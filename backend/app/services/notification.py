import logging
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

class NotificationService:
    """Service governing updates, push webhooks, and client warnings."""

    def __init__(self, db: Session):
        self.db = db

    async def notify_job_update(self, job_id: str, status: str, payload: dict) -> None:
        """Dispatches job status changes to client sockets or callback links."""
        logger.info(f"Notification triggered for job {job_id}. Status: {status}. Payload size: {len(payload)}")
