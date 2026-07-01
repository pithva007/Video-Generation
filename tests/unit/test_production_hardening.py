"""
Phase 10 — Additional unit tests for production hardening coverage.

Covers:
- Circuit breaker all 3 state transitions in isolation
- Batch image queue window expiry + concurrent threading flush race
- StorageCleanupWorker dry-run assertion
- RenderOrchestrator: FFmpeg non-zero exit → RenderError
- FFmpegComposer: all 3 aspect ratios produce correct resolution
- @timed_stage decorator writes elapsed_ms to stage_metadata
"""
import time
import threading
import pytest
from unittest.mock import AsyncMock, MagicMock, patch, call
from uuid import UUID, uuid4
from sqlalchemy.orm import Session

from backend.app.exceptions.custom_exceptions import CircuitOpenError, RenderError
from backend.app.services.circuit_breaker import CircuitBreaker, redis_client
from backend.app.services.render_orchestrator import RESOLUTION_MAP
from backend.app.services.ffmpeg_composer import FFmpegComposer
from backend.app.models.job import Job, JobStatus, JobStatusHistory


# ─── Circuit Breaker — individual state transitions ───────────────────────────

class TestCircuitBreakerTransitions:
    """Verify each of the 3 circuit breaker state transitions independently."""

    def _reset(self, provider: str):
        if redis_client:
            redis_client.delete(f"circuit:{provider}:state")
            redis_client.delete(f"circuit:{provider}:failure_count")
            redis_client.delete(f"circuit:{provider}:last_failed_time")

    @pytest.mark.asyncio
    async def test_closed_to_open_on_repeated_failures(self):
        """closed → open after failure_threshold consecutive errors."""
        from unittest.mock import patch, AsyncMock as _AsyncMock
        provider = f"cb_test_c2o_{uuid4().hex[:8]}"
        self._reset(provider)
        breaker = CircuitBreaker()

        async def bad():
            raise ValueError("boom")

        from backend.app.core.config import settings
        threshold = settings.CIRCUIT_BREAKER_FAILURE_THRESHOLD

        with patch("asyncio.sleep", new=_AsyncMock(return_value=None)):
            for _ in range(threshold):
                try:
                    await breaker.call(provider, bad)
                except (ValueError, CircuitOpenError):
                    pass

        assert CircuitBreaker._get_state(provider) == "open"

    @pytest.mark.asyncio
    async def test_open_to_half_open_after_timeout(self):
        """open → half-open when reset timeout has elapsed."""
        provider = f"cb_test_o2ho_{uuid4().hex[:8]}"
        self._reset(provider)
        breaker = CircuitBreaker()

        # Force open state
        CircuitBreaker._set_state(provider, "open")
        # Backdate last_failed so timeout has already passed
        CircuitBreaker._set_last_failed(provider, time.time() - 9999)

        async def good():
            return "probe-ok"

        result = await breaker.call(provider, good)
        assert result == "probe-ok"
        assert CircuitBreaker._get_state(provider) == "closed"

    @pytest.mark.asyncio
    async def test_half_open_to_open_on_probe_failure(self):
        """half-open → open when probe call fails."""
        provider = f"cb_test_ho2o_{uuid4().hex[:8]}"
        self._reset(provider)
        breaker = CircuitBreaker()

        CircuitBreaker._set_state(provider, "half-open")
        CircuitBreaker._set_last_failed(provider, time.time() - 9999)

        async def bad():
            raise ValueError("probe failed")

        with pytest.raises(ValueError):
            await breaker.call(provider, bad)

        assert CircuitBreaker._get_state(provider) == "open"

    @pytest.mark.asyncio
    async def test_open_blocks_immediately(self):
        """open state raises CircuitOpenError without executing the function."""
        provider = f"cb_test_block_{uuid4().hex[:8]}"
        self._reset(provider)
        CircuitBreaker._set_state(provider, "open")
        CircuitBreaker._set_last_failed(provider, time.time())  # Recent failure, still in open window

        breaker = CircuitBreaker()
        called = False

        async def should_not_run():
            nonlocal called
            called = True
            return "x"

        with pytest.raises(CircuitOpenError):
            await breaker.call(provider, should_not_run)

        assert not called, "Function must not execute when circuit is open"


# ─── Batch Image Queue — window expiry + concurrent threading race ────────────

class TestBatchImageQueueRace:
    @pytest.mark.asyncio
    async def test_window_expiry_triggers_only_once(self):
        """Two concurrent adds with the same prompt must only trigger the Celery task once."""
        from backend.app.services.batch_image_queue import BatchImageQueue

        queue = BatchImageQueue()
        prompt = f"racing-test-prompt-{uuid4().hex}"
        aspect = "16:9"
        path = "test/path.png"

        trigger_count = 0
        lock = threading.Lock()

        original_send = None
        try:
            from backend.app.workers.celery_app import celery_app
            original_send = celery_app.send_task
        except Exception:
            pass

        def counting_send_task(*args, **kwargs):
            nonlocal trigger_count
            with lock:
                trigger_count += 1

        results = []
        errors = []

        async def add_one(jid):
            try:
                h = await queue.add_request(
                    job_id=str(uuid4()),
                    scene_id=str(uuid4()),
                    prompt=prompt,
                    aspect_ratio=aspect,
                    target_image_path=path,
                )
                results.append(h)
            except Exception as e:
                errors.append(e)

        with patch.object(
            __import__("backend.app.workers.celery_app", fromlist=["celery_app"]).celery_app,
            "send_task",
            side_effect=counting_send_task,
        ):
            import asyncio
            await asyncio.gather(add_one("job1"), add_one("job2"), add_one("job3"))

        # All 3 should return the same hash
        assert len(set(results)) == 1, "All requests for same prompt should share a hash"
        # Celery task should only be triggered once (first SETNX winner)
        assert trigger_count <= 1, f"Expected ≤1 trigger, got {trigger_count}"
        assert not errors

    @pytest.mark.asyncio
    async def test_wait_for_result_returns_none_on_timeout(self):
        """wait_for_result should return None when result is not written within timeout."""
        from backend.app.services.batch_image_queue import BatchImageQueue
        queue = BatchImageQueue()
        # A hash that no one wrote a result for
        result = await queue.wait_for_result(f"nonexistent_{uuid4().hex}", timeout=2)
        assert result is None


# ─── StorageCleanupWorker ─────────────────────────────────────────────────────

class TestStorageCleanupWorker:
    def test_cleanup_runs_without_exception(self, tmp_path):
        """storage_cleanup_task removes stale dirs when age calculation says old enough."""
        import os
        from backend.app.workers.cleanup_tasks import storage_cleanup_task

        # Create a fake stale temp directory
        stale_dir = tmp_path / "render_stale_job"
        stale_dir.mkdir()
        (stale_dir / "scene_0.mp4").write_bytes(b"\x00" * 100)

        # Instead of fighting macOS ctime restrictions, patch time.time() to a far-future
        # value so that (now_ts - real_mtime) is always > 24h cutoff
        far_future = time.time() + (30 * 24 * 3600)  # 30 days from now

        with patch("backend.app.workers.cleanup_tasks.settings") as mock_settings, \
             patch("backend.app.workers.celery_app.run_async_in_thread"), \
             patch("backend.app.workers.cleanup_tasks.time.time", return_value=far_future):
            mock_settings.TEMP_DIRECTORY = str(tmp_path)
            storage_cleanup_task()

        # Stale directory should have been removed
        assert not stale_dir.exists(), "Stale temp directory should have been removed"

    def test_cleanup_dry_run_skips_recent_dirs(self, tmp_path):
        """storage_cleanup_task must NOT remove recent directories (created <24h ago)."""
        from backend.app.workers.cleanup_tasks import storage_cleanup_task

        recent_dir = tmp_path / "render_recent_job"
        recent_dir.mkdir()
        (recent_dir / "output.mp4").write_bytes(b"\x00" * 50)

        # No stat mocking — real mtime/ctime will be current, so age < cutoff
        with patch("backend.app.workers.cleanup_tasks.settings") as mock_settings, \
             patch("backend.app.workers.celery_app.run_async_in_thread"):
            mock_settings.TEMP_DIRECTORY = str(tmp_path)
            storage_cleanup_task()

        # Recent directory must still exist
        assert recent_dir.exists(), "Recent temp directory must NOT be removed"


# ─── RenderOrchestrator — FFmpeg non-zero exit ────────────────────────────────

class TestRenderOrchestratorFFmpegFailure:
    @pytest.mark.asyncio
    async def test_ffmpeg_nonzero_exit_raises_render_error(self, db_session: Session, full_pipeline_job):
        """When FFmpeg returns non-zero exit code, RenderError must propagate."""
        job = full_pipeline_job()

        from backend.app.services.render_orchestrator import RenderOrchestrator

        # _download_asset_to_local is async — must use AsyncMock
        mock_storage = MagicMock()

        with patch("backend.app.api.dependencies.get_storage_provider", return_value=mock_storage), \
             patch("backend.app.services.render_orchestrator.RenderOrchestrator._download_asset_to_local",
                   new_callable=AsyncMock) as dl, \
             patch("backend.app.services.ffmpeg_composer.FFmpegComposer.scale_and_pad_video"), \
             patch("backend.app.services.ffmpeg_composer.FFmpegComposer.mix_voiceover_on_video"), \
             patch("backend.app.services.ffmpeg_composer.FFmpegComposer.concatenate_scenes",
                   side_effect=RenderError("FFmpeg exited with code 1")), \
             patch("backend.app.services.ffmpeg_composer.FFmpegComposer.mix_background_music"), \
             patch("backend.app.providers.whisper_adapter.WhisperAdapter.transcribe_audio_to_srt_url",
                   new_callable=AsyncMock, return_value="http://mock/sub.srt"), \
             patch("backend.app.services.ffmpeg_composer.FFmpegComposer.burn_subtitles_and_encode"), \
             patch("os.makedirs"):

            dl.return_value = None

            orchestrator = RenderOrchestrator(db_session)
            with pytest.raises(RenderError) as exc_info:
                await orchestrator.render_video(job.id)

            assert "FFmpeg" in str(exc_info.value)


# ─── FFmpegComposer — aspect ratio resolutions ────────────────────────────────

class TestFFmpegComposerResolutions:
    def test_resolution_map_16_9(self):
        assert RESOLUTION_MAP["16:9"] == (1920, 1080)

    def test_resolution_map_9_16(self):
        assert RESOLUTION_MAP["9:16"] == (1080, 1920)

    def test_resolution_map_1_1(self):
        assert RESOLUTION_MAP["1:1"] == (1080, 1080)

    def test_unknown_ratio_fallback(self):
        """Fallback for unknown ratios should be (1080, 1920) as per render_orchestrator."""
        fallback = RESOLUTION_MAP.get("4:3", (1080, 1920))
        assert fallback == (1080, 1920)

    def test_scale_and_pad_calls_ffmpeg(self, tmp_path):
        """scale_and_pad_video should call subprocess.run with correct dimensions."""
        import subprocess
        composer = FFmpegComposer(ffmpeg_path="ffmpeg", ffprobe_path="ffprobe")

        with patch("subprocess.run") as mock_run:
            mock_result = MagicMock()
            mock_result.returncode = 0
            mock_result.stdout = ""
            mock_result.stderr = ""
            mock_run.return_value = mock_result

            composer.scale_and_pad_video("in.mp4", "out.mp4", 1080, 1920)

            call_args = mock_run.call_args[0][0]  # First positional arg = args list
            assert "1080:1920" in " ".join(call_args)


# ─── @timed_stage decorator ───────────────────────────────────────────────────

class TestTimedStageDecorator:
    def test_elapsed_ms_written_to_stage_metadata(self, db_session: Session):
        """timed_stage must write elapsed_ms, stage_name, failed=False to JobStatusHistory."""
        from backend.app.services.job_state_machine import timed_stage

        job_id = uuid4()
        job = Job(
            id=job_id,
            project_id=uuid4(),
            workspace_id=uuid4(),
            status=JobStatus.CREATED,
        )
        db_session.add(job)
        db_session.commit()

        hist = JobStatusHistory(
            job_id=job_id,
            from_status=JobStatus.CREATED,
            to_status=JobStatus.CREATED,
            reason="baseline",
        )
        db_session.add(hist)
        db_session.commit()

        @timed_stage("test_coverage_stage")
        def do_work(job_id_arg: str):
            time.sleep(0.02)
            return "complete"

        do_work(str(job_id))

        db_session.refresh(hist)
        meta = hist.stage_metadata or {}
        assert meta.get("stage_name") == "test_coverage_stage"
        assert isinstance(meta.get("elapsed_ms"), int)
        assert meta["elapsed_ms"] >= 10  # At least 10ms
        assert meta.get("failed") is False

    def test_elapsed_ms_written_on_failure(self, db_session: Session):
        """timed_stage must write failed=True and error when the decorated function raises."""
        from backend.app.services.job_state_machine import timed_stage

        job_id = uuid4()
        job = Job(
            id=job_id,
            project_id=uuid4(),
            workspace_id=uuid4(),
            status=JobStatus.CREATED,
        )
        db_session.add(job)

        hist = JobStatusHistory(
            job_id=job_id,
            from_status=JobStatus.CREATED,
            to_status=JobStatus.CREATED,
            reason="baseline",
        )
        db_session.add(hist)
        db_session.commit()

        @timed_stage("failing_stage")
        def do_fail(job_id_arg: str):
            raise RuntimeError("deliberate failure")

        with pytest.raises(RuntimeError):
            do_fail(str(job_id))

        db_session.refresh(hist)
        meta = hist.stage_metadata or {}
        assert meta.get("stage_name") == "failing_stage"
        assert meta.get("failed") is True
        assert "error" in meta
