import os
from celery import Celery

# Load configurations from environment
redis_url = os.getenv("REDIS_URL", "redis://localhost:6379/0")

# Initialize Celery app
celery_app = Celery(
    "video_generation_platform",
    broker=redis_url,
    backend=redis_url,
    include=[
        "backend.app.workers.research_tasks",
        "backend.app.workers.planning_tasks",
        "backend.app.workers.image_tasks",
        "backend.app.workers.video_tasks",
        "backend.app.workers.speech_tasks",
        "backend.app.workers.subtitle_tasks",
        "backend.app.workers.rendering_tasks",
        "backend.app.workers.cleanup_tasks",
        "backend.app.workers.notification_tasks",
        "backend.app.workers.asset_tasks",
    ]
)

# Standard configurations
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    # Route tasks to distinct queues for hardware isolation
    task_routes={
        "backend.app.workers.research_tasks.*": {"queue": "research"},
        "backend.app.workers.planning_tasks.*": {"queue": "planning"},
        "backend.app.workers.image_tasks.*": {"queue": "image"},
        "backend.app.workers.video_tasks.*": {"queue": "video"},
        "backend.app.workers.speech_tasks.*": {"queue": "audio"},
        "backend.app.workers.subtitle_tasks.*": {"queue": "audio"},
        "backend.app.workers.rendering_tasks.*": {"queue": "rendering"},
        "backend.app.workers.cleanup_tasks.*": {"queue": "cleanup"},
        "backend.app.workers.notification_tasks.*": {"queue": "cleanup"},
        "backend.app.workers.asset_tasks.*": {"queue": "video"},
    },
    # Ensure tasks are acknowledged only after successful completion
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    # Max task execution configurations
    task_time_limit=900,  # 15 minutes max
)


def run_async_in_thread(coro):
    """Runs an async coroutine in a separate thread to avoid event loop conflicts in tests."""
    from concurrent.futures import ThreadPoolExecutor
    import asyncio
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(asyncio.run, coro)
        return future.result()
