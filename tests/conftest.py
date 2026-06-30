import pytest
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

# Setup in-memory SQLite database engine for testing
SQLALCHEMY_DATABASE_URL = "sqlite:///:memory:"
engine = create_engine(SQLALCHEMY_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

@pytest.fixture(scope="session", autouse=True)
def setup_test_db() -> Generator[None, None, None]:
    """Creates schema tables on test suite initialization and cleans them up after."""
    Base.metadata.create_all(bind=engine)
    yield
    Base.metadata.drop_all(bind=engine)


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
