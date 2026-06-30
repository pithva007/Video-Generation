import logging
import json
import sys
from datetime import datetime, timezone
from typing import Any, Dict
from backend.app.core.config import settings

class JSONFormatter(logging.Formatter):
    """Custom logging formatter outputting structured JSON logs."""

    def format(self, record: logging.LogRecord) -> str:
        log_data: Dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "log_level": record.levelname,
            "message": record.getMessage(),
            "logger_name": record.name,
            "thread_name": record.threadName,
        }

        # Embed extra context properties if available
        if hasattr(record, "request_id"):
            log_data["request_id"] = getattr(record, "request_id")
        else:
            log_data["request_id"] = None

        if hasattr(record, "job_id"):
            log_data["job_id"] = getattr(record, "job_id")
        if hasattr(record, "project_id"):
            log_data["project_id"] = getattr(record, "project_id")
        if hasattr(record, "worker"):
            log_data["worker"] = getattr(record, "worker")
        if hasattr(record, "execution_time_ms"):
            log_data["execution_time_ms"] = getattr(record, "execution_time_ms")
        if hasattr(record, "gpu_memory_allocated_bytes"):
            log_data["gpu_memory_allocated_bytes"] = getattr(record, "gpu_memory_allocated_bytes")
        if hasattr(record, "retry_count"):
            log_data["retry_count"] = getattr(record, "retry_count")

        # Capture exception traces
        if record.exc_info:
            log_data["exception"] = self.formatException(record.exc_info)

        return json.dumps(log_data)


def setup_logging() -> None:
    """Configures system-wide logging formats according to environment settings."""
    logger = logging.getLogger()
    logger.setLevel(getattr(logging, settings.LOG_LEVEL.upper(), logging.INFO))

    # Clean existing handlers
    logger.handlers = []

    handler = logging.StreamHandler(sys.stdout)
    if settings.LOG_FORMAT.lower() == "json":
        handler.setFormatter(JSONFormatter())
    else:
        # Standard readable formatting for local console runs
        console_fmt = logging.Formatter(
            "[%(asctime)s] %(levelname)s in %(name)s: %(message)s"
        )
        handler.setFormatter(console_fmt)

    logger.addHandler(handler)
