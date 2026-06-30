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
    """Provides a FastAPI TestClient with database session overrides and default authenticated mock user."""
    # Seed mock user for route authentication
    mock_user_id = UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfa")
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

    def _get_test_db():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _get_test_db
    app.dependency_overrides[get_current_user] = lambda: user
    
    with TestClient(app) as c:
        yield c
        
    app.dependency_overrides.clear()
