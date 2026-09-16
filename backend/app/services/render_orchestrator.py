import os
import shutil
import time
import logging
from io import BytesIO
from decimal import Decimal
from typing import List, Tuple, Dict, Any, Optional
from uuid import UUID
from sqlalchemy.orm import Session
from backend.app.core.config import settings
from backend.app.exceptions.custom_exceptions import AdapterUnavailableError, ExternalServiceError, NotFoundError, RenderError
from backend.app.models.job import Job, JobStatus
from backend.app.models.project import Project, Scene, GeneratedAsset, CostLedger, CostStage, AssetType, AssetStatus
from backend.app.services.job_state_machine import JobStateMachine
from backend.app.services.ffmpeg_composer import FFmpegComposer
from backend.app.providers.whisper_adapter import WhisperAdapter
from backend.app.providers.subtitle import SubtitleCompilationRequest, SubtitleStyle
from backend.app.providers.speech import WordTimestamp
from backend.app.repositories.job import job_repository
from backend.app.repositories.project import project_repository

logger = logging.getLogger(__name__)

RESOLUTION_MAP = {
    "16:9": (1920, 1080),
    "9:16": (1080, 1920),
    "1:1": (1080, 1080)
}


def map_words_to_timeline(scene_word_specs: List[tuple], fade_used: float) -> List[WordTimestamp]:
    """Lays each scene's word timings onto the final concatenated timeline.

    Each crossfade overlaps adjacent scenes by `fade_used` seconds, so scene i starts
    at sum(previous durations) - i*fade_used rather than at the naive cumulative sum.

    Prefers the TTS engine's own per-word timings when the lane supplies them. Falls
    back to spreading words evenly across the clip when it does not — which is a real
    compromise, not a neutral one: uniform spacing gives "extraordinarily" exactly as
    much screen time as "a", so word-level captions visibly drift against the speech.

    Today only the ElevenLabs lane returns true alignments; kokoro_local, piper and
    replicate_xtts all synthesize uniform estimates internally, so they land in the
    same place either way. Closing that gap on the free lane needs a real forced-
    alignment pass (the current WhisperAdapter does no ASR — it only formats SRT).

    Args:
        scene_word_specs: Per scene, (narration_text, voice_duration, scene_duration,
            tts_word_timestamps or None).
        fade_used: Crossfade overlap between adjacent scenes, in seconds.

    Returns:
        Word timestamps in global timeline order.
    """
    global_word_timestamps: List[WordTimestamp] = []
    scene_start = 0.0

    for narration, voice_duration, scene_duration, tts_words in scene_word_specs:
        if tts_words:
            for w in tts_words:
                global_word_timestamps.append(
                    WordTimestamp(
                        word=w["word"],
                        start_time=scene_start + w["start_time"],
                        end_time=scene_start + w["end_time"],
                    )
                )
        else:
            words = narration.split()
            word_dur = voice_duration / max(len(words), 1)
            logger.warning(
                f"caption_sync: no TTS word timings for this scene; captions fall back to "
                f"uniform {word_dur:.3f}s/word spacing and will drift against the speech."
            )
            for w_idx, word in enumerate(words):
                global_word_timestamps.append(
                    WordTimestamp(
                        word=word,
                        start_time=scene_start + w_idx * word_dur,
                        end_time=scene_start + (w_idx + 1) * word_dur,
                    )
                )
        scene_start += scene_duration - fade_used

    return global_word_timestamps


class RenderOrchestrator:
    """Service coordinates video file assembly, audio mixing, subtitle burning, and storage finalization."""

    def __init__(self, db: Session):
        self.db = db
        self.state_machine = JobStateMachine(db)
        self.composer = FFmpegComposer()

    def _log_cost(self, job_id: Any, stage: CostStage, estimated_cost: float, unit: str) -> None:
        """Logs render stage costs to the CostLedger."""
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

    async def _download_asset_to_local(self, storage, asset_path: str, local_dest: str) -> None:
        """Helper to download assets from StorageProvider or HTTP URLs to local temp path."""
        if asset_path.startswith("http://") or asset_path.startswith("https://"):
            import httpx
            async with httpx.AsyncClient() as client:
                res = await client.get(asset_path)
                if res.status_code != 200:
                    raise RenderError(f"Failed downloading external stock asset: {asset_path}")
                data_bytes = res.content
        elif asset_path.startswith("file://"):
            # LocalStorageProvider.upload() returns "file://<absolute-path>", which
            # is what's persisted as GeneratedAsset.storage_path — not a key relative
            # to base_directory, so it can't go through storage.download() unchanged.
            local_path = asset_path[len("file://"):]
            if not os.path.exists(local_path):
                raise RenderError(f"Local asset file not found: {local_path}")
            with open(local_path, "rb") as f:
                data_bytes = f.read()
        else:
            stream = await storage.download(asset_path)
            data_bytes = stream.getvalue()

        with open(local_dest, "wb") as f:
            f.write(data_bytes)

    async def render_video(self, job_id: Any) -> GeneratedAsset:
        """Downloads, letterboxes, composites, concatenates, transcribes, and encodes the final MP4 video."""
        clean_job_id = UUID(str(job_id)) if not isinstance(job_id, UUID) else job_id

        # 1. Retrieve job & project metadata
        job = job_repository.get(self.db, clean_job_id)
        if not job:
            raise NotFoundError(f"Job {job_id} not found.")

        project = project_repository.get(self.db, job.project_id)
        
        # Determine aspect ratio resolutions
        aspect_ratio = project.aspect_ratio or "9:16"
        width, height = RESOLUTION_MAP.get(aspect_ratio, (1080, 1920))

        # Retrieve scenes in sequential index order
        scenes = self.db.query(Scene).filter_by(job_id=clean_job_id).order_by(Scene.scene_index).all()
        if not scenes:
            raise RenderError("Cannot render video for job with zero planned scenes.")

        # Setup temp storage directory for this job execution
        temp_dir = os.path.join(settings.TEMP_DIRECTORY, f"render_{clean_job_id}")
        os.makedirs(temp_dir, exist_ok=True)

        from backend.app.api.dependencies import get_storage_provider
        storage = get_storage_provider()
        whisper = WhisperAdapter(storage)

        try:
            logger.info(f"Initiating render composition pipeline for job {clean_job_id} in {temp_dir}...")
            
            # Step A: Process scene-by-scene visual + audio mixing
            scene_mixed_paths = []
            scene_word_specs = []  # (narration_text, voice_duration, scene_duration, tts_word_timestamps)
            has_precise_alignment = []
            timeline_offset = 0.0

            for idx, scene in enumerate(scenes):
                # Download scene visual clip. A scene may have BOTH a still
                # (consistency-chain IMAGE row) and a VIDEO_CLIP animated from
                # it — the moving clip must always win, so query it explicitly
                # instead of relying on unordered .first() over both types.
                visual_asset = self.db.query(GeneratedAsset).filter_by(
                    job_id=job.id,
                    scene_id=scene.id,
                    asset_type=AssetType.VIDEO_CLIP
                ).first() or self.db.query(GeneratedAsset).filter_by(
                    job_id=job.id,
                    scene_id=scene.id,
                    asset_type=AssetType.IMAGE
                ).first()

                if not visual_asset:
                    raise RenderError(f"Missing video/image asset for scene index {scene.scene_index}")

                # Download voiceover audio clip
                voice_asset = self.db.query(GeneratedAsset).filter_by(
                    job_id=job.id,
                    scene_id=scene.id,
                    asset_type=AssetType.VOICEOVER
                ).first()

                if not voice_asset:
                    raise RenderError(f"Missing voiceover audio asset for scene index {scene.scene_index}")

                local_vis = os.path.join(temp_dir, f"scene_{idx}_raw.mp4")
                local_voice = os.path.join(temp_dir, f"scene_{idx}_voice.wav")
                local_scaled = os.path.join(temp_dir, f"scene_{idx}_scaled.mp4")
                local_fitted = os.path.join(temp_dir, f"scene_{idx}_fitted.mp4")
                local_mixed = os.path.join(temp_dir, f"scene_{idx}_mixed.mp4")

                # Download visual and audio files
                await self._download_asset_to_local(storage, visual_asset.storage_path, local_vis)
                await self._download_asset_to_local(storage, voice_asset.storage_path, local_voice)

                # Pace the scene by its actual narration length, not the
                # planned estimate — this keeps subtitles in sync and stops
                # clips from freezing on their last frame under long audio.
                voice_duration = self.composer.probe_duration(local_voice)
                if voice_duration <= 0.0:
                    voice_duration = scene.duration_seconds or 3.0
                scene_duration = voice_duration + 0.35  # small breath between scenes

                # Letterbox/scale scene video clip to match project aspect ratio
                self.composer.scale_and_pad_video(local_vis, local_scaled, width, height)

                # Loop/trim the clip so its length matches the narration
                self.composer.fit_video_to_duration(local_scaled, local_fitted, scene_duration)

                # Mix voiceover onto scaled scene video clip
                self.composer.mix_voiceover_on_video(local_fitted, local_voice, local_mixed)
                scene_mixed_paths.append(local_mixed)

                timestamps = voice_asset.word_timestamps
                is_precisely_aligned = voice_asset.generator_name == "elevenlabs" and bool(timestamps)
                if not is_precisely_aligned and settings.CAPTION_ALIGNMENT_PROVIDER == "elevenlabs":
                    try:
                        aligned = await whisper.force_align_audio(local_voice, scene.narration_text or "")
                        if aligned:
                            timestamps = [word.model_dump() for word in aligned]
                            is_precisely_aligned = True
                    except (AdapterUnavailableError, ExternalServiceError) as alignment_exc:
                        logger.warning(
                            "Caption alignment unavailable for scene %s: %s. "
                            "Using readable non-animated captions.",
                            scene.scene_index,
                            alignment_exc,
                        )

                scene_word_specs.append(
                    (scene.narration_text or "", voice_duration, scene_duration, timestamps)
                )
                has_precise_alignment.append(is_precisely_aligned)
                timeline_offset += scene_duration

            # Step B: Concatenate scene clips — crossfade transitions when
            # enabled and safe (small scene counts only; the demuxer concat is
            # the OOM-proof path), falling back to the plain cut on any error.
            concat_path = os.path.join(temp_dir, "concat.mp4")
            fade_used = 0.0
            if (
                settings.TRANSITION_STYLE == "crossfade"
                and 2 <= len(scene_mixed_paths) <= 8
            ):
                try:
                    self.composer.concatenate_with_crossfade(scene_mixed_paths, concat_path, fade_duration=0.25)
                    fade_used = 0.25
                except RenderError as fade_exc:
                    logger.warning(f"Crossfade concat failed ({fade_exc}); falling back to cut transitions.")
            if fade_used == 0.0:
                self.composer.concatenate_scenes(scene_mixed_paths, concat_path)

            # Map word timestamps onto the final timeline. Each crossfade
            # overlaps the scenes by fade_used seconds, so scene i starts at
            # sum(previous durations) - i*fade_used.
            global_word_timestamps = map_words_to_timeline(scene_word_specs, fade_used)
            timeline_offset -= fade_used * max(0, len(scene_word_specs) - 1)

            # Step C: Mix backing music under video
            music_asset = self.db.query(GeneratedAsset).filter_by(
                job_id=job.id,
                scene_id=None,
                asset_type=AssetType.MUSIC
            ).first()

            final_mixed_path = os.path.join(temp_dir, "mixed_music.mp4")
            if music_asset:
                local_music = os.path.join(temp_dir, "music.mp3")
                await self._download_asset_to_local(storage, music_asset.storage_path, local_music)
                self.composer.mix_background_music(concat_path, local_music, final_mixed_path, db_level=-18.0)
            else:
                shutil.copy(concat_path, final_mixed_path)

            # Step D: Run Whisper transcription and compile subtitles SRT file
            srt_path = os.path.join(temp_dir, "subtitles.srt")
            sub_storage_path = f"{settings.ENVIRONMENT}/{clean_job_id}/output/subtitles.srt"

            # Execute Whisper transcription to local SRT + upload to storage
            srt_url = await whisper.transcribe_audio_to_srt_url(
                audio_path_local=final_mixed_path,
                word_timestamps=global_word_timestamps,
                storage_path=sub_storage_path
            )
            # transcribe_audio_to_srt_url only uploads to the StorageProvider and
            # returns a URL — it never writes the local srt_path that the ffmpeg
            # subtitle burn step below needs, so fetch it back to disk.
            await self._download_asset_to_local(storage, srt_url, srt_path)

            # Register subtitles as a GeneratedAsset
            sub_asset = GeneratedAsset(
                job_id=job.id,
                scene_id=None,
                asset_type=AssetType.SUBTITLE_FILE,
                generator_name="whisper",
                storage_path=sub_storage_path,
                generation_cost=Decimal("0.0000"),
                status=AssetStatus.GENERATED
            )
            self.db.add(sub_asset)

            # Step E: Burn captions and execute final encode. Phase C default:
            # word-level animated ASS captions built from the same word
            # timeline as the SRT; CAPTION_STYLE=minimal (or any ASS failure)
            # falls back to the proven SRT lower-thirds — captions must never
            # kill a render.
            final_mp4_path = os.path.join(temp_dir, "final.mp4")
            ass_burned = False
            if settings.CAPTIONS_ENABLED and settings.CAPTION_STYLE in ("pop", "karaoke") and global_word_timestamps and all(has_precise_alignment):
                try:
                    from backend.app.providers.storage import store_bytes
                    from backend.app.services.caption_builder import build_ass_captions

                    ass_content = build_ass_captions(
                        global_word_timestamps,
                        width=width,
                        height=height,
                        style=settings.CAPTION_STYLE,
                        font_name=settings.CAPTION_FONT,
                        uppercase=settings.CAPTION_UPPERCASE,
                        active_color=settings.CAPTION_ACTIVE_COLOR,
                    )
                    ass_path = os.path.join(temp_dir, "captions.ass")
                    with open(ass_path, "w", encoding="utf-8") as af:
                        af.write(ass_content)
                    ass_url = await store_bytes(
                        storage,
                        f"{settings.ENVIRONMENT}/{clean_job_id}/output/captions.ass",
                        ass_content.encode("utf-8"),
                        "text/plain",
                    )
                    self.db.add(GeneratedAsset(
                        job_id=job.id,
                        scene_id=None,
                        asset_type=AssetType.SUBTITLE_FILE,
                        generator_name=f"caption_builder_{settings.CAPTION_STYLE}",
                        storage_path=f"{settings.ENVIRONMENT}/{clean_job_id}/output/captions.ass",
                        generation_cost=Decimal("0.0000"),
                        status=AssetStatus.GENERATED
                    ))
                    self.composer.burn_ass_captions_and_encode(
                        video_path=final_mixed_path,
                        ass_path=ass_path,
                        output_path=final_mp4_path,
                        fonts_dir=settings.CAPTION_FONTS_DIR,
                        bitrate_kbps=4000,
                        title=project.title
                    )
                    ass_burned = True
                except Exception as caption_exc:
                    logger.warning(
                        f"Animated caption burn failed for job {clean_job_id}: {caption_exc}. "
                        "Falling back to SRT lower-thirds."
                    )
            elif settings.CAPTIONS_ENABLED and settings.CAPTION_STYLE in ("pop", "karaoke"):
                logger.info(
                    "Skipping animated captions for job %s because at least one scene has no real word alignment.",
                    clean_job_id,
                )
            if not ass_burned:
                self.composer.burn_subtitles_and_encode(
                    video_path=final_mixed_path,
                    srt_path=srt_path,
                    output_path=final_mp4_path,
                    bitrate_kbps=4000,
                    title=project.title
                )

            # Step F: Upload final video file to StorageProvider
            final_storage_path = f"{settings.ENVIRONMENT}/{clean_job_id}/output/final.mp4"
            with open(final_mp4_path, "rb") as final_f:
                final_buffer = BytesIO(final_f.read())
            
            uploaded_mp4_url = await storage.upload(final_storage_path, final_buffer, "video/mp4")

            # Register Final Video GeneratedAsset
            final_asset = GeneratedAsset(
                job_id=job.id,
                scene_id=None,
                asset_type=AssetType.VIDEO_CLIP,
                generator_name="ffmpeg",
                storage_path=final_storage_path,
                generation_cost=Decimal("0.0000"),
                status=AssetStatus.GENERATED
            )
            self.db.add(final_asset)
            
            # Log cost ledger record for the render stage
            # Estimating cost proportional to real rendering duration overhead
            render_duration = timeline_offset
            estimated_gpu_seconds = render_duration * 1.5
            self._log_cost(
                job_id=clean_job_id,
                stage=CostStage.RENDER,
                estimated_cost=estimated_gpu_seconds,
                unit="gpu_seconds"
            )

            self.db.commit()
            return final_asset

        except Exception as e:
            logger.error(f"Unhandled render pipeline error for job {clean_job_id}: {e}")
            raise e
            
        finally:
            # Clean up temp folder regardless of success or failure
            if os.path.exists(temp_dir):
                logger.info(f"Cleaning up rendering temp directory: {temp_dir}")
                shutil.rmtree(temp_dir)
