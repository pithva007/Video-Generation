import os
import ssl
from celery import Celery

# Load configurations from environment
redis_url = os.getenv("REDIS_URL", "redis://localhost:6379/0")

# Configure SSL for rediss:// connections (Upstash, Render Redis, etc.)
broker_use_ssl = None
redis_backend_use_ssl = None

if redis_url.startswith("rediss://"):
    broker_use_ssl = {
        'ssl_cert_reqs': ssl.CERT_NONE
    }
    redis_backend_use_ssl = {
        'ssl_cert_reqs': ssl.CERT_NONE
    }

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
        "backend.app.workers.batch_tasks",
        "backend.app.workers.campaign_tasks",
    ]
)

# Standard configurations
celery_app.conf.update(
    broker_use_ssl=broker_use_ssl,
    redis_backend_use_ssl=redis_backend_use_ssl,
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    # Route tasks to distinct queues for hardware isolation
    task_routes={
        "backend.app.workers.research_tasks.*": {"queue": "queue.research"},
        "backend.app.workers.planning_tasks.*": {"queue": "queue.planning"},
        "backend.app.workers.image_tasks.*": {"queue": "queue.image_gen"},
        "backend.app.workers.video_tasks.*": {"queue": "queue.video_gen"},
        "backend.app.workers.speech_tasks.*": {"queue": "queue.voice_gen"},
        "backend.app.workers.subtitle_tasks.*": {"queue": "queue.voice_gen"},
        "backend.app.workers.rendering_tasks.*": {"queue": "queue.render"},
        "backend.app.workers.cleanup_tasks.*": {"queue": "queue.cleanup"},
        "backend.app.workers.notification_tasks.*": {"queue": "queue.research"},
        "backend.app.workers.asset_tasks.*": {"queue": "queue.video_gen"},
        "backend.app.workers.batch_tasks.*": {"queue": "queue.image_gen"},
        "backend.app.workers.campaign_tasks.*": {"queue": "queue.planning"},
    },
    # Ensure tasks are acknowledged only after successful completion
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    # Max task execution configurations
    task_time_limit=1800,  # 30 minutes max — generate_assets_task blocks on the full serialized visual+voice+music chain
)

# Include cleanup task in Celery Beat schedule to run daily at midnight
from celery.schedules import crontab
celery_app.conf.beat_schedule = {
    "daily-storage-cleanup": {
        "task": "backend.app.workers.cleanup_tasks.storage_cleanup_task",
        "schedule": crontab(hour=0, minute=0),
    }
}


def run_async_in_thread(coro):
    """Runs an async coroutine in a separate thread to avoid event loop conflicts in tests."""
    from concurrent.futures import ThreadPoolExecutor
    import asyncio
    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(asyncio.run, coro)
        return future.result()
