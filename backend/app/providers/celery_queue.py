from typing import Any, Dict, Optional
from celery.result import AsyncResult
from backend.app.workers.celery_app import celery_app
from backend.app.providers.queue import QueueProvider
from backend.app.exceptions.custom_exceptions import QueueError

class CeleryQueueProvider(QueueProvider):
    """Celery-backed distributed task queue adapter implementing the QueueProvider interface."""

    async def enqueue(self, task_name: str, payload: Dict[str, Any], queue: Optional[str] = None) -> str:
        try:
            kwargs = queue_args = {}
            if queue:
                queue_args = {"queue": queue}
            
            result = celery_app.send_task(
                name=task_name,
                kwargs=payload,
                **queue_args
            )
            return result.id
        except Exception as e:
            raise QueueError(f"Failed to enqueue task {task_name}: {e}")

    async def cancel(self, task_id: str) -> bool:
        try:
            # Terminate and signal task execution stop
            celery_app.control.revoke(task_id, terminate=True, signal="SIGTERM")
            return True
        except Exception as e:
            raise QueueError(f"Failed to cancel task {task_id}: {e}")

    async def status(self, task_id: str) -> Dict[str, Any]:
        try:
            res = AsyncResult(task_id, app=celery_app)
            error_msg = None
            if res.status == "FAILURE":
                error_msg = str(res.result)
            return {
                "task_id": task_id,
                "status": res.status,  # PENDING, STARTED, SUCCESS, FAILURE, REVOKED
                "result": res.result if res.status == "SUCCESS" else None,
                "error_message": error_msg
            }
        except Exception as e:
            raise QueueError(f"Failed to fetch task status for {task_id}: {e}")

    async def schedule(self, task_name: str, payload: Dict[str, Any], delay_seconds: int, queue: Optional[str] = None) -> str:
        try:
            kwargs = queue_args = {}
            if queue:
                queue_args = {"queue": queue}
            
            result = celery_app.send_task(
                name=task_name,
                kwargs=payload,
                countdown=delay_seconds,
                **queue_args
            )
            return result.id
        except Exception as e:
            raise QueueError(f"Failed to schedule task {task_name}: {e}")
