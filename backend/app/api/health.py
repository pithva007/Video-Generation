from fastapi import APIRouter, Depends, Response, status
from backend.app.services.health import HealthService
from backend.app.api.dependencies import get_health_service

router = APIRouter(tags=["health"])

@router.get("/health")
async def health(health_service: HealthService = Depends(get_health_service)) -> dict:
    """Performs full diagnostics across database, redis, workers, disk space, and configs."""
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
