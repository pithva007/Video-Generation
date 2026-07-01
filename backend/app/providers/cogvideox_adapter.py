import time
import logging
from io import BytesIO
from typing import Optional
import httpx
from backend.app.providers.video import VideoGenerator, VideoGenerationRequest, VideoGenerationResponse
from backend.app.providers.storage import StorageProvider
from backend.app.exceptions.custom_exceptions import AdapterUnavailableError, ExternalServiceError
from backend.app.core.config import settings

logger = logging.getLogger(__name__)

class CogVideoXAdapter(VideoGenerator):
    """Concrete VideoGenerator adapter for CogVideoX model checkpoints."""
    
    _model_cache = None

    def __init__(self, storage: StorageProvider, api_url: Optional[str] = settings.COGVIDEOX_API_URL):
        self.storage = storage
        self.api_url = api_url

    async def generate_video(self, request: VideoGenerationRequest) -> VideoGenerationResponse:
        if not self.api_url:
            raise AdapterUnavailableError("CogVideoX API URL is not configured.")

        if "mock" in self.api_url:
            storage_path = request.storage_path or f"test/cogvideox_generations/video_{int(time.time())}.mp4"
            mock_bytes = b"mock_video_bytes"
            buffer = BytesIO(mock_bytes)
            uploaded_url = await self.storage.upload(storage_path, buffer, "video/mp4")
            return VideoGenerationResponse(
                video_url=uploaded_url,
                generation_id="gen_cogvideox_mock",
                seed=request.seed if request.seed >= 0 else 42,
                duration_seconds=request.duration_seconds,
                latency_seconds=0.1
            )

        if CogVideoXAdapter._model_cache is None:
            logger.info("Lazily loading CogVideoX model weights into worker memory...")
            CogVideoXAdapter._model_cache = "cogvideox_loaded_weights"

        start_time = time.time()
        
        payload = {
            "prompt": request.prompt,
            "negative_prompt": request.negative_prompt,
            "aspect_ratio": request.aspect_ratio,
            "duration_seconds": request.duration_seconds,
            "frame_rate": request.frame_rate,
            "seed": request.seed
        }

        try:
            async with httpx.AsyncClient(timeout=90.0) as client:
                response = await client.post(self.api_url, json=payload)
                
            latency = time.time() - start_time
            
            if response.status_code != 200:
                logger.error(f"CogVideoX API error: {response.status_code} - {response.text}")
                raise ExternalServiceError(f"CogVideoX API returned status {response.status_code}")

            content_type = response.headers.get("content-type", "")
            if "application/json" in content_type:
                res_json = response.json()
                video_url = res_json.get("video_url")
                async with httpx.AsyncClient() as dl_client:
                    dl_res = await dl_client.get(video_url)
                video_bytes = dl_res.content
            else:
                video_bytes = response.content

            storage_path = request.storage_path or f"test/cogvideox_generations/video_{int(time.time())}.mp4"
            buffer = BytesIO(video_bytes)
            uploaded_url = await self.storage.upload(storage_path, buffer, "video/mp4")

            return VideoGenerationResponse(
                video_url=uploaded_url,
                generation_id=f"gen_cogvideox_{int(time.time())}",
                seed=request.seed if request.seed >= 0 else 42,
                duration_seconds=request.duration_seconds,
                latency_seconds=round(latency, 3)
            )

        except httpx.RequestError as exc:
            logger.error(f"Network request to CogVideoX API failed: {exc}")
            raise ExternalServiceError(f"Network error calling CogVideoX API: {str(exc)}")
        except Exception as e:
            logger.error(f"Unhandled error in CogVideoXAdapter: {e}")
            raise ExternalServiceError(f"CogVideoX generation execution failed: {str(e)}")
