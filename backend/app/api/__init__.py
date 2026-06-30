from backend.app.api.projects import router as projects_router
from backend.app.api.jobs import router as jobs_router
from backend.app.api.auth import router as auth_router

__all__ = [
    "projects_router",
    "jobs_router",
    "auth_router",
]
