import base64
import json
import logging
import time
from io import BytesIO
from typing import Any, Dict, Optional

import httpx

from backend.app.core.config import settings
from backend.app.exceptions.custom_exceptions import AdapterUnavailableError, ExternalServiceError
from backend.app.providers.replicate_base import ReplicateClient
from backend.app.providers.storage import StorageProvider, fetch_bytes
from backend.app.providers.video import VideoGenerator, VideoGenerationRequest, VideoGenerationResponse

logger = logging.getLogger(__name__)

_VALID_ASPECT_RATIOS = {"16:9", "9:16", "1:1"}
# Kling and most hosted i2v models accept only a discrete set of clip lengths.
_SUPPORTED_DURATIONS = (5, 10)


class ReplicateI2VProvider(VideoGenerator):
    """Image-to-video on Replicate (Kling / Minimax / similar hosted models).

    This is the premium counterpart to KenBurnsAdapter and the reason the i2v lane
    exists at all. It strictly REQUIRES a scene still (`request.image_url`) and will
    not fall back to text-to-video: that constraint is the whole point.

    A text-to-video model redraws the subject from scratch on every scene, so faces,
    lighting and wardrobe drift between shots — which is precisely what makes AI video
    read as AI video. Generating the still ONCE from the pinned IdentityKit (character
    card + reference image + fixed seed) and then only letting the video model ANIMATE
    that exact frame is what buys cross-scene consistency. Handing this model a prompt
    with no image would silently discard that consistency, so we raise instead.

    COST: every call is billed per clip (see REPLICATE_I2V_COST_PER_CLIP, ~$0.25 at
    Kling standard rates). A 6-scene video is ~6 calls. Do not point a bulk campaign
    at this lane without a spend cap.

    Model slugs and input schemas on Replicate drift frequently. The image input is
    named `start_image` on Kling but `first_frame_image` on Minimax, so the parameter
    name is configurable (REPLICATE_I2V_IMAGE_PARAM) rather than hardcoded — a wrong
    name here surfaces as a confusing 422 from Replicate, not as a clean error.
    """

    def __init__(
        self,
        storage: StorageProvider,
        api_token: Optional[str] = None,
        model_slug: Optional[str] = None,
    ):
        self.storage = storage
        self.client = ReplicateClient(api_token or settings.REPLICATE_API_TOKEN)
        self.model_slug = model_slug or settings.REPLICATE_I2V_MODEL

    async def _image_to_data_uri(self, key: str) -> str:
        """Replicate accepts base64 data URIs for file inputs, so the bucket stays private."""
        data = await fetch_bytes(self.storage, key)
        return "data:image/png;base64," + base64.b64encode(data).decode("utf-8")

    def _extra_input(self) -> Dict[str, Any]:
        raw = (settings.REPLICATE_I2V_EXTRA_INPUT or "").strip()
        if not raw:
            return {}
        try:
            extra = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise AdapterUnavailableError(f"REPLICATE_I2V_EXTRA_INPUT is not valid JSON: {exc}")
        if not isinstance(extra, dict):
            raise AdapterUnavailableError("REPLICATE_I2V_EXTRA_INPUT must be a JSON object.")
        return extra

    async def generate_video(self, request: VideoGenerationRequest) -> VideoGenerationResponse:
        if not self.model_slug:
            raise AdapterUnavailableError("REPLICATE_I2V_MODEL is not configured.")
        if not request.image_url:
            # Refusing here is deliberate. Silently degrading to text-to-video would
            # throw away the character consistency the still was generated to hold.
            raise AdapterUnavailableError(
                "ReplicateI2VProvider requires a scene still (image_url). Without one there is "
                "nothing to animate, and falling back to text-to-video would break character "
                "consistency across scenes."
            )

        start_time = time.time()

        aspect_ratio = request.aspect_ratio if request.aspect_ratio in _VALID_ASPECT_RATIOS else "9:16"
        requested = request.duration_seconds or 5.0
        # Snap to the nearest supported clip length; the renderer fits the clip to the
        # narration afterwards, so overshooting is safe and undershooting is not.
        duration = min(_SUPPORTED_DURATIONS, key=lambda d: (abs(d - requested), -d))

        input_payload: Dict[str, Any] = {
            "prompt": request.prompt,
            settings.REPLICATE_I2V_IMAGE_PARAM: await self._image_to_data_uri(request.image_url),
            "duration": duration,
            "aspect_ratio": aspect_ratio,
        }
        if request.negative_prompt:
            input_payload["negative_prompt"] = request.negative_prompt
        input_payload.update(self._extra_input())

        try:
            output = await self.client.run_prediction(
                model_slug=self.model_slug,
                input=input_payload,
                poll_interval_seconds=5.0,
                timeout_seconds=900.0,  # hosted i2v routinely takes several minutes
            )

            video_url = output if isinstance(output, str) else (output[0] if isinstance(output, list) and output else None)
            if not video_url:
                raise ExternalServiceError(f"Replicate {self.model_slug} returned no output: {output}")

            async with httpx.AsyncClient(timeout=180.0) as dl_client:
                dl_res = await dl_client.get(video_url)
                if dl_res.status_code != 200:
                    raise ExternalServiceError(
                        f"Failed downloading Replicate i2v output ({dl_res.status_code})."
                    )
            video_bytes = dl_res.content

            storage_path = request.storage_path or f"replicate_i2v/video_{int(time.time())}.mp4"
            uploaded_url = await self.storage.upload(storage_path, BytesIO(video_bytes), "video/mp4")

            return VideoGenerationResponse(
                video_url=uploaded_url,
                generation_id=f"gen_replicate_i2v_{int(time.time())}",
                seed=request.seed if request.seed is not None and request.seed >= 0 else 42,
                duration_seconds=float(duration),
                latency_seconds=round(time.time() - start_time, 3),
            )

        except (AdapterUnavailableError, ExternalServiceError):
            raise
        except httpx.RequestError as exc:
            raise ExternalServiceError(f"Network error calling Replicate {self.model_slug}: {exc}")
        except Exception as exc:
            logger.error(f"Unhandled error in ReplicateI2VProvider: {exc}")
            raise ExternalServiceError(f"Replicate {self.model_slug} generation failed: {exc}")
