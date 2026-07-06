"""End-to-end pipeline integration test (claude.md §4).

Drives ONE job through the real Celery task chain in eager mode —
created → queued → researching → planning → generating_assets →
assets_complete → rendering → completed — with:

- a REAL LocalStorageProvider rooted in a pytest tmp directory,
- REAL FFmpeg work (Ken Burns motion render, silent music synth, scene
  scaling/concat, subtitle burn) over real media bytes,
- and every EXTERNAL provider (LLM research/planning, image generation,
  TTS) mocked at the adapter boundary, per the testing standards.

Asserts the terminal state AND that a playable final.mp4 exists on disk.
"""
import os
import shutil
import subprocess
import wave
from contextlib import ExitStack
from io import BytesIO
from unittest.mock import patch
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.models.job import Job, JobStatus
from backend.app.models.project import (
    AssetType,
    GeneratedAsset,
    Project,
    Scene,
    SceneType,
)
from backend.app.providers.local_storage import LocalStorageProvider
from backend.app.providers.speech import SpeechGenerationResponse
from backend.app.services.ffmpeg_composer import FFmpegComposer
from backend.app.services.job_state_machine import JobStateMachine

WORKSPACE_ID = uuid4()
VOICE_SECONDS = 1.0

_FFMPEG = settings.FFMPEG_PATH if os.path.exists(settings.FFMPEG_PATH) else shutil.which("ffmpeg")
_FFPROBE = settings.FFPROBE_PATH if os.path.exists(settings.FFPROBE_PATH) else shutil.which("ffprobe")

# The end-to-end render is REAL FFmpeg work. On hosts without ffmpeg (all of
# it lives in the worker image) skip instead of faking the render — run this
# suite inside the container: docker exec -w /workspace vg_backend \
#   python -m pytest tests/integration -q
pytestmark = pytest.mark.skipif(
    not (_FFMPEG and _FFPROBE),
    reason="ffmpeg+ffprobe required (run inside vg_backend/vg_worker container)",
)


def _make_wav_bytes(duration: float = VOICE_SECONDS, rate: int = 16000) -> bytes:
    """A real (silent) mono WAV so ffprobe/ffmpeg treat it as genuine audio."""
    buf = BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x00" * int(rate * duration))
    return buf.getvalue()


def _make_png_bytes(tmp_path, ffmpeg_path: str) -> bytes:
    """A real PNG frame (via lavfi) for the Ken Burns motion lane to animate."""
    out = tmp_path / "still_source.png"
    subprocess.run(
        [ffmpeg_path, "-y", "-f", "lavfi", "-i", "color=c=orange:s=270x480",
         "-frames:v", "1", str(out)],
        check=True, capture_output=True,
    )
    return out.read_bytes()


@pytest.mark.integration
def test_job_pipeline_created_to_completed_renders_final_mp4(
    db_session: Session, celery_eager_mode, tmp_path
):
    ffmpeg_path = _FFMPEG
    storage_root = tmp_path / "storage"
    storage = LocalStorageProvider(base_directory=str(storage_root))
    png_bytes = _make_png_bytes(tmp_path, ffmpeg_path)

    # ---- Seed the job at its true starting point --------------------------
    project = Project(
        id=uuid4(), user_id=uuid4(), workspace_id=WORKSPACE_ID,
        title="Integration Smoke", script="Bees dance. Bees make honey.",
        duration=3.0, aspect_ratio="9:16", style="cinematic",
    )
    job = Job(id=uuid4(), project_id=project.id, workspace_id=WORKSPACE_ID, status=JobStatus.CREATED)
    db_session.add_all([project, job])
    db_session.commit()
    JobStateMachine(db_session).transition_to(job.id, JobStatus.QUEUED, reason="Integration dispatch.")

    # ---- Stage fakes at the documented service/adapter boundaries ---------
    async def fake_run_research(self, job_id):
        sm = JobStateMachine(db_session)
        sm.transition_to(job_id, JobStatus.RESEARCHING, reason="itest")
        sm.transition_to(job_id, JobStatus.RESEARCH_COMPLETE, reason="itest")

    async def fake_plan_scenes(self, job_id):
        sm = JobStateMachine(db_session)
        sm.transition_to(job_id, JobStatus.PLANNING, reason="itest")
        for idx, line in enumerate(["Bees dance to talk.", "Bees make honey for winter."]):
            db_session.add(Scene(
                project_id=project.id, job_id=job.id, scene_index=idx,
                scene_type=SceneType.HOOK if idx == 0 else SceneType.BODY,
                narration_text=line, visual_description=f"Cinematic bee shot {idx}",
                duration_seconds=VOICE_SECONDS,
            ))
        db_session.commit()
        sm.transition_to(job_id, JobStatus.PLANNING_COMPLETE, reason="itest")

    async def fake_consistent_image(storage_arg, prompt, negative, aspect, storage_path, kit):
        # Store REAL image bytes where the chain would have — Ken Burns then
        # animates them with real FFmpeg.
        await storage_arg.upload(storage_path, BytesIO(png_bytes), "image/png")
        return storage_path, "pollinations"

    async def fake_generate_speech(self, request):
        uploaded = await storage.upload(request.storage_path, BytesIO(_make_wav_bytes()), "audio/wav")
        return SpeechGenerationResponse(
            audio_url=uploaded, generation_id="itest_tts",
            duration_seconds=VOICE_SECONDS, word_timestamps=[], latency_seconds=0.01,
        )

    with ExitStack() as stack:
        for target, value in [
            ("VIDEO_PROVIDER", "motion"),        # Ken Burns lane: $0, no network
            ("TTS_PROVIDER", "self_hosted"),     # routes to the patched XTTSAdapter
            ("MUSIC_PROVIDER", "silent"),        # exercise the silent-track fallback path
            ("TRANSITION_STYLE", "cut"),         # deterministic per-scene durations for the duration assert
            ("CAPTION_STYLE", "minimal"),        # keep the SRT lower-thirds contract this test asserts
            ("TEMP_DIRECTORY", str(tmp_path / "temp")),
            ("FFMPEG_PATH", ffmpeg_path),        # silent-music synth uses it directly
        ]:
            stack.enter_context(patch.object(settings, target, value))
        stack.enter_context(patch(
            "backend.app.api.dependencies.get_storage_provider", return_value=storage))
        stack.enter_context(patch(
            "backend.app.services.research_orchestrator.ResearchOrchestrator.run_research",
            new=fake_run_research))
        stack.enter_context(patch(
            "backend.app.services.planner.PlannerService.plan_and_persist_scenes",
            new=fake_plan_scenes))
        stack.enter_context(patch(
            "backend.app.services.consistency.generate_consistent_image",
            new=fake_consistent_image))
        stack.enter_context(patch(
            "backend.app.providers.xtts_adapter.XTTSAdapter.generate_speech",
            new=fake_generate_speech))
        # pytest.ini points AUDIOCRAFT_API_URL at a mock endpoint whose fake
        # bytes aren't real MP3 data — force "no provider" so the orchestrator
        # exercises its REAL ffmpeg silent-track fallback instead.
        from backend.app.exceptions.custom_exceptions import AdapterUnavailableError
        stack.enter_context(patch(
            "backend.app.providers.audiocraft_adapter.AudioCraftAdapter.generate_music",
            side_effect=AdapterUnavailableError("no music provider configured")))

        from backend.app.workers.orchestrator import build_pipeline_chain
        build_pipeline_chain(str(job.id), str(project.id)).apply_async()

    # ---- Terminal state ----------------------------------------------------
    db_session.refresh(job)
    db_session.refresh(project)
    assert job.status == JobStatus.COMPLETED
    assert project.status == "RENDERED"

    # ---- Every artifact class was produced and registered -------------------
    def assets_of(kind):
        return db_session.query(GeneratedAsset).filter_by(job_id=job.id, asset_type=kind).all()

    scene_clips = [a for a in assets_of(AssetType.VIDEO_CLIP) if a.scene_id is not None]
    assert len(scene_clips) == 2
    assert all(a.generator_name == "kenburns" for a in scene_clips)
    assert all(a.generator_name == "pollinations" for a in assets_of(AssetType.IMAGE))
    assert len(assets_of(AssetType.VOICEOVER)) == 2
    assert [a.generator_name for a in assets_of(AssetType.MUSIC)] == ["silent_fallback"]
    assert [a.generator_name for a in assets_of(AssetType.SUBTITLE_FILE)] == ["whisper"]

    # ---- A real, playable final MP4 exists in storage ----------------------
    final_path = storage_root / settings.ENVIRONMENT / str(job.id) / "output" / "final.mp4"
    assert final_path.exists() and final_path.stat().st_size > 0
    duration = FFmpegComposer().probe_duration(str(final_path))
    expected = 2 * (VOICE_SECONDS + 0.35)  # voice + per-scene breath
    assert duration == pytest.approx(expected, abs=0.5)
