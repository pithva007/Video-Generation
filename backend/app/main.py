import time
import logging
import json
from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from backend.app.core.config import settings
from backend.app.core.logger import setup_logging
from backend.app.exceptions.custom_exceptions import BaseAppException
from backend.app.api.projects import router as projects_router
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

# Apply Security & Native Middlewares
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.add_middleware(
    TrustedHostMiddleware,
    allowed_hosts=["*"]  # Restrict to verified deployment domains in production
)

app.add_middleware(
    GZipMiddleware,
    minimum_size=1000  # Compress payloads exceeding 1KB
)

# --- Timing, Request ID, and JSON Structured Logging Middleware ---
@app.middleware("http")
async def log_and_time_requests(request: Request, call_next):
    start_time = time.time()
    
    # Resolve or create correlation Request ID
    request_id = request.headers.get("X-Request-ID") or f"req_{str(time.time()).replace('.', '')}"
    request.state.request_id = request_id
    
    # Execute downstream request pipeline
    response = await call_next(request)
    
    latency_ms = round((time.time() - start_time) * 1000, 2)
    response.headers["X-Request-ID"] = request_id
    response.headers["X-Process-Time-Ms"] = str(latency_ms)

    # Compile structured JSON logging fields
    log_payload = {
        "timestamp": time.time(),
        "request_id": request_id,
        "method": request.method,
        "path": request.url.path,
        "status_code": response.status_code,
        "execution_time_ms": latency_ms,
        "client_ip": request.client.host if request.client else "unknown"
    }
    
    # Log requests with structured JSON formatting
    logger.info(json.dumps(log_payload))
    return response

# --- Register API Routers ---
app.include_router(auth_router, prefix="/api/v1")
app.include_router(projects_router, prefix="/api/v1")
app.include_router(jobs_router, prefix="/api/v1")
app.include_router(users_router, prefix="/api/v1")
app.include_router(storage_router, prefix="/api/v1")
app.include_router(metrics_router, prefix="/api/v1")

# Mount health checks both at root (for system probes) and under v1 group
app.include_router(health_router)
app.include_router(health_router, prefix="/api/v1")

# --- Custom Exception Handlers (Standardizing JSON responses) ---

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
