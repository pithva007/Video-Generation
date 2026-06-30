import os
import shutil
import time
from sqlalchemy import text
from sqlalchemy.orm import Session
from backend.app.core.redis import redis_manager
from backend.app.core.config import settings

class HealthService:
    """Service evaluating gateway database connection, cache nodes, and worker pools health statuses."""

    def __init__(self, db: Session):
        self.db = db

    def check_database(self) -> bool:
        """Validates database connectivity by executing a raw SQL query."""
        try:
            self.db.execute(text("SELECT 1"))
            return True
        except Exception:
            return False

    def check_redis(self) -> bool:
        """Validates cache nodes connectivity by pinging the Redis client."""
        return redis_manager.ping()

    def check_worker(self) -> bool:
        """Validates Celery worker responsiveness. Returns offline if workers are down."""
        try:
            # Attempt to query active celery nodes
            from backend.app.workers.celery_app import celery_app
            inspect = celery_app.control.inspect()
            stats = inspect.stats()
            return stats is not None and len(stats) > 0
        except Exception:
            # Fallback to offline if celery is not connected
            return False

    def check_disk(self) -> dict:
        """Inspects disk usage on temp/storage paths, preventing disk exhaustion."""
        try:
            # Inspect output path directory
            total, used, free = shutil.disk_usage(settings.OUTPUT_DIRECTORY)
            return {
                "total_gb": round(total / (1024 ** 3), 2),
                "used_gb": round(used / (1024 ** 3), 2),
                "free_gb": round(free / (1024 ** 3), 2),
                "percent_used": round((used / total) * 100, 2),
                "status": "healthy" if (free / total) > 0.05 else "critical"  # Fail if under 5% free
            }
        except Exception as e:
            return {"status": "error", "message": str(e)}

    def check_configuration(self) -> dict:
        """Validates environment setup configurations."""
        required_keys = ["JWT_SECRET", "DATABASE_URL", "REDIS_URL"]
        missing = []
        for key in required_keys:
            if not getattr(settings, key, None):
                missing.append(key)
        return {
            "status": "healthy" if not missing else "degraded",
            "missing_variables": missing
        }

    def compile_full_health(self) -> dict:
        """Assembles metrics from all services and returns a health status payload."""
        start_time = time.time()
        db_ok = self.check_database()
        redis_ok = self.check_redis()
        worker_ok = self.check_worker()
        disk_info = self.check_disk()
        config_info = self.check_configuration()
        latency_ms = round((time.time() - start_time) * 1000, 2)

        overall = "healthy"
        if not db_ok or not redis_ok or disk_info.get("status") == "critical":
            overall = "unhealthy"
        elif not worker_ok or config_info.get("status") == "degraded":
            overall = "degraded"

        return {
            "status": overall,
            "latency_ms": latency_ms,
            "checks": {
                "database": "online" if db_ok else "offline",
                "redis": "online" if redis_ok else "offline",
                "workers": "online" if worker_ok else "offline",
                "disk": disk_info,
                "configuration": config_info
            }
        }
