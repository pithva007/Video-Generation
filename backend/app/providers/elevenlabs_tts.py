import base64
import logging
import time
import uuid
from typing import Any, Dict, List

import httpx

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

ELEVENLABS_API_BASE = "https://api.elevenlabs.io/v1"
_GENERIC_VOICE_IDS = {"", "default", "standard_male", "standard_female"}


def fold_characters_to_words(
    characters: List[str],
    starts: List[float],
    ends: List[float],
) -> List[WordTimestamp]:
    """Folds ElevenLabs' character-level alignment into word timestamps.

    ElevenLabs reports timing per *character*, but captions are rendered per word,
    so the character runs between whitespace get collapsed. A word's start is the
    start of its first character and its end is the end of its last — punctuation
    stays attached to the word it trails, which is what reads correctly on screen.

    Args:
        characters: Per-character text from the alignment block.
        starts: Per-character start times, parallel to `characters`.
        ends: Per-character end times, parallel to `characters`.

    Returns:
        Word-level timestamps in order. Empty if the alignment is unusable.
    """
    if not characters or len(characters) != len(starts) or len(characters) != len(ends):
        return []

    words: List[WordTimestamp] = []
    current = ""
    word_start = 0.0
    last_end = 0.0

    for char, start, end in zip(characters, starts, ends):
        if char.isspace():
            if current:
                words.append(WordTimestamp(word=current, start_time=word_start, end_time=last_end))
                current = ""
            continue

        if not current:
            word_start = start
        current += char
        last_end = end

    if current:
        words.append(WordTimestamp(word=current, start_time=word_start, end_time=last_end))

    return words


class ElevenLabsTTSAdapter(SpeechGenerator):
    """ElevenLabs text-to-speech with a pinned voice per IdentityKit.

    Voice consistency = the same ElevenLabs voice_id on every scene of every
    variation. Only use stock voices, or voices you have cloned with the speaker's
    explicit consent, per ElevenLabs' terms.

    Uses the /with-timestamps endpoint so the synthesizer hands back its own
    character alignment. That matters beyond convenience: the alternative is
    transcribing the audio we *just generated* with Whisper to guess back the word
    timings, which costs a CPU-bound ASR pass per scene and is strictly less
    accurate — the synthesizer knows where it put each word, an ASR model can only
    infer it. The timings come free with the audio in the same call.
    """

    def __init__(self, storage: StorageProvider):
        self.storage = storage
        self.api_key = settings.ELEVENLABS_API_KEY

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
        url = f"{ELEVENLABS_API_BASE}/text-to-speech/{voice_id}/with-timestamps"

        try:
            async with httpx.AsyncClient(timeout=120.0) as client:
                res = await client.post(
                    url,
                    headers={"xi-api-key": self.api_key, "Content-Type": "application/json"},
                    json=body,
                )
        except httpx.RequestError as exc:
            raise ExternalServiceError(f"Network error calling ElevenLabs API: {exc}")

        if res.status_code != 200:
            raise ExternalServiceError(
                f"ElevenLabs API returned {res.status_code}", details={"response": res.text[:2000]}
            )

        try:
            payload: Dict[str, Any] = res.json()
            audio_bytes = base64.b64decode(payload["audio_base64"])
        except (ValueError, KeyError) as exc:
            raise ExternalServiceError(f"ElevenLabs returned a malformed with-timestamps payload: {exc}")

        # `normalized_alignment` aligns against ElevenLabs' normalized text ("$5" spoken
        # as "five dollars"), which no longer matches the script we caption from. Align
        # to the original text so the burned-in words match the narration verbatim.
        alignment = payload.get("alignment") or {}
        word_timestamps = fold_characters_to_words(
            alignment.get("characters", []),
            alignment.get("character_start_times_seconds", []),
            alignment.get("character_end_times_seconds", []),
        )

        if word_timestamps:
            # The last word's end IS the audio length — no ffprobe subprocess needed.
            duration = word_timestamps[-1].end_time
        else:
            # Alignment can come back null. Downstream still needs a duration to cut
            # the scene to, and WhisperAdapter remains the fallback for the captions.
            logger.warning(
                "elevenlabs: no usable alignment returned; falling back to Whisper for word timings"
            )
            duration = len(audio_bytes) / 16000.0  # ~128kbps mp3 estimate

        storage_path = request.storage_path or f"elevenlabs/{uuid.uuid4()}.mp3"
        await store_bytes(self.storage, storage_path, audio_bytes, "audio/mpeg")

        return SpeechGenerationResponse(
            audio_url=storage_path,
            generation_id=str(uuid.uuid4()),
            duration_seconds=duration,
            word_timestamps=word_timestamps,
            latency_seconds=time.time() - start,
        )
