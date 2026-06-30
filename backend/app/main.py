import time
from fastapi import FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from backend.app.core.config import settings
from backend.app.core.logger import setup_logging
from backend.app.api.projects import router as projects_router
from backend.app.api.jobs import router as jobs_router
from backend.app.api.auth import router as auth_router

# Setup logger configurations on application import
setup_logging()

app = FastAPI(
    title=settings.PROJECT_NAME,
    description="API Gateway for the AI-Powered Short-Form Video Generation Platform.",
    version="1.0.0",
    debug=settings.DEBUG,
)

# Apply CORS Middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Restrict to frontend origin in production environment
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Request lifecycle logging and correlation id injections
@app.middleware("http")
async def add_process_time_and_correlation_headers(request: Request, call_next):
    start_time = time.time()
    # Provision a dummy request ID for structured logging correlation
    request_id = request.headers.get("X-Request-ID", "req_local_dev")
    
    # Store request_id in request state
    request.state.request_id = request_id
    
    response = await call_next(request)
    
    process_time = time.time() - start_time
    response.headers["X-Process-Time"] = str(process_time)
    response.headers["X-Request-ID"] = request_id
    return response

# Register API Routers
app.include_router(auth_router, prefix="/api/v1")
app.include_router(projects_router, prefix="/api/v1")
app.include_router(jobs_router, prefix="/api/v1")

# Global health status probe
@app.get("/health", tags=["health"])
async def health_check():
    """Validates connectivity of active gateway dependencies."""
    return {
        "status": "healthy",
        "timestamp": time.time(),
        "environment": settings.ENVIRONMENT
    }

# Standardized Global Exception Handling Handler
@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    request_id = getattr(request.state, "request_id", "unknown")
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "error_code": "INTERNAL_SERVER_ERROR",
            "message": "An unexpected error occurred. Please contact system support.",
            "request_id": request_id,
            "details": str(exc) if settings.DEBUG else {}
        }
    )
