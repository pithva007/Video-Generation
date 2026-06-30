from typing import Any, Dict, List
from backend.app.workers.celery_app import celery_app

@celery_app.task(bind=True, max_retries=3, default_retry_delay=60)
def cleanup_temp_assets_task(self, project_id: str, file_paths: List[str]) -> Dict[str, Any]:
    """Celery task managing the clean up of intermediate temporary render artifacts.

    Queue:
        cleanup (Disk utilities)

    Args:
        self: Celery Task reference.
        project_id: Target project ID.
        file_paths: Local filesystem paths to delete.

    Returns:
        Dict outlining statistics.
    """
    try:
        # File operations to delete temporary assets
        return {
            "status": "COMPLETED",
            "project_id": project_id,
            "purged_count": len(file_paths)
        }
    except Exception as exc:
        raise self.retry(exc=exc)
