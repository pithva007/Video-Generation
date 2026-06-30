from typing import Optional
from sqlalchemy import select
from sqlalchemy.orm import Session
from backend.app.models.job import Job
from backend.app.repositories.base import BaseRepository

class JobRepository(BaseRepository[Job]):
    """Repository handling custom queries and database operations for Job records."""

    def __init__(self):
        super().__init__(Job)

    def get_by_celery_task_id(self, db: Session, task_id: str) -> Optional[Job]:
        """Looks up a job by its Celery task execution ID."""
        stmt = select(Job).where(Job.celery_task_id == task_id, Job.is_deleted == False)
        return db.execute(stmt).scalar_one_or_none()

job_repository = JobRepository()
