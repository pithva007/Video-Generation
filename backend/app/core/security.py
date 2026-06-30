from jose import jwt, JWTError
from passlib.context import CryptContext
from backend.app.core.config import settings

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verifies that a plain text password matches a secure hash."""
    return pwd_context.verify(plain_password, hashed_password)


def get_password_hash(password: str) -> str:
    """Computes a secure Bcrypt password hash."""
    return pwd_context.hash(password)


def verify_token(token: str) -> dict:
    """Decodes and validates a JSON Web Token (JWT).

    Args:
        token: The signed JWT string from client request headers.

    Returns:
        The decoded claims payload dict.

    Raises:
        JWTError: If signature validation or expiration checks fail.
    """
    payload = jwt.decode(token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM])
    return payload
