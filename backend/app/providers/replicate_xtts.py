import time
import logging
import asyncio
import os
import subprocess
import tempfile
from io import BytesIO
from typing import Optional
import httpx
from backend.app.providers.speech import SpeechGenerator, SpeechGenerationRequest, SpeechGenerationResponse, WordTimestamp
from backend.app.providers.storage import StorageProvider
from backend.app.providers.replicate_base import ReplicateClient
from backend.app.exceptions.custom_exceptions import AdapterUnavailableError, ExternalServiceError
from backend.app.core.config import settings

logger = logging.getLogger(__name__)

# Publicly hosted reference speaker sample used as the default voice-clone
# source. Taken from Replicate's own lucataco/xtts-v2 example output, since
# the model requires a `speaker` reference audio URL and the pipeline has no
# per-project voice sample configured yet.
DEFAULT_SPEAKER_SAMPLE_URL = "https://replicate.delivery/pbxt/Jt79w0xsT64R1JsiJ0LQRL8UcWspg5J4RFrU6YwEKpOT1ukS/male.wav"


def _probe_duration_seconds(audio_bytes: bytes) -> Optional[float]:
    """Reads actual audio duration via ffprobe. Returns None on failure so
    the caller can fall back to an estimate."""
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
            tmp.write(audio_bytes)
            tmp_path = tmp.name
        result = subprocess.run(
            [settings.FFPROBE_PATH, "-v", "error", "-show_entries", "format=duration",
             "-of", "default=noprint_wrappers=1:nokey=1", tmp_path],
            capture_output=True, text=True, timeout=15
        )
        return float(result.stdout.strip())
    except Exception as e:
        logger.warning(f"ffprobe duration check failed: {e}")
        return None
    finally:
        if tmp_path and os.path.exists(tmp_path):
            os.unlink(tmp_path)


class ReplicateXTTSProvider(SpeechGenerator):
    """Concrete SpeechGenerator adapter calling the lucataco/xtts-v2 model on Replicate."""

    def __init__(
        self,
        storage: StorageProvider,
        api_token: Optional[str] = settings.REPLICATE_API_TOKEN,
        model_slug: str = settings.REPLICATE_XTTS_MODEL,
    ):
        self.storage = storage
        self.client = ReplicateClient(api_token)
        self.model_slug = model_slug

    async def generate_speech(self, request: SpeechGenerationRequest) -> SpeechGenerationResponse:
        if not self.model_slug:
            raise AdapterUnavailableError("REPLICATE_XTTS_MODEL is not configured.")

        start_time = time.time()

        try:
            output = await self.client.run_prediction(
                model_slug=self.model_slug,
                input={
                    "text": request.text,
                    "speaker": DEFAULT_SPEAKER_SAMPLE_URL,
                    "language": "en",
                },
                poll_interval_seconds=2.0,
                timeout_seconds=120.0,
            )

            audio_url = output if isinstance(output, str) else (output[0] if isinstance(output, list) and output else None)
            if not audio_url:
                raise ExternalServiceError(f"Replicate xtts-v2 returned no output for prediction: {output}")

            async with httpx.AsyncClient(timeout=60.0) as dl_client:
                dl_res = await dl_client.get(audio_url)
            audio_bytes = dl_res.content

            latency = time.time() - start_time

            # xtts-v2 does not return word-level timestamps. Estimate evenly
            # across the actual audio duration (probed via ffprobe when
            # possible) so downstream subtitle sync has something to work with.
            duration = await asyncio.to_thread(_probe_duration_seconds, audio_bytes)
            words = request.text.split()
            if duration is None:
                duration = max(len(words) * 0.4, 1.0)

            word_timestamps = []
            if words:
                per_word = duration / len(words)
                for i, w in enumerate(words):
                    word_timestamps.append(WordTimestamp(
                        word=w,
                        start_time=round(i * per_word, 3),
                        end_time=round((i + 1) * per_word, 3),
                    ))

            storage_path = request.storage_path or f"test/replicate_xtts_generations/audio_{int(time.time())}.wav"
            buffer = BytesIO(audio_bytes)
            uploaded_url = await self.storage.upload(storage_path, buffer, "audio/wav")

            return SpeechGenerationResponse(
                audio_url=uploaded_url,
                generation_id=f"gen_replicate_xtts_{int(time.time())}",
                duration_seconds=round(duration, 3),
                word_timestamps=word_timestamps,
                latency_seconds=round(latency, 3)
            )

        except httpx.RequestError as exc:
            logger.error(f"Network request to Replicate xtts-v2 failed: {exc}")
            raise ExternalServiceError(f"Network error calling Replicate xtts-v2: {str(exc)}")
        except (AdapterUnavailableError, ExternalServiceError):
            raise
        except Exception as e:
            logger.error(f"Unhandled error in ReplicateXTTSProvider: {e}")
            raise ExternalServiceError(f"Replicate xtts-v2 generation execution failed: {str(e)}")
