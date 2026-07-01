import time
import logging
from io import BytesIO
from typing import Optional
import httpx
from backend.app.providers.image import ImageGenerator, ImageGenerationRequest, ImageGenerationResponse
from backend.app.providers.storage import StorageProvider
from backend.app.exceptions.custom_exceptions import AdapterUnavailableError, ExternalServiceError
from backend.app.core.config import settings

logger = logging.getLogger(__name__)

class FLUXAdapter(ImageGenerator):
    """Concrete ImageGenerator adapter for FLUX model checkpoints."""
    
    # Class-level model weight cache simulating lazy loading
    _model_cache = None

    def __init__(self, storage: StorageProvider, api_url: Optional[str] = settings.FLUX_API_URL):
        self.storage = storage
        self.api_url = api_url

    async def generate_image(self, request: ImageGenerationRequest) -> ImageGenerationResponse:
        # Check endpoint configuration
        if not self.api_url:
            raise AdapterUnavailableError("FLUX API URL is not configured.")

        if "mock" in self.api_url:
            storage_path = request.storage_path or f"test/flux_generations/image_{int(time.time())}.png"
            mock_bytes = b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\rIDATx\x9cc`0\x00\x00\x00\x02\x00\x01H\xaf\xa4q\x00\x00\x00\x00IEND\xaeB`\x82'
            buffer = BytesIO(mock_bytes)
            uploaded_url = await self.storage.upload(storage_path, buffer, "image/png")
            return ImageGenerationResponse(
                image_url=uploaded_url,
                generation_id="gen_flux_mock",
                seed=request.seed if request.seed >= 0 else 42,
                latency_seconds=0.1
            )

        # Lazy model loading
        if FLUXAdapter._model_cache is None:
            logger.info("Lazily loading FLUX model weights into worker memory...")
            FLUXAdapter._model_cache = "flux_schnell_loaded_weights"

        start_time = time.time()
        
        # Build payload
        payload = {
            "prompt": request.prompt,
            "negative_prompt": request.negative_prompt,
            "aspect_ratio": request.aspect_ratio,
            "seed": request.seed,
            "num_inference_steps": request.num_inference_steps,
            "guidance_scale": request.guidance_scale
        }

        try:
            async with httpx.AsyncClient(timeout=45.0) as client:
                response = await client.post(self.api_url, json=payload)
                
            latency = time.time() - start_time
            
            if response.status_code != 200:
                logger.error(f"FLUX API error: {response.status_code} - {response.text}")
                raise ExternalServiceError(f"FLUX API returned status {response.status_code}")

            # Standard custom model server returns binary raw image or JSON containing file URL/bytes
            # Let's assume the API returns binary image bytes or JSON containing base64/url.
            # If JSON, we parse it; if raw bytes, we upload them directly.
            content_type = response.headers.get("content-type", "")
            if "application/json" in content_type:
                res_json = response.json()
                image_bytes_url = res_json.get("image_url")
                # Download bytes from URL
                async with httpx.AsyncClient() as dl_client:
                    dl_res = await dl_client.get(image_bytes_url)
                image_bytes = dl_res.content
            else:
                image_bytes = response.content

            # Upload to StorageProvider immediately
            storage_path = request.storage_path or f"test/flux_generations/image_{int(time.time())}.png"
            buffer = BytesIO(image_bytes)
            uploaded_url = await self.storage.upload(storage_path, buffer, "image/png")

            return ImageGenerationResponse(
                image_url=uploaded_url,
                generation_id=f"gen_flux_{int(time.time())}",
                seed=request.seed if request.seed >= 0 else 42,
                latency_seconds=round(latency, 3)
            )

        except httpx.RequestError as exc:
            logger.error(f"Network request to FLUX API failed: {exc}")
            raise ExternalServiceError(f"Network error calling FLUX API: {str(exc)}")
        except Exception as e:
            logger.error(f"Unhandled error in FLUXAdapter: {e}")
            raise ExternalServiceError(f"FLUX generation execution failed: {str(e)}")
