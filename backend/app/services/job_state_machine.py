from typing import Optional, Any
from sqlalchemy.orm import Session
from backend.app.models.job import Job, JobStatus, JobStatusHistory
from backend.app.exceptions.custom_exceptions import InvalidStateTransitionError, NotFoundError
from backend.app.repositories.job import job_repository

# Allowed transition state machine mapping rules
ALLOWED_TRANSITIONS = {
    JobStatus.CREATED: [JobStatus.QUEUED, JobStatus.FAILED, JobStatus.CANCELLED],
    JobStatus.QUEUED: [JobStatus.RESEARCHING, JobStatus.FAILED, JobStatus.CANCELLED],
    JobStatus.RESEARCHING: [JobStatus.RESEARCH_COMPLETE, JobStatus.FAILED, JobStatus.CANCELLED],
    JobStatus.RESEARCH_COMPLETE: [JobStatus.PLANNING, JobStatus.FAILED, JobStatus.CANCELLED],
    JobStatus.PLANNING: [JobStatus.PLANNING_COMPLETE, JobStatus.FAILED, JobStatus.CANCELLED],
    JobStatus.PLANNING_COMPLETE: [JobStatus.GENERATING_ASSETS, JobStatus.FAILED, JobStatus.CANCELLED],
    JobStatus.GENERATING_ASSETS: [JobStatus.ASSETS_COMPLETE, JobStatus.FAILED, JobStatus.CANCELLED],
    JobStatus.ASSETS_COMPLETE: [JobStatus.RENDERING, JobStatus.FAILED, JobStatus.CANCELLED],
    JobStatus.RENDERING: [JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED],
    JobStatus.COMPLETED: [],
    JobStatus.FAILED: [],
    JobStatus.CANCELLED: [],
}

class JobStateMachine:
    """Service governing state transition controls and histories logs for asynchronous jobs."""

    def __init__(self, db: Session):
        self.db = db

    def transition_to(
        self, 
        job_id: str, 
        to_status: JobStatus, 
        reason: Optional[str] = None, 
        worker_name: Optional[str] = None
    ) -> Job:
        """Transitions a job to a new status.

        Args:
            job_id: The ID of the targeted Job.
            to_status: The target status to transition to.
            reason: Optional explanation or error message.
            worker_name: Optional worker host executing the transition.

        Returns:
            The updated Job database model instance.

        Raises:
            NotFoundError: If Job does not exist.
            InvalidStateTransitionError: If the transition violates the state machine rules.
        """
        job = job_repository.get(self.db, job_id)
        if not job or job.is_deleted:
            raise NotFoundError("Job not found.")

        from_status = job.status
        
        # If already in target status, return as no-op
        if from_status == to_status:
            return job

        # Validate transition eligibility
        allowed = ALLOWED_TRANSITIONS.get(from_status, [])
        if to_status not in allowed:
            raise InvalidStateTransitionError(
                f"Illegal state transition from '{from_status.value}' to '{to_status.value}'."
            )

        # Update status
        job.status = to_status
        
        # Handle failure capturing metadata
        if to_status == JobStatus.FAILED:
            job.failure_stage = from_status.value
            job.failure_reason = reason or "Execution failure"
            job.error_message = reason

        # Log transition history
        history = JobStatusHistory(
            job_id=job.id,
            from_status=from_status,
            to_status=to_status,
            reason=reason,
            worker_name=worker_name
        )
        self.db.add(history)
        self.db.commit()
        self.db.refresh(job)

        return job


import functools
import time
import logging
from uuid import UUID

logger = logging.getLogger(__name__)

def _save_stage_timing(job_id: Any, stage_name: str, elapsed_ms: int, failed: bool = False, error: str = ""):
    if not job_id:
        return
    from backend.app.core.database import SessionLocal
    from backend.app.models.job import JobStatusHistory
    db = SessionLocal()
    try:
        clean_id = UUID(str(job_id)) if not isinstance(job_id, UUID) else job_id
        # Find the latest history record for this job
        history = db.query(JobStatusHistory).filter_by(job_id=clean_id).order_by(JobStatusHistory.timestamp.desc()).first()
        if history:
            meta = dict(history.stage_metadata or {})
            meta["elapsed_ms"] = elapsed_ms
            meta["stage_name"] = stage_name
            meta["failed"] = failed
            if error:
                meta["error"] = error[:200]
            history.stage_metadata = meta
            db.add(history)
            db.commit()
    except Exception as ex:
        logger.error(f"Failed to save stage timing: {ex}")
    finally:
        db.close()

def timed_stage(stage_name: str):
    """Decorator to measure pipeline stage duration and record it to the latest JobStatusHistory."""
    def decorator(func):
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            job_id = None
            if len(args) > 1:
                # E.g. self, job_id, ...
                job_id = args[1]
            elif len(args) > 0:
                # E.g. job_id, ...
                job_id = args[0]
            if not job_id and "job_id" in kwargs:
                job_id = kwargs["job_id"]

            start = time.time()
            try:
                result = func(*args, **kwargs)
                elapsed = int((time.time() - start) * 1000)
                _save_stage_timing(job_id, stage_name, elapsed)
                return result
            except Exception as e:
                elapsed = int((time.time() - start) * 1000)
                _save_stage_timing(job_id, stage_name, elapsed, failed=True, error=str(e))
                raise e
        return wrapper
    return decorator
