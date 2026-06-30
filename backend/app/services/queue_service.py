from typing import Any, Dict, Optional
from backend.app.providers.queue import QueueProvider

class QueueService:
    """Service governing distributed task queuing operations."""

    def __init__(self, queue_provider: QueueProvider):
        self.queue_provider = queue_provider

    async def enqueue_task(self, task_name: str, payload: Dict[str, Any], queue: Optional[str] = None) -> str:
        """Enqueues an asynchronous background task execution."""
        return await self.queue_provider.enqueue(task_name, payload, queue)

    async def cancel_task(self, task_id: str) -> bool:
        """Cancels a scheduled or currently executing job task."""
        return await self.queue_provider.cancel(task_id)

    async def check_task_status(self, task_id: str) -> Dict[str, Any]:
        """Queries the status and returns metadata of a task execution."""
        return await self.queue_provider.status(task_id)
