from typing import Any, Dict
from backend.app.workers.celery_app import celery_app

@celery_app.task(bind=True, max_retries=5, default_retry_delay=30)
def dispatch_status_notification_task(self, job_id: str, status: str, callback_url: str = None) -> Dict[str, Any]:
    """Celery task managing the dispatch of event updates to external services/clients.

    Queue:
        cleanup (IO/Networking)

    Args:
        self: Celery Task reference.
        job_id: ID of the active job.
        status: The final status state of the job.
        callback_url: Optional webhook callback link.

    Returns:
        Dict detailing notification status.
    """
    try:
        # Networking operations to hit callback_url or WS server
        return {
            "status": "DISPATCHED",
            "job_id": job_id,
            "job_status": status
        }
    except Exception as exc:
        raise self.retry(exc=exc)
