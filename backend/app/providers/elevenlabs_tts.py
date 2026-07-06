import logging
import os
import subprocess
import tempfile
import time
import uuid

import httpx

from backend.app.core.config import settings
from backend.app.exceptions.custom_exceptions import AdapterUnavailableError, ExternalServiceError
from backend.app.providers.speech import SpeechGenerationRequest, SpeechGenerationResponse, SpeechGenerator
from backend.app.providers.storage import StorageProvider, store_bytes

logger = logging.getLogger(__name__)

ELEVENLABS_API_BASE = "https://api.elevenlabs.io/v1"
_GENERIC_VOICE_IDS = {"", "default", "standard_male", "standard_female"}


class ElevenLabsTTSAdapter(SpeechGenerator):
    """ElevenLabs text-to-speech with a pinned voice per IdentityKit.

    Voice consistency = the same ElevenLabs voice_id on every scene of every
    variation. Only use stock voices or voices you have cloned with the
    speaker's explicit consent per ElevenLabs' terms.

    Word timestamps are returned empty; the existing WhisperAdapter aligns
    words from the rendered audio downstream, exactly as with other TTS lanes.
    """

    def __init__(self, storage: StorageProvider):
        self.storage = storage
        self.api_key = settings.ELEVENLABS_API_KEY

    def _probe_duration(self, audio_bytes: bytes) -> float:
        ffprobe = settings.FFPROBE_PATH if os.path.exists(settings.FFPROBE_PATH) else "ffprobe"
        try:
            with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as tmp:
                tmp.write(audio_bytes)
                tmp_path = tmp.name
            res = subprocess.run(
                [ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", tmp_path],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=False,
            )
            os.unlink(tmp_path)
            return float(res.stdout.strip())
        except Exception:
            return len(audio_bytes) / 16000.0  # ~128kbps mp3 fallback estimate

    async def generate_speech(self, request: SpeechGenerationRequest) -> SpeechGenerationResponse:
        if not self.api_key:
            raise AdapterUnavailableError("ELEVENLABS_API_KEY is not configured.")

        start = time.time()
        voice_id = request.voice_profile_id
        if voice_id in _GENERIC_VOICE_IDS:
            voice_id = settings.ELEVENLABS_VOICE_ID

        body = {
            "text": request.text,
            "model_id": settings.ELEVENLABS_MODEL,
            "voice_settings": {"stability": 0.5, "similarity_boost": 0.75, "speed": request.speed_factor},
        }
        url = f"{ELEVENLABS_API_BASE}/text-to-speech/{voice_id}"

        try:
            async with httpx.AsyncClient(timeout=120.0) as client:
                res = await client.post(url, headers={"xi-api-key": self.api_key, "Content-Type": "application/json"}, json=body)
        except httpx.RequestError as exc:
            raise ExternalServiceError(f"Network error calling ElevenLabs API: {exc}")

        if res.status_code != 200:
            raise ExternalServiceError(f"ElevenLabs API returned {res.status_code}", details={"response": res.text[:2000]})

        audio_bytes = res.content
        duration = self._probe_duration(audio_bytes)

        storage_path = request.storage_path or f"elevenlabs/{uuid.uuid4()}.mp3"
        await store_bytes(self.storage, storage_path, audio_bytes, "audio/mpeg")

        return SpeechGenerationResponse(
            audio_url=storage_path,
            generation_id=str(uuid.uuid4()),
            duration_seconds=duration,
            word_timestamps=[],
            latency_seconds=time.time() - start,
        )
