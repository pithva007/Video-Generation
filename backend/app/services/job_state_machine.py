from typing import Optional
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
