from typing import List, Optional
from sqlalchemy.orm import Session
from backend.app.models.job import Job, JobLog
from backend.app.repositories.job import job_repository
from backend.app.repositories.project import project_repository
from backend.app.repositories.audit_log import audit_log_repository
from backend.app.providers.queue import QueueProvider
from backend.app.exceptions.custom_exceptions import NotFoundError, QueueError

class JobService:
    """Service governing asynchronous task orchestration and job lifecycle tracking."""

    def __init__(self, db: Session, queue_provider: QueueProvider):
        self.db = db
        self.queue_provider = queue_provider

    async def create_and_start_job(self, project_id: str, user_id: str) -> Job:
        """Instantiates a video generation tracking job and dispatches the research task."""
        # Validate project belongs to user
        project = project_repository.get(self.db, project_id)
        if not project or str(project.user_id) != str(user_id) or project.is_deleted:
            raise NotFoundError("Project not found.")

        # Create new Job record
        job = job_repository.create(
            self.db,
            obj_in={
                "project_id": project.id,
                "status": "PENDING"
            }
        )

        try:
            # Dispatch the initial pipeline task: Research
            task_id = await self.queue_provider.enqueue(
                task_name="backend.app.workers.research_tasks.research_script_task",
                payload={"project_id": str(project.id), "title": project.title, "script": project.script},
                queue="research"
            )
            
            # Save Celery execution ID and update status
            job = job_repository.update(
                self.db,
                db_obj=job,
                obj_in={"celery_task_id": task_id, "status": "RUNNING"}
            )

            # Log execution event
            audit_log_repository.create(
                self.db,
                obj_in={
                    "user_id": user_id,
                    "action": "JOB_STARTED",
                    "resource_type": "JOB",
                    "resource_id": str(job.id),
                    "meta_data": {"celery_task_id": task_id}
                }
            )

            # Insert initial trace log
            initial_log = JobLog(
                job_id=job.id,
                message="Dispatched initial research pipeline task.",
                log_level="INFO"
            )
            self.db.add(initial_log)
            self.db.commit()

        except Exception as e:
            job_repository.update(
                self.db,
                db_obj=job,
                obj_in={"status": "FAILED", "error_message": f"Failed to enqueue task: {e}"}
            )
            raise QueueError(f"Task dispatching failed: {e}")

        return job

    async def get_job(self, job_id: str, user_id: str) -> Job:
        """Retrieves job tracking details, verifying project ownership."""
        job = job_repository.get(self.db, job_id)
        if not job or job.is_deleted:
            raise NotFoundError("Job not found.")
        
        # Verify ownership via project relation
        if str(job.project.user_id) != str(user_id):
            raise NotFoundError("Job not found.")
            
        return job

    async def list_jobs(self, user_id: str, skip: int = 0, limit: int = 100) -> List[Job]:
        """Lists execution jobs across all project workspaces owned by the user."""
        # Query matching project IDs
        projects = project_repository.get_multi(self.db, filters={"user_id": user_id})
        project_ids = [p.id for p in projects]
        
        if not project_ids:
            return []
            
        # Offset query jobs
        from sqlalchemy import select
        stmt = select(Job).where(Job.project_id.in_(project_ids), Job.is_deleted == False).offset(skip).limit(limit)
        return list(self.db.execute(stmt).scalars().all())

    async def cancel_job(self, job_id: str, user_id: str) -> Job:
        """Revokes a Celery worker execution task and transitions the job state to FAILED."""
        job = await self.get_job(job_id, user_id)
        
        if job.status in ["COMPLETED", "FAILED"]:
            return job

        if job.celery_task_id:
            await self.queue_provider.cancel(job.celery_task_id)

        job = job_repository.update(
            self.db,
            db_obj=job,
            obj_in={"status": "FAILED", "error_message": "Job cancelled by user request."}
        )

        # Log log entries
        cancel_log = JobLog(
            job_id=job.id,
            message="Task execution revoked.",
            log_level="WARNING"
        )
        self.db.add(cancel_log)
        self.db.commit()

        # Log auditable change
        audit_log_repository.create(
            self.db,
            obj_in={
                "user_id": user_id,
                "action": "JOB_CANCELLED",
                "resource_type": "JOB",
                "resource_id": str(job.id)
            }
        )
        return job
