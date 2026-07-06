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
    # The stock short-circuit only fires when FORCE_AI_VIDEO_GENERATION is off;
    # pin it explicitly so the test doesn't inherit the developer's .env (where
    # it is deliberately ON) and fall through to live AI provider calls.
    from backend.app.core.config import settings as app_settings
    with patch.object(app_settings, "FORCE_AI_VIDEO_GENERATION", False):
        asset = await orchestrator.generate_scene_visual(str(job_id), str(scene_id))

    # Assert visual generation was skipped and marked generator=stock
    assert asset.generator_name == "stock"
    assert asset.asset_type == AssetType.VIDEO_CLIP
    assert asset.storage_path == "https://pexels.com/stock-video.mp4"
    assert asset.status == AssetStatus.GENERATED


@pytest.mark.asyncio
@patch("backend.app.providers.kenburns_adapter.KenBurnsAdapter.generate_video")
@patch("backend.app.providers.cogvideox_adapter.CogVideoXAdapter.generate_video")
@patch("backend.app.providers.ltx_adapter.LTXAdapter.generate_video")
@patch("backend.app.providers.wan_adapter.WanAdapter.generate_video")
@patch("backend.app.providers.hf_space_video.HFSpaceVideoProvider.generate_video")
@patch("backend.app.services.consistency.generate_consistent_image")
async def test_orchestrator_video_generation_fallback(
    mock_consistent_image, mock_hf, mock_wan, mock_ltx, mock_cogvideox, mock_kenburns, db_session: Session
):
    """Every AI video provider fails → Ken Burns (the universal final fallback)
    animates the consistency-chain still, and the pipeline never dies."""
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

    # Consistency chain produces the scene still via pollinations (free).
    mock_consistent_image.return_value = ("development/img/scene_0.png", "pollinations")

    # Every AI video provider in the legacy/t2v chain fails...
    mock_hf.side_effect = ExternalServiceError("ZeroGPU quota exhausted.")
    mock_wan.side_effect = AdapterUnavailableError("Wan API not configured.")
    mock_ltx.side_effect = AdapterUnavailableError("LTX API not configured.")
    mock_cogvideox.side_effect = AdapterUnavailableError("CogVideoX API not configured.")
    # ...so Ken Burns animates the still as the guaranteed last resort.
    mock_kenburns.return_value = VideoGenerationResponse(
        video_url="development/video/scene_0.mp4", generation_id="kb", seed=1, duration_seconds=5.0, latency_seconds=0.5
    )

    from backend.app.core.config import settings as app_settings
    orchestrator = AssetGenerationOrchestrator(db_session)
    with patch.object(app_settings, "VIDEO_PROVIDER", "hf_space"):
        asset = await orchestrator.generate_scene_visual(str(job_id), str(scene_id))

    # Assert the chain fell all the way through to Ken Burns
    assert asset.generator_name == "kenburns"
    assert asset.storage_path == "development/video/scene_0.mp4"
    assert asset.status == AssetStatus.GENERATED
    assert float(asset.generation_cost) == 0.0
    mock_hf.assert_awaited_once()
    mock_kenburns.assert_awaited_once()
    # Ken Burns received the consistent still as its source frame
    kb_request = mock_kenburns.await_args.args[0]
    assert kb_request.image_url == "development/img/scene_0.png"

    # The still is registered with its REAL free generator and zero cost
    image_asset = db_session.query(GeneratedAsset).filter_by(job_id=job_id, asset_type=AssetType.IMAGE).first()
    assert image_asset is not None
    assert image_asset.generator_name == "pollinations"
    assert float(image_asset.generation_cost) == 0.0

    # Cost ledger: image_gen (0.0, free provider) then video_gen (0.0, kenburns)
    ledgers = db_session.query(CostLedger).filter_by(job_id=job_id).all()
    assert len(ledgers) == 2
    assert ledgers[0].stage == CostStage.IMAGE_GEN
    assert float(ledgers[0].actual_cost) == 0.0
    assert ledgers[1].stage == CostStage.video_gen
    assert float(ledgers[1].actual_cost) == 0.0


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
