"""
Phase 10 — Worker and service coverage tests (corrected).
Targets modules with low coverage using the correct service APIs.
"""
import pytest
import time
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import UUID, uuid4
from sqlalchemy.orm import Session

from backend.app.models.job import Job, JobStatus, JobStatusHistory


# ─── ProjectService branch coverage ──────────────────────────────────────────

class TestProjectServiceBranches:
    @pytest.mark.asyncio
    async def test_create_project(self, db_session: Session):
        """ProjectService.create_project inserts and returns a project."""
        from backend.app.services.project import ProjectService

        svc = ProjectService(db_session)
        project = await svc.create_project(
            user_id=str(UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfa")),
            workspace_id=str(UUID("028f9d0c-a33f-7e04-8b65-68a529e71dfb")),
            title="Coverage Project",
            script="Coverage script narration.",
            duration=15.0,
            aspect_ratio="9:16",
            style="cinematic",
        )
        assert project.title == "Coverage Project"

    @pytest.mark.asyncio
    async def test_get_project_not_found(self, db_session: Session):
        """ProjectService.get_project raises NotFoundError for unknown project."""
        from backend.app.services.project import ProjectService
        from backend.app.exceptions.custom_exceptions import NotFoundError

        svc = ProjectService(db_session)
        with pytest.raises(NotFoundError):
            await svc.get_project(project_id=str(uuid4()), workspace_id=str(uuid4()))

    @pytest.mark.asyncio
    async def test_list_projects_empty(self, db_session: Session):
        """ProjectService.list_projects returns [] for empty workspace."""
        from backend.app.services.project import ProjectService

        svc = ProjectService(db_session)
        result = await svc.list_projects(workspace_id=str(uuid4()))
        assert result == []

    @pytest.mark.asyncio
    async def test_delete_project(self, db_session: Session):
        """ProjectService.delete_project soft-deletes a project."""
        from backend.app.services.project import ProjectService

        svc = ProjectService(db_session)
        workspace_id = str(UUID("028f9d0c-a33f-7e04-8b65-68a529e71dfb"))
        user_id = str(UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfa"))
        project = await svc.create_project(
            user_id=user_id,
            workspace_id=workspace_id,
            title="To Delete",
            script="Will be deleted.",
            duration=10.0,
            aspect_ratio="9:16",
            style="cinematic",
        )
        result = await svc.delete_project(str(project.id), workspace_id, user_id)
        assert result is True


# ─── UserService branch coverage ─────────────────────────────────────────────

class TestUserServiceBranches:
    def test_get_user_by_id_not_found(self, db_session: Session):
        """UserService.get_user_by_id raises NotFoundError for unknown user."""
        from backend.app.services.user import UserService
        from backend.app.exceptions.custom_exceptions import NotFoundError

        svc = UserService(db_session)
        with pytest.raises(NotFoundError):
            svc.get_user_by_id(str(uuid4()))


# ─── Auth service branches ────────────────────────────────────────────────────

class TestAuthServiceBranches:
    def test_register_user_raises_on_duplicate(self, db_session: Session):
        """AuthService.register_user raises on duplicate email."""
        from backend.app.services.auth import AuthenticationService

        svc = AuthenticationService(db_session)
        svc.register_user("unique_cov@test.com", "Password1!")
        with pytest.raises(Exception):
            svc.register_user("unique_cov@test.com", "Password1!")

    def test_authenticate_user_raises_on_wrong_password(self, db_session: Session):
        """AuthService.authenticate_user raises on wrong password."""
        from backend.app.services.auth import AuthenticationService

        svc = AuthenticationService(db_session)
        svc.register_user("auth_cov@test.com", "CorrectPass1!")
        with pytest.raises(Exception):
            svc.authenticate_user("auth_cov@test.com", "WrongPass")

    def test_verify_access_token_raises_on_invalid(self, db_session: Session):
        """AuthService.verify_access_token raises on invalid JWT."""
        from backend.app.services.auth import AuthenticationService

        svc = AuthenticationService(db_session)
        with pytest.raises(Exception):
            svc.verify_access_token("not.a.valid.jwt")


# ─── Job State Machine branches ────────────────────────────────────────────────

class TestJobStateMachineBranches:
    def test_invalid_transition_raises(self, db_session: Session):
        """JobStateMachine.transition_to raises InvalidStateTransitionError for illegal transition."""
        from backend.app.services.job_state_machine import JobStateMachine
        from backend.app.exceptions.custom_exceptions import InvalidStateTransitionError

        job = Job(id=uuid4(), project_id=uuid4(), workspace_id=uuid4(), status=JobStatus.COMPLETED)
        db_session.add(job)
        db_session.commit()

        machine = JobStateMachine(db_session)
        with pytest.raises(InvalidStateTransitionError):
            machine.transition_to(str(job.id), to_status=JobStatus.QUEUED)

    def test_noop_transition_same_status(self, db_session: Session):
        """Transitioning to same status is a no-op and returns the job."""
        from backend.app.services.job_state_machine import JobStateMachine

        job = Job(id=uuid4(), project_id=uuid4(), workspace_id=uuid4(), status=JobStatus.QUEUED)
        db_session.add(job)
        db_session.commit()

        machine = JobStateMachine(db_session)
        result = machine.transition_to(str(job.id), to_status=JobStatus.QUEUED)
        assert result.status == JobStatus.QUEUED

    def test_transition_to_failed_sets_failure_reason(self, db_session: Session):
        """Transitioning to FAILED sets job.failure_reason and error_message."""
        from backend.app.services.job_state_machine import JobStateMachine

        job = Job(id=uuid4(), project_id=uuid4(), workspace_id=uuid4(), status=JobStatus.RENDERING)
        db_session.add(job)
        db_session.commit()

        machine = JobStateMachine(db_session)
        result = machine.transition_to(str(job.id), to_status=JobStatus.FAILED, reason="FFmpeg crash")
        db_session.refresh(result)
        assert result.failure_reason == "FFmpeg crash"
        assert result.error_message == "FFmpeg crash"

    def test_transition_writes_history(self, db_session: Session):
        """transition_to creates a JobStatusHistory record."""
        from backend.app.services.job_state_machine import JobStateMachine

        job = Job(id=uuid4(), project_id=uuid4(), workspace_id=uuid4(), status=JobStatus.QUEUED)
        db_session.add(job)
        db_session.commit()

        machine = JobStateMachine(db_session)
        machine.transition_to(str(job.id), to_status=JobStatus.RESEARCHING, reason="starting")

        history = db_session.query(JobStatusHistory).filter_by(job_id=job.id).first()
        assert history is not None
        assert history.from_status == JobStatus.QUEUED
        assert history.to_status == JobStatus.RESEARCHING


# ─── CleanupTask utility functions ────────────────────────────────────────────

class TestCleanupTaskCoverage:
    def test_get_dir_size_on_nonexistent(self):
        """_get_dir_size should return 0 for non-existent paths without raising."""
        from backend.app.workers.cleanup_tasks import _get_dir_size
        result = _get_dir_size("/nonexistent/path/12345_coverage_test")
        assert result == 0

    def test_get_dir_size_with_files(self, tmp_path):
        """_get_dir_size correctly sums file sizes in a directory."""
        from backend.app.workers.cleanup_tasks import _get_dir_size
        (tmp_path / "a.mp4").write_bytes(b"\x00" * 1000)
        (tmp_path / "b.wav").write_bytes(b"\x00" * 500)
        sub = tmp_path / "sub"
        sub.mkdir()
        (sub / "c.mp4").write_bytes(b"\x00" * 250)
        size = _get_dir_size(str(tmp_path))
        assert size == 1750

    def test_cleanup_does_not_raise(self, tmp_path):
        """storage_cleanup_task runs cleanly with a mocked temp directory."""
        from backend.app.workers.cleanup_tasks import storage_cleanup_task
        import os

        stale = tmp_path / "render_stale"
        stale.mkdir()
        (stale / "scene.mp4").write_bytes(b"\x00" * 100)
        old_ts = time.time() - (25 * 3600)

        orig_stat = os.stat
        def side_effect(path, *args, **kwargs):
            if str(path) == str(stale):
                mock_res = MagicMock()
                mock_res.st_mtime = old_ts
                mock_res.st_ctime = old_ts
                mock_res.st_mode = 16877  # standard directory mode
                return mock_res
            return orig_stat(path, *args, **kwargs)

        with patch("backend.app.workers.cleanup_tasks.settings") as ms:
            ms.TEMP_DIRECTORY = str(tmp_path)
            with patch("backend.app.workers.celery_app.run_async_in_thread"), \
                 patch("backend.app.workers.cleanup_tasks.os.stat", side_effect=side_effect):
                storage_cleanup_task()

        assert not stale.exists()

    def test_cleanup_preserves_recent_dirs(self, tmp_path):
        """storage_cleanup_task must NOT remove directories created less than 24h ago."""
        from backend.app.workers.cleanup_tasks import storage_cleanup_task
        import os

        recent = tmp_path / "render_recent"
        recent.mkdir()
        (recent / "output.mp4").write_bytes(b"\x00" * 50)

        orig_stat = os.stat
        def side_effect(path, *args, **kwargs):
            if str(path) == str(recent):
                mock_res = MagicMock()
                mock_res.st_mtime = time.time()
                mock_res.st_ctime = time.time()
                mock_res.st_mode = 16877  # standard directory mode
                return mock_res
            return orig_stat(path, *args, **kwargs)

        with patch("backend.app.workers.cleanup_tasks.settings") as ms:
            ms.TEMP_DIRECTORY = str(tmp_path)
            with patch("backend.app.workers.celery_app.run_async_in_thread"), \
                 patch("backend.app.workers.cleanup_tasks.os.stat", side_effect=side_effect):
                storage_cleanup_task()

        assert recent.exists()




# ─── Health service coverage ──────────────────────────────────────────────────

class TestHealthServiceCoverage:
    def test_health_check_database_returns_true(self, db_session: Session):
        """HealthService.check_database returns True when DB is connected."""
        from backend.app.services.health import HealthService

        svc = HealthService(db_session)
        assert svc.check_database() is True

    def test_compile_full_health_has_status_key(self, db_session: Session):
        """HealthService.compile_full_health returns a dict with 'status'."""
        from backend.app.services.health import HealthService

        svc = HealthService(db_session)
        result = svc.compile_full_health()
        assert isinstance(result, dict)
        assert "status" in result


# ─── Validation service coverage ─────────────────────────────────────────────

class TestValidationServiceCoverage:
    def test_validate_project_input_valid(self):
        """ValidationService accepts valid project inputs."""
        from backend.app.services.validation import ValidationService

        svc = ValidationService()
        ok, msg = svc.validate_project_input(
            title="Valid title", script="Valid script", duration=30.0, aspect_ratio="9:16"
        )
        assert ok is True
        assert msg == ""

    def test_validate_project_input_invalid_ratio(self):
        """ValidationService rejects invalid aspect ratio."""
        from backend.app.services.validation import ValidationService

        svc = ValidationService()
        ok, msg = svc.validate_project_input(
            title="Title", script="Script", duration=30.0, aspect_ratio="4:3"
        )
        assert ok is False
        assert "Aspect ratio" in msg

    def test_validate_project_input_empty_title(self):
        """ValidationService rejects empty title."""
        from backend.app.services.validation import ValidationService

        svc = ValidationService()
        ok, msg = svc.validate_project_input(
            title="", script="Script", duration=30.0, aspect_ratio="9:16"
        )
        assert ok is False

    def test_validate_project_input_bad_duration(self):
        """ValidationService rejects duration outside [5, 180] range."""
        from backend.app.services.validation import ValidationService

        svc = ValidationService()
        ok, msg = svc.validate_project_input(
            title="Title", script="Script", duration=200.0, aspect_ratio="9:16"
        )
        assert ok is False

    def test_validate_uploaded_file_too_large(self):
        """ValidationService.validate_uploaded_file raises for oversized files."""
        from backend.app.services.validation import ValidationService
        from backend.app.exceptions.custom_exceptions import ValidationError

        svc = ValidationService()
        with pytest.raises(ValidationError):
            svc.validate_uploaded_file(file_size_bytes=60 * 1024 * 1024, mime_type="image/png")

    def test_validate_uploaded_file_invalid_mime(self):
        """ValidationService.validate_uploaded_file raises for unsupported MIME type."""
        from backend.app.services.validation import ValidationService
        from backend.app.exceptions.custom_exceptions import ValidationError

        svc = ValidationService()
        with pytest.raises(ValidationError):
            svc.validate_uploaded_file(file_size_bytes=1000, mime_type="application/octet-stream")

    def test_validate_prompt_length_too_long(self):
        """ValidationService.validate_prompt_length raises for prompts > 2000 chars."""
        from backend.app.services.validation import ValidationService
        from backend.app.exceptions.custom_exceptions import ValidationError

        svc = ValidationService()
        with pytest.raises(ValidationError):
            svc.validate_prompt_length("x" * 2001)

    def test_validate_prompt_length_empty(self):
        """ValidationService.validate_prompt_length raises for empty prompt."""
        from backend.app.services.validation import ValidationService
        from backend.app.exceptions.custom_exceptions import ValidationError

        svc = ValidationService()
        with pytest.raises(ValidationError):
            svc.validate_prompt_length("   ")


# ─── Capacity service coverage ────────────────────────────────────────────────

class TestCapacityServiceCoverage:
    def test_can_accept_job_returns_true_when_no_config(self, db_session: Session):
        """CapacityService.can_accept_job returns True when no config row exists (default allow)."""
        from backend.app.services.capacity import CapacityService

        svc = CapacityService(db_session)
        result = svc.can_accept_job("queue.nonexistent_coverage")
        assert result is True

    def test_increment_in_flight_no_op_without_config(self, db_session: Session):
        """increment_in_flight is a no-op when no WorkerCapacity row exists."""
        from backend.app.services.capacity import CapacityService

        svc = CapacityService(db_session)
        svc.increment_in_flight("queue.nonexistent_coverage")  # must not raise

    def test_decrement_in_flight_no_op_without_config(self, db_session: Session):
        """decrement_in_flight is a no-op when no WorkerCapacity row exists."""
        from backend.app.services.capacity import CapacityService

        svc = CapacityService(db_session)
        svc.decrement_in_flight("queue.nonexistent_coverage")  # must not raise


# ─── Prometheus metrics module ────────────────────────────────────────────────

class TestPrometheusMetrics:
    def test_record_job_status_increments_counter(self):
        """record_job_status increments the video_jobs_total counter."""
        from backend.app.core.metrics import video_jobs_total, record_job_status

        before = video_jobs_total.labels(status="cov_test_status")._value.get()
        record_job_status("cov_test_status")
        after = video_jobs_total.labels(status="cov_test_status")._value.get()
        assert after == before + 1

    def test_record_cache_hit_increments(self):
        """record_cache_hit increments cache_hits_total."""
        from backend.app.core.metrics import cache_hits_total, record_cache_hit

        before = cache_hits_total.labels(cache_type="research")._value.get()
        record_cache_hit("research")
        after = cache_hits_total.labels(cache_type="research")._value.get()
        assert after == before + 1

    def test_record_circuit_state_open(self):
        """record_circuit_state sets gauge to 1.0 for 'open'."""
        from backend.app.core.metrics import circuit_breaker_state, record_circuit_state

        record_circuit_state("cov_provider", "open")
        assert circuit_breaker_state.labels(provider="cov_provider")._value.get() == 1.0

    def test_record_circuit_state_closed(self):
        """record_circuit_state sets gauge to 0.0 for 'closed'."""
        from backend.app.core.metrics import circuit_breaker_state, record_circuit_state

        record_circuit_state("cov_provider", "closed")
        assert circuit_breaker_state.labels(provider="cov_provider")._value.get() == 0.0

    def test_record_circuit_state_half_open(self):
        """record_circuit_state sets gauge to 2.0 for 'half-open'."""
        from backend.app.core.metrics import circuit_breaker_state, record_circuit_state

        record_circuit_state("cov_provider_ho", "half-open")
        assert circuit_breaker_state.labels(provider="cov_provider_ho")._value.get() == 2.0

    def test_record_stage_duration(self):
        """record_stage_duration observes a value in the histogram."""
        from backend.app.core.metrics import video_jobs_duration_seconds, record_stage_duration

        record_stage_duration("cov_planning", 2.5)
        hist = video_jobs_duration_seconds.labels(stage="cov_planning")
        assert hist._sum.get() >= 2.5

    def test_record_cost(self):
        """record_cost increments the cost counter."""
        from backend.app.core.metrics import video_generation_cost_total, record_cost

        before = video_generation_cost_total.labels(stage="cov_render")._value.get()
        record_cost("cov_render", 0.05)
        after = video_generation_cost_total.labels(stage="cov_render")._value.get()
        assert after == pytest.approx(before + 0.05, abs=0.001)

    def test_worker_queue_depth_gauge(self):
        """worker_queue_depth gauge can be set without error."""
        from backend.app.core.metrics import worker_queue_depth

        worker_queue_depth.labels(queue_name="queue.cov_test").set(42)
        assert worker_queue_depth.labels(queue_name="queue.cov_test")._value.get() == 42.0

    def test_active_jobs_gauge(self):
        """active_jobs_gauge can be set without error."""
        from backend.app.core.metrics import active_jobs_gauge

        active_jobs_gauge.set(7)
        assert active_jobs_gauge._value.get() == 7.0


# ─── HTML Sanitization schema ─────────────────────────────────────────────────

class TestHTMLSanitizationSchema:
    def test_no_html_in_title(self):
        """ProjectCreate strips HTML from title."""
        from backend.app.schemas.project import ProjectCreate

        p = ProjectCreate(
            title="<h1>Big <b>title</b></h1>",
            script="Script",
            duration=10.0,
            aspect_ratio="9:16",
            style="cinematic",
        )
        assert "<h1>" not in p.title
        assert "<b>" not in p.title
        assert "Big title" in p.title

    def test_no_html_in_script(self):
        """ProjectCreate strips HTML from script."""
        from backend.app.schemas.project import ProjectCreate

        p = ProjectCreate(
            title="Title",
            script="<p>Hello <script>alert('xss')</script> world</p>",
            duration=10.0,
            aspect_ratio="9:16",
            style="cinematic",
        )
        assert "<p>" not in p.script
        assert "Hello" in p.script

    def test_update_schema_strips_html(self):
        """ProjectUpdate also strips HTML from title/script when provided."""
        from backend.app.schemas.project import ProjectUpdate

        u = ProjectUpdate(title="<em>Update</em>", script="<b>New</b> script")
        assert "<em>" not in u.title
        assert "<b>" not in u.script
        assert "Update" in u.title

    def test_clean_title_passes_through_unchanged(self):
        """ProjectCreate keeps clean titles unchanged."""
        from backend.app.schemas.project import ProjectCreate

        p = ProjectCreate(
            title="Clean Title Without HTML",
            script="Clean script.",
            duration=10.0,
            aspect_ratio="9:16",
            style="cinematic",
        )
        assert p.title == "Clean Title Without HTML"


# ─── QueueService coverage ────────────────────────────────────────────────────

class TestQueueServiceCoverage:
    @pytest.mark.asyncio
    async def test_enqueue_task_delegates_to_provider(self):
        """QueueService.enqueue_task delegates to the queue provider."""
        from backend.app.services.queue_service import QueueService
        from backend.app.providers.queue import QueueProvider

        mock_provider = MagicMock(spec=QueueProvider)
        mock_provider.enqueue = AsyncMock(return_value="task-123")

        svc = QueueService(mock_provider)
        task_id = await svc.enqueue_task("my.task", {"job_id": "abc"})
        assert task_id == "task-123"

    @pytest.mark.asyncio
    async def test_cancel_task_delegates_to_provider(self):
        """QueueService.cancel_task delegates to the queue provider."""
        from backend.app.services.queue_service import QueueService
        from backend.app.providers.queue import QueueProvider

        mock_provider = MagicMock(spec=QueueProvider)
        mock_provider.cancel = AsyncMock(return_value=True)

        svc = QueueService(mock_provider)
        result = await svc.cancel_task("task-123")
        assert result is True

    @pytest.mark.asyncio
    async def test_check_task_status_delegates_to_provider(self):
        """QueueService.check_task_status delegates to the queue provider."""
        from backend.app.services.queue_service import QueueService
        from backend.app.providers.queue import QueueProvider

        mock_provider = MagicMock(spec=QueueProvider)
        mock_provider.status = AsyncMock(return_value={"status": "SUCCESS"})

        svc = QueueService(mock_provider)
        result = await svc.check_task_status("task-123")
        assert result["status"] == "SUCCESS"


# ─── JobService coverage ──────────────────────────────────────────────────────

class TestJobServiceCoverage:
    @pytest.mark.asyncio
    async def test_get_job_raises_not_found(self, db_session: Session):
        """JobService.get_job raises NotFoundError for unknown job."""
        from backend.app.services.job import JobService
        from backend.app.exceptions.custom_exceptions import NotFoundError
        from backend.app.providers.celery_queue import CeleryQueueProvider

        svc = JobService(db_session, MagicMock(spec=CeleryQueueProvider))
        with pytest.raises(NotFoundError):
            await svc.get_job(str(uuid4()), str(uuid4()))

    @pytest.mark.asyncio
    async def test_list_jobs_empty(self, db_session: Session):
        """JobService.list_jobs returns [] for workspace with no jobs."""
        from backend.app.services.job import JobService
        from backend.app.providers.celery_queue import CeleryQueueProvider

        svc = JobService(db_session, MagicMock(spec=CeleryQueueProvider))
        jobs = await svc.list_jobs(str(uuid4()))
        assert jobs == []

    @pytest.mark.asyncio
    async def test_create_and_start_job_not_found_project(self, db_session: Session):
        """JobService.create_and_start_job raises NotFoundError for unknown project."""
        from backend.app.services.job import JobService
        from backend.app.exceptions.custom_exceptions import NotFoundError
        from backend.app.providers.celery_queue import CeleryQueueProvider

        svc = JobService(db_session, MagicMock(spec=CeleryQueueProvider))
        with pytest.raises(NotFoundError):
            await svc.create_and_start_job(
                project_id=str(uuid4()),
                user_id=str(uuid4()),
                workspace_id=str(uuid4()),
            )


# ─── Worker tasks — import and Celery routing smoke tests ─────────────────────

class TestWorkerTaskImports:
    """Verify all worker tasks are importable and have correct Celery task names."""

    def test_planning_task_importable(self):
        from backend.app.workers.planning_tasks import generate_timeline_plan_task
        assert generate_timeline_plan_task is not None

    def test_research_task_importable(self):
        from backend.app.workers.research_tasks import research_script_task, prewarm_stock_assets_task
        assert research_script_task is not None
        assert prewarm_stock_assets_task is not None

    def test_rendering_task_importable(self):
        from backend.app.workers.rendering_tasks import render_video_composite_task
        assert render_video_composite_task is not None

    def test_image_task_importable(self):
        from backend.app.workers.image_tasks import generate_image_asset_task
        assert generate_image_asset_task is not None

    def test_speech_task_importable(self):
        from backend.app.workers.speech_tasks import generate_speech_voiceover_task
        assert generate_speech_voiceover_task is not None

    def test_video_task_importable(self):
        from backend.app.workers.video_tasks import generate_video_asset_task
        assert generate_video_asset_task is not None

    def test_subtitle_task_importable(self):
        from backend.app.workers.subtitle_tasks import compile_subtitles_task
        assert compile_subtitles_task is not None

    def test_batch_task_importable(self):
        from backend.app.workers.batch_tasks import batch_image_generation_task
        assert batch_image_generation_task is not None

    def test_cleanup_task_importable(self):
        from backend.app.workers.cleanup_tasks import storage_cleanup_task, cleanup_temp_assets_task
        assert storage_cleanup_task is not None
        assert cleanup_temp_assets_task is not None

    def test_notification_task_importable(self):
        from backend.app.workers.notification_tasks import dispatch_status_notification_task
        assert dispatch_status_notification_task is not None

    def test_orchestrator_importable(self):
        from backend.app.workers.orchestrator import build_pipeline_chain
        assert build_pipeline_chain is not None

    def test_celery_app_configured(self):
        from backend.app.workers.celery_app import celery_app
        assert celery_app.conf.task_serializer == "json"



# ─── ALLOWED_TRANSITIONS completeness ────────────────────────────────────────

class TestAllowedTransitions:
    """Verify ALLOWED_TRANSITIONS covers all defined statuses."""

    def test_all_statuses_have_transition_rules(self):
        from backend.app.services.job_state_machine import ALLOWED_TRANSITIONS
        from backend.app.models.job import JobStatus

        for status in JobStatus:
            assert status in ALLOWED_TRANSITIONS, f"{status} missing from ALLOWED_TRANSITIONS"

    def test_terminal_states_have_no_transitions(self):
        from backend.app.services.job_state_machine import ALLOWED_TRANSITIONS
        from backend.app.models.job import JobStatus

        for terminal in [JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED]:
            assert ALLOWED_TRANSITIONS[terminal] == [], \
                f"{terminal} should have no allowed transitions (terminal state)"

    def test_cancelled_is_reachable_from_every_non_terminal(self):
        from backend.app.services.job_state_machine import ALLOWED_TRANSITIONS
        from backend.app.models.job import JobStatus

        terminals = {JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED}
        for status, transitions in ALLOWED_TRANSITIONS.items():
            if status not in terminals:
                assert JobStatus.CANCELLED in transitions, \
                    f"{status} must allow cancellation"


# ─── Security headers middleware ──────────────────────────────────────────────

class TestSecurityHeaders:
    def test_security_headers_on_health_endpoint(self, client):
        """Every response carries the required security headers."""
        resp = client.get("/health")
        assert resp.headers.get("x-content-type-options") == "nosniff"
        assert resp.headers.get("x-frame-options") == "DENY"
        assert resp.headers.get("x-xss-protection") == "1; mode=block"
        assert "content-security-policy" in resp.headers
        assert "referrer-policy" in resp.headers

    def test_x_request_id_always_present(self, client):
        """Every response includes X-Request-ID header."""
        resp = client.get("/health")
        assert "x-request-id" in resp.headers

    def test_x_process_time_always_present(self, client):
        """Every response includes X-Process-Time-Ms header."""
        resp = client.get("/health")
        assert "x-process-time-ms" in resp.headers
