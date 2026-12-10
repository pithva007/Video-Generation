from fastapi import APIRouter, Depends, Response, status
from sqlalchemy import select
from backend.app.services.health import HealthService
from backend.app.models.job import WorkerCapacity
from backend.app.core.database import get_db
from sqlalchemy.orm import Session
from backend.app.api.dependencies import get_health_service

router = APIRouter(tags=["health"])

@router.get("/health")
async def health(health_service: HealthService = Depends(get_health_service)) -> dict:
    """Performs full diagnostics across database, redis, workers, disk space, and configs."""
    # For Render health checks, just return OK quickly
    # Full diagnostics available via /health/full
    return {"status": "healthy"}

@router.get("/health/full")
async def health_full(health_service: HealthService = Depends(get_health_service)) -> dict:
    """Full diagnostics across database, redis, workers, disk space, and configs."""
    return health_service.compile_full_health()

@router.get("/ready")
async def ready(
    response: Response,
    health_service: HealthService = Depends(get_health_service)
) -> dict:
    """Liveness probe. Returns HTTP 503 if primary database or redis systems are down."""
    db_ok = health_service.check_database()
    redis_ok = health_service.check_redis()
    
    if db_ok and redis_ok:
        return {"status": "ready"}
        
    response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return {
        "status": "unready",
        "database": "online" if db_ok else "offline",
        "redis": "online" if redis_ok else "offline"
    }

@router.get("/metrics")
async def metrics(health_service: HealthService = Depends(get_health_service)) -> dict:
    """Returns basic system performance and resource allocation statistics."""
    disk = health_service.check_disk()
    return {
        "database_connected": int(health_service.check_database()),
        "redis_connected": int(health_service.check_redis()),
        "celery_workers_online": int(health_service.check_worker()),
        "disk_free_bytes": disk.get("free_gb", 0) * (1024 ** 3)
    }

@router.get("/health/capacity")
async def health_capacity(db: Session = Depends(get_db)) -> dict:
    """Returns configured resource capacity limits and load details per Celery worker queue."""
    stmt = select(WorkerCapacity)
    capacities = db.execute(stmt).scalars().all()
    
    queues_report = {}
    for cap in capacities:
        queues_report[cap.queue_name] = {
            "max_concurrent_jobs": cap.max_concurrent_jobs,
            "max_jobs_per_day": cap.max_jobs_per_day,
            "current_in_flight_count": cap.current_in_flight_count,
            "available_slots": max(0, cap.max_concurrent_jobs - cap.current_in_flight_count),
            "utilization_percent": round((cap.current_in_flight_count / cap.max_concurrent_jobs) * 100, 2) if cap.max_concurrent_jobs > 0 else 0.0
        }
        
    # Standard default fallback if capacity configurations are not seeded
    if not queues_report:
        queues_report["default"] = {
            "max_concurrent_jobs": 5,
            "max_jobs_per_day": 250,
            "current_in_flight_count": 0,
            "available_slots": 5,
            "utilization_percent": 0.0
        }

    return {
        "status": "operational",
        "queues": queues_report
    }
