from backend.app.api import campaigns_router
import time
import logging
import json
from collections import defaultdict
from backend.app.core.redis import redis_manager
from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from prometheus_fastapi_instrumentator import Instrumentator
from backend.app.core.config import settings
from backend.app.core.logger import setup_logging
from backend.app.core.metrics import http_requests_total
from backend.app.exceptions.custom_exceptions import BaseAppException
from backend.app.api.projects import router as projects_router
from backend.app.api.workspaces import router as workspaces_router
from backend.app.api.jobs import router as jobs_router
from backend.app.api.auth import router as auth_router
from backend.app.api.users import router as users_router
from backend.app.api.storage import router as storage_router
from backend.app.api.health import router as health_router
from backend.app.api.metrics import router as metrics_router

# Setup structured logger configurations
setup_logging()
logger = logging.getLogger("api_gateway")

app = FastAPI(
    title=settings.PROJECT_NAME,
    description="REST API Gateway for Video Generation Platform.",
    version="1.0.0",
    debug=settings.DEBUG,
)

cors_allowed_origins = settings.cors_allowed_origins
trusted_hosts = settings.trusted_hosts

# ─── Prometheus instrumentation (/metrics — unauthenticated, Prometheus-internal) ───
Instrumentator().instrument(app).expose(app, endpoint="/metrics", include_in_schema=False)

# Apply Security & Native Middlewares
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# TrustedHostMiddleware disabled for Render deployment
# Render's internal health checks come from various IPs
# Re-enable in production with proper host list
# app.add_middleware(
#     TrustedHostMiddleware,
#     allowed_hosts=trusted_hosts,
# )

app.add_middleware(
    GZipMiddleware,
    minimum_size=1000  # Compress payloads exceeding 1KB
)

# ─── Redis-backed rate limiting ──────────────────────────────────────────────
# Atomic sliding-window counter via a Lua script: one shared counter per
# (key, time-bucket) across ALL API pods. Falls back to an in-process counter
# only when Redis is completely unreachable (e.g. cold local dev start).
_rate_limit_fallback: dict = defaultdict(lambda: {"count": 0, "bucket": -1})
_RATE_LIMIT_LUA = """
local count = redis.call('INCR', KEYS[1])
if count == 1 then
    redis.call('EXPIRE', KEYS[1], ARGV[1])
end
return count
"""


def _redis_eval_rate_limit(key: str, window_seconds: int) -> int:
    """Synchronous Redis Lua eval — called via asyncio.to_thread to avoid blocking the event loop."""
    return int(redis_manager.client.eval(
        _RATE_LIMIT_LUA,
        1,
        key,
        window_seconds * 2,   # TTL is 2× the window so the key outlives the bucket
    ))


async def _check_rate_limit(key: str, max_requests: int, window_seconds: int = 60) -> bool:
    """Returns True (allowed) or False (limit exceeded).

    Uses an async-safe Redis call so it never blocks the FastAPI event loop.
    Falls back to a local in-process counter only when Redis is unreachable,
    so the app degrades gracefully on cold starts or transient Redis outages.
    """
    import asyncio
    now = int(time.time())
    bucket = now // window_seconds
    redis_key = f"rate_limit:{key}:{bucket}"
    try:
        count = await asyncio.to_thread(_redis_eval_rate_limit, redis_key, window_seconds)
        return count <= max_requests
    except Exception as exc:
        logger.warning("Redis rate limit unavailable; using in-process fallback: %s", exc)

    # In-process fallback (single-pod only — acceptable during Redis downtime)
    entry = _rate_limit_fallback[key]
    if entry["bucket"] != bucket:
        entry["count"] = 0
        entry["bucket"] = bucket
    entry["count"] += 1
    return entry["count"] <= max_requests


# ─── Security Headers + Rate Limiting + Logging Middleware ───────────────────
@app.middleware("http")
async def global_middleware(request: Request, call_next):
    start_time = time.time()

    # Resolve or create correlation Request ID
    request_id = request.headers.get("X-Request-ID") or f"req_{str(time.time()).replace('.', '')}"
    request.state.request_id = request_id

    # ── Rate limiting ─────────────────────────────────────────────────────────
    path = request.url.path
    method = request.method

    # POST /api/v1/jobs — 10 req/min per workspace
    if method == "POST" and path == "/api/v1/jobs":
        workspace_id = request.headers.get("x-workspace-id", "unknown")
        if not await _check_rate_limit(f"jobs:{workspace_id}", max_requests=10, window_seconds=60):
            logger.warning(f"Rate limit exceeded for workspace {workspace_id} on POST /jobs")
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={"error_code": "RATE_LIMITED", "message": "Too many requests. Retry after 1 minute."},
                headers={"Retry-After": "60"},
            )

    # POST /api/v1/auth/login — 5 req/min per IP
    if method == "POST" and path == "/api/v1/auth/login":
        client_ip = request.client.host if request.client else "unknown"
        if not await _check_rate_limit(f"login:{client_ip}", max_requests=5, window_seconds=60):
            logger.warning(f"Rate limit exceeded for IP {client_ip} on POST /auth/login")
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={"error_code": "RATE_LIMITED", "message": "Too many login attempts. Retry after 1 minute."},
                headers={"Retry-After": "60"},
            )

    # Execute downstream request pipeline
    response = await call_next(request)

    latency_ms = round((time.time() - start_time) * 1000, 2)
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Process-Time-Ms"] = str(latency_ms)

    # ── Security headers ──────────────────────────────────────────────────────
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    if settings.ENVIRONMENT == "production":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"

    # CSP: 'self' for scripts/styles, allow Google Fonts (used by frontend),
    # allow the configured storage endpoint for media (images/video served from
    # MinIO or S3), and allow data: URIs for inline assets. The API itself never
    # serves an HTML page that loads scripts, so this header primarily protects
    # any future web-facing surface and signals intent to security scanners.
    storage_src = ""
    if settings.STORAGE_ENDPOINT:
        scheme = "https" if settings.STORAGE_SECURE else "http"
        storage_src = f" {scheme}://{settings.STORAGE_ENDPOINT}"

    response.headers["Content-Security-Policy"] = (
        f"default-src 'self';"
        f" font-src 'self' https://fonts.gstatic.com data:;"
        f" style-src 'self' 'unsafe-inline' https://fonts.googleapis.com;"
        f" img-src 'self' data: blob:{storage_src};"
        f" media-src 'self' blob:{storage_src};"
        f" connect-src 'self'{storage_src};"
        f" script-src 'self' 'unsafe-inline';"
        f" frame-ancestors 'none'"
    )

    # ── Structured JSON log ───────────────────────────────────────────────────
    # Extract correlation IDs from headers if forwarded by workers/services
    job_id = request.headers.get("x-job-id") or getattr(request.state, "job_id", None)
    workspace_id = request.headers.get("x-workspace-id") or getattr(request.state, "workspace_id", None)

    log_payload = {
        "timestamp": time.time(),
        "request_id": request_id,
        "job_id": job_id,
        "workspace_id": str(workspace_id) if workspace_id else None,
        "method": method,
        "path": path,
        "status_code": response.status_code,
        "execution_time_ms": latency_ms,
        "client_ip": request.client.host if request.client else "unknown",
    }
    logger.info(json.dumps(log_payload))

    # ── Prometheus HTTP counter ───────────────────────────────────────────────
    try:
        http_requests_total.labels(
            method=method,
            path=path,
            status_code=str(response.status_code),
        ).inc()
    except Exception:
        pass  # Never fail a request due to metrics

    return response


# ─── Register API Routers ─────────────────────────────────────────────────────
app.include_router(auth_router, prefix="/api/v1")
app.include_router(workspaces_router, prefix="/api/v1")
app.include_router(projects_router, prefix="/api/v1")
app.include_router(jobs_router, prefix="/api/v1")
app.include_router(campaigns_router, prefix="/api/v1")
app.include_router(users_router, prefix="/api/v1")
app.include_router(storage_router, prefix="/api/v1")
app.include_router(metrics_router, prefix="/api/v1")

# Simple no-auth endpoints for quick access
from backend.app.api.simple import router as simple_router
app.include_router(simple_router, prefix="/api/v1")

# Mount health checks both at root (for system probes) and under v1 group
app.include_router(health_router)
app.include_router(health_router, prefix="/api/v1")

# ─── Background queue-depth poller (updates worker_queue_depth gauge every 30s) ─
from contextlib import asynccontextmanager
import asyncio


async def _poll_queue_depths():
    """Background coroutine that updates queue depth gauges every 30 seconds."""
    from backend.app.core.metrics import worker_queue_depth
    QUEUES = ["queue.planning", "queue.research", "queue.video", "queue.audio", "queue.rendering", "queue.cleanup"]
    while True:
        try:
            import redis as redis_lib
            r = redis_lib.from_url(settings.REDIS_URL, decode_responses=True)
            for q in QUEUES:
                depth = r.llen(q) or 0
                worker_queue_depth.labels(queue_name=q).set(depth)
        except Exception:
            pass  # Redis may not be available in test environments
        await asyncio.sleep(30)


@app.on_event("startup")
async def startup_event():
    settings.validate_startup_configuration()
    asyncio.create_task(_poll_queue_depths())


# ─── Custom Exception Handlers (Standardizing JSON responses) ─────────────────

@app.exception_handler(BaseAppException)
async def app_exception_handler(request: Request, exc: BaseAppException):
    request_id = getattr(request.state, "request_id", "unknown")
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error_code": exc.error_code,
            "message": exc.message,
            "request_id": request_id,
            "details": exc.details
        }
    )

@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    request_id = getattr(request.state, "request_id", "unknown")
    errors = {}
    for err in exc.errors():
        loc = " -> ".join(str(l) for l in err["loc"])
        errors[loc] = err["msg"]
        
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "error_code": "VALIDATION_ERROR",
            "message": "Input validation constraints failed.",
            "request_id": request_id,
            "details": errors
        }
    )

@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    request_id = getattr(request.state, "request_id", "unknown")
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error_code": "HTTP_ERROR",
            "message": exc.detail,
            "request_id": request_id,
            "details": {}
        }
    )

@app.exception_handler(Exception)
async def general_exception_handler(request: Request, exc: Exception):
    request_id = getattr(request.state, "request_id", "unknown")
    logger.exception(f"Unhandled server error occurred on request {request_id}: {exc}")
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "error_code": "INTERNAL_SERVER_ERROR",
            "message": "An unexpected error occurred. Please contact system support.",
            "request_id": request_id,
            "details": str(exc) if settings.DEBUG else {}
        }
    )
