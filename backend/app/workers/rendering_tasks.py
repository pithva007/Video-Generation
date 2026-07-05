import logging
from typing import Any, Dict
from uuid import UUID
from backend.app.workers.celery_app import celery_app
from backend.app.core.database import SessionLocal
from backend.app.models.job import JobStatus
from backend.app.services.job_state_machine import timed_stage

logger = logging.getLogger(__name__)

# Retry configurations loaded from settings
MAX_RETRIES = 2
RETRY_DELAY = 120

@celery_app.task(bind=True, max_retries=MAX_RETRIES, default_retry_delay=RETRY_DELAY)
@timed_stage("rendering")
def render_video_composite_task(self, job_id: str, project_id: str) -> Dict[str, Any]:
    """Celery task combining generated audio, images, subtitle overlays into final MP4 video.

    Queue:
        rendering (GPU/FFmpeg-bound)
    """
    db = SessionLocal()
    
    # Resolve imports dynamically to avoid circular import issues
    from backend.app.services.job_state_machine import JobStateMachine
    from backend.app.services.render_orchestrator import RenderOrchestrator
    from backend.app.workers.celery_app import run_async_in_thread
    
    state_machine = JobStateMachine(db)
    clean_job_id = UUID(str(job_id)) if not isinstance(job_id, UUID) else job_id
    
    try:
        # Transition job status to rendering
        state_machine.transition_to(
            job_id=clean_job_id,
            to_status=JobStatus.RENDERING,
            worker_name=self.request.hostname
        )
        
        # Instantiate RenderOrchestrator and execute render pipeline
        orchestrator = RenderOrchestrator(db)
        run_async_in_thread(orchestrator.render_video(clean_job_id))

        # Transition job status to completed
        state_machine.transition_to(
            job_id=clean_job_id,
            to_status=JobStatus.COMPLETED,
            reason="Video render and composition pipeline completed successfully."
        )

        # Mark the parent project as rendered so download/listing surfaces
        # reflect that a final MP4 exists.
        from backend.app.models.project import Project
        project = db.query(Project).filter(Project.id == UUID(str(project_id))).first()
        if project:
            project.status = "RENDERED"
            db.commit()

        db.close()
        return {"status": "success", "job_id": str(clean_job_id)}

    except Exception as exc:
        logger.error(f"Error executing rendering task for job {job_id}: {exc}")
        
        from backend.app.repositories.job import job_repository
        db_fail = SessionLocal()
        state_machine_fail = JobStateMachine(db_fail)
        job = job_repository.get(db_fail, clean_job_id)
        
        if job and job.status != JobStatus.FAILED:
            state_machine_fail.transition_to(
                job_id=clean_job_id,
                to_status=JobStatus.FAILED,
                reason=f"Rendering task failed: {str(exc)}",
                worker_name=self.request.hostname
            )
            job.failure_stage = "rendering"
            # Capture captured stderr from RenderError in failure_reason
            if hasattr(exc, "details") and isinstance(exc.details, dict) and "stderr" in exc.details:
                job.failure_reason = f"render_failed: {str(exc.details['stderr'])[:200]}"
            else:
                job.failure_reason = "render_failed"
            db_fail.add(job)
            db_fail.commit()
            
        db_fail.close()
        db.close()
        raise exc
