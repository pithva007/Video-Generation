from datetime import datetime, timedelta, timezone
from typing import Optional
from jose import jwt
from passlib.context import CryptContext
from sqlalchemy.orm import Session

class AuthenticationService:
    """Service governing user authentication, encryption, and token lifecycles.

    Responsibilities:
        - Verify user credentials.
        - Sign and validate JWT authorization web tokens.
        - Encrypt and verify password hashes using Bcrypt.
    """

    def __init__(self, db: Session, secret_key: str, algorithm: str = "HS256", token_expiry_minutes: int = 1440):
        """Initializes AuthenticationService.

        Args:
            db: SQLAlchemy relational database session.
            secret_key: JWT signature secret key.
            algorithm: JWT encryption algorithm.
            token_expiry_minutes: Token validity window.
        """
        self.db = db
        self.secret_key = secret_key
        self.algorithm = algorithm
        self.token_expiry_minutes = token_expiry_minutes
        self.pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

    def verify_password(self, plain_password: str, hashed_password: str) -> bool:
        """Compares plain passwords with standard hashed records."""
        return self.pwd_context.verify(plain_password, hashed_password)

    def get_password_hash(self, password: str) -> str:
        """Converts raw passwords to secure Bcrypt hashes."""
        return self.pwd_context.hash(password)

    def create_access_token(self, data: dict, expires_delta: Optional[timedelta] = None) -> str:
        """Signs and encodes a standard payload dictionary as a JWT string."""
        to_encode = data.copy()
        if expires_delta:
            expire = datetime.now(timezone.utc) + expires_delta
        else:
            expire = datetime.now(timezone.utc) + timedelta(minutes=self.token_expiry_minutes)
        to_encode.update({"exp": expire})
        encoded_jwt = jwt.encode(to_encode, self.secret_key, algorithm=self.algorithm)
        return encoded_jwt
