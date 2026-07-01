import os
import shutil
import time
import logging
from datetime import datetime, timezone
from uuid import UUID
from backend.app.core.config import settings
from backend.app.core.database import SessionLocal
from backend.app.workers.celery_app import celery_app
from backend.app.providers.local_storage import LocalStorageProvider
from backend.app.providers.s3_storage import S3StorageProvider

def get_storage_provider():
    if settings.STORAGE_PROVIDER == "s3":
        return S3StorageProvider(
            endpoint_url=settings.STORAGE_ENDPOINT,
            access_key=settings.STORAGE_ACCESS_KEY,
            secret_key=settings.STORAGE_SECRET_KEY,
            bucket_name=settings.STORAGE_BUCKET_NAME
        )
    return LocalStorageProvider(base_directory="./storage")

logger = logging.getLogger(__name__)

def _get_dir_size(path: str) -> int:
    """Calculates cumulative size of a directory in bytes."""
    total = 0
    try:
        for entry in os.scandir(path):
            if entry.is_file():
                total += entry.stat().st_size
            elif entry.is_dir():
                total += _get_dir_size(entry.path)
    except Exception:
        pass
    return total

async def _purge_expired_artifacts():
    db = SessionLocal()
    storage = get_storage_provider()
    try:
        from backend.app.models.project import ResearchArtifact, ArtifactType
        now = datetime.now(timezone.utc)
        
        expired_artifacts = db.query(ResearchArtifact).filter(
            ResearchArtifact.cached_until < now
        ).all()

        logger.info(f"Found {len(expired_artifacts)} expired research artifacts to purge.")
        for art in expired_artifacts:
            if art.source_url:
                clean_path = art.source_url
                if "prewarmed/" in art.source_url or "uploads/" in art.source_url:
                    idx = art.source_url.find("prewarmed/")
                    if idx == -1:
                        idx = art.source_url.find("uploads/")
                    if idx != -1:
                        clean_path = art.source_url[idx:]
                
                try:
                    if await storage.exists(clean_path):
                        await storage.delete(clean_path)
                        logger.info(f"Purged expired storage file: {clean_path}")
                except Exception as del_err:
                    logger.warning(f"Failed to delete expired storage file {clean_path}: {del_err}")

            db.delete(art)
        db.commit()
    except Exception as e:
        logger.error(f"Error purging expired research artifacts: {e}")
    finally:
        db.close()

@celery_app.task(name="backend.app.workers.cleanup_tasks.storage_cleanup_task")
def storage_cleanup_task() -> None:
    """Scheduled task to sweep and delete stale temp files and expired database artifacts."""
    logger.info("Executing StorageCleanupWorker sweep...")
    total_reclaimed = 0

    # 1. Clean Stale Temp Folders (> 24 hours old)
    now_ts = time.time()
    cutoff_seconds = 24 * 3600
    temp_dir = settings.TEMP_DIRECTORY

    if os.path.exists(temp_dir):
        try:
            for item in os.listdir(temp_dir):
                item_path = os.path.join(temp_dir, item)
                if os.path.isdir(item_path):
                    stat = os.stat(item_path)
                    age = now_ts - max(stat.st_mtime, stat.st_ctime)
                    if age > cutoff_seconds:
                        dir_size = _get_dir_size(item_path)
                        logger.info(f"Removing stale temp directory: {item_path} ({dir_size} bytes)")
                        shutil.rmtree(item_path)
                        total_reclaimed += dir_size
        except Exception as e:
            logger.error(f"Error cleaning temp directory: {e}")

    # 2. Clean Expired ResearchArtifacts (async)
    from backend.app.workers.celery_app import run_async_in_thread
    try:
        run_async_in_thread(_purge_expired_artifacts())
    except Exception as exc:
        logger.error(f"Failed to execute expired artifacts purge in thread: {exc}")

    logger.info(f"StorageCleanupWorker complete. Reclaimed {total_reclaimed} bytes from temp directories.")

@celery_app.task(name="backend.app.workers.cleanup_tasks.cleanup_temp_assets_task")
def cleanup_temp_assets_task(job_id: str) -> None:
    """Legacy stub task for temp assets cleanup."""
    pass
