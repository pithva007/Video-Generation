import asyncio
import logging
import random
import time
import urllib.parse
import uuid

import httpx

from backend.app.core.config import settings
from backend.app.exceptions.custom_exceptions import AdapterUnavailableError, ExternalServiceError
from backend.app.providers.image import ImageGenerationRequest, ImageGenerationResponse, ImageGenerator
from backend.app.providers.storage import StorageProvider, store_bytes

logger = logging.getLogger(__name__)

POLLINATIONS_API_BASE = "https://image.pollinations.ai/prompt"

_ASPECT_DIMENSIONS = {
    "9:16": (720, 1280),
    "16:9": (1280, 720),
    "1:1": (1024, 1024),
}


class PollinationsImageAdapter(ImageGenerator):
    """Free, keyless image generation via pollinations.ai, which serves
    open-weight diffusion models (FLUX.1-schnell family) over a plain GET API.

    Role in the consistency chain: zero-cost last resort. It cannot consume
    reference images, so character consistency relies on the IdentityKit's
    verbatim character card plus the pinned seed — weaker than
    reference-conditioned providers, but it keeps the motion/Ken Burns lane
    alive when no paid image provider is configured.
    """

    _RATE_KEY = "ratelimit:pollinations"

    def __init__(self, storage: StorageProvider):
        self.storage = storage
        self.model = settings.POLLINATIONS_IMAGE_MODEL

    async def _acquire_rate_slot(self, deadline_seconds: float = 180.0) -> None:
        """Serializes calls across ALL worker processes via a Redis cooldown key.

        A chord fans a job's scenes out in parallel, but this endpoint allows
        ~one anonymous generation per IP every few seconds — concurrent
        requests all 429. Each caller must claim the cooldown key (SET NX EX)
        before talking to the API; everyone else waits their turn. Degrades to
        no gating when Redis is unreachable or the interval is 0 (unit tests).
        """
        interval = settings.POLLINATIONS_MIN_INTERVAL_SECONDS
        if interval <= 0:
            return
        try:
            from backend.app.core.redis import redis_manager
            client = redis_manager.client
            client.ping()
        except Exception:
            return
        start = time.time()
        while time.time() - start < deadline_seconds:
            try:
                if client.set(self._RATE_KEY, "1", nx=True, ex=int(max(1, interval))):
                    return
            except Exception:
                return
            await asyncio.sleep(1.0 + random.uniform(0, 0.5))
        logger.warning("Pollinations rate-slot wait exceeded deadline; proceeding anyway.")

    async def generate_image(self, request: ImageGenerationRequest) -> ImageGenerationResponse:
        if not settings.POLLINATIONS_ENABLED:
            raise AdapterUnavailableError("Pollinations provider is disabled (POLLINATIONS_ENABLED=false).")

        start = time.time()
        width, height = _ASPECT_DIMENSIONS.get(request.aspect_ratio, (720, 1280))

        prompt = request.prompt
        if request.negative_prompt:
            prompt += f"\nAvoid: {request.negative_prompt}"

        seed = request.seed if request.seed is not None and request.seed >= 0 else 42
        params = urllib.parse.urlencode({
            "width": width,
            "height": height,
            "seed": seed,
            "model": self.model,
            "nologo": "true",
        })
        # safe="" so "/" in prompt text (e.g. LLM-written URLs or "24/7") is
        # percent-encoded too — raw slashes become path segments and 404.
        url = f"{POLLINATIONS_API_BASE}/{urllib.parse.quote(prompt[:1500], safe='')}?{params}"

        # The keyless free tier rate-limits aggressively when a job's scenes
        # fan out in parallel — 429/5xx are routine, not fatal, so retry with
        # backoff before giving up (this adapter is usually the LAST link in
        # the image chain; failing here kills the whole motion lane).
        res = None
        last_exc: Exception | None = None
        for attempt in range(4):
            if attempt:
                await asyncio.sleep((2 ** attempt) + random.uniform(0, 1))
            await self._acquire_rate_slot()
            try:
                async with httpx.AsyncClient(timeout=180.0, follow_redirects=True) as client:
                    res = await client.get(url)
            except httpx.RequestError as exc:
                last_exc = exc
                logger.warning(f"Pollinations network error (attempt {attempt + 1}/4): {exc}")
                continue
            if res.status_code in (429, 500, 502, 503, 504):
                last_exc = None
                logger.warning(f"Pollinations returned {res.status_code} (attempt {attempt + 1}/4); backing off.")
                continue
            break

        if res is None:
            raise ExternalServiceError(f"Network error calling Pollinations API: {last_exc}")
        if res.status_code != 200:
            raise ExternalServiceError(
                f"Pollinations API returned {res.status_code}", details={"response": res.text[:1000]}
            )
        if not res.headers.get("content-type", "").startswith("image/"):
            raise ExternalServiceError(
                "Pollinations returned a non-image response.", details={"response": res.text[:1000]}
            )

        storage_path = request.storage_path or f"pollinations/{uuid.uuid4()}.png"
        await store_bytes(self.storage, storage_path, res.content, "image/png")

        return ImageGenerationResponse(
            image_url=storage_path,
            generation_id=str(uuid.uuid4()),
            seed=seed,
            latency_seconds=time.time() - start,
        )
