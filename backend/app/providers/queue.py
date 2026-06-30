from abc import ABC, abstractmethod
from typing import Any, Dict, Optional

class QueueProvider(ABC):
    """Abstract interface defining standard distributed queue operations."""

    @abstractmethod
    async def enqueue(self, task_name: str, payload: Dict[str, Any], queue: Optional[str] = None) -> str:
        """Enqueues a task to run asynchronously.

        Args:
            task_name: Fully qualified Celery task path name (e.g. backend.app.workers.research_tasks.research_script_task).
            payload: Keyword arguments to pass to the task.
            queue: The name of the target route queue.

        Returns:
            The dispatched task correlation ID.

        Raises:
            QueueError: If task dispatching fails.
        """
        pass

    @abstractmethod
    async def cancel(self, task_id: str) -> bool:
        """Cancels/terminates a running or queued task.

        Args:
            task_id: Unique correlation ID of the task to terminate.

        Returns:
            True if cancellation was successful, otherwise False.
        """
        pass

    @abstractmethod
    async def status(self, task_id: str) -> Dict[str, Any]:
        """Queries the execution status and return metadata of a task.

        Args:
            task_id: Unique correlation task ID.

        Returns:
            A dict containing state (PENDING, SUCCESS, FAILURE), result, and error details.
        """
        pass

    @abstractmethod
    async def schedule(self, task_name: str, payload: Dict[str, Any], delay_seconds: int, queue: Optional[str] = None) -> str:
        """Schedules a task to execute after a specified time delay.

        Args:
            task_name: Fully qualified Celery task path.
            payload: Arguments for task invocation.
            delay_seconds: Seconds to wait before execution.
            queue: Optional queue route.

        Returns:
            The scheduled task correlation ID.
        """
        pass
