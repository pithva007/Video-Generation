from fastapi import Depends, Header, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session
from backend.app.core.database import get_db
from backend.app.core.config import settings
from backend.app.providers.local_storage import LocalStorageProvider
from backend.app.providers.s3_storage import S3StorageProvider
from backend.app.providers.celery_queue import CeleryQueueProvider
from backend.app.services.auth import AuthenticationService
from backend.app.services.user import UserService
from backend.app.services.project import ProjectService
from backend.app.services.job import JobService
from backend.app.services.storage import StorageService
from backend.app.services.queue_service import QueueService
from backend.app.services.health import HealthService
from backend.app.services.configuration import ConfigurationService
from backend.app.services.validation import ValidationService
from backend.app.models.user import User

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")

# --- Service Provisioners ---

def get_auth_service(db: Session = Depends(get_db)) -> AuthenticationService:
    return AuthenticationService(db)


def get_user_service(db: Session = Depends(get_db)) -> UserService:
    return UserService(db)


def get_current_user(
    token: str = Depends(oauth2_scheme), 
    auth_service: AuthenticationService = Depends(get_auth_service)
) -> User:
    """Security dependency returning the authenticated user from JWT token claims."""
    return auth_service.verify_access_token(token)


def get_project_service(db: Session = Depends(get_db)) -> ProjectService:
    return ProjectService(db)


def get_queue_provider() -> CeleryQueueProvider:
    return CeleryQueueProvider()


def get_queue_service(provider: CeleryQueueProvider = Depends(get_queue_provider)) -> QueueService:
    return QueueService(provider)


def get_job_service(
    db: Session = Depends(get_db), 
    queue_provider: CeleryQueueProvider = Depends(get_queue_provider)
) -> JobService:
    return JobService(db, queue_provider)


def get_storage_provider() -> LocalStorageProvider:
    # Resolve active storage provider
    if settings.STORAGE_PROVIDER == "s3":
        return S3StorageProvider(
            endpoint_url=settings.STORAGE_ENDPOINT,
            access_key=settings.STORAGE_ACCESS_KEY,
            secret_key=settings.STORAGE_SECRET_KEY,
            bucket_name=settings.STORAGE_BUCKET_NAME
        )
    return LocalStorageProvider(base_directory="./storage")


def get_storage_service(provider=Depends(get_storage_provider)) -> StorageService:
    return StorageService(provider)


def get_health_service(db: Session = Depends(get_db)) -> HealthService:
    return HealthService(db)


def get_validation_service() -> ValidationService:
    return ValidationService()


def get_configuration_service() -> ConfigurationService:
    return ConfigurationService()
