import asyncio
import base64
import json
import logging
import time
import uuid
from typing import Any, Dict, Optional

import httpx

from backend.app.core.config import settings
from backend.app.exceptions.custom_exceptions import AdapterUnavailableError, ExternalServiceError
from backend.app.providers.image import ImageGenerationRequest, ImageGenerationResponse, ImageGenerator
from backend.app.providers.storage import StorageProvider, fetch_bytes, store_bytes
from backend.app.providers.video import VideoGenerationRequest, VideoGenerationResponse, VideoGenerator

logger = logging.getLogger(__name__)

FAL_QUEUE_BASE = "https://queue.fal.run"

_FLUX_SIZE = {"9:16": "portrait_16_9", "16:9": "landscape_16_9", "1:1": "square_hd"}


class FalClient:
    """Minimal client for fal.ai's serverless queue API (submit → poll → fetch)."""

    def __init__(self, api_key: Optional[str]):
        self.api_key = api_key

    async def run(self, model_id: str, payload: Dict[str, Any], timeout_seconds: float = 300.0, poll_interval: float = 2.0) -> Dict[str, Any]:
        if not self.api_key:
            raise AdapterUnavailableError("FAL_KEY is not configured.")
        headers = {"Authorization": f"Key {self.api_key}", "Content-Type": "application/json"}

        try:
            async with httpx.AsyncClient(timeout=60.0) as client:
                submit = await client.post(f"{FAL_QUEUE_BASE}/{model_id}", headers=headers, json=payload)
                if submit.status_code not in (200, 201, 202):
                    raise ExternalServiceError(f"fal.ai submit returned {submit.status_code} for {model_id}", details={"response": submit.text[:2000]})
                info = submit.json()
                status_url = info.get("status_url")
                response_url = info.get("response_url")
                if not status_url or not response_url:
                    return info  # synchronous response shape

                start = time.time()
                while True:
                    if time.time() - start > timeout_seconds:
                        raise ExternalServiceError(f"fal.ai request for {model_id} timed out after {timeout_seconds}s")
                    st = await client.get(status_url, headers=headers)
                    status = st.json().get("status") if st.status_code == 200 else None
                    if status == "COMPLETED":
                        out = await client.get(response_url, headers=headers)
                        if out.status_code != 200:
                            raise ExternalServiceError(f"fal.ai response fetch returned {out.status_code}", details={"response": out.text[:2000]})
                        return out.json()
                    if status in ("FAILED", "ERROR", "CANCELLED"):
                        raise ExternalServiceError(f"fal.ai request {status} for {model_id}", details={"response": st.text[:2000]})
                    await asyncio.sleep(poll_interval)
        except httpx.RequestError as exc:
            raise ExternalServiceError(f"Network error calling fal.ai: {exc}")

    async def download(self, url: str) -> bytes:
        async with httpx.AsyncClient(timeout=120.0) as client:
            res = await client.get(url)
            if res.status_code != 200:
                raise ExternalServiceError(f"Failed downloading fal.ai output asset ({res.status_code}).")
            return res.content


async def _storage_key_to_data_uri(storage: StorageProvider, key: str) -> str:
    """fal accepts base64 data URIs for image inputs — lets us keep buckets private."""
    data = await fetch_bytes(storage, key)
    return "data:image/png;base64," + base64.b64encode(data).decode("utf-8")


class FalImageAdapter(ImageGenerator):
    """fal.ai image generation.

    - No reference images → text-to-image via FAL_IMAGE_MODEL (default FLUX schnell).
    - With reference image → reference-conditioned EDIT via FAL_IMAGE_EDIT_MODEL
      (default FLUX Kontext), preserving the IdentityKit character.
    Verify current model slugs at https://fal.ai/models (they change often).
    """

    def __init__(self, storage: StorageProvider):
        self.storage = storage
        self.client = FalClient(settings.FAL_KEY)

    async def generate_image(self, request: ImageGenerationRequest) -> ImageGenerationResponse:
        start = time.time()
        refs = request.reference_image_urls or []

        if refs:
            model = settings.FAL_IMAGE_EDIT_MODEL
            payload: Dict[str, Any] = {
                "prompt": (
                    "Keep the exact same person from the input image — identical face, hair, clothing. "
                    f"Place them in this new scene: {request.prompt}"
                ),
                "image_url": await _storage_key_to_data_uri(self.storage, refs[0]),
            }
        else:
            model = settings.FAL_IMAGE_MODEL
            payload = {"prompt": request.prompt, "image_size": _FLUX_SIZE.get(request.aspect_ratio, "portrait_16_9")}
            if request.negative_prompt:
                payload["negative_prompt"] = request.negative_prompt
        if request.seed and request.seed >= 0:
            payload["seed"] = request.seed

        result = await self.client.run(model, payload, timeout_seconds=180.0)
        image_url = None
        if isinstance(result.get("images"), list) and result["images"]:
            image_url = result["images"][0].get("url")
        elif isinstance(result.get("image"), dict):
            image_url = result["image"].get("url")
        if not image_url:
            raise ExternalServiceError("fal.ai image response contained no image URL.", details={"response": str(result)[:1000]})

        image_bytes = await self.client.download(image_url)
        storage_path = request.storage_path or f"fal/{uuid.uuid4()}.png"
        await store_bytes(self.storage, storage_path, image_bytes, "image/png")

        return ImageGenerationResponse(
            image_url=storage_path,
            generation_id=str(uuid.uuid4()),
            seed=request.seed,
            latency_seconds=time.time() - start,
        )


class FalI2VAdapter(VideoGenerator):
    """fal.ai image-to-video ("ingredients → video").

    Strictly requires request.image_url (the consistent scene still). Animating
    an existing image is what guarantees the character stays identical — the
    video model can only move them, never redesign them. Raises
    AdapterUnavailableError without an image so fallback chains skip cleanly.

    Model via FAL_I2V_MODEL; pass extra model-specific params as JSON in
    FAL_I2V_EXTRA_INPUT (e.g. '{"resolution": "480p"}'). VERIFY the slug at
    https://fal.ai/models — image-to-video model IDs change frequently.
    """

    def __init__(self, storage: StorageProvider):
        self.storage = storage
        self.client = FalClient(settings.FAL_KEY)

    async def generate_video(self, request: VideoGenerationRequest) -> VideoGenerationResponse:
        if not request.image_url:
            raise AdapterUnavailableError("FalI2VAdapter requires a source image (request.image_url).")

        start = time.time()
        payload: Dict[str, Any] = {
            "prompt": request.prompt,
            "image_url": await _storage_key_to_data_uri(self.storage, request.image_url),
        }
        try:
            payload.update(json.loads(settings.FAL_I2V_EXTRA_INPUT or "{}"))
        except json.JSONDecodeError:
            logger.warning("FAL_I2V_EXTRA_INPUT is not valid JSON; ignoring.")
        if request.seed and request.seed >= 0:
            payload["seed"] = request.seed

        result = await self.client.run(settings.FAL_I2V_MODEL, payload, timeout_seconds=600.0, poll_interval=3.0)
        video_url = None
        if isinstance(result.get("video"), dict):
            video_url = result["video"].get("url")
        elif isinstance(result.get("videos"), list) and result["videos"]:
            video_url = result["videos"][0].get("url")
        if not video_url:
            raise ExternalServiceError("fal.ai i2v response contained no video URL.", details={"response": str(result)[:1000]})

        video_bytes = await self.client.download(video_url)
        storage_path = request.storage_path or f"fal/{uuid.uuid4()}.mp4"
        await store_bytes(self.storage, storage_path, video_bytes, "video/mp4")

        return VideoGenerationResponse(
            video_url=storage_path,
            generation_id=str(uuid.uuid4()),
            seed=request.seed,
            duration_seconds=request.duration_seconds,
            latency_seconds=time.time() - start,
        )
