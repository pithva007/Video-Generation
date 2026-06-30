from sqlalchemy import select
from sqlalchemy.orm import Session
from backend.app.models.job import WorkerCapacity

class CapacityService:
    """Service governing distributed workers capacity thresholds and job admission gates."""

    def __init__(self, db: Session):
        self.db = db

    def can_accept_job(self, queue_name: str) -> bool:
        """Evaluates concurrency capacity limits for a targeted Celery queue.

        Returns:
            True if capacity is available, otherwise False.
        """
        stmt = select(WorkerCapacity).where(WorkerCapacity.queue_name == queue_name)
        config = self.db.execute(stmt).scalar_one_or_none()
        if not config:
            # default to allowing if config not found
            return True

        if config.current_in_flight_count >= config.max_concurrent_jobs:
            return False

        return True

    def increment_in_flight(self, queue_name: str) -> None:
        """Increments active task counts on worker status."""
        stmt = select(WorkerCapacity).where(WorkerCapacity.queue_name == queue_name)
        config = self.db.execute(stmt).scalar_one_or_none()
        if config:
            config.current_in_flight_count += 1
            self.db.add(config)
            self.db.commit()

    def decrement_in_flight(self, queue_name: str) -> None:
        """Decrements active task counts on worker status."""
        stmt = select(WorkerCapacity).where(WorkerCapacity.queue_name == queue_name)
        config = self.db.execute(stmt).scalar_one_or_none()
        if config and config.current_in_flight_count > 0:
            config.current_in_flight_count -= 1
            self.db.add(config)
            self.db.commit()
