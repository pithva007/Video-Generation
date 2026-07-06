import logging
from typing import Any, Dict
from uuid import UUID

from celery import chain, chord, group

from backend.app.core.database import SessionLocal
from backend.app.models.job import JobStatus
from backend.app.models.project import Scene
from backend.app.services.job_state_machine import timed_stage
from backend.app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)

# Retry configurations
MAX_RETRIES = 2
RETRY_DELAY = 30


def _mark_job_failed(job_id: UUID, stage: str, reason: str, worker_name: str = "") -> None:
    """Marks a job FAILED in its own session (safe from a task's except path)."""
    from backend.app.repositories.job import job_repository
    from backend.app.services.job_state_machine import JobStateMachine

    db = SessionLocal()
    try:
        job = job_repository.get(db, job_id)
        if job and job.status != JobStatus.FAILED:
            JobStateMachine(db).transition_to(
                job_id=job_id,
                to_status=JobStatus.FAILED,
                reason=reason,
                worker_name=worker_name or None,
            )
            job.failure_stage = stage
            job.failure_reason = reason
            db.add(job)
            db.commit()
    finally:
        db.close()


def _retry_or_fail(task, exc: Exception, job_id: UUID, failure_reason: str) -> None:
    """Schedules a spaced task re-run for transient failures; only after the
    retry budget is spent does the job get marked FAILED.

    Free-tier providers 429 routinely — a scene that fails right now very
    often succeeds 30s later, so instant job death was throwing away
    recoverable work. celery's Retry signal must pass through untouched or
    the scheduled re-run would be recorded as a failure.
    """
    from celery.exceptions import Retry

    try:
        task.retry(exc=exc)
    except Retry:
        logger.warning(f"Job {job_id}: transient failure, retry scheduled ({failure_reason}): {exc}")
        raise
    except Exception as final_exc:
        logger.error(f"Job {job_id}: retries exhausted, marking FAILED ({failure_reason}): {final_exc}")
        _mark_job_failed(job_id, "generating_assets", failure_reason, task.request.hostname or "")
        raise final_exc


@celery_app.task(bind=True, max_retries=MAX_RETRIES, default_retry_delay=RETRY_DELAY)
@timed_stage("generating_assets")
def generate_assets_task(self, job_id: str, scene_id: str = "") -> Dict[str, Any]:
    """Non-blocking coordinator for scene asset generation.

    Previous implementation blocked the worker slot with `result.get()` on the
    sub-workflow (a Celery anti-pattern that deadlocks under load and forced a
    30-minute task_time_limit across the whole pipeline). This version builds a
    chord: a header group of per-scene (visual → voice) chains, whose callback
    runs music → finalize → render. The coordinator returns immediately after
    dispatch; the worker slot is freed, and task_time_limit now only bounds
    individual leaf tasks.

    Args:
        job_id: Job UUID string.
        scene_id: Ignored. Retained for backward compatibility with legacy
            pipeline signatures that passed a placeholder scene id.

    Queue:
        video (GPU-bound)
    """
    db = SessionLocal()
    from backend.app.services.job_state_machine import JobStateMachine
    state_machine = JobStateMachine(db)

    try:
        clean_job_id = UUID(str(job_id)) if not isinstance(job_id, UUID) else job_id

        # Transition job status to generating_assets
        state_machine.transition_to(
            job_id=clean_job_id,
            to_status=JobStatus.GENERATING_ASSETS,
            reason="Asset generation pipeline started."
        )

        # Resolve project_id for the render callback.
        from backend.app.repositories.job import job_repository
        job = job_repository.get(db, clean_job_id)
        project_id = str(job.project_id) if job else ""

        # Retrieve all scenes for the current job
        scenes = db.query(Scene).filter_by(job_id=clean_job_id).order_by(Scene.scene_index).all()

        # Deferred import breaks the circular chain with rendering/services.
        from backend.app.workers.rendering_tasks import render_video_composite_task

        callback = chain(
            generate_job_music_task.si(str(clean_job_id)),
            finalize_assets_task.si(str(clean_job_id)),
            render_video_composite_task.si(str(clean_job_id), project_id),
        )

        if not scenes:
            logger.info(f"Job {clean_job_id}: no scenes found; skipping to music/finalize/render.")
            callback.apply_async()
            db.close()
            return {"status": "dispatched", "job_id": str(clean_job_id), "scene_count": 0}

        # Header: each scene runs visual → voice as its own chain, all scenes in parallel.
        header = group(
            chain(
                generate_scene_visual_task.si(str(clean_job_id), str(s.id)),
                generate_scene_voice_task.si(str(clean_job_id), str(s.id)),
            )
            for s in scenes
        )

        # If any header task exhausts retries, that leaf marks the job FAILED
        # itself and the chord callback simply never fires — no orphaned render.
        chord(header)(callback)

        logger.info(
            f"Job {clean_job_id}: dispatched chord of {len(scenes)} scene chains → music → finalize → render."
        )
        db.close()
        return {"status": "dispatched", "job_id": str(clean_job_id), "scene_count": len(scenes)}

    except Exception as exc:
        logger.error(f"Asset generation pipeline orchestration failed: {exc}")
        db.close()
        clean_job_id = UUID(str(job_id)) if not isinstance(job_id, UUID) else job_id
        _retry_or_fail(self, exc, clean_job_id, f"Max retries exhausted in asset generation: {str(exc)}")


@celery_app.task(bind=True, max_retries=MAX_RETRIES, default_retry_delay=RETRY_DELAY)
def generate_scene_visual_task(self, job_id: str, scene_id: str) -> None:
    """Generates visual elements (image + video fallback chain) for a specific scene."""
    db = SessionLocal()
    from backend.app.services.asset_generation_orchestrator import AssetGenerationOrchestrator
    orchestrator = AssetGenerationOrchestrator(db)

    clean_job_id = UUID(str(job_id)) if not isinstance(job_id, UUID) else job_id
    clean_scene_id = UUID(str(scene_id)) if not isinstance(scene_id, UUID) else scene_id

    try:
        from backend.app.workers.celery_app import run_async_in_thread
        run_async_in_thread(orchestrator.generate_scene_visual(clean_job_id, clean_scene_id))
    except Exception as exc:
        logger.warning(f"generate_scene_visual_task attempt failed for scene {scene_id}: {exc}")
        db.close()
        _retry_or_fail(self, exc, clean_job_id, f"scene_{scene_id}_visual_failed")
    db.close()


@celery_app.task(bind=True, max_retries=MAX_RETRIES, default_retry_delay=RETRY_DELAY)
def generate_scene_voice_task(self, job_id: str, scene_id: str) -> None:
    """Generates speech elements (TTS voiceover clip) for a specific scene."""
    db = SessionLocal()
    from backend.app.services.asset_generation_orchestrator import AssetGenerationOrchestrator
    orchestrator = AssetGenerationOrchestrator(db)

    clean_job_id = UUID(str(job_id)) if not isinstance(job_id, UUID) else job_id
    clean_scene_id = UUID(str(scene_id)) if not isinstance(scene_id, UUID) else scene_id

    try:
        from backend.app.workers.celery_app import run_async_in_thread
        run_async_in_thread(orchestrator.generate_scene_voice(clean_job_id, clean_scene_id))
    except Exception as exc:
        logger.warning(f"generate_scene_voice_task attempt failed for scene {scene_id}: {exc}")
        db.close()
        _retry_or_fail(self, exc, clean_job_id, f"scene_{scene_id}_voice_failed")
    db.close()


@celery_app.task(bind=True, max_retries=MAX_RETRIES, default_retry_delay=RETRY_DELAY)
def generate_job_music_task(self, job_id: str, *args) -> None:
    """Generates audio background music track for the job.

    Accepts and ignores extra positional args so it can serve as a chord
    callback (Celery passes the header group's results as the first argument).
    """
    db = SessionLocal()
    from backend.app.services.asset_generation_orchestrator import AssetGenerationOrchestrator
    orchestrator = AssetGenerationOrchestrator(db)

    clean_job_id = UUID(str(job_id)) if not isinstance(job_id, UUID) else job_id

    try:
        from backend.app.workers.celery_app import run_async_in_thread
        run_async_in_thread(orchestrator.generate_job_music(clean_job_id))
    except Exception as exc:
        logger.warning(f"generate_job_music_task attempt failed for job {job_id}: {exc}")
        db.close()
        _retry_or_fail(self, exc, clean_job_id, "job_music_failed")
    db.close()


@celery_app.task(bind=True)
def finalize_assets_task(self, job_id: str) -> None:
    """Invokes orchestrator finalizer to transition job status to assets_complete."""
    db = SessionLocal()
    from backend.app.services.asset_generation_orchestrator import AssetGenerationOrchestrator
    orchestrator = AssetGenerationOrchestrator(db)
    clean_job_id = UUID(str(job_id)) if not isinstance(job_id, UUID) else job_id
    try:
        orchestrator.finalize_generation(clean_job_id)
    finally:
        db.close()
