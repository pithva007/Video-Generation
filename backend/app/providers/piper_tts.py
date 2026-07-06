"""Piper TTS adapter (Task 6, optional alternative voice).

Runs the piper-tts neural TTS fully locally and free, like Kokoro. NOTE:
Kokoro (kokoro_local) remains the default/recommended free voice for this
platform — Piper is offered only as an alternative for users who prefer its
voices or need a language Kokoro doesn't cover. Do not switch the default to
Piper.

Enable with TTS_PROVIDER=piper. The voice model (.onnx + .onnx.json) is
resolved from PIPER_VOICE_PATH or cached under MODEL_CACHE_DIR/piper; if
absent the adapter raises AdapterUnavailableError so the caller keeps Kokoro
as the working lane.
"""
import asyncio
import glob
import logging
import os
import time
import uuid
import wave
from io import BytesIO

from backend.app.core.config import settings
from backend.app.exceptions.custom_exceptions import AdapterUnavailableError, ExternalServiceError
from backend.app.providers.speech import (
    SpeechGenerationRequest,
    SpeechGenerationResponse,
    SpeechGenerator,
    WordTimestamp,
)
from backend.app.providers.storage import StorageProvider, store_bytes

logger = logging.getLogger(__name__)


class PiperTTSProvider(SpeechGenerator):
    """Local, CPU-only neural TTS via piper-tts. Free, no network, no key."""

    _voice_instance = None  # process-wide singleton; model load is expensive

    def __init__(self, storage: StorageProvider, voice_path: str = ""):
        self.storage = storage
        self.voice_path = voice_path or self._resolve_voice_path()

    def _resolve_voice_path(self) -> str:
        explicit = getattr(settings, "PIPER_VOICE_PATH", "") or ""
        if explicit:
            return explicit
        cache = os.path.join(settings.MODEL_CACHE_DIR, "piper")
        found = sorted(glob.glob(os.path.join(cache, "*.onnx")))
        return found[0] if found else ""

    def _load_voice(self):
        if PiperTTSProvider._voice_instance is None:
            if not self.voice_path or not os.path.exists(self.voice_path):
                raise AdapterUnavailableError(
                    f"Piper voice model not found (PIPER_VOICE_PATH / {settings.MODEL_CACHE_DIR}/piper)."
                )
            try:
                from piper.voice import PiperVoice
            except ImportError as exc:
                raise AdapterUnavailableError(f"piper-tts is not installed: {exc}")
            logger.info(f"Loading Piper voice model into worker memory: {self.voice_path}")
            PiperTTSProvider._voice_instance = PiperVoice.load(self.voice_path)
        return PiperTTSProvider._voice_instance

    def _synthesize_sync(self, text: str) -> bytes:
        voice = self._load_voice()
        buf = BytesIO()
        with wave.open(buf, "wb") as wav_file:
            voice.synthesize(text, wav_file)
        return buf.getvalue()

    @staticmethod
    def _wav_duration(wav_bytes: bytes) -> float:
        with wave.open(BytesIO(wav_bytes), "rb") as w:
            frames, rate = w.getnframes(), w.getframerate()
            return frames / float(rate) if rate else 0.0

    async def generate_speech(self, request: SpeechGenerationRequest) -> SpeechGenerationResponse:
        start = time.time()
        try:
            audio_bytes = await asyncio.to_thread(self._synthesize_sync, request.text)
        except AdapterUnavailableError:
            raise
        except Exception as exc:
            logger.error(f"Piper synthesis failed: {exc}")
            raise ExternalServiceError(f"Piper TTS generation failed: {exc}")

        duration = self._wav_duration(audio_bytes)

        # Piper returns no word alignments; distribute evenly across the real
        # measured duration (Whisper re-aligns downstream, as with Kokoro).
        words = request.text.split()
        word_timestamps = []
        if words and duration > 0:
            per_word = duration / len(words)
            word_timestamps = [
                WordTimestamp(word=w, start_time=round(i * per_word, 3), end_time=round((i + 1) * per_word, 3))
                for i, w in enumerate(words)
            ]

        storage_path = request.storage_path or f"piper/{uuid.uuid4()}.wav"
        uploaded = await store_bytes(self.storage, storage_path, audio_bytes, "audio/wav")

        return SpeechGenerationResponse(
            audio_url=uploaded,
            generation_id=f"gen_piper_{int(time.time())}",
            duration_seconds=round(duration, 3),
            word_timestamps=word_timestamps,
            latency_seconds=round(time.time() - start, 3),
        )
