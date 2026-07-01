import pytest
from unittest.mock import patch
from uuid import UUID
from typing import Generator
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from backend.app.main import app
from backend.app.core.database import get_db
from backend.app.api.dependencies import get_current_user
from backend.app.models.base import Base
from backend.app.models.user import User, Settings
from backend.app.models.workspace import Organization, Workspace, WorkspaceMembership, WorkspaceRole
from backend.app.models.job import Job
from backend.app.models.project import Project, Scene, ScenePrompt, ResearchArtifact, GeneratedAsset, CostLedger

# Setup in-memory SQLite database engine for testing
SQLALCHEMY_DATABASE_URL = "sqlite:///:memory:"
engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

@pytest.fixture(scope="session", autouse=True)
def disable_batching_by_default() -> None:
    """Disables batching by default in unit/integration tests to run them synchronously."""
    from backend.app.core.config import settings
    settings.BATCH_WINDOW_SECONDS = 0

@pytest.fixture(scope="session", autouse=True)
def setup_test_db() -> Generator[None, None, None]:
    """Creates schema tables on test suite initialization and cleans them up after."""
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
def celery_eager_mode() -> Generator[None, None, None]:
    """Forces Celery to execute tasks synchronously/eagerly in-memory during a specific test."""
    from backend.app.workers.celery_app import celery_app
    original_eager = celery_app.conf.task_always_eager
    original_propagate = celery_app.conf.task_eager_propagates
    celery_app.conf.update(
        task_always_eager=True,
        task_eager_propagates=True,
    )
    yield
    celery_app.conf.update(
        task_always_eager=original_eager,
        task_eager_propagates=original_propagate,
    )


@pytest.fixture
def db_session() -> Generator[Session, None, None]:
    """Provides a transactional database session for unit/integration tests."""
    connection = engine.connect()
    transaction = connection.begin()
    session = TestingSessionLocal(bind=connection)
    
    yield session
    
    session.close()
    transaction.rollback()
    connection.close()


@pytest.fixture(autouse=True)
def flush_redis() -> Generator[None, None, None]:
    """Flushes Redis database before each test run to ensure strict isolation."""
    import redis
    from backend.app.core.config import settings
    try:
        r = redis.from_url(settings.REDIS_URL)
        r.flushdb()
    except Exception:
        pass
    yield


@pytest.fixture(autouse=True)
def mock_session_local(db_session: Session) -> Generator[None, None, None]:
    """Mocks SessionLocal globally across app modules and workers to reuse the test transaction."""
    # Temporarily make session.close a no-op to allow session reuse across task boundaries in tests
    original_close = db_session.close
    db_session.close = lambda: None
    try:
        with patch("backend.app.core.database.SessionLocal", return_value=db_session), \
             patch("backend.app.workers.asset_tasks.SessionLocal", return_value=db_session), \
             patch("backend.app.workers.planning_tasks.SessionLocal", return_value=db_session), \
             patch("backend.app.workers.research_tasks.SessionLocal", return_value=db_session), \
             patch("backend.app.workers.rendering_tasks.SessionLocal", return_value=db_session):
            yield
    finally:
        db_session.close = original_close


@pytest.fixture
def client(db_session: Session) -> Generator[TestClient, None, None]:
    """Provides a FastAPI TestClient with database session overrides and default authenticated mock user/workspace."""
    mock_user_id = UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfa")
    mock_workspace_id = UUID("028f9d0c-a33f-7e04-8b65-68a529e71dfb")
    mock_org_id = UUID("038f9d0c-a33f-7e04-8b65-68a529e71dfc")

    # Seed mock organization and workspace
    org = db_session.get(Organization, mock_org_id)
    if not org:
        org = Organization(id=mock_org_id, name="Test Organization")
        db_session.add(org)
        db_session.commit()

    workspace = db_session.get(Workspace, mock_workspace_id)
    if not workspace:
        workspace = Workspace(id=mock_workspace_id, organization_id=mock_org_id, name="Test Workspace")
        db_session.add(workspace)
        db_session.commit()

    # Seed mock user for route authentication
    user = db_session.get(User, mock_user_id)
    if not user:
        user = User(
            id=mock_user_id,
            email="test_user@domain.com",
            hashed_password="mocked_password",
            is_active=True
        )
        settings_obj = Settings(
            user_id=mock_user_id,
            default_aspect_ratio="9:16",
            default_style="cinematic"
        )
        db_session.add(user)
        db_session.add(settings_obj)
        db_session.commit()

    # Seed membership
    membership = db_session.query(WorkspaceMembership).filter_by(
        workspace_id=mock_workspace_id,
        user_id=mock_user_id
    ).first()
    if not membership:
        membership = WorkspaceMembership(
            workspace_id=mock_workspace_id,
            user_id=mock_user_id,
            role=WorkspaceRole.OWNER
        )
        db_session.add(membership)
        db_session.commit()

    def _get_test_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _get_test_db
    app.dependency_overrides[get_current_user] = lambda: user
    
    # Configure client to include workspace headers by default
    with TestClient(app, headers={"x-workspace-id": str(mock_workspace_id)}) as c:
        yield c
        
    app.dependency_overrides.clear()
