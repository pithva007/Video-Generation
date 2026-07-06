import pytest
import json
import time
from io import BytesIO
from unittest.mock import MagicMock, AsyncMock, patch
from uuid import uuid4, UUID
from decimal import Decimal
from sqlalchemy.orm import Session

# 1. Test batch_image_generation_task and _generate_and_distribute_images
@pytest.mark.asyncio
async def test_generate_and_distribute_images_success(db_session: Session):
    from backend.app.workers.batch_tasks import _generate_and_distribute_images
    from backend.app.models.project import CostLedger, CostStage
    
    prompt_hash = "mock_hash_123"
    prompt = "beautiful sunset"
    aspect_ratio = "1:1"
    job_id = uuid4()
    scene_id = uuid4()
    target_path = "mock/output/scene.png"
    
    # Mock Redis client
    mock_redis = MagicMock()
    mock_redis.set.return_value = True # Lock acquired
    
    queue_data = [
        {
            "job_id": str(job_id),
            "scene_id": str(scene_id),
            "target_image_path": target_path
        }
    ]
    mock_redis.get.return_value = json.dumps(queue_data)
    
    # Mock Storage provider — batch_tasks goes through the store_bytes/
    # fetch_bytes compat shims, which use upload/download on a raw provider.
    mock_storage = MagicMock(spec=["upload", "download"])
    mock_storage.download = AsyncMock(return_value=BytesIO(b"fake_image_bytes"))
    mock_storage.upload = AsyncMock(return_value="file://stored.png")
    
    # Mock FLUXAdapter
    mock_flux = MagicMock()
    mock_flux.generate_image = AsyncMock(return_value=MagicMock())
    
    with patch("backend.app.workers.batch_tasks.redis_client", mock_redis), \
         patch("backend.app.workers.batch_tasks.get_storage_provider", return_value=mock_storage), \
         patch("backend.app.workers.batch_tasks.FLUXAdapter", return_value=mock_flux), \
         patch("backend.app.workers.batch_tasks.SessionLocal", return_value=db_session):
         
        await _generate_and_distribute_images(prompt_hash, prompt, aspect_ratio)
        
    # Verify Redis interactions
    mock_redis.set.assert_any_call(f"batch:image:lock:{prompt_hash}", "1", ex=60, nx=True)
    mock_redis.setex.assert_called_with(f"batch:image:result:{prompt_hash}", 3600, target_path)
    mock_redis.delete.assert_any_call(f"batch:image:queue:{prompt_hash}")
    
    # Verify CostLedger entry in DB — self-hosted FLUX batch images are free
    ledger = db_session.query(CostLedger).filter_by(job_id=job_id).first()
    assert ledger is not None
    assert ledger.stage == CostStage.IMAGE_GEN
    assert ledger.actual_cost == Decimal("0.0000")

@pytest.mark.asyncio
async def test_generate_and_distribute_images_no_lock():
    from backend.app.workers.batch_tasks import _generate_and_distribute_images
    
    mock_redis = MagicMock()
    mock_redis.set.return_value = False # Lock failed
    
    with patch("backend.app.workers.batch_tasks.redis_client", mock_redis):
        await _generate_and_distribute_images("hash", "prompt", "1:1")
        mock_redis.get.assert_not_called()

# 2. Test BatchImageQueue when redis_client is None
@pytest.mark.asyncio
async def test_batch_image_queue_no_redis():
    from backend.app.services.batch_image_queue import BatchImageQueue
    
    with patch("backend.app.services.batch_image_queue.redis_client", None):
        queue = BatchImageQueue()
        h = await queue.add_request(str(uuid4()), str(uuid4()), "prompt", "1:1", "path")
        assert h == ""
        
        res = await queue.wait_for_result("hash", timeout=1)
        assert res is None

# 3. Test CircuitBreaker when redis_client is None
@pytest.mark.asyncio
async def test_circuit_breaker_no_redis():
    from backend.app.services.circuit_breaker import CircuitBreaker
    
    with patch("backend.app.services.circuit_breaker.redis_client", None):
        breaker = CircuitBreaker()
        assert breaker._get_state("provider") == "closed"
        assert breaker._get_failures("provider") == 0
        
        async def dummy():
            return "ok"
        res = await breaker.call("provider", dummy)
        assert res == "ok"

# 4. Test purge_expired_artifacts
@pytest.mark.asyncio
async def test_purge_expired_artifacts(db_session: Session):
    from backend.app.workers.cleanup_tasks import _purge_expired_artifacts
    from backend.app.models.project import ResearchArtifact, ArtifactType
    from datetime import datetime, timedelta, timezone
    
    # Create expired artifact
    art = ResearchArtifact(
        id=uuid4(),
        job_id=uuid4(),
        artifact_type=ArtifactType.FACT,
        content_hash="stale_content_hash",
        source_url="prewarmed/stale_file.txt",
        cached_until=datetime.now(timezone.utc) - timedelta(hours=1)
    )
    db_session.add(art)
    db_session.commit()
    
    mock_storage = MagicMock()
    mock_storage.exists = AsyncMock(return_value=True)
    mock_storage.delete = AsyncMock()
    
    with patch("backend.app.workers.cleanup_tasks.SessionLocal", return_value=db_session), \
         patch("backend.app.workers.cleanup_tasks.get_storage_provider", return_value=mock_storage):
        await _purge_expired_artifacts()
        
    mock_storage.exists.assert_called_with("prewarmed/stale_file.txt")
    mock_storage.delete.assert_called_with("prewarmed/stale_file.txt")
    
    # Verify database deletion
    db_session.expire_all()
    res = db_session.query(ResearchArtifact).filter_by(id=art.id).first()
    assert res is None

# 5. Call cleanup_temp_assets_task for coverage
def test_cleanup_temp_assets_task():
    from backend.app.workers.cleanup_tasks import cleanup_temp_assets_task
    cleanup_temp_assets_task(str(uuid4())) # Should just run pass without error

# 6. Test storage provider selection in cleanup_tasks
def test_get_storage_provider_s3():
    from backend.app.workers.cleanup_tasks import get_storage_provider
    from backend.app.providers.s3_storage import S3StorageProvider
    
    with patch("backend.app.workers.cleanup_tasks.settings") as mock_settings, \
         patch.object(S3StorageProvider, "_ensure_bucket_exists", return_value=None):
        mock_settings.STORAGE_PROVIDER = "s3"
        mock_settings.STORAGE_ENDPOINT = "http://s3"
        mock_settings.STORAGE_ACCESS_KEY = "key"
        mock_settings.STORAGE_SECRET_KEY = "secret"
        mock_settings.STORAGE_BUCKET_NAME = "bucket"
        
        provider = get_storage_provider()
        assert isinstance(provider, S3StorageProvider)

# 7. Test simple worker tasks (image, speech, video, subtitle, notification)
def test_simple_worker_tasks():
    from backend.app.workers.image_tasks import generate_image_asset_task
    from backend.app.workers.speech_tasks import generate_speech_voiceover_task
    from backend.app.workers.video_tasks import generate_video_asset_task
    from backend.app.workers.subtitle_tasks import compile_subtitles_task
    from backend.app.workers.notification_tasks import dispatch_status_notification_task

    res = generate_image_asset_task("scene_1", "prompt", "1:1")
    assert res["status"] == "COMPLETED"

    res = generate_speech_voiceover_task("scene_1", "text", "voice_id")
    assert res["status"] == "COMPLETED"

    res = generate_video_asset_task("scene_1", "prompt", "1:1", 5.0)
    assert res["status"] == "COMPLETED"

    res = compile_subtitles_task("project_1", [], {})
    assert res["status"] == "COMPLETED"

    res = dispatch_status_notification_task("job_1", "COMPLETED", "http://callback")
    assert res["status"] == "DISPATCHED"

# 8. Test generate_timeline_plan_task
def test_generate_timeline_plan_task():
    from backend.app.workers.planning_tasks import generate_timeline_plan_task
    
    mock_db = MagicMock()
    mock_state_machine = MagicMock()
    mock_planner = MagicMock()
    mock_planner.plan_and_persist_scenes = AsyncMock()

    with patch("backend.app.workers.planning_tasks.SessionLocal", return_value=mock_db), \
         patch("backend.app.services.job_state_machine.JobStateMachine", return_value=mock_state_machine), \
         patch("backend.app.api.dependencies.get_llm_provider", return_value=MagicMock()), \
         patch("backend.app.services.planner.PlannerService", return_value=mock_planner), \
         patch("backend.app.workers.celery_app.run_async_in_thread") as mock_run_async:
         
        res = generate_timeline_plan_task("job-123", "proj-456")
        assert res == {"status": "success", "job_id": "job-123"}
        mock_run_async.assert_called_once()

# 9. Test generate_timeline_plan_task failure path
def test_generate_timeline_plan_task_failure():
    from backend.app.workers.planning_tasks import generate_timeline_plan_task

    # Celery auto-binds `self`; mock retry on the task object itself
    generate_timeline_plan_task.retry = MagicMock(side_effect=Exception("retry exception"))

    mock_db = MagicMock()
    mock_state_machine = MagicMock()

    try:
        with patch("backend.app.workers.planning_tasks.SessionLocal", return_value=mock_db), \
             patch("backend.app.services.job_state_machine.JobStateMachine", return_value=mock_state_machine), \
             patch("backend.app.api.dependencies.get_llm_provider", side_effect=ValueError("llm error")):

            with pytest.raises(Exception) as exc_info:
                generate_timeline_plan_task("job-123", "proj-456")

            assert "retry exception" in str(exc_info.value)
            mock_state_machine.transition_to.assert_called()
    finally:
        # Restore original retry so other tests are not affected
        del generate_timeline_plan_task.retry

# 10. Test research_script_task
def test_research_script_task():
    from backend.app.workers.research_tasks import research_script_task
    
    mock_db = MagicMock()
    mock_state_machine = MagicMock()
    mock_orchestrator = MagicMock()
    mock_orchestrator.run_research = AsyncMock()

    with patch("backend.app.workers.research_tasks.SessionLocal", return_value=mock_db), \
         patch("backend.app.services.job_state_machine.JobStateMachine", return_value=mock_state_machine), \
         patch("backend.app.api.dependencies.get_llm_provider", return_value=MagicMock()), \
         patch("backend.app.providers.tavily_research.TavilyResearchProvider"), \
         patch("backend.app.providers.asset_source.PexelsAssetSourceProvider"), \
         patch("backend.app.services.research_orchestrator.ResearchOrchestrator", return_value=mock_orchestrator), \
         patch("backend.app.workers.celery_app.run_async_in_thread") as mock_run_async:
         
        res = research_script_task("job-123", "proj-456")
        assert res == {"status": "success", "job_id": "job-123"}
        mock_run_async.assert_called_once()

# 11. Test research_script_task failure path
def test_research_script_task_failure():
    from backend.app.workers.research_tasks import research_script_task

    # Celery auto-binds `self`; mock retry on the task object itself
    research_script_task.retry = MagicMock(side_effect=Exception("retry exception"))

    mock_db = MagicMock()
    mock_state_machine = MagicMock()

    try:
        with patch("backend.app.workers.research_tasks.SessionLocal", return_value=mock_db), \
             patch("backend.app.services.job_state_machine.JobStateMachine", return_value=mock_state_machine), \
             patch("backend.app.api.dependencies.get_llm_provider", side_effect=ValueError("llm error")):

            with pytest.raises(Exception) as exc_info:
                research_script_task("job-123", "proj-456")

            assert "retry exception" in str(exc_info.value)
            mock_state_machine.transition_to.assert_called()
    finally:
        del research_script_task.retry

# 12. Test prewarm_stock_assets_task and _prewarm_assets
@pytest.mark.asyncio
async def test_prewarm_assets(db_session: Session):
    from backend.app.workers.research_tasks import _prewarm_assets
    from backend.app.models.project import ResearchArtifact, ArtifactType
    
    job_id = uuid4()
    # Create an image artifact with HTTP url
    art = ResearchArtifact(
        id=uuid4(),
        job_id=job_id,
        artifact_type=ArtifactType.IMAGE,
        source_url="http://mock-pexels/image.png",
        content_hash="hash"
    )
    db_session.add(art)
    db_session.commit()
    
    # _prewarm_assets talks to a raw StorageProvider: upload() + generate_url(),
    # both awaited — so both must be AsyncMocks (a MagicMock return can't be
    # awaited and silently drops the artifact into the error branch).
    mock_storage = MagicMock()
    mock_storage.upload = AsyncMock(return_value="file://storage/prewarmed.png")
    mock_storage.generate_url = AsyncMock(return_value="https://s3/prewarmed.png")

    # Mock httpx response
    mock_response = MagicMock(status_code=200, content=b"image_content")

    with patch("backend.app.workers.research_tasks.SessionLocal", return_value=db_session), \
         patch("backend.app.workers.research_tasks.get_storage_provider", return_value=mock_storage), \
         patch("httpx.AsyncClient.get", new=AsyncMock(return_value=mock_response)):

        await _prewarm_assets(str(job_id))

    db_session.refresh(art)
    assert art.source_url == "https://s3/prewarmed.png"
    mock_storage.upload.assert_awaited_once()

# 13. Test prewarm_stock_assets_task call
def test_prewarm_stock_assets_task():
    from backend.app.workers.research_tasks import prewarm_stock_assets_task
    with patch("backend.app.workers.celery_app.run_async_in_thread") as mock_run:
        prewarm_stock_assets_task("job-123")
        mock_run.assert_called_once()
