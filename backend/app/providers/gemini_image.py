import base64
import logging
import time
import uuid
from typing import List

import httpx

from backend.app.core.config import settings
from backend.app.exceptions.custom_exceptions import AdapterUnavailableError, ExternalServiceError
from backend.app.providers.image import ImageGenerationRequest, ImageGenerationResponse, ImageGenerator
from backend.app.providers.storage import StorageProvider, fetch_bytes, store_bytes

logger = logging.getLogger(__name__)

GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta"

_ASPECT_HINT = {
    "9:16": "vertical 9:16 portrait framing",
    "16:9": "widescreen 16:9 landscape framing",
    "1:1": "square 1:1 framing",
}


class GeminiImageAdapter(ImageGenerator):
    """Google Gemini image generation ("Nano Banana" family).

    Its defining strength for this platform: multi-image reference conditioning.
    We pass the IdentityKit's master character image alongside the scene prompt,
    and the model renders the SAME character in the new scene — the key trick
    for keeping cheap pipelines visually coherent.

    Model is env-configurable via GEMINI_IMAGE_MODEL:
      - "gemini-2.5-flash-image"     (Nano Banana — fast/cheap, ~$0.04 per image)
      - "gemini-3-pro-image-preview" (Nano Banana Pro — higher fidelity)
    Verify current model IDs at https://ai.google.dev/gemini-api/docs/image-generation
    """

    def __init__(self, storage: StorageProvider):
        self.storage = storage
        self.api_key = settings.GEMINI_API_KEY
        self.model = settings.GEMINI_IMAGE_MODEL

    async def _load_reference_parts(self, reference_image_urls: List[str]) -> List[dict]:
        parts: List[dict] = []
        for ref in reference_image_urls[:3]:
            try:
                data = await fetch_bytes(self.storage, ref)
                parts.append({"inline_data": {"mime_type": "image/png", "data": base64.b64encode(data).decode("utf-8")}})
            except Exception as exc:
                logger.warning(f"Gemini adapter: failed loading reference image '{ref}': {exc}")
        return parts

    async def generate_image(self, request: ImageGenerationRequest) -> ImageGenerationResponse:
        if not self.api_key:
            raise AdapterUnavailableError("GEMINI_API_KEY is not configured.")

        start = time.time()
        aspect = _ASPECT_HINT.get(request.aspect_ratio, request.aspect_ratio)

        text = f"Generate a single photorealistic image, {aspect}.\n{request.prompt}"
        if request.reference_image_urls:
            text = (
                "Using the attached reference image(s) of the character, generate a NEW image of the exact "
                f"same person — identical face, hair, clothing and features — in this scene, {aspect}.\n{request.prompt}"
            )
        if request.negative_prompt:
            text += f"\nAvoid: {request.negative_prompt}"

        parts: List[dict] = [{"text": text}]
        parts += await self._load_reference_parts(request.reference_image_urls or [])

        body = {"contents": [{"parts": parts}], "generationConfig": {"responseModalities": ["IMAGE"]}}
        url = f"{GEMINI_API_BASE}/models/{self.model}:generateContent"

        try:
            async with httpx.AsyncClient(timeout=120.0) as client:
                res = await client.post(url, headers={"x-goog-api-key": self.api_key, "Content-Type": "application/json"}, json=body)
        except httpx.RequestError as exc:
            raise ExternalServiceError(f"Network error calling Gemini API: {exc}")

        if res.status_code != 200:
            raise ExternalServiceError(f"Gemini API returned {res.status_code}", details={"response": res.text[:2000]})

        image_b64 = None
        try:
            for part in res.json()["candidates"][0]["content"]["parts"]:
                inline = part.get("inlineData") or part.get("inline_data")
                if inline and inline.get("data"):
                    image_b64 = inline["data"]
                    break
        except (KeyError, IndexError, TypeError):
            pass
        if not image_b64:
            raise ExternalServiceError("Gemini returned no image part (possible safety block).", details={"response": res.text[:1000]})

        image_bytes = base64.b64decode(image_b64)
        storage_path = request.storage_path or f"gemini/{uuid.uuid4()}.png"
        await store_bytes(self.storage, storage_path, image_bytes, "image/png")

        return ImageGenerationResponse(
            image_url=storage_path,
            generation_id=str(uuid.uuid4()),
            seed=request.seed,
            latency_seconds=time.time() - start,
        )
