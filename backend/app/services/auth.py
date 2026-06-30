import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple
from jose import jwt, JWTError
from sqlalchemy.orm import Session
from backend.app.core.config import settings
from backend.app.core.security import verify_password, get_password_hash
from backend.app.models.user import User
from backend.app.repositories.user import user_repository
from backend.app.repositories.audit_log import audit_log_repository
from backend.app.exceptions.custom_exceptions import AuthenticationError

class AuthenticationService:
    """Service governing authentication, registration, password hashing, and token lifecycles."""

    def __init__(self, db: Session):
        self.db = db
        self.secret_key = settings.JWT_SECRET
        self.algorithm = settings.JWT_ALGORITHM
        self.token_expiry_minutes = settings.ACCESS_TOKEN_EXPIRE_MINUTES

    def authenticate_user(self, email: str, plain_password: str) -> User:
        """Validates credentials and returns the User object.

        Raises:
            AuthenticationError: If email is not registered or password fails verification.
        """
        user = user_repository.get_by_email(self.db, email)
        if not user or not verify_password(plain_password, user.hashed_password):
            raise AuthenticationError("Invalid email or password.")
        
        # Log authentication event
        audit_log_repository.create(
            self.db,
            obj_in={
                "user_id": user.id,
                "action": "USER_LOGIN",
                "resource_type": "USER",
                "resource_id": str(user.id)
            }
        )
        return user

    def register_user(self, email: str, plain_password: str) -> User:
        """Registers a new user, hashes password, and creates base settings.

        Raises:
            AuthenticationError: If email is already registered.
        """
        existing = user_repository.get_by_email(self.db, email)
        if existing:
            raise AuthenticationError("Email already registered.")

        hashed_password = get_password_hash(plain_password)
        user = user_repository.create(
            self.db,
            obj_in={
                "email": email,
                "hashed_password": hashed_password,
                "is_active": True
            }
        )
        
        # Write default settings
        from backend.app.models.user import Settings
        db_settings = Settings(
            user_id=user.id,
            default_aspect_ratio="9:16",
            default_style="cinematic"
        )
        self.db.add(db_settings)
        self.db.commit()

        # Log registration event
        audit_log_repository.create(
            self.db,
            obj_in={
                "user_id": user.id,
                "action": "USER_REGISTERED",
                "resource_type": "USER",
                "resource_id": str(user.id)
            }
        )
        return user

    def create_tokens(self, user_id: str) -> Tuple[str, str]:
        """Generates a tuple of (access_token, refresh_token) for the user."""
        now = datetime.now(timezone.utc)
        
        # Access Token with standard unique JTI claim
        access_expires = now + timedelta(minutes=self.token_expiry_minutes)
        access_payload = {
            "sub": str(user_id),
            "type": "access",
            "jti": str(uuid.uuid4()),
            "exp": access_expires
        }
        access_token = jwt.encode(access_payload, self.secret_key, algorithm=self.algorithm)

        # Refresh Token (valid for 30 days)
        refresh_expires = now + timedelta(days=30)
        refresh_payload = {
            "sub": str(user_id),
            "type": "refresh",
            "jti": str(uuid.uuid4()),
            "exp": refresh_expires
        }
        refresh_token = jwt.encode(refresh_payload, self.secret_key, algorithm=self.algorithm)

        return access_token, refresh_token

    def refresh_access_token(self, refresh_token: str) -> str:
        """Validates a refresh token and generates a new access token."""
        try:
            payload = jwt.decode(refresh_token, self.secret_key, algorithms=[self.algorithm])
            if payload.get("type") != "refresh":
                raise AuthenticationError("Invalid token type.")
            
            user_id = payload.get("sub")
            if not user_id:
                raise AuthenticationError("Invalid token payload.")
                
            user = user_repository.get(self.db, user_id)
            if not user or user.is_deleted:
                raise AuthenticationError("User account deleted.")

            # Sign unique new access token
            access_expires = datetime.now(timezone.utc) + timedelta(minutes=self.token_expiry_minutes)
            access_payload = {
                "sub": str(user.id),
                "type": "access",
                "jti": str(uuid.uuid4()),
                "exp": access_expires
            }
            return jwt.encode(access_payload, self.secret_key, algorithm=self.algorithm)
        except JWTError:
            raise AuthenticationError("Invalid or expired refresh token.")
            
    def verify_access_token(self, token: str) -> User:
        """Validates an access token and returns the corresponding User.

        Raises:
            AuthenticationError: If token validation fails.
        """
        try:
            payload = jwt.decode(token, self.secret_key, algorithms=[self.algorithm])
            if payload.get("type") != "access":
                raise AuthenticationError("Invalid token type.")
            
            user_id = payload.get("sub")
            if not user_id:
                raise AuthenticationError("Invalid token claims.")
                
            user = user_repository.get(self.db, user_id)
            if not user or user.is_deleted:
                raise AuthenticationError("User account deactivated.")
                
            return user
        except JWTError:
            raise AuthenticationError("Invalid or expired access token.")
