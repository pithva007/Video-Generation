from typing import Optional
from sqlalchemy import select
from sqlalchemy.orm import Session
from backend.app.models.user import User
from backend.app.repositories.base import BaseRepository

class UserRepository(BaseRepository[User]):
    """Repository handling custom queries and database operations for User records."""

    def __init__(self):
        super().__init__(User)

    def get_by_email(self, db: Session, email: str) -> Optional[User]:
        """Looks up a user by email, excluding soft deleted accounts."""
        stmt = select(User).where(User.email == email, User.is_deleted == False)
        return db.execute(stmt).scalar_one_or_none()

user_repository = UserRepository()
