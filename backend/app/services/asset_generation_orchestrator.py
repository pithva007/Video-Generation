import time
import os
import logging
import asyncio
import subprocess
import tempfile
from decimal import Decimal
from io import BytesIO
from typing import List, Tuple, Dict, Any, Optional
from uuid import UUID
from sqlalchemy.orm import Session
from backend.app.core.config import settings
from backend.app.exceptions.custom_exceptions import ExternalServiceError, NotFoundError, AdapterUnavailableError
from backend.app.models.job import Job, JobStatus
from backend.app.models.project import Project, Scene, ScenePrompt, ResearchArtifact, GeneratedAsset, CostLedger, CostStage, AssetType, AssetStatus
from backend.app.providers import (
    FLUXAdapter, WanAdapter, LTXAdapter, CogVideoXAdapter, ReplicateWanProvider, HFSpaceVideoProvider,
    XTTSAdapter, ReplicateXTTSProvider, KokoroLocalProvider, AudioCraftAdapter,
)
from backend.app.providers.image import ImageGenerationRequest
from backend.app.providers.video import VideoGenerationRequest
from backend.app.providers.speech import SpeechGenerationRequest
from backend.app.providers.music import MusicGenerationRequest, MusicGenerationResponse
from backend.app.services.job_state_machine import JobStateMachine
from backend.app.repositories.job import job_repository
from backend.app.repositories.project import project_repository

logger = logging.getLogger(__name__)

class AssetGenerationOrchestrator:
    """Service orchestrating AI generation models execution, fallbacks, cost ledgering, and S3 persistence."""

    def __init__(self, db: Session):
        self.db = db
        self.state_machine = JobStateMachine(db)

    def _log_cost(self, job_id: Any, stage: CostStage, estimated_cost: float, unit: str) -> None:
        """Logs cost to the CostLedger."""
        clean_job_id = UUID(str(job_id)) if not isinstance(job_id, UUID) else job_id
        ledger = CostLedger(
            job_id=clean_job_id,
            stage=stage,
            estimated_cost=Decimal(str(round(estimated_cost, 4))),
            actual_cost=Decimal(str(round(estimated_cost, 4))),
            unit=unit
        )
        self.db.add(ledger)
        self.db.commit()

    async def generate_scene_visual(self, job_id: Any, scene_id: Any) -> GeneratedAsset:
        """Determines visual source (stock vs image/video generation fallback chain) and persists generated assets."""
        clean_job_id = UUID(str(job_id)) if not isinstance(job_id, UUID) else job_id
        clean_scene_id = UUID(str(scene_id)) if not isinstance(scene_id, UUID) else scene_id

        scene = self.db.query(Scene).filter_by(id=clean_scene_id).first()
        if not scene:
            raise NotFoundError(f"Scene {scene_id} not found.")

        job = job_repository.get(self.db, clean_job_id)
        project = project_repository.get(self.db, job.project_id)

        # 1. Check for stock assets (stock_licensed confirmed). Scene-linked
        # artifacts win; otherwise draw from the job-wide pool. Rotate by
        # scene_index (preferring moving footage over stills) so each scene
        # gets distinct visuals instead of every scene reusing the first row.
        scene_stock = self.db.query(ResearchArtifact).filter(
            ResearchArtifact.job_id == job.id,
            ResearchArtifact.scene_id == scene.id,
            ResearchArtifact.source_type == "stock_licensed",
            ResearchArtifact.license_status == "licensed"
        ).order_by(ResearchArtifact.created_at).all()

        job_stock = scene_stock or self.db.query(ResearchArtifact).filter(
            ResearchArtifact.job_id == job.id,
            ResearchArtifact.source_type == "stock_licensed",
            ResearchArtifact.license_status == "licensed"
        ).order_by(ResearchArtifact.created_at).all()

        stock_artifact = None
        if job_stock:
            videos = [a for a in job_stock if a.artifact_type.value == "video_clip"]
            pool = videos or job_stock
            stock_artifact = pool[(scene.scene_index or 0) % len(pool)]

        if stock_artifact and not settings.FORCE_AI_VIDEO_GENERATION:
            logger.info(f"Scene {scene_id} visual: found stock asset. Skipping AI generation.")
            asset = GeneratedAsset(
                job_id=job.id,
                scene_id=scene.id,
                asset_type=AssetType.VIDEO_CLIP if stock_artifact.artifact_type.value == "video_clip" else AssetType.IMAGE,
                generator_name="stock",
                storage_path=stock_artifact.source_url,
                generation_cost=Decimal("0.0000"),
                status=AssetStatus.GENERATED
            )
            self.db.add(asset)
            self.db.commit()
            return asset

        # 2. Cache Miss / research_gap - Generate Visuals
        logger.info(f"Scene {scene_id} visual: cache miss/research_gap. Initiating AI visual generation pipeline.")
        
        prompt = scene.visual_prompt or scene.visual_description or "A beautiful cinematic visual."
        aspect_ratio = project.aspect_ratio
        
        # Step A: Image Generation (FLUX) with Batching support.
        # The generated image is not consumed by any of the video generators
        # below (they are all text-to-video, prompt-only) — it exists only as
        # a standalone visual. Skip it gracefully when no image provider is
        # configured rather than blocking video generation on it.
        from backend.app.api.dependencies import get_storage_provider
        storage = get_storage_provider()
        image_path = f"{settings.ENVIRONMENT}/{clean_job_id}/generating_assets/image/scene_{scene.scene_index}.png"

        if not settings.FLUX_API_URL:
            logger.info(f"No image provider configured (FLUX_API_URL unset); skipping standalone image generation for scene {scene_id}.")
        elif settings.BATCH_WINDOW_SECONDS > 0:
            from backend.app.services.batch_image_queue import BatchImageQueue
            batch_queue = BatchImageQueue()
            prompt_hash = await batch_queue.add_request(
                job_id=str(clean_job_id),
                scene_id=str(clean_scene_id),
                prompt=prompt,
                aspect_ratio=aspect_ratio,
                target_image_path=image_path
            )
            # Wait for batch worker to generate the image
            result = await batch_queue.wait_for_result(prompt_hash)
            if not result:
                raise ExternalServiceError(f"Batch image generation timed out for hash {prompt_hash}")
        else:
            flux = FLUXAdapter(storage)
            try:
                img_res = await flux.generate_image(ImageGenerationRequest(
                    prompt=prompt,
                    aspect_ratio=aspect_ratio,
                    storage_path=image_path
                ))

                # Log cost
                self._log_cost(
                    job_id=clean_job_id,
                    stage=CostStage.IMAGE_GEN,
                    estimated_cost=0.03,
                    unit="api_calls"
                )
            except Exception as e:
                logger.error(f"FLUX image generation failed for scene {scene_id}: {e}")
                raise e

        # Step B: Video Generation Fallback Chain.
        # When VIDEO_PROVIDER=replicate/hf_space, try that provider first;
        # self-hosted adapters remain in the chain as later fallbacks (they
        # no-op with AdapterUnavailableError when unconfigured).
        adapters = []
        if settings.VIDEO_PROVIDER == "replicate":
            adapters.append(("replicate_wan", ReplicateWanProvider(storage)))
        elif settings.VIDEO_PROVIDER == "hf_space":
            adapters.append(("hf_space", HFSpaceVideoProvider(storage)))
        adapters += [
            ("wan", WanAdapter(storage)),
            ("ltx", LTXAdapter(storage)),
            ("cogvideox", CogVideoXAdapter(storage))
        ]
        
        video_path = f"{settings.ENVIRONMENT}/{clean_job_id}/generating_assets/video/scene_{scene.scene_index}.mp4"
        last_error = None
        video_asset = None
        chosen_generator = None

        video_costs = {"hf_space": Decimal("0.0000")}

        for name, adapter in adapters:
            try:
                logger.info(f"Attempting video generation for scene {scene_id} using {name}...")
                vid_res = await adapter.generate_video(VideoGenerationRequest(
                    prompt=prompt,
                    aspect_ratio=aspect_ratio,
                    duration_seconds=scene.duration_seconds or 3.0,
                    storage_path=video_path
                ))

                # Log cost
                self._log_cost(
                    job_id=clean_job_id,
                    stage=CostStage.video_gen,
                    estimated_cost=float(video_costs.get(name, Decimal("0.1500"))),
                    unit="api_calls"
                )

                video_asset = vid_res
                chosen_generator = name
                break
            except (AdapterUnavailableError, ExternalServiceError) as exc:
                logger.warning(f"Video generator {name} failed: {exc}. Trying next in fallback chain.")
                last_error = exc
                continue

        if not video_asset:
            raise ExternalServiceError(
                f"All video generators in the fallback chain failed. Last error: {last_error}"
            )

        # Write GeneratedAsset for Video
        asset = GeneratedAsset(
            job_id=job.id,
            scene_id=scene.id,
            asset_type=AssetType.VIDEO_CLIP,
            generator_name=chosen_generator,
            storage_path=video_asset.video_url,
            generation_cost=video_costs.get(chosen_generator, Decimal("0.1500")),
            status=AssetStatus.GENERATED
        )
        self.db.add(asset)
        self.db.commit()
        return asset

    async def generate_scene_voice(self, job_id: Any, scene_id: Any) -> GeneratedAsset:
        """Generates TTS voiceover for a scene and uploads it to storage."""
        clean_job_id = UUID(str(job_id)) if not isinstance(job_id, UUID) else job_id
        clean_scene_id = UUID(str(scene_id)) if not isinstance(scene_id, UUID) else scene_id

        scene = self.db.query(Scene).filter_by(id=clean_scene_id).first()
        if not scene:
            raise NotFoundError(f"Scene {scene_id} not found.")

        job = job_repository.get(self.db, clean_job_id)
        from backend.app.api.dependencies import get_storage_provider
        storage = get_storage_provider()

        if settings.TTS_PROVIDER == "replicate":
            xtts = ReplicateXTTSProvider(storage)
        elif settings.TTS_PROVIDER == "kokoro_local":
            xtts = KokoroLocalProvider(storage)
        else:
            xtts = XTTSAdapter(storage)
        voice_path = f"{settings.ENVIRONMENT}/{clean_job_id}/generating_assets/voice/scene_{scene.scene_index}.wav"

        narration = scene.narration_text or "No voice."

        try:
            logger.info(f"Generating voiceover for scene {scene_id}...")
            voice_res = await xtts.generate_speech(SpeechGenerationRequest(
                text=narration,
                voice_profile_id="standard_male",
                storage_path=voice_path
            ))
            
            tts_generator_names = {"replicate": "replicate_xtts", "kokoro_local": "kokoro_local"}
            tts_costs = {"replicate": Decimal("0.0100"), "kokoro_local": Decimal("0.0000")}
            voice_cost = tts_costs.get(settings.TTS_PROVIDER, Decimal("0.0100"))

            # Log cost
            self._log_cost(
                job_id=clean_job_id,
                stage=CostStage.VOICE_GEN,
                estimated_cost=float(voice_cost),
                unit="api_calls"
            )

            # Write GeneratedAsset
            asset = GeneratedAsset(
                job_id=job.id,
                scene_id=scene.id,
                asset_type=AssetType.VOICEOVER,
                generator_name=tts_generator_names.get(settings.TTS_PROVIDER, "xtts"),
                storage_path=voice_res.audio_url,
                generation_cost=voice_cost,
                status=AssetStatus.GENERATED
            )
            self.db.add(asset)
            
            # Update scene duration with actual voice clip duration
            scene.duration_seconds = voice_res.duration_seconds
            self.db.add(scene)
            
            self.db.commit()
            return asset
        except Exception as e:
            logger.error(f"Voice generation failed for scene {scene_id}: {e}")
            raise e

    async def _generate_silent_track_bytes(self, duration_seconds: float) -> bytes:
        """Synthesizes a silent MP3 of the given duration via ffmpeg, used as a
        fallback backing track when no music provider is configured."""

        def _run() -> bytes:
            with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tmp:
                tmp_path = tmp.name
            try:
                subprocess.run(
                    [
                        settings.FFMPEG_PATH, "-y",
                        "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
                        "-t", str(max(duration_seconds, 1.0)),
                        "-q:a", "9",
                        "-acodec", "libmp3lame",
                        tmp_path,
                    ],
                    check=True, capture_output=True, timeout=30,
                )
                with open(tmp_path, "rb") as f:
                    return f.read()
            finally:
                if os.path.exists(tmp_path):
                    os.unlink(tmp_path)

        return await asyncio.to_thread(_run)

    async def generate_job_music(self, job_id: Any) -> GeneratedAsset:
        """Generates background track for a job and uploads it to storage.

        Falls back to a silent track when no music provider is configured
        (AudioCraft is not required to get a first video out)."""
        clean_job_id = UUID(str(job_id)) if not isinstance(job_id, UUID) else job_id

        job = job_repository.get(self.db, clean_job_id)
        project = project_repository.get(self.db, job.project_id)

        from backend.app.api.dependencies import get_storage_provider
        storage = get_storage_provider()

        audiocraft = AudioCraftAdapter(storage)
        music_path = f"{settings.ENVIRONMENT}/{clean_job_id}/generating_assets/music/bg_track.mp3"

        prompt = f"Upbeat corporate electronic background music, style {project.style}"

        try:
            try:
                logger.info(f"Generating backing music track for job {job_id}...")
                music_res = await audiocraft.generate_music(MusicGenerationRequest(
                    prompt=prompt,
                    duration_seconds=project.duration,
                    storage_path=music_path
                ))
                generator_name = "audiocraft"
                cost = Decimal("0.0500")
            except AdapterUnavailableError:
                logger.warning(f"No music provider configured for job {job_id}; falling back to a silent backing track.")
                silent_bytes = await self._generate_silent_track_bytes(project.duration)
                uploaded_url = await storage.upload(music_path, BytesIO(silent_bytes), "audio/mp3")
                music_res = MusicGenerationResponse(
                    audio_url=uploaded_url,
                    generation_id="gen_silent_fallback",
                    duration_seconds=project.duration,
                    latency_seconds=0.0
                )
                generator_name = "silent_fallback"
                cost = Decimal("0.0000")

            # Log cost
            self._log_cost(
                job_id=clean_job_id,
                stage=CostStage.MUSIC_GEN,
                estimated_cost=float(cost),
                unit="api_calls"
            )

            # Write GeneratedAsset
            asset = GeneratedAsset(
                job_id=job.id,
                scene_id=None,
                asset_type=AssetType.MUSIC,
                generator_name=generator_name,
                storage_path=music_res.audio_url,
                generation_cost=cost,
                status=AssetStatus.GENERATED
            )
            self.db.add(asset)
            self.db.commit()
            return asset
        except Exception as e:
            logger.error(f"Music generation failed for job {job_id}: {e}")
            raise e

    def finalize_generation(self, job_id: Any) -> None:
        """Transitions job state to assets_complete."""
        clean_job_id = UUID(str(job_id)) if not isinstance(job_id, UUID) else job_id
        self.state_machine.transition_to(
            job_id=clean_job_id,
            to_status=JobStatus.ASSETS_COMPLETE,
            reason="All scene media and backing music generated successfully."
        )
