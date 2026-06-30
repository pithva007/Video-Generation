from sqlalchemy.orm import Session
from backend.app.models.user import User, Settings
from backend.app.repositories.user import user_repository
from backend.app.exceptions.custom_exceptions import NotFoundError

class UserService:
    """Service governing user profile details and settings operations."""

    def __init__(self, db: Session):
        self.db = db

    def get_user_by_id(self, user_id: str) -> User:
        """Looks up a user profile by ID, throwing NotFoundError if missing."""
        user = user_repository.get(self.db, user_id)
        if not user or user.is_deleted:
            raise NotFoundError("User not found.")
        return user

    def update_user_settings(self, user_id: str, default_aspect_ratio: str, default_style: str) -> Settings:
        """Updates aspect ratio and video style preference templates."""
        user = self.get_user_by_id(user_id)
        if not user.settings:
            # Create settings if missing
            user.settings = Settings(user_id=user.id)

        user.settings.default_aspect_ratio = default_aspect_ratio
        user.settings.default_style = default_style
        self.db.add(user.settings)
        self.db.commit()
        self.db.refresh(user.settings)
        return user.settings

    def delete_user(self, user_id: str) -> None:
        """Soft-deletes the user profile and their api key credentials."""
        user = self.get_user_by_id(user_id)
        user_repository.soft_delete(self.db, id=user.id)
