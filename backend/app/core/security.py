import bcrypt
from jose import jwt, JWTError
from backend.app.core.config import settings

def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verifies that a plain text password matches a secure hash using bcrypt directly."""
    try:
        return bcrypt.checkpw(
            plain_password.encode("utf-8"), 
            hashed_password.encode("utf-8")
        )
    except Exception:
        return False


def get_password_hash(password: str) -> str:
    """Computes a secure Bcrypt password hash directly."""
    salt = bcrypt.gensalt()
    hashed = bcrypt.hashpw(password.encode("utf-8"), salt)
    return hashed.decode("utf-8")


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
