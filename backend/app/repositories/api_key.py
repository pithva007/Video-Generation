from typing import Optional
from sqlalchemy import select
from sqlalchemy.orm import Session
from backend.app.models.user import APIKey
from backend.app.repositories.base import BaseRepository

class APIKeyRepository(BaseRepository[APIKey]):
    """Repository handling custom queries and database operations for APIKey records."""

    def __init__(self):
        super().__init__(APIKey)

    def get_by_key_hash(self, db: Session, key_hash: str) -> Optional[APIKey]:
        """Looks up a developer API key by its SHA-256 hash representation."""
        stmt = select(APIKey).where(APIKey.key_hash == key_hash, APIKey.is_deleted == False)
        return db.execute(stmt).scalar_one_or_none()

api_key_repository = APIKeyRepository()
