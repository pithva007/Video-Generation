import pytest
import json
from decimal import Decimal
from uuid import UUID
from unittest.mock import MagicMock, AsyncMock, patch
from sqlalchemy.orm import Session
from backend.app.models.job import Job, JobStatus
from backend.app.models.project import Project, Scene, ResearchArtifact, GeneratedAsset, CostLedger, ArtifactType, SourceType, LicenseStatus, AssetType, AssetStatus, CostStage
from backend.app.services.asset_generation_orchestrator import AssetGenerationOrchestrator
from backend.app.exceptions.custom_exceptions import AdapterUnavailableError, ExternalServiceError
from backend.app.providers import ImageGenerationResponse, VideoGenerationResponse, SpeechGenerationResponse, MusicGenerationResponse, WordTimestamp

@pytest.fixture
def mock_storage():
    storage = MagicMock()
    storage.upload = AsyncMock(return_value="https://s3.bucket/path/asset.png")
    return storage


@pytest.mark.asyncio
async def test_flux_adapter_unconfigured_error(mock_storage):
    from backend.app.providers.flux_adapter import FLUXAdapter
    from backend.app.providers.image import ImageGenerationRequest
    
    # Empty url triggers AdapterUnavailableError
    adapter = FLUXAdapter(storage=mock_storage, api_url=None)
    with pytest.raises(AdapterUnavailableError):
        await adapter.generate_image(ImageGenerationRequest(prompt="test"))


@pytest.mark.asyncio
@patch("httpx.AsyncClient")
async def test_flux_adapter_happy_path(mock_httpx_client, mock_storage):
    from backend.app.providers.flux_adapter import FLUXAdapter
    from backend.app.providers.image import ImageGenerationRequest
    
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.headers = {"content-type": "image/png"}
    mock_response.content = b"fake_image_bytes"
    
    # Configure httpx client mock
    mock_client_instance = AsyncMock()
    mock_client_instance.post.return_value = mock_response
    mock_httpx_client.return_value.__aenter__.return_value = mock_client_instance

    adapter = FLUXAdapter(storage=mock_storage, api_url="http://flux-server/generate")
    res = await adapter.generate_image(ImageGenerationRequest(prompt="cinematic visual", aspect_ratio="9:16"))
    
    assert res.image_url == "https://s3.bucket/path/asset.png"
    assert "gen_flux_" in res.generation_id


@pytest.mark.asyncio
async def test_orchestrator_stock_asset_skip(db_session: Session):
    job_id = UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfa")
    project_id = UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfb")
    scene_id = UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfc")
    workspace_id = UUID("028f9d0c-a33f-7e04-8b65-68a529e71dfb")

    job = Job(id=job_id, project_id=project_id, workspace_id=workspace_id, status=JobStatus.PLANNING_COMPLETE)
    project = Project(id=project_id, user_id=job_id, workspace_id=workspace_id, title="Title", script="Script.", duration=10.0, aspect_ratio="9:16", style="cinematic")
    scene = Scene(id=scene_id, project_id=project_id, job_id=job_id, scene_index=0, duration_seconds=5.0)
    
    # Stock artifact already confirmed for this scene
    artifact = ResearchArtifact(
        id=UUID("038f9d0c-a33f-7e04-8b65-68a529e71dfa"),
        job_id=job_id,
        scene_id=scene_id,
        artifact_type=ArtifactType.VIDEO_CLIP,
        source_url="https://pexels.com/stock-video.mp4",
        source_type=SourceType.STOCK_LICENSED,
        license_status=LicenseStatus.LICENSED
    )
    
    db_session.add(job)
    db_session.add(project)
    db_session.add(scene)
    db_session.add(artifact)
    db_session.commit()

    orchestrator = AssetGenerationOrchestrator(db_session)
    asset = await orchestrator.generate_scene_visual(str(job_id), str(scene_id))

    # Assert visual generation was skipped and marked generator=stock
    assert asset.generator_name == "stock"
    assert asset.asset_type == AssetType.VIDEO_CLIP
    assert asset.storage_path == "https://pexels.com/stock-video.mp4"
    assert asset.status == AssetStatus.GENERATED


@pytest.mark.asyncio
@patch("backend.app.providers.flux_adapter.FLUXAdapter.generate_image")
@patch("backend.app.providers.wan_adapter.WanAdapter.generate_video")
@patch("backend.app.providers.ltx_adapter.LTXAdapter.generate_video")
@patch("backend.app.providers.cogvideox_adapter.CogVideoXAdapter.generate_video")
async def test_orchestrator_video_generation_fallback(
    mock_cogvideox, mock_ltx, mock_wan, mock_flux, db_session: Session
):
    job_id = UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfa")
    project_id = UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfb")
    scene_id = UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfc")
    workspace_id = UUID("028f9d0c-a33f-7e04-8b65-68a529e71dfb")

    job = Job(id=job_id, project_id=project_id, workspace_id=workspace_id, status=JobStatus.PLANNING_COMPLETE)
    project = Project(id=project_id, user_id=job_id, workspace_id=workspace_id, title="Title", script="Script.", duration=10.0, aspect_ratio="9:16", style="cinematic")
    scene = Scene(id=scene_id, project_id=project_id, job_id=job_id, scene_index=0, duration_seconds=5.0)
    db_session.add(job)
    db_session.add(project)
    db_session.add(scene)
    db_session.commit()

    # Configure Mocks
    # Flux image succeeds
    mock_flux.return_value = ImageGenerationResponse(image_url="http://s3/img.png", generation_id="1", seed=1, latency_seconds=0.1)
    
    # 1. Wan fails with AdapterUnavailableError
    mock_wan.side_effect = AdapterUnavailableError("Wan API not configured.")
    # 2. LTX succeeds!
    mock_ltx.return_value = VideoGenerationResponse(video_url="https://s3/ltx_clip.mp4", generation_id="2", seed=2, duration_seconds=5.0, latency_seconds=0.5)

    orchestrator = AssetGenerationOrchestrator(db_session)
    asset = await orchestrator.generate_scene_visual(str(job_id), str(scene_id))

    # Assert fallback chain tried LTX and succeeded
    assert asset.generator_name == "ltx"
    assert asset.storage_path == "https://s3/ltx_clip.mp4"
    assert asset.status == AssetStatus.GENERATED

    # Assert cost ledger contains both image_gen and ltx/video_gen entries
    ledgers = db_session.query(CostLedger).filter_by(job_id=job_id).all()
    assert len(ledgers) == 2
    assert ledgers[0].stage == CostStage.IMAGE_GEN
    assert ledgers[1].stage == CostStage.video_gen


@pytest.mark.asyncio
@patch("backend.app.workers.rendering_tasks.render_video_composite_task.run")
@patch("backend.app.services.asset_generation_orchestrator.AssetGenerationOrchestrator.generate_scene_visual")
@patch("backend.app.services.asset_generation_orchestrator.AssetGenerationOrchestrator.generate_scene_voice")
@patch("backend.app.services.asset_generation_orchestrator.AssetGenerationOrchestrator.generate_job_music")
def test_celery_task_generation_pipeline(
    mock_music, mock_voice, mock_visual, mock_render, db_session: Session, celery_eager_mode
):
    from backend.app.workers.asset_tasks import generate_assets_task

    job_id = UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfa")
    project_id = UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfb")
    scene_id = UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfc")
    workspace_id = UUID("028f9d0c-a33f-7e04-8b65-68a529e71dfb")

    job = Job(id=job_id, project_id=project_id, workspace_id=workspace_id, status=JobStatus.PLANNING_COMPLETE)
    project = Project(id=project_id, user_id=job_id, workspace_id=workspace_id, title="Title", script="Script.", duration=10.0, aspect_ratio="9:16", style="cinematic")
    scene = Scene(id=scene_id, project_id=project_id, job_id=job_id, scene_index=0, duration_seconds=5.0)
    db_session.add(job)
    db_session.add(project)
    db_session.add(scene)
    db_session.commit()

    # Mock orchestrator methods called by sub-tasks
    mock_visual.return_value = GeneratedAsset(job_id=job_id, scene_id=scene_id, asset_type=AssetType.VIDEO_CLIP, generator_name="wan", storage_path="path", status=AssetStatus.GENERATED)
    mock_voice.return_value = GeneratedAsset(job_id=job_id, scene_id=scene_id, asset_type=AssetType.VOICEOVER, generator_name="xtts", storage_path="path", status=AssetStatus.GENERATED)
    mock_music.return_value = GeneratedAsset(job_id=job_id, scene_id=None, asset_type=AssetType.MUSIC, generator_name="audiocraft", storage_path="path", status=AssetStatus.GENERATED)

    # Run the coordinator synchronously; in eager mode the dispatched chord
    # (scene chains -> music -> finalize -> render) executes inline. Render is
    # mocked out so the assets stage's terminal status remains observable.
    result = generate_assets_task.apply(args=[str(job_id), "dummy"]).get()
    assert result["status"] == "dispatched"
    assert result["scene_count"] == 1

    # Verify job status transitions to assets_complete
    db_session.refresh(job)
    assert job.status == JobStatus.ASSETS_COMPLETE
