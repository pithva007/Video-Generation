from backend.app.api.projects import router as projects_router
from backend.app.api.jobs import router as jobs_router
from backend.app.api.auth import router as auth_router
from backend.app.api.users import router as users_router
from backend.app.api.storage import router as storage_router
from backend.app.api.health import router as health_router
from backend.app.api.campaigns import router as campaigns_router

__all__ = [
    "projects_router",
    "jobs_router",
    "auth_router",
    "users_router",
    "storage_router",
    "health_router",
    "campaigns_router",
]
