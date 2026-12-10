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
        # artifacts win unconditionally. Job-wide artifacts are assigned in
        # scene_index order, but we first exclude any artifact already claimed
        # by another scene's GeneratedAsset to prevent concurrent Celery tasks
        # from assigning the same stock clip to multiple scenes.
        scene_stock = self.db.query(ResearchArtifact).filter(
            ResearchArtifact.job_id == job.id,
            ResearchArtifact.scene_id == scene.id,
            ResearchArtifact.source_type == "stock_licensed",
            ResearchArtifact.license_status == "licensed"
        ).order_by(ResearchArtifact.created_at).all()

        stock_artifact = None
        if scene_stock:
            # Scene-linked stock always wins — no dedup needed, it belongs here.
            stock_artifact = scene_stock[0]
        elif settings.STOCK_ASSETS_ENABLED and not settings.FORCE_AI_VIDEO_GENERATION:
            # Job-wide stock: find artifacts NOT already consumed by another scene.
            # Query existing GeneratedAsset rows with generator_name="stock" to
            # build the exclusion set, preventing concurrent scenes from taking
            # the same clip.
            used_urls = {
                row.storage_path
                for row in self.db.query(GeneratedAsset).filter(
                    GeneratedAsset.job_id == job.id,
                    GeneratedAsset.generator_name == "stock",
                ).all()
            }

            job_stock_all = self.db.query(ResearchArtifact).filter(
                ResearchArtifact.job_id == job.id,
                ResearchArtifact.source_type == "stock_licensed",
                ResearchArtifact.license_status == "licensed"
            ).order_by(ResearchArtifact.created_at).all()

            videos = [
                a for a in job_stock_all
                if a.artifact_type.value == "video_clip" and a.source_url not in used_urls
            ]
            pool = videos or [
                a for a in job_stock_all if a.source_url not in used_urls
            ]

            if pool:
                # Assign in scene_index order so each scene gets a unique clip.
                # If we've already used all available clips, fall through to AI.
                stock_index = scene.scene_index or 0
                stock_artifact = pool[stock_index % len(pool)] if stock_index >= len(pool) else pool[stock_index]
                # Log a warning when the pool is exhausted and we're cycling.
                if stock_index >= len(pool):
                    logger.warning(
                        f"Stock pool exhausted for job {job_id}: only {len(pool)} unused clip(s) "
                        f"available for scene_index={stock_index}. Falling back to AI generation "
                        f"to avoid repeating footage."
                    )
                    stock_artifact = None  # force AI lane

        if stock_artifact and settings.STOCK_ASSETS_ENABLED and not settings.FORCE_AI_VIDEO_GENERATION:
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
        
        from backend.app.services.consistency import (
            apply_kit_to_prompt,
            generate_consistent_image,
            load_identity_kit,
        )

        kit = load_identity_kit(self.db, project)

        # The image model and the video model need DIFFERENT prompts. Feeding one string
        # to both means the diffusion model silently discards the camera verbs while the
        # video model gets nothing from "35mm lens, shallow depth of field" — and any
        # hologram/UI/text language in the concept gets baked into the still as garbled
        # pseudo-lettering, which is the loudest "AI generated" tell there is.
        # AssetDecomposer splits them; fall back to the shared prompt when a scene was
        # planned before decomposition existed (or when it is switched off).
        sp = scene.scene_prompt
        shared = scene.visual_prompt or scene.visual_description or "A beautiful cinematic visual."
        image_base = (sp.image_prompt if sp and sp.image_prompt else None) or shared
        video_base = (sp.video_prompt if sp and sp.video_prompt else None) or shared

        prompt = apply_kit_to_prompt(image_base, kit)  # still generation
        video_prompt_text = apply_kit_to_prompt(video_base, kit)  # motion generation
        negative_prompt = (kit.negative_prompt if kit else "") or ""
        seed = kit.seed if kit else -1
        aspect_ratio = project.aspect_ratio
        
        # Step A: Consistency chain (Gemini ref-conditioned -> fal -> FLUX).
        # The generated still is BOTH a standalone visual AND the source frame
        # for the motion / image-to-video lanes below. Conditioning every scene
        # on the IdentityKit's master reference image is what keeps the same
        # character across all scenes on low-cost models.
        from backend.app.api.dependencies import get_storage_provider
        storage = get_storage_provider()
        image_path = f"{settings.ENVIRONMENT}/{clean_job_id}/generating_assets/image/scene_{scene.scene_index}.png"

        # TEMPORARY: Skip image generation if provider quota exhausted
        # Create a simple placeholder so Ken Burns has something to animate
        generated_image = None
        image_provider = None
        
        # Try to generate image, but don't fail if it doesn't work
        try:
            generated_image, image_provider = await generate_consistent_image(
                storage, prompt, negative_prompt, aspect_ratio, image_path, kit
            )
            if generated_image:
                scene.image_url = generated_image
                self.db.add(scene)
                image_costs = {"fal": Decimal("0.0300"), "gemini": Decimal("0.0390")}
                image_cost = image_costs.get(image_provider, Decimal("0.0000"))
                self.db.add(GeneratedAsset(
                    job_id=job.id,
                    scene_id=scene.id,
                    asset_type=AssetType.IMAGE,
                    generator_name=image_provider or "unknown",
                    storage_path=generated_image,
                    generation_cost=image_cost,
                    status=AssetStatus.GENERATED
                ))
                self.db.commit()
                self._log_cost(
                    job_id=clean_job_id,
                    stage=CostStage.IMAGE_GEN,
                    estimated_cost=float(image_cost),
                    unit="api_calls"
                )
        except Exception as e:
            logger.warning(f"Image generation failed for scene {scene_id}: {e}. Continuing with video-only generation.")

        # Step B: Video lane resolution.
        # Campaign lane wins; otherwise settings.VIDEO_PROVIDER (extended with
        # 'motion' and 'i2v'). Ken Burns is ALWAYS the final fallback when a
        # scene image exists, so the pipeline never dies holding a still.
        from backend.app.providers.kenburns_adapter import KenBurnsAdapter

        lane = settings.VIDEO_PROVIDER
        if getattr(project, "campaign_id", None):
            from backend.app.models.campaign import Campaign
            campaign = self.db.query(Campaign).filter_by(id=project.campaign_id).first()
            if campaign:
                lane = campaign.lane
        # A promoted project outranks its campaign: the campaign fanned out cheaply,
        # and this one video earned the expensive lane on its own merits.
        if getattr(project, "lane_override", None):
            lane = project.lane_override
        # Campaign "t2v" means the legacy text-to-video chain, which must still
        # honor the platform's configured provider (replicate/hf_space/...).
        if lane == "t2v":
            lane = settings.VIDEO_PROVIDER

        adapters = []
        if lane == "motion":
            # Ken Burns requires an image - only use if we have one
            if generated_image:
                adapters = [("kenburns", KenBurnsAdapter(storage))]
            else:
                # No image available, skip to text-to-video
                adapters = [("hf_space", HFSpaceVideoProvider(storage))]
        elif lane in ("i2v", "fal_i2v"):
            # Both engines animate the SAME pinned still, so they are interchangeable
            # here. Ken Burns stays appended as the last resort: if the paid engine is
            # down or out of credit, the scene still ships with motion rather than
            # failing the whole job on a held frame.
            if settings.I2V_PROVIDER == "replicate":
                from backend.app.providers.replicate_i2v import ReplicateI2VProvider
                adapters = [("replicate_i2v", ReplicateI2VProvider(storage))]
            else:
                from backend.app.providers.fal_adapter import FalI2VAdapter
                adapters = [("fal_i2v", FalI2VAdapter(storage))]
            # Only add Ken Burns if we have an image
            if generated_image:
                adapters.append(("kenburns", KenBurnsAdapter(storage)))
        else:
            if lane == "replicate":
                adapters.append(("replicate_wan", ReplicateWanProvider(storage)))
            elif lane == "hf_space":
                adapters.append(("hf_space", HFSpaceVideoProvider(storage)))
            # Skip local model adapters (wan, ltx, cogvideox) - not installed
            # Only add Ken Burns if we have an image to animate
            if generated_image:
                adapters.append(("kenburns", KenBurnsAdapter(storage)))
        
        video_path = f"{settings.ENVIRONMENT}/{clean_job_id}/generating_assets/video/scene_{scene.scene_index}.mp4"
        last_error = None
        video_asset = None
        chosen_generator = None

        # Prices come from services.pricing, which the SpendGuard also reads. A second
        # copy here is how a budget cap drifts away from the bill it is supposed to cap.
        from backend.app.services.pricing import video_cost_per_clip

        for name, adapter in adapters:
            try:
                logger.info(f"Attempting video generation for scene {scene_id} using {name}...")
                vid_res = await adapter.generate_video(VideoGenerationRequest(
                    # Motion prompt, not the still prompt. The video model needs verbs
                    # ("slow dolly-in"), not the lens and lighting terms that produced
                    # the frame it is animating.
                    prompt=video_prompt_text,
                    negative_prompt=negative_prompt,
                    aspect_ratio=aspect_ratio,
                    duration_seconds=scene.duration_seconds or 3.0,
                    seed=seed,
                    image_url=(generated_image or None),
                    storage_path=video_path,
                    scene_index=scene.scene_index,
                    variation_key=str(project.id),
                ))

                # Log cost
                self._log_cost(
                    job_id=clean_job_id,
                    stage=CostStage.VIDEO_GEN,
                    estimated_cost=float(video_cost_per_clip(name)),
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
            generation_cost=video_cost_per_clip(chosen_generator),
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

        from backend.app.services.consistency import load_identity_kit
        kit = load_identity_kit(self.db, scene.project)
        voice_profile_id = kit.voice_id if kit and kit.voice_id else settings.DEFAULT_VOICE_ID

        if settings.TTS_PROVIDER == "elevenlabs":
            from backend.app.providers.elevenlabs_tts import ElevenLabsTTSAdapter
            xtts = ElevenLabsTTSAdapter(storage)
        elif settings.TTS_PROVIDER == "replicate":
            xtts = ReplicateXTTSProvider(storage)
        elif settings.TTS_PROVIDER == "kokoro_local":
            xtts = KokoroLocalProvider(storage)
        elif settings.TTS_PROVIDER == "piper":
            from backend.app.providers.piper_tts import PiperTTSProvider
            xtts = PiperTTSProvider(storage)
        else:
            xtts = XTTSAdapter(storage)
        voice_path = f"{settings.ENVIRONMENT}/{clean_job_id}/generating_assets/voice/scene_{scene.scene_index}.wav"

        narration = scene.narration_text or "No voice."

        try:
            logger.info(f"Generating voiceover for scene {scene_id}...")
            voice_res = await xtts.generate_speech(SpeechGenerationRequest(
                text=narration,
                voice_profile_id=voice_profile_id,
                storage_path=voice_path
            ))
            
            tts_generator_names = {"replicate": "replicate_xtts", "kokoro_local": "kokoro_local", "elevenlabs": "elevenlabs", "piper": "piper"}
            tts_costs = {"replicate": Decimal("0.0100"), "kokoro_local": Decimal("0.0000"), "elevenlabs": Decimal("0.0200"), "piper": Decimal("0.0000")}
            voice_cost = tts_costs.get(settings.TTS_PROVIDER, Decimal("0.0100"))

            # Log cost
            self._log_cost(
                job_id=clean_job_id,
                stage=CostStage.VOICE_GEN,
                estimated_cost=float(voice_cost),
                unit="api_calls"
            )

            # Write GeneratedAsset. Carry the TTS engine's own word timings through to
            # the renderer: it is the only place they exist, and without them captions
            # fall back to uniform spacing and drift out of sync with the speech.
            asset = GeneratedAsset(
                job_id=job.id,
                scene_id=scene.id,
                asset_type=AssetType.VOICEOVER,
                generator_name=tts_generator_names.get(settings.TTS_PROVIDER, "xtts"),
                storage_path=voice_res.audio_url,
                generation_cost=voice_cost,
                status=AssetStatus.GENERATED,
                word_timestamps=[w.model_dump() for w in voice_res.word_timestamps] or None,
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

        music_path = f"{settings.ENVIRONMENT}/{clean_job_id}/generating_assets/music/bg_track.mp3"

        prompt = f"Upbeat corporate electronic background music, style {project.style}"

        # MUSIC_PROVIDER=local_library picks a user-supplied CC0 track from
        # assets/music (deterministic per kit seed); anything else keeps the
        # AudioCraft-or-silent behavior. Every branch degrades to the silent
        # fallback — a missing bed must never fail the job.
        if settings.MUSIC_PROVIDER == "local_library":
            from backend.app.providers.local_music import LocalMusicLibraryAdapter
            provider, provider_name, provider_cost = LocalMusicLibraryAdapter(storage), "local_library", Decimal("0.0000")
        else:
            provider, provider_name, provider_cost = AudioCraftAdapter(storage), "audiocraft", Decimal("0.0500")

        from backend.app.services.consistency import load_identity_kit
        kit = load_identity_kit(self.db, project)

        try:
            try:
                logger.info(f"Generating backing music track for job {job_id} via {provider_name}...")
                music_res = await provider.generate_music(MusicGenerationRequest(
                    prompt=prompt,
                    duration_seconds=project.duration,
                    storage_path=music_path,
                    style=project.style or "",
                    seed=(kit.seed if kit else -1),
                ))
                generator_name = provider_name
                cost = provider_cost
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
