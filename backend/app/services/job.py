from typing import List, Optional
from sqlalchemy.orm import Session
from backend.app.models.job import Job, JobLog, JobStatus
from backend.app.repositories.job import job_repository
from backend.app.repositories.project import project_repository
from backend.app.repositories.audit_log import audit_log_repository
from backend.app.providers.queue import QueueProvider
from backend.app.exceptions.custom_exceptions import NotFoundError, QueueError
from backend.app.services.job_state_machine import JobStateMachine
from backend.app.services.capacity import CapacityService
from backend.app.workers.orchestrator import build_pipeline_chain

class JobService:
    """Service governing asynchronous task orchestration and job lifecycle tracking."""

    def __init__(self, db: Session, queue_provider: QueueProvider):
        self.db = db
        self.queue_provider = queue_provider

    async def create_and_start_job(self, project_id: str, user_id: str, workspace_id: str) -> Job:
        """Instantiates a video generation tracking job, verifies capacity, and dispatches Celery chain.

        If capacity limit is reached, job is queued with queued_reason: capacity_limited.
        """
        # Validate project belongs to workspace
        project = project_repository.get(self.db, project_id)
        if not project or str(project.workspace_id) != str(workspace_id) or project.is_deleted:
            raise NotFoundError("Project not found.")

        # 1. Create Job in CREATED status
        job = job_repository.create(
            self.db,
            obj_in={
                "project_id": project.id,
                "workspace_id": workspace_id,
                "status": JobStatus.CREATED
            }
        )

        state_machine = JobStateMachine(self.db)
        capacity_service = CapacityService(self.db)

        # Log creation history audit
        # Transitioning to CREATED writes history entry
        # Wait, job was created with status CREATED, let's write a status history entry for CREATED.
        from backend.app.models.job import JobStatusHistory
        history_init = JobStatusHistory(
            job_id=job.id,
            from_status=JobStatus.CREATED,
            to_status=JobStatus.CREATED,
            reason="Job record created."
        )
        self.db.add(history_init)
        self.db.commit()

        # 2. Check Admission capacity gate
        if not capacity_service.can_accept_job("queue.video_gen"):
            job.queued_reason = "capacity_limited"
            self.db.add(job)
            self.db.commit()

            # Transition status to QUEUED with delay reason
            state_machine.transition_to(
                job_id=str(job.id),
                to_status=JobStatus.QUEUED,
                reason="Capacity limit reached. Task queued for later execution."
            )
            return job

        try:
            # 3. Transition to QUEUED and trigger Celery Chain
            state_machine.transition_to(
                job_id=str(job.id),
                to_status=JobStatus.QUEUED,
                reason="Queue capacity available. Submitting pipeline to broker."
            )

            # Build and enqueue Celery pipeline chain
            pipeline = build_pipeline_chain(str(job.id), str(project.id))
            result = pipeline.apply_async()

            # Save Celery execution task ID
            job = job_repository.update(
                self.db,
                db_obj=job,
                obj_in={"celery_task_id": result.id}
            )

            # Increment active capacity count
            capacity_service.increment_in_flight("queue.video_gen")

            # Log execution event
            audit_log_repository.create(
                self.db,
                obj_in={
                    "user_id": user_id,
                    "action": "JOB_STARTED",
                    "resource_type": "JOB",
                    "resource_id": str(job.id),
                    "meta_data": {"celery_task_id": result.id}
                }
            )

            # Insert initial trace log
            initial_log = JobLog(
                job_id=job.id,
                message="Dispatched orchestration research & production signature chain.",
                log_level="INFO"
            )
            self.db.add(initial_log)
            self.db.commit()

        except Exception as e:
            state_machine.transition_to(
                job_id=str(job.id),
                to_status=JobStatus.FAILED,
                reason=f"Failed to submit pipeline: {str(e)}"
            )
            raise QueueError(f"Task dispatching failed: {e}")

        return job

    async def get_job(self, job_id: str, workspace_id: str) -> Job:
        """Retrieves job tracking details, verifying workspace ownership."""
        job = job_repository.get(self.db, job_id)
        if not job or job.is_deleted:
            raise NotFoundError("Job not found.")
        
        # Verify workspace scoping matches
        if str(job.workspace_id) != str(workspace_id):
            raise NotFoundError("Job not found.")
            
        return job

    async def list_jobs(self, workspace_id: str, skip: int = 0, limit: int = 100) -> List[Job]:
        """Lists execution jobs across a workspace."""
        return job_repository.get_multi(
            self.db,
            filters={"workspace_id": workspace_id},
            skip=skip,
            limit=limit
        )

    async def cancel_job(self, job_id: str, workspace_id: str) -> Job:
        """Revokes a Celery worker execution task and transitions the job state to CANCELLED."""
        job = await self.get_job(job_id, workspace_id)
        
        if job.status in [JobStatus.COMPLETED, JobStatus.FAILED, JobStatus.CANCELLED]:
            return job

        if job.celery_task_id:
            await self.queue_provider.cancel(job.celery_task_id)

        # Transition status to CANCELLED via state machine
        state_machine = JobStateMachine(self.db)
        job = state_machine.transition_to(
            job_id=str(job.id),
            to_status=JobStatus.CANCELLED,
            reason="Job cancelled by user request."
        )

        # Decrement capacity slots
        capacity_service = CapacityService(self.db)
        capacity_service.decrement_in_flight("queue.video_gen")

        return job
