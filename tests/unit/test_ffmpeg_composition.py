import pytest
import os
import shutil
from uuid import UUID
from unittest.mock import MagicMock, AsyncMock, patch
from sqlalchemy.orm import Session
from backend.app.models.job import Job, JobStatus
from backend.app.models.project import Project, Scene, GeneratedAsset, CostLedger, AssetType, AssetStatus, CostStage
from backend.app.services.render_orchestrator import RenderOrchestrator
from backend.app.exceptions.custom_exceptions import RenderError
from backend.app.services.ffmpeg_composer import FFmpegComposer

@pytest.fixture
def mock_storage():
    storage = MagicMock()
    # Echo the storage key back (as LocalStorageProvider does) instead of an
    # https:// URL — the orchestrator fetches the uploaded SRT back to disk,
    # and an http-shaped URL would send that fetch through a live HTTP client.
    storage.upload = AsyncMock(side_effect=lambda path, data, content_type: f"stored/{path}")
    storage.download = AsyncMock(return_value=MagicMock(getvalue=lambda: b"fake_media_bytes"))
    return storage


VOICE_DURATION_S = 5.0
# render_orchestrator paces each scene at voice duration + a 0.35s breath
SCENE_BREATH_S = 0.35


@pytest.fixture
def mock_composer():
    composer = MagicMock()
    composer.has_audio_stream.return_value = True
    # probe_duration must return a real float: the orchestrator compares it to
    # 0.0 and paces the scene timeline (and the render cost ledger) with it.
    composer.probe_duration.return_value = VOICE_DURATION_S

    # Simulate FFmpeg output file creation when running commands
    def fake_cmd_execution(*args, **kwargs):
        output_path = kwargs.get("output_path")
        if not output_path:
            # Scan arguments backwards for the output filename ending with .mp4 or .srt
            for arg in reversed(args):
                if isinstance(arg, str) and (arg.endswith(".mp4") or arg.endswith(".srt")):
                    output_path = arg
                    break
        if output_path:
            with open(output_path, "w") as f:
                f.write("fake_mp4_contents")

    composer.scale_and_pad_video.side_effect = fake_cmd_execution
    composer.fit_video_to_duration.side_effect = fake_cmd_execution
    composer.mix_voiceover_on_video.side_effect = fake_cmd_execution
    composer.concatenate_scenes.side_effect = fake_cmd_execution
    composer.mix_background_music.side_effect = fake_cmd_execution
    composer.burn_subtitles_and_encode.side_effect = fake_cmd_execution
    return composer


@pytest.mark.asyncio
@pytest.mark.parametrize("aspect_ratio,expected_res", [
    ("16:9", (1920, 1080)),
    ("9:16", (1080, 1920)),
    ("1:1", (1080, 1080))
])
@patch("backend.app.api.dependencies.get_storage_provider")
async def test_render_pipeline_happy_path(
    mock_get_storage, aspect_ratio, expected_res, db_session: Session, mock_storage, mock_composer
):
    mock_get_storage.return_value = mock_storage
    
    job_id = UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfa")
    project_id = UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfb")
    scene_id = UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfc")
    workspace_id = UUID("028f9d0c-a33f-7e04-8b65-68a529e71dfb")

    job = Job(id=job_id, project_id=project_id, workspace_id=workspace_id, status=JobStatus.GENERATING_ASSETS)
    project = Project(id=project_id, user_id=job_id, workspace_id=workspace_id, title="Title", script="Script.", duration=10.0, aspect_ratio=aspect_ratio, style="cinematic")
    scene = Scene(id=scene_id, project_id=project_id, job_id=job_id, scene_index=0, duration_seconds=5.0, narration_text="Mock narrate text.")
    
    # Generated assets from Phase 6
    vis_asset = GeneratedAsset(job_id=job_id, scene_id=scene_id, asset_type=AssetType.VIDEO_CLIP, generator_name="wan", storage_path="path/video.mp4", status=AssetStatus.GENERATED)
    voice_asset = GeneratedAsset(job_id=job_id, scene_id=scene_id, asset_type=AssetType.VOICEOVER, generator_name="xtts", storage_path="path/voice.wav", status=AssetStatus.GENERATED)
    music_asset = GeneratedAsset(job_id=job_id, scene_id=None, asset_type=AssetType.MUSIC, generator_name="audiocraft", storage_path="path/music.mp3", status=AssetStatus.GENERATED)

    db_session.add(job)
    db_session.add(project)
    db_session.add(scene)
    db_session.add(vis_asset)
    db_session.add(voice_asset)
    db_session.add(music_asset)
    db_session.commit()

    orchestrator = RenderOrchestrator(db_session)
    orchestrator.composer = mock_composer

    # Run video render
    final_asset = await orchestrator.render_video(str(job_id))
    
    # Verify final MP4 is registered
    assert final_asset.generator_name == "ffmpeg"
    assert final_asset.asset_type == AssetType.VIDEO_CLIP
    assert final_asset.storage_path.endswith(f"{job_id}/output/final.mp4")

    # Verify subtitle track is compiled and registered
    sub_asset = db_session.query(GeneratedAsset).filter_by(job_id=job_id, asset_type=AssetType.SUBTITLE_FILE).first()
    assert sub_asset is not None
    assert sub_asset.generator_name == "whisper"

    # Verify CostLedger entry for render stage: timeline = voice + breath, ×1.5 gpu-s
    ledger = db_session.query(CostLedger).filter_by(job_id=job_id, stage=CostStage.RENDER).first()
    assert ledger is not None
    assert ledger.unit == "gpu_seconds"
    assert float(ledger.estimated_cost) == pytest.approx((VOICE_DURATION_S + SCENE_BREATH_S) * 1.5)


@pytest.mark.asyncio
@patch("backend.app.api.dependencies.get_storage_provider")
async def test_render_pipeline_failure_and_cleanup(
    mock_get_storage, db_session: Session, mock_storage
):
    mock_get_storage.return_value = mock_storage
    
    job_id = UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfa")
    project_id = UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfb")
    scene_id = UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfc")
    workspace_id = UUID("028f9d0c-a33f-7e04-8b65-68a529e71dfb")

    job = Job(id=job_id, project_id=project_id, workspace_id=workspace_id, status=JobStatus.GENERATING_ASSETS)
    project = Project(id=project_id, user_id=job_id, workspace_id=workspace_id, title="Title", script="Script.", duration=10.0, aspect_ratio="9:16", style="cinematic")
    scene = Scene(id=scene_id, project_id=project_id, job_id=job_id, scene_index=0, duration_seconds=5.0, narration_text="Mock narrate text.")
    
    vis_asset = GeneratedAsset(job_id=job_id, scene_id=scene_id, asset_type=AssetType.VIDEO_CLIP, generator_name="wan", storage_path="path/video.mp4", status=AssetStatus.GENERATED)
    voice_asset = GeneratedAsset(job_id=job_id, scene_id=scene_id, asset_type=AssetType.VOICEOVER, generator_name="xtts", storage_path="path/voice.wav", status=AssetStatus.GENERATED)

    db_session.add(job)
    db_session.add(project)
    db_session.add(scene)
    db_session.add(vis_asset)
    db_session.add(voice_asset)
    db_session.commit()

    # Fail FFmpeg during scaling to trigger RenderError
    failing_composer = MagicMock()
    failing_composer.probe_duration.return_value = VOICE_DURATION_S
    failing_composer.scale_and_pad_video.side_effect = RenderError("FFmpeg process crashed", details={"stderr": "out of memory"})

    orchestrator = RenderOrchestrator(db_session)
    orchestrator.composer = failing_composer

    with pytest.raises(RenderError):
        await orchestrator.render_video(str(job_id))

    # Verify temp dir cleanup: check that no temp directories matching the job ID remain on disk
    temp_dir_path = os.path.join(os.getenv("TEMP_DIRECTORY", "./temp"), f"render_{job_id}")
    assert not os.path.exists(temp_dir_path)


@pytest.mark.asyncio
@patch("backend.app.api.dependencies.get_storage_provider")
def test_celery_rendering_task_failure_propagation(
    mock_get_storage, db_session: Session, mock_storage, celery_eager_mode
):
    from backend.app.workers.rendering_tasks import render_video_composite_task
    mock_get_storage.return_value = mock_storage
    
    job_id = UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfa")
    project_id = UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfb")
    scene_id = UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfc")
    workspace_id = UUID("028f9d0c-a33f-7e04-8b65-68a529e71dfb")

    job = Job(id=job_id, project_id=project_id, workspace_id=workspace_id, status=JobStatus.ASSETS_COMPLETE)
    project = Project(id=project_id, user_id=job_id, workspace_id=workspace_id, title="Title", script="Script.", duration=10.0, aspect_ratio="9:16", style="cinematic")
    scene = Scene(id=scene_id, project_id=project_id, job_id=job_id, scene_index=0, duration_seconds=5.0, narration_text="Mock narrate text.")
    
    vis_asset = GeneratedAsset(job_id=job_id, scene_id=scene_id, asset_type=AssetType.VIDEO_CLIP, generator_name="wan", storage_path="path/video.mp4", status=AssetStatus.GENERATED)
    voice_asset = GeneratedAsset(job_id=job_id, scene_id=scene_id, asset_type=AssetType.VOICEOVER, generator_name="xtts", storage_path="path/voice.wav", status=AssetStatus.GENERATED)

    db_session.add(job)
    db_session.add(project)
    db_session.add(scene)
    db_session.add(vis_asset)
    db_session.add(voice_asset)
    db_session.commit()

    # Fail FFmpeg during scaling in the Celery worker task run
    failing_composer = MagicMock()
    failing_composer.probe_duration.return_value = VOICE_DURATION_S
    failing_composer.scale_and_pad_video.side_effect = RenderError("FFmpeg failed", details={"stderr": "invalid codec"})

    # Patch composer instantiations inside the orchestrator
    with patch("backend.app.services.render_orchestrator.FFmpegComposer", return_value=failing_composer):
        with pytest.raises(RenderError):
            render_video_composite_task.apply(args=[str(job_id), str(project_id)]).get()

    # Verify job status transitions to FAILED
    db_session.refresh(job)
    assert job.status == JobStatus.FAILED
    assert job.failure_stage == "rendering"
    assert "invalid codec" in job.failure_reason
