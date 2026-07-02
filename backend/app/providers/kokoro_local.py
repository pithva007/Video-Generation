import os
import time
import logging
import asyncio
from io import BytesIO
from typing import Optional
from backend.app.providers.speech import SpeechGenerator, SpeechGenerationRequest, SpeechGenerationResponse, WordTimestamp
from backend.app.providers.storage import StorageProvider
from backend.app.exceptions.custom_exceptions import AdapterUnavailableError, ExternalServiceError
from backend.app.core.config import settings

logger = logging.getLogger(__name__)

_DEFAULT_VOICE = "af_sarah"
_DEFAULT_MODEL_PATH = "/workspace/models/kokoro/kokoro-v1.0.int8.onnx"
_DEFAULT_VOICES_PATH = "/workspace/models/kokoro/voices-v1.0.bin"


class KokoroLocalProvider(SpeechGenerator):
    """Concrete SpeechGenerator adapter running Kokoro-82M fully locally via
    onnxruntime (CPU-only) — no network call, no cost, ever. Model weights are
    baked into the worker image at build time (see docker/Dockerfile.worker)."""

    # Lazily-loaded, process-wide singleton — the ONNX session is expensive to
    # construct and safe to reuse across requests within one worker process.
    _kokoro_instance = None

    def __init__(
        self,
        storage: StorageProvider,
        model_path: str = _DEFAULT_MODEL_PATH,
        voices_path: str = _DEFAULT_VOICES_PATH,
    ):
        self.storage = storage
        self.model_path = model_path
        self.voices_path = voices_path

    def _load_kokoro(self):
        if KokoroLocalProvider._kokoro_instance is None:
            if not os.path.exists(self.model_path) or not os.path.exists(self.voices_path):
                raise AdapterUnavailableError(
                    f"Kokoro model files not found at {self.model_path} / {self.voices_path}."
                )
            from kokoro_onnx import Kokoro
            logger.info("Loading Kokoro-82M ONNX model into worker memory...")
            KokoroLocalProvider._kokoro_instance = Kokoro(self.model_path, self.voices_path)
        return KokoroLocalProvider._kokoro_instance

    async def generate_speech(self, request: SpeechGenerationRequest) -> SpeechGenerationResponse:
        start_time = time.time()

        try:
            kokoro = await asyncio.to_thread(self._load_kokoro)

            samples, sample_rate = await asyncio.to_thread(
                kokoro.create,
                request.text,
                voice=_DEFAULT_VOICE,
                speed=request.speed_factor or 1.0,
                lang="en-us",
            )

            duration = len(samples) / float(sample_rate)

            import soundfile as sf
            buf = BytesIO()
            sf.write(buf, samples, sample_rate, format="WAV")
            audio_bytes = buf.getvalue()

            latency = time.time() - start_time

            # Kokoro does not return word-level timestamps; distribute evenly
            # across the real (measured, not estimated) audio duration.
            words = request.text.split()
            word_timestamps = []
            if words:
                per_word = duration / len(words)
                for i, w in enumerate(words):
                    word_timestamps.append(WordTimestamp(
                        word=w,
                        start_time=round(i * per_word, 3),
                        end_time=round((i + 1) * per_word, 3),
                    ))

            storage_path = request.storage_path or f"test/kokoro_generations/audio_{int(time.time())}.wav"
            uploaded_url = await self.storage.upload(storage_path, BytesIO(audio_bytes), "audio/wav")

            return SpeechGenerationResponse(
                audio_url=uploaded_url,
                generation_id=f"gen_kokoro_{int(time.time())}",
                duration_seconds=round(duration, 3),
                word_timestamps=word_timestamps,
                latency_seconds=round(latency, 3)
            )

        except AdapterUnavailableError:
            raise
        except Exception as e:
            logger.error(f"Unhandled error in KokoroLocalProvider: {e}")
            raise ExternalServiceError(f"Kokoro local generation failed: {str(e)}")
