import hashlib
from uuid import UUID
from datetime import datetime, timezone
from fastapi import Depends, Header, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session
from backend.app.core.database import get_db
from backend.app.core.config import settings
from backend.app.providers.local_storage import LocalStorageProvider
from backend.app.providers.s3_storage import S3StorageProvider
from backend.app.providers.celery_queue import CeleryQueueProvider
from backend.app.providers.anthropic_llm import AnthropicLLMProvider
from backend.app.providers.groq_llm import GroqLLMProvider
from backend.app.providers.llm import LLMProvider
from backend.app.providers.tavily_research import TavilyResearchProvider
from backend.app.providers.asset_source import PexelsAssetSourceProvider
from backend.app.services.auth import AuthenticationService
from backend.app.services.user import UserService
from backend.app.services.project import ProjectService
from backend.app.services.workspace import WorkspaceService
from backend.app.services.job import JobService
from backend.app.services.storage import StorageService
from backend.app.services.queue_service import QueueService
from backend.app.services.health import HealthService
from backend.app.services.configuration import ConfigurationService
from backend.app.services.validation import ValidationService
from backend.app.services.job_state_machine import JobStateMachine
from backend.app.services.capacity import CapacityService
from backend.app.services.research_orchestrator import ResearchOrchestrator
from backend.app.services.asset_generation_orchestrator import AssetGenerationOrchestrator
from backend.app.services.render_orchestrator import RenderOrchestrator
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


def get_workspace_service(db: Session = Depends(get_db)) -> WorkspaceService:
    return WorkspaceService(db)


def get_queue_provider() -> CeleryQueueProvider:
    return CeleryQueueProvider()


def get_queue_service(provider: CeleryQueueProvider = Depends(get_queue_provider)) -> QueueService:
    return QueueService(provider)


def get_job_service(
    db: Session = Depends(get_db), 
    queue_provider: CeleryQueueProvider = Depends(get_queue_provider)
) -> JobService:
    return JobService(db, queue_provider)


def get_storage_provider():
    # Resolve active storage provider
    if settings.STORAGE_PROVIDER in {"s3", "minio"}:
        return S3StorageProvider(
            endpoint_url=settings.STORAGE_ENDPOINT,
            access_key=settings.STORAGE_ACCESS_KEY,
            secret_key=settings.STORAGE_SECRET_KEY,
            bucket_name=settings.STORAGE_BUCKET_NAME,
            secure=settings.STORAGE_SECURE,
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


def get_job_state_machine(db: Session = Depends(get_db)) -> JobStateMachine:
    return JobStateMachine(db)


def get_capacity_service(db: Session = Depends(get_db)) -> CapacityService:
    return CapacityService(db)


def get_llm_provider() -> LLMProvider:
    # Ordered fallback chain (LLM_PROVIDER_ORDER, default groq,gemini): on
    # Groq's frequent free-tier 429s the call fails over to Gemini so the
    # multi-variation script generator still produces REAL distinct hooks.
    from backend.app.providers.fallback_llm import build_llm_chain
    return build_llm_chain()


def get_research_provider() -> TavilyResearchProvider:
    return TavilyResearchProvider()


def get_asset_source_provider() -> PexelsAssetSourceProvider:
    return PexelsAssetSourceProvider()


def get_research_orchestrator(
    db: Session = Depends(get_db),
    llm: GroqLLMProvider = Depends(get_llm_provider),
    research: TavilyResearchProvider = Depends(get_research_provider),
    asset_source: PexelsAssetSourceProvider = Depends(get_asset_source_provider)
) -> ResearchOrchestrator:
    return ResearchOrchestrator(db, llm, research, asset_source)


def get_asset_generation_orchestrator(
    db: Session = Depends(get_db)
) -> AssetGenerationOrchestrator:
    return AssetGenerationOrchestrator(db)


def get_render_orchestrator(
    db: Session = Depends(get_db)
) -> RenderOrchestrator:
    return RenderOrchestrator(db)


def get_active_workspace(
    x_workspace_id: UUID = Header(..., description="Active Workspace ID Header"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
) -> UUID:
    """Verifies that the authenticated user has access to the workspace specified in the headers.

    Raises:
        HTTPException (403): If membership validation fails.
    """
    from backend.app.models.workspace import WorkspaceMembership
    from sqlalchemy import select

    stmt = select(WorkspaceMembership).where(
        WorkspaceMembership.workspace_id == x_workspace_id,
        WorkspaceMembership.user_id == current_user.id
    )
    membership = db.execute(stmt).scalar_one_or_none()
    if not membership:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="User does not have access to the specified workspace."
        )
    return x_workspace_id


def verify_api_key(
    x_api_key: str = Header(..., description="Developer API Access Key"),
    db: Session = Depends(get_db)
) -> UUID:
    """Validates developer API key hashes and returns the linked workspace ID.

    Raises:
        HTTPException (401): If key is invalid or expired.
    """
    from backend.app.repositories.api_key import api_key_repository

    key_hash = hashlib.sha256(x_api_key.encode()).hexdigest()
    api_key_record = api_key_repository.get_by_key_hash(db, key_hash)
    if not api_key_record or api_key_record.is_deleted:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API Key."
        )

    if api_key_record.expires_at and api_key_record.expires_at < datetime.now(timezone.utc):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="API Key has expired."
        )

    return api_key_record.workspace_id


def require_workspace_owner(
    x_workspace_id: UUID = Header(..., description="Active Workspace ID Header"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db)
) -> UUID:
    """Verifies that the authenticated user is the owner of the active workspace."""
    from backend.app.models.workspace import WorkspaceMembership, WorkspaceRole
    from sqlalchemy import select

    stmt = select(WorkspaceMembership).where(
        WorkspaceMembership.workspace_id == x_workspace_id,
        WorkspaceMembership.user_id == current_user.id,
        WorkspaceMembership.role == WorkspaceRole.OWNER
    )
    membership = db.execute(stmt).scalar_one_or_none()
    if not membership:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Requires workspace owner privilege."
        )
    return x_workspace_id
