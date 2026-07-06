"""
test_service_coverage.py
Targeted tests to push overall line coverage past 80%.
Covers:
  - UserService (update_user_settings with/without existing settings, delete_user)
  - PromptService (compile_prompt happy + FileNotFoundError)
  - RenderService, ImageService, MusicService, SpeechService, VideoService, SubtitleService
  - StorageService (generate_download_url Redis cache-hit / cache-miss / errors / no-redis)
  - asset_tasks worker: no-scenes path, exception branches in visual/voice/music tasks, finalize
  - JobService: capacity-limited path, dispatch-error path, cancel_job terminal early-return
"""
import pytest
import tempfile
import os
from unittest.mock import MagicMock, AsyncMock, patch
from uuid import uuid4, UUID
from io import BytesIO
from sqlalchemy.orm import Session


# ---------------------------------------------------------------------------
# UserService
# ---------------------------------------------------------------------------

class TestUserService:

    def _seed_user(self, db_session: Session):
        from backend.app.models.user import User
        user = User(id=uuid4(), email=f"u{uuid4().hex[:6]}@test.com", hashed_password="x")
        db_session.add(user)
        db_session.commit()
        return user

    def test_update_user_settings_existing(self, db_session: Session):
        """update_user_settings when user already has a settings row."""
        from backend.app.models.user import User, Settings
        from backend.app.services.user import UserService

        user = User(id=uuid4(), email=f"u{uuid4().hex[:6]}@test.com", hashed_password="x")
        db_session.add(user)
        db_session.flush()

        settings = Settings(id=uuid4(), user_id=user.id,
                            default_aspect_ratio="16:9", default_style="cinematic")
        db_session.add(settings)
        db_session.commit()

        svc = UserService(db_session)
        result = svc.update_user_settings(str(user.id), "1:1", "documentary")
        assert result.default_aspect_ratio == "1:1"
        assert result.default_style == "documentary"

    def test_update_user_settings_creates_missing(self, db_session: Session):
        """update_user_settings when user has NO existing settings row."""
        from backend.app.models.user import User
        from backend.app.services.user import UserService

        user = User(id=uuid4(), email=f"u{uuid4().hex[:6]}@test.com", hashed_password="x")
        db_session.add(user)
        db_session.commit()

        svc = UserService(db_session)
        result = svc.update_user_settings(str(user.id), "9:16", "vlog")
        assert result.default_aspect_ratio == "9:16"

    def test_delete_user(self, db_session: Session):
        """delete_user soft-deletes the user."""
        from backend.app.models.user import User
        from backend.app.services.user import UserService

        user = User(id=uuid4(), email=f"u{uuid4().hex[:6]}@test.com", hashed_password="x")
        db_session.add(user)
        db_session.commit()

        svc = UserService(db_session)
        svc.delete_user(str(user.id))

        db_session.expire_all()
        refreshed = db_session.query(User).filter_by(id=user.id).first()
        assert refreshed.is_deleted is True

    def test_get_user_not_found(self, db_session: Session):
        from backend.app.services.user import UserService
        from backend.app.exceptions.custom_exceptions import NotFoundError
        svc = UserService(db_session)
        with pytest.raises(NotFoundError):
            svc.get_user_by_id(str(uuid4()))


# ---------------------------------------------------------------------------
# PromptService
# ---------------------------------------------------------------------------

class TestPromptService:
    def test_compile_prompt_happy(self):
        from backend.app.services.prompt import PromptService

        with tempfile.TemporaryDirectory() as tmpdir:
            tmpl_path = os.path.join(tmpdir, "test_prompt.md")
            with open(tmpl_path, "w") as f:
                f.write("Hello {name}, you have {count} items.")

            svc = PromptService(prompts_directory=tmpdir)
            result = svc.compile_prompt("test_prompt.md", {"name": "World", "count": 3})
            assert result == "Hello World, you have 3 items."

    def test_compile_prompt_file_not_found(self):
        from backend.app.services.prompt import PromptService
        svc = PromptService(prompts_directory="/nonexistent/path")
        with pytest.raises(FileNotFoundError):
            svc.compile_prompt("missing.md", {})


# ---------------------------------------------------------------------------
# Placeholder services
# ---------------------------------------------------------------------------

class TestPlaceholderServices:
    @pytest.mark.asyncio
    async def test_render_service(self, db_session: Session):
        from backend.app.services.render import RenderService
        svc = RenderService(db_session, ffmpeg_path="/usr/bin/ffmpeg")
        assert svc.db is db_session
        assert svc.ffmpeg_path == "/usr/bin/ffmpeg"
        result = await svc.render_project_video("proj-1", [], [], "", "")
        assert result == ""

    @pytest.mark.asyncio
    async def test_image_service(self, db_session: Session):
        from backend.app.services.image import ImageService
        svc = ImageService(db_session, MagicMock(), MagicMock())
        result = await svc.generate_scene_image("scene-1", "a sunset", "16:9")
        assert result == ""

    @pytest.mark.asyncio
    async def test_music_service(self, db_session: Session):
        from backend.app.services.music import MusicService
        svc = MusicService(db_session, MagicMock(), MagicMock())
        result = await svc.generate_project_music("proj-1", "jazz", 120.0)
        assert result == ""

    @pytest.mark.asyncio
    async def test_speech_service_raises_not_implemented(self, db_session: Session):
        """SpeechService.generate_voiceover is a placeholder that raises NotImplementedError."""
        from backend.app.services.speech import SpeechService
        svc = SpeechService(db_session, MagicMock(), MagicMock())
        with pytest.raises(NotImplementedError):
            await svc.generate_voiceover("scene-1", "hello world", "en-US")

    @pytest.mark.asyncio
    async def test_subtitle_service(self, db_session: Session):
        from backend.app.services.subtitle import SubtitleService
        mock_gen = MagicMock()
        svc = SubtitleService(db_session, mock_gen)
        result = await svc.generate_project_subtitles("proj-1", [], MagicMock())
        assert result == ""

    @pytest.mark.asyncio
    async def test_video_service(self, db_session: Session):
        from backend.app.services.video import VideoService
        svc = VideoService(db_session, MagicMock(), MagicMock())
        result = await svc.generate_scene_video("scene-1", "a car chase", "16:9", 5.0)
        assert result == ""


# ---------------------------------------------------------------------------
# StorageService — generate_download_url Redis paths
# ---------------------------------------------------------------------------

class TestStorageService:

    @pytest.mark.asyncio
    async def test_generate_download_url_redis_cache_hit(self):
        from backend.app.services.storage import StorageService
        mock_provider = MagicMock()
        svc = StorageService(mock_provider)

        mock_redis = MagicMock()
        mock_redis.get.return_value = "https://cached-url/file.mp4"

        with patch("backend.app.services.storage.redis_client", mock_redis):
            url = await svc.generate_download_url("some/file.mp4", expiration_seconds=3600)

        assert url == "https://cached-url/file.mp4"
        mock_provider.generate_url.assert_not_called()

    @pytest.mark.asyncio
    async def test_generate_download_url_redis_cache_miss(self):
        from backend.app.services.storage import StorageService
        mock_provider = MagicMock()
        mock_provider.generate_url = AsyncMock(return_value="https://fresh-url/file.mp4")
        svc = StorageService(mock_provider)

        mock_redis = MagicMock()
        mock_redis.get.return_value = None  # cache miss

        with patch("backend.app.services.storage.redis_client", mock_redis):
            url = await svc.generate_download_url("some/file.mp4", expiration_seconds=3600)

        assert url == "https://fresh-url/file.mp4"
        mock_redis.setex.assert_called_once()

    @pytest.mark.asyncio
    async def test_generate_download_url_no_redis(self):
        from backend.app.services.storage import StorageService
        mock_provider = MagicMock()
        mock_provider.generate_url = AsyncMock(return_value="https://direct-url/file.mp4")
        svc = StorageService(mock_provider)

        with patch("backend.app.services.storage.redis_client", None):
            url = await svc.generate_download_url("some/file.mp4")

        assert url == "https://direct-url/file.mp4"

    @pytest.mark.asyncio
    async def test_generate_download_url_redis_get_exception(self):
        """Redis get throws; should fall through to generate_url."""
        from backend.app.services.storage import StorageService
        mock_provider = MagicMock()
        mock_provider.generate_url = AsyncMock(return_value="https://fallback/file.mp4")
        svc = StorageService(mock_provider)

        mock_redis = MagicMock()
        mock_redis.get.side_effect = Exception("redis down")

        with patch("backend.app.services.storage.redis_client", mock_redis):
            url = await svc.generate_download_url("some/file.mp4")

        assert url == "https://fallback/file.mp4"

    @pytest.mark.asyncio
    async def test_generate_download_url_redis_set_exception(self):
        """Redis setex throws; URL should still be returned."""
        from backend.app.services.storage import StorageService
        mock_provider = MagicMock()
        mock_provider.generate_url = AsyncMock(return_value="https://ok/file.mp4")
        svc = StorageService(mock_provider)

        mock_redis = MagicMock()
        mock_redis.get.return_value = None
        mock_redis.setex.side_effect = Exception("redis down")

        with patch("backend.app.services.storage.redis_client", mock_redis):
            url = await svc.generate_download_url("some/file.mp4")

        assert url == "https://ok/file.mp4"

    @pytest.mark.asyncio
    async def test_upload_download_delete_exist_delegates(self):
        from backend.app.services.storage import StorageService
        mock_provider = MagicMock()
        mock_provider.upload = AsyncMock(return_value="url")
        mock_provider.download = AsyncMock(return_value=BytesIO(b"data"))
        mock_provider.delete = AsyncMock()
        mock_provider.exists = AsyncMock(return_value=True)
        svc = StorageService(mock_provider)

        assert await svc.upload_asset("f", BytesIO(), "image/png") == "url"
        assert (await svc.download_asset("f")).read() == b"data"
        await svc.delete_asset("f")
        assert await svc.asset_exists("f") is True


# ---------------------------------------------------------------------------
# asset_tasks worker — exception paths
# ---------------------------------------------------------------------------

class TestAssetTasks:

    def test_generate_assets_task_no_scenes(self, db_session: Session):
        """generate_assets_task skips scene fan-out and dispatches the callback
        chain directly when no scenes exist for the job."""
        from backend.app.workers.asset_tasks import generate_assets_task
        from backend.app.models.job import Job, JobStatus

        job = Job(
            id=uuid4(), workspace_id=uuid4(),
            project_id=uuid4(), status=JobStatus.QUEUED
        )
        db_session.add(job)
        db_session.commit()

        mock_sm = MagicMock()
        mock_sm.transition_to.return_value = job

        # conftest already patches SessionLocal; we patch JobStateMachine at
        # source, and chain so the music->finalize->render callback is
        # dispatched against a mock instead of the real broker.
        with patch("backend.app.services.job_state_machine.JobStateMachine", return_value=mock_sm), \
             patch("backend.app.workers.asset_tasks.chain") as mock_chain:
            result = generate_assets_task(str(job.id), str(uuid4()))

        assert result["status"] == "dispatched"
        assert result["scene_count"] == 0
        mock_chain.return_value.apply_async.assert_called_once()

    def test_generate_assets_task_exception_path(self, db_session: Session):
        """generate_assets_task exception path: retry exhausted → job marked FAILED."""
        from backend.app.workers.asset_tasks import generate_assets_task
        from backend.app.models.job import Job, JobStatus

        job = Job(
            id=uuid4(), workspace_id=uuid4(),
            project_id=uuid4(), status=JobStatus.QUEUED
        )
        db_session.add(job)
        db_session.commit()

        mock_sm = MagicMock()
        # Make transition_to raise on first call to trigger exception branch
        mock_sm.transition_to.side_effect = RuntimeError("sm broken")

        # retry raises immediately (simulates MaxRetriesExceededError)
        generate_assets_task.retry = MagicMock(side_effect=RuntimeError("retry exc"))

        try:
            with patch("backend.app.services.job_state_machine.JobStateMachine",
                       return_value=mock_sm):
                with pytest.raises(RuntimeError):
                    generate_assets_task(str(job.id), str(uuid4()))
        finally:
            del generate_assets_task.retry

    def test_generate_scene_visual_task_exception(self, db_session: Session):
        """generate_scene_visual_task exception branch marks job FAILED."""
        from backend.app.workers.asset_tasks import generate_scene_visual_task
        from backend.app.models.job import Job, JobStatus

        job = Job(
            id=uuid4(), workspace_id=uuid4(),
            project_id=uuid4(), status=JobStatus.GENERATING_ASSETS
        )
        db_session.add(job)
        db_session.commit()

        mock_sm = MagicMock()
        mock_repo = MagicMock()
        mock_repo.get.return_value = job

        with patch("backend.app.workers.celery_app.run_async_in_thread",
                   side_effect=RuntimeError("gpu OOM")), \
             patch("backend.app.services.job_state_machine.JobStateMachine",
                   return_value=mock_sm), \
             patch("backend.app.repositories.job.job_repository", mock_repo):
            with pytest.raises(RuntimeError, match="gpu OOM"):
                generate_scene_visual_task(str(job.id), str(uuid4()))

        mock_sm.transition_to.assert_called()

    def test_generate_scene_voice_task_exception(self, db_session: Session):
        """generate_scene_voice_task exception branch marks job FAILED."""
        from backend.app.workers.asset_tasks import generate_scene_voice_task
        from backend.app.models.job import Job, JobStatus

        job = Job(
            id=uuid4(), workspace_id=uuid4(),
            project_id=uuid4(), status=JobStatus.GENERATING_ASSETS
        )
        db_session.add(job)
        db_session.commit()

        mock_sm = MagicMock()
        mock_repo = MagicMock()
        mock_repo.get.return_value = job

        with patch("backend.app.workers.celery_app.run_async_in_thread",
                   side_effect=RuntimeError("tts failure")), \
             patch("backend.app.services.job_state_machine.JobStateMachine",
                   return_value=mock_sm), \
             patch("backend.app.repositories.job.job_repository", mock_repo):
            with pytest.raises(RuntimeError, match="tts failure"):
                generate_scene_voice_task(str(job.id), str(uuid4()))

        mock_sm.transition_to.assert_called()

    def test_generate_job_music_task_exception(self, db_session: Session):
        """generate_job_music_task exception branch marks job FAILED."""
        from backend.app.workers.asset_tasks import generate_job_music_task
        from backend.app.models.job import Job, JobStatus

        job = Job(
            id=uuid4(), workspace_id=uuid4(),
            project_id=uuid4(), status=JobStatus.GENERATING_ASSETS
        )
        db_session.add(job)
        db_session.commit()

        mock_sm = MagicMock()
        mock_repo = MagicMock()
        mock_repo.get.return_value = job

        with patch("backend.app.workers.celery_app.run_async_in_thread",
                   side_effect=RuntimeError("music api down")), \
             patch("backend.app.services.job_state_machine.JobStateMachine",
                   return_value=mock_sm), \
             patch("backend.app.repositories.job.job_repository", mock_repo):
            with pytest.raises(RuntimeError, match="music api down"):
                generate_job_music_task(str(job.id))

        mock_sm.transition_to.assert_called()

    def test_finalize_assets_task(self, db_session: Session):
        """finalize_assets_task calls orchestrator.finalize_generation."""
        from backend.app.workers.asset_tasks import finalize_assets_task

        mock_orchestrator = MagicMock()
        mock_orchestrator.finalize_generation = MagicMock()

        with patch("backend.app.services.asset_generation_orchestrator.AssetGenerationOrchestrator",
                   return_value=mock_orchestrator):
            finalize_assets_task(str(uuid4()))

        mock_orchestrator.finalize_generation.assert_called_once()


# ---------------------------------------------------------------------------
# JobService — edge paths (mock project_repository to avoid DB schema issues)
# ---------------------------------------------------------------------------

class TestJobServiceEdges:

    @pytest.mark.asyncio
    async def test_cancel_job_terminal_state_early_return(self, db_session: Session):
        """cancel_job returns immediately when job is already COMPLETED/FAILED/CANCELLED."""
        from backend.app.services.job import JobService
        from backend.app.models.job import Job, JobStatus

        job = Job(
            id=uuid4(), workspace_id=uuid4(),
            project_id=uuid4(), status=JobStatus.COMPLETED
        )
        db_session.add(job)
        db_session.commit()

        mock_queue = MagicMock()
        svc = JobService(db_session, mock_queue)

        result = await svc.cancel_job(str(job.id), str(job.workspace_id))
        assert result.status == JobStatus.COMPLETED
        mock_queue.cancel.assert_not_called()

    @pytest.mark.asyncio
    async def test_create_and_start_job_capacity_limited(self, db_session: Session):
        """create_and_start_job queues the job when capacity is exhausted."""
        from backend.app.services.job import JobService
        from backend.app.models.job import Job, JobStatus
        from backend.app.models.project import Project

        ws_id = uuid4()
        user_id = uuid4()
        project_id = uuid4()

        # Mock project_repository.get to return a fake project without DB insertion
        mock_project = MagicMock()
        mock_project.id = project_id
        mock_project.workspace_id = ws_id
        mock_project.is_deleted = False

        mock_queue = MagicMock()
        mock_capacity = MagicMock()
        mock_capacity.can_accept_job.return_value = False
        mock_sm = MagicMock()
        mock_sm.transition_to = MagicMock(return_value=MagicMock())

        with patch("backend.app.services.job.project_repository") as mock_proj_repo, \
             patch("backend.app.services.job.CapacityService", return_value=mock_capacity), \
             patch("backend.app.services.job.JobStateMachine", return_value=mock_sm):
            mock_proj_repo.get.return_value = mock_project

            svc = JobService(db_session, mock_queue)
            job = await svc.create_and_start_job(str(project_id), str(user_id), str(ws_id))

        assert job.queued_reason == "capacity_limited"

    @pytest.mark.asyncio
    async def test_create_and_start_job_dispatch_failure(self, db_session: Session):
        """create_and_start_job raises QueueError when pipeline dispatch throws."""
        from backend.app.services.job import JobService
        from backend.app.exceptions.custom_exceptions import QueueError

        ws_id = uuid4()
        user_id = uuid4()
        project_id = uuid4()

        mock_project = MagicMock()
        mock_project.id = project_id
        mock_project.workspace_id = ws_id
        mock_project.is_deleted = False

        mock_queue = MagicMock()
        mock_capacity = MagicMock()
        mock_capacity.can_accept_job.return_value = True
        mock_sm = MagicMock()
        mock_sm.transition_to = MagicMock(return_value=MagicMock())
        mock_pipeline = MagicMock()
        mock_pipeline.apply_async.side_effect = Exception("broker down")

        with patch("backend.app.services.job.project_repository") as mock_proj_repo, \
             patch("backend.app.services.job.CapacityService", return_value=mock_capacity), \
             patch("backend.app.services.job.JobStateMachine", return_value=mock_sm), \
             patch("backend.app.services.job.build_pipeline_chain", return_value=mock_pipeline):
            mock_proj_repo.get.return_value = mock_project

            svc = JobService(db_session, mock_queue)
            with pytest.raises(QueueError):
                await svc.create_and_start_job(str(project_id), str(user_id), str(ws_id))
