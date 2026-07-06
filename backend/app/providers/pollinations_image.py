import logging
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

    def __init__(self, storage: StorageProvider):
        self.storage = storage
        self.model = settings.POLLINATIONS_IMAGE_MODEL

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
        url = f"{POLLINATIONS_API_BASE}/{urllib.parse.quote(prompt[:1500])}?{params}"

        try:
            async with httpx.AsyncClient(timeout=180.0, follow_redirects=True) as client:
                res = await client.get(url)
        except httpx.RequestError as exc:
            raise ExternalServiceError(f"Network error calling Pollinations API: {exc}")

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
