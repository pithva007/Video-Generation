import time
import logging
from io import BytesIO
from typing import Optional
import httpx
from backend.app.providers.video import VideoGenerator, VideoGenerationRequest, VideoGenerationResponse
from backend.app.providers.storage import StorageProvider
from backend.app.providers.replicate_base import ReplicateClient
from backend.app.exceptions.custom_exceptions import AdapterUnavailableError, ExternalServiceError
from backend.app.core.config import settings

logger = logging.getLogger(__name__)

# wan-video/wan-2.2-t2v-fast's `aspect_ratio` input is a strict enum.
_VALID_ASPECT_RATIOS = {"16:9", "9:16"}
# `num_frames` is constrained to [81, 121]; 81 is the model's own recommended
# default ("81 frames give the best results"), so we hold it fixed and vary
# `frames_per_second` (constrained to [5, 30]) to approximate the scene's
# requested duration instead.
_NUM_FRAMES = 81
_MIN_FPS = 5
_MAX_FPS = 30


class ReplicateWanProvider(VideoGenerator):
    """Concrete VideoGenerator adapter calling the wan-video/wan-2.2-t2v-fast model on Replicate."""

    def __init__(
        self,
        storage: StorageProvider,
        api_token: Optional[str] = settings.REPLICATE_API_TOKEN,
        model_slug: str = settings.REPLICATE_WAN_MODEL,
    ):
        self.storage = storage
        self.client = ReplicateClient(api_token)
        self.model_slug = model_slug

    async def generate_video(self, request: VideoGenerationRequest) -> VideoGenerationResponse:
        if not self.model_slug:
            raise AdapterUnavailableError("REPLICATE_WAN_MODEL is not configured.")

        start_time = time.time()

        aspect_ratio = request.aspect_ratio if request.aspect_ratio in _VALID_ASPECT_RATIOS else "9:16"
        duration = request.duration_seconds or 3.0
        fps = max(_MIN_FPS, min(_MAX_FPS, round(_NUM_FRAMES / duration)))

        input_payload = {
            "prompt": request.prompt,
            "aspect_ratio": aspect_ratio,
            "num_frames": _NUM_FRAMES,
            "frames_per_second": fps,
        }
        if request.seed is not None and request.seed >= 0:
            input_payload["seed"] = request.seed

        try:
            output = await self.client.run_prediction(
                model_slug=self.model_slug,
                input=input_payload,
                poll_interval_seconds=5.0,
                timeout_seconds=600.0,
            )

            video_url = output if isinstance(output, str) else (output[0] if isinstance(output, list) and output else None)
            if not video_url:
                raise ExternalServiceError(f"Replicate wan-2.2-t2v-fast returned no output for prediction: {output}")

            async with httpx.AsyncClient(timeout=120.0) as dl_client:
                dl_res = await dl_client.get(video_url)
            video_bytes = dl_res.content

            latency = time.time() - start_time

            storage_path = request.storage_path or f"test/replicate_wan_generations/video_{int(time.time())}.mp4"
            buffer = BytesIO(video_bytes)
            uploaded_url = await self.storage.upload(storage_path, buffer, "video/mp4")

            return VideoGenerationResponse(
                video_url=uploaded_url,
                generation_id=f"gen_replicate_wan_{int(time.time())}",
                seed=request.seed if request.seed is not None and request.seed >= 0 else 42,
                duration_seconds=round(_NUM_FRAMES / fps, 3),
                latency_seconds=round(latency, 3)
            )

        except httpx.RequestError as exc:
            logger.error(f"Network request to Replicate wan-2.2-t2v-fast failed: {exc}")
            raise ExternalServiceError(f"Network error calling Replicate wan-2.2-t2v-fast: {str(exc)}")
        except (AdapterUnavailableError, ExternalServiceError):
            raise
        except Exception as e:
            logger.error(f"Unhandled error in ReplicateWanProvider: {e}")
            raise ExternalServiceError(f"Replicate wan-2.2-t2v-fast generation execution failed: {str(e)}")
