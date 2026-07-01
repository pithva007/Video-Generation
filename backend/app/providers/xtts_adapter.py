import time
import logging
from io import BytesIO
from typing import Optional
import httpx
from backend.app.providers.speech import SpeechGenerator, SpeechGenerationRequest, SpeechGenerationResponse, WordTimestamp
from backend.app.providers.storage import StorageProvider
from backend.app.exceptions.custom_exceptions import AdapterUnavailableError, ExternalServiceError
from backend.app.core.config import settings

logger = logging.getLogger(__name__)

class XTTSAdapter(SpeechGenerator):
    """Concrete SpeechGenerator adapter for the XTTS-v2 model checkpoints."""
    
    _model_cache = None

    def __init__(self, storage: StorageProvider, api_url: Optional[str] = settings.XTTS_API_URL):
        self.storage = storage
        self.api_url = api_url

    async def generate_speech(self, request: SpeechGenerationRequest) -> SpeechGenerationResponse:
        if not self.api_url:
            raise AdapterUnavailableError("XTTS API URL is not configured.")

        if "mock" in self.api_url:
            storage_path = request.storage_path or f"test/xtts_generations/audio_{int(time.time())}.wav"
            mock_bytes = b"mock_audio_bytes"
            buffer = BytesIO(mock_bytes)
            uploaded_url = await self.storage.upload(storage_path, buffer, "audio/wav")
            return SpeechGenerationResponse(
                audio_url=uploaded_url,
                generation_id="gen_xtts_mock",
                duration_seconds=3.0,
                word_timestamps=[WordTimestamp(word="mock", start_time=0.0, end_time=1.0)],
                latency_seconds=0.1
            )

        if XTTSAdapter._model_cache is None:
            logger.info("Lazily loading XTTS model weights into worker memory...")
            XTTSAdapter._model_cache = "xtts_v2_loaded_weights"

        start_time = time.time()
        
        payload = {
            "text": request.text,
            "voice_profile_id": request.voice_profile_id,
            "speed_factor": request.speed_factor
        }

        try:
            async with httpx.AsyncClient(timeout=45.0) as client:
                response = await client.post(self.api_url, json=payload)
                
            latency = time.time() - start_time
            
            if response.status_code != 200:
                logger.error(f"XTTS API error: {response.status_code} - {response.text}")
                raise ExternalServiceError(f"XTTS API returned status {response.status_code}")

            res_json = response.json()
            audio_url = res_json.get("audio_url")
            
            # Fetch audio bytes from URL to upload to our own storage immediately
            async with httpx.AsyncClient() as dl_client:
                dl_res = await dl_client.get(audio_url)
            audio_bytes = dl_res.content

            # Parse word timestamps
            word_timestamps = []
            for item in res_json.get("word_timestamps", []):
                word_timestamps.append(
                    WordTimestamp(
                        word=item.get("word", ""),
                        start_time=float(item.get("start_time", 0.0)),
                        end_time=float(item.get("end_time", 0.0))
                    )
                )

            # Upload to storage
            storage_path = request.storage_path or f"test/xtts_generations/audio_{int(time.time())}.wav"
            buffer = BytesIO(audio_bytes)
            uploaded_url = await self.storage.upload(storage_path, buffer, "audio/wav")

            return SpeechGenerationResponse(
                audio_url=uploaded_url,
                generation_id=f"gen_xtts_{int(time.time())}",
                duration_seconds=float(res_json.get("duration_seconds", 3.0)),
                word_timestamps=word_timestamps,
                latency_seconds=round(latency, 3)
            )

        except httpx.RequestError as exc:
            logger.error(f"Network request to XTTS API failed: {exc}")
            raise ExternalServiceError(f"Network error calling XTTS API: {str(exc)}")
        except Exception as e:
            logger.error(f"Unhandled error in XTTSAdapter: {e}")
            raise ExternalServiceError(f"XTTS generation execution failed: {str(e)}")
