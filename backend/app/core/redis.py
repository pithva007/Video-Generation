import json
import time
import logging
from typing import Any, Optional, Callable
import redis
from redis.exceptions import ConnectionError, TimeoutError
from backend.app.core.config import settings
from backend.app.exceptions.custom_exceptions import QueueError

logger = logging.getLogger(__name__)

class RedisManager:
    """Redis connection manager providing caching, distributed locking, and health checks."""

    def __init__(self, redis_url: str = settings.REDIS_URL):
        self.redis_url = redis_url
        self.pool = redis.ConnectionPool.from_url(
            redis_url,
            max_connections=50,
            decode_responses=True,
            socket_timeout=5.0,
            socket_connect_timeout=5.0
        )
        self.client = redis.Redis(connection_pool=self.pool)

    def ping(self) -> bool:
        """Pings the Redis server to check connectivity."""
        try:
            return self.client.ping()
        except (ConnectionError, TimeoutError) as e:
            logger.error(f"Redis connection failed: {e}")
            return False

    def get(self, key: str) -> Optional[Any]:
        """Gets a deserialized JSON value from Redis."""
        try:
            val = self.client.get(key)
            if val:
                return json.loads(val)
            return None
        except Exception as e:
            logger.warning(f"Failed to GET key {key} from Redis: {e}")
            return None

    def set(self, key: str, value: Any, ttl_seconds: Optional[int] = None) -> bool:
        """Sets a JSON serialized value in Redis with optional TTL expiration."""
        try:
            payload = json.dumps(value)
            return self.client.set(key, payload, ex=ttl_seconds)
        except Exception as e:
            logger.warning(f"Failed to SET key {key} in Redis: {e}")
            return False

    def delete(self, key: str) -> bool:
        """Deletes a key from Redis."""
        try:
            return bool(self.client.delete(key))
        except Exception as e:
            logger.warning(f"Failed to DELETE key {key} in Redis: {e}")
            return False

    def lock(self, lock_name: str, timeout_seconds: int = 10):
        """Acquires a distributed lock using Redis."""
        return self.client.lock(name=lock_name, timeout=timeout_seconds, blocking_timeout=2)


def retry_redis_operation(max_retries: int = 3, initial_delay: float = 0.5):
    """Decorator helper to retry operations upon Redis connection issues."""
    def decorator(func: Callable):
        def wrapper(*args, **kwargs):
            delay = initial_delay
            last_exc = None
            for attempt in range(max_retries):
                try:
                    return func(*args, **kwargs)
                except (ConnectionError, TimeoutError) as e:
                    last_exc = e
                    logger.warning(f"Redis operation failed on attempt {attempt+1}: {e}. Retrying in {delay}s...")
                    time.sleep(delay)
                    delay *= 2
            logger.error("Redis max retries exhausted.")
            raise QueueError(f"Redis connection lost: {last_exc}")
        return wrapper
    return decorator

# Instantiate global redis manager
redis_manager = RedisManager()
