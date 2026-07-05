import time
import logging
import redis
import inspect
import asyncio
import random
from typing import Any, Callable
from backend.app.core.config import settings
from backend.app.exceptions.custom_exceptions import CircuitOpenError

logger = logging.getLogger(__name__)

# Single Redis client pool for circuit states
try:
    redis_client = redis.from_url(settings.REDIS_URL, decode_responses=True)
except Exception as e:
    logger.error(f"Failed to connect to Redis for CircuitBreaker: {e}")
    redis_client = None

class CircuitBreaker:
    """Redis-backed circuit breaker to isolate and fail-fast for external developer API providers."""

    @staticmethod
    def _get_state(provider: str) -> str:
        if not redis_client:
            return "closed"
        return redis_client.get(f"circuit:{provider}:state") or "closed"

    @staticmethod
    def _set_state(provider: str, state: str) -> None:
        if redis_client:
            redis_client.set(f"circuit:{provider}:state", state)

    @staticmethod
    def _get_failures(provider: str) -> int:
        if not redis_client:
            return 0
        val = redis_client.get(f"circuit:{provider}:failure_count")
        return int(val) if val else 0

    @staticmethod
    def _incr_failures(provider: str) -> int:
        if not redis_client:
            return 0
        return int(redis_client.incr(f"circuit:{provider}:failure_count"))

    @staticmethod
    def _reset_failures(provider: str) -> None:
        if redis_client:
            redis_client.delete(f"circuit:{provider}:failure_count")

    @staticmethod
    def _get_last_failed(provider: str) -> float:
        if not redis_client:
            return 0.0
        val = redis_client.get(f"circuit:{provider}:last_failed_time")
        return float(val) if val else 0.0

    @staticmethod
    def _set_last_failed(provider: str, timestamp: float) -> None:
        if redis_client:
            redis_client.set(f"circuit:{provider}:last_failed_time", str(timestamp))

    async def call(self, provider_name: str, func: Callable, *args, **kwargs) -> Any:
        """Executes a coroutine wrapped by the circuit breaker logic and retry policy."""
        # Determine retry parameters based on provider type
        max_retries = 3
        base_delay = 2.0
        jitter_pct = 0.2
        
        if "pexels" in provider_name.lower():
            # Stock API calls: max 2 retries, 1s/2s
            max_retries = 2
            base_delay = 1.0
            jitter_pct = 0.0

        state = self._get_state(provider_name)
        now = time.time()

        if state == "open":
            last_failed = self._get_last_failed(provider_name)
            timeout = settings.CIRCUIT_BREAKER_RESET_TIMEOUT_SECONDS
            
            if now - last_failed > timeout:
                logger.warning(f"Circuit breaker for provider '{provider_name}' transitioning from OPEN to HALF-OPEN (reset timeout expired)")
                self._set_state(provider_name, "half-open")
                state = "half-open"
            else:
                logger.error(f"Circuit breaker for provider '{provider_name}' is OPEN. Blocking request.")
                raise CircuitOpenError(f"Circuit breaker for provider '{provider_name}' is open due to previous failures.")

        async def _execute_with_retry():
            for attempt in range(max_retries):
                try:
                    if inspect.iscoroutinefunction(func):
                        return await func(*args, **kwargs)
                    else:
                        return func(*args, **kwargs)
                except Exception as e:
                    # Do not retry if the error is already a CircuitOpenError or ValidationError
                    from backend.app.exceptions.custom_exceptions import ValidationError
                    if isinstance(e, (CircuitOpenError, ValidationError)):
                        raise e
                    
                    if attempt == max_retries - 1:
                        raise e

                    # Calculate exponential delay with backoff
                    delay = base_delay * (2 ** attempt)
                    if jitter_pct > 0:
                        delay += delay * random.uniform(-jitter_pct, jitter_pct)

                    # Rate-limited calls need to outwait the provider's quota
                    # window (e.g. Groq free tier resets per minute); a 2-4s
                    # backoff just burns the remaining attempts. Honor the
                    # provider's suggested wait when it names one.
                    err_text = str(e)
                    if "429" in err_text or "rate_limit" in err_text.lower():
                        import re
                        hinted = re.search(r"try again in (\d+(?:\.\d+)?)s", err_text)
                        suggested = float(hinted.group(1)) + 1.5 if hinted else 15.0
                        delay = max(delay, suggested)

                    logger.warning(f"Provider '{provider_name}' failed (attempt {attempt+1}/{max_retries}): {e}. Retrying in {delay:.2f}s...")
                    await asyncio.sleep(max(0.1, delay))

        try:
            result = await _execute_with_retry()

            # Success path
            if state == "half-open":
                logger.warning(f"Circuit breaker for provider '{provider_name}' transitioning from HALF-OPEN to CLOSED (successful probe call)")
                self._set_state(provider_name, "closed")
                self._reset_failures(provider_name)
            elif state == "closed":
                self._reset_failures(provider_name)

            return result

        except Exception as e:
            if isinstance(e, CircuitOpenError):
                raise e

            # Failure path
            failures = self._incr_failures(provider_name)
            self._set_last_failed(provider_name, now)
            threshold = settings.CIRCUIT_BREAKER_FAILURE_THRESHOLD

            if state == "half-open":
                logger.warning(f"Circuit breaker for provider '{provider_name}' transitioning from HALF-OPEN back to OPEN (probe call failed)")
                self._set_state(provider_name, "open")
            elif state == "closed" and failures >= threshold:
                logger.warning(f"Circuit breaker for provider '{provider_name}' transitioning from CLOSED to OPEN (consecutive failures: {failures})")
                self._set_state(provider_name, "open")

            raise e
