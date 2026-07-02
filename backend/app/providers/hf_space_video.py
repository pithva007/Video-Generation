import time
import logging
import asyncio
from io import BytesIO
from typing import Optional
from backend.app.providers.video import VideoGenerator, VideoGenerationRequest, VideoGenerationResponse
from backend.app.providers.storage import StorageProvider
from backend.app.exceptions.custom_exceptions import AdapterUnavailableError, ExternalServiceError
from backend.app.core.config import settings

logger = logging.getLogger(__name__)

_DEFAULT_NEGATIVE_PROMPT = "worst quality, inconsistent motion, blurry, jittery, distorted"

# Verified live 2026-07-02 via `gradio_client.Client(...).view_api()` against
# the real /text_to_video endpoint. Height/width sliders step by 32 in
# [256, 1280]; duration_ui slider spans [0.3, 8.5] seconds.
_MIN_DURATION = 0.3
_MAX_DURATION = 8.5
_HEIGHT_9_16, _WIDTH_9_16 = 832, 480
_HEIGHT_16_9, _WIDTH_16_9 = 480, 832
_GENERATION_TIMEOUT_SECONDS = 600.0  # community ZeroGPU queue can be slow; a timeout here is expected, not a bug


class HFSpaceVideoProvider(VideoGenerator):
    """Concrete VideoGenerator adapter calling a free, community-hosted
    Hugging Face Space running LTX-Video text-to-video via its public Gradio
    API. Tries each configured Space in order, falling back to the next if
    one is down/erroring (Spaces come and go — see settings.HF_VIDEO_SPACES)."""

    def __init__(
        self,
        storage: StorageProvider,
        hf_token: Optional[str] = settings.HF_TOKEN,
        space_ids: Optional[str] = settings.HF_VIDEO_SPACES,
    ):
        self.storage = storage
        self.hf_token = hf_token
        self.space_ids = [s.strip() for s in (space_ids or "").split(",") if s.strip()]

    def _get_client(self, space_id: str):
        from gradio_client import Client
        return Client(space_id, token=self.hf_token or None)

    async def generate_video(self, request: VideoGenerationRequest) -> VideoGenerationResponse:
        if not self.space_ids:
            raise AdapterUnavailableError("HF_VIDEO_SPACES is not configured.")

        duration = max(_MIN_DURATION, min(_MAX_DURATION, request.duration_seconds or 3.0))
        if request.aspect_ratio == "16:9":
            height, width = _HEIGHT_16_9, _WIDTH_16_9
        else:
            height, width = _HEIGHT_9_16, _WIDTH_9_16
        seed = request.seed if request.seed is not None and request.seed >= 0 else 42

        last_error: Optional[Exception] = None
        for space_id in self.space_ids:
            start_time = time.time()
            try:
                logger.info(f"Requesting video from HF Space '{space_id}' (duration={duration}s, {width}x{height})...")
                client = await asyncio.to_thread(self._get_client, space_id)

                result = await asyncio.wait_for(
                    asyncio.to_thread(
                        client.predict,
                        prompt=request.prompt,
                        negative_prompt=request.negative_prompt or _DEFAULT_NEGATIVE_PROMPT,
                        input_image_filepath=None,
                        input_video_filepath=None,
                        height_ui=float(height),
                        width_ui=float(width),
                        mode="text-to-video",
                        duration_ui=float(duration),
                        ui_frames_to_use=9,
                        seed_ui=seed,
                        randomize_seed=False,
                        ui_guidance_scale=1,
                        improve_texture_flag=False,  # halves compute on the free ZeroGPU quota; quality tradeoff accepted for reliability
                        api_name="/text_to_video",
                    ),
                    timeout=_GENERATION_TIMEOUT_SECONDS,
                )

                video_info, returned_seed = result
                video_path = video_info.get("video") if isinstance(video_info, dict) else video_info
                if not video_path:
                    raise ExternalServiceError(f"HF Space '{space_id}' returned no video output.")

                with open(video_path, "rb") as f:
                    video_bytes = f.read()

                latency = time.time() - start_time

                storage_path = request.storage_path or f"test/hf_space_generations/video_{int(time.time())}.mp4"
                buffer = BytesIO(video_bytes)
                uploaded_url = await self.storage.upload(storage_path, buffer, "video/mp4")

                return VideoGenerationResponse(
                    video_url=uploaded_url,
                    generation_id=f"gen_hfspace_{int(time.time())}",
                    seed=int(returned_seed) if returned_seed is not None else seed,
                    duration_seconds=duration,
                    latency_seconds=round(latency, 3)
                )

            except asyncio.TimeoutError as exc:
                logger.warning(f"HF Space '{space_id}' timed out after {_GENERATION_TIMEOUT_SECONDS}s. Trying next candidate if any.")
                last_error = ExternalServiceError(f"HF Space '{space_id}' timed out after {_GENERATION_TIMEOUT_SECONDS}s")
                continue
            except Exception as e:
                logger.warning(f"HF Space '{space_id}' failed: {e}. Trying next candidate if any.")
                last_error = e
                continue

        raise ExternalServiceError(f"All configured HF Spaces failed. Last error: {last_error}")
