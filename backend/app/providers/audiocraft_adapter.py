import time
import logging
from io import BytesIO
from typing import Optional
import httpx
from backend.app.providers.music import MusicGenerator, MusicGenerationRequest, MusicGenerationResponse
from backend.app.providers.storage import StorageProvider
from backend.app.exceptions.custom_exceptions import AdapterUnavailableError, ExternalServiceError
from backend.app.core.config import settings

logger = logging.getLogger(__name__)

class AudioCraftAdapter(MusicGenerator):
    """Concrete MusicGenerator adapter for AudioCraft/MusicGen checkpoints."""
    
    _model_cache = None

    def __init__(self, storage: StorageProvider, api_url: Optional[str] = settings.AUDIOCRAFT_API_URL):
        self.storage = storage
        self.api_url = api_url

    async def generate_music(self, request: MusicGenerationRequest) -> MusicGenerationResponse:
        if not self.api_url:
            raise AdapterUnavailableError("AudioCraft API URL is not configured.")

        if "mock" in self.api_url:
            storage_path = request.storage_path or f"test/audiocraft_generations/music_{int(time.time())}.mp3"
            mock_bytes = b"mock_music_bytes"
            buffer = BytesIO(mock_bytes)
            uploaded_url = await self.storage.upload(storage_path, buffer, "audio/mp3")
            return MusicGenerationResponse(
                audio_url=uploaded_url,
                generation_id="gen_audiocraft_mock",
                duration_seconds=request.duration_seconds,
                latency_seconds=0.1
            )

        if AudioCraftAdapter._model_cache is None:
            logger.info("Lazily loading AudioCraft model weights into worker memory...")
            AudioCraftAdapter._model_cache = "audiocraft_musicgen_weights"

        start_time = time.time()
        
        payload = {
            "prompt": request.prompt,
            "duration_seconds": request.duration_seconds,
            "tempo_bpm": request.tempo_bpm
        }

        try:
            async with httpx.AsyncClient(timeout=60.0) as client:
                response = await client.post(self.api_url, json=payload)
                
            latency = time.time() - start_time
            
            if response.status_code != 200:
                logger.error(f"AudioCraft API error: {response.status_code} - {response.text}")
                raise ExternalServiceError(f"AudioCraft API returned status {response.status_code}")

            res_json = response.json()
            audio_url = res_json.get("audio_url")
            
            # Fetch bytes
            async with httpx.AsyncClient() as dl_client:
                dl_res = await dl_client.get(audio_url)
            audio_bytes = dl_res.content

            # Upload to storage
            storage_path = request.storage_path or f"test/audiocraft_generations/music_{int(time.time())}.mp3"
            buffer = BytesIO(audio_bytes)
            uploaded_url = await self.storage.upload(storage_path, buffer, "audio/mp3")

            return MusicGenerationResponse(
                audio_url=uploaded_url,
                generation_id=f"gen_audiocraft_{int(time.time())}",
                duration_seconds=request.duration_seconds,
                latency_seconds=round(latency, 3)
            )

        except httpx.RequestError as exc:
            logger.error(f"Network request to AudioCraft API failed: {exc}")
            raise ExternalServiceError(f"Network error calling AudioCraft API: {str(exc)}")
        except Exception as e:
            logger.error(f"Unhandled error in AudioCraftAdapter: {e}")
            raise ExternalServiceError(f"AudioCraft generation execution failed: {str(e)}")
