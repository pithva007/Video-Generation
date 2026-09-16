import time
import logging
from io import BytesIO
from typing import List, Optional
import httpx
from backend.app.providers.subtitle import SubtitleGenerator, SubtitleCompilationRequest, SubtitleCompilationResponse
from backend.app.providers.speech import WordTimestamp
from backend.app.providers.storage import StorageProvider
from backend.app.exceptions.custom_exceptions import ExternalServiceError, AdapterUnavailableError
from backend.app.core.config import settings

logger = logging.getLogger(__name__)

class WhisperAdapter(SubtitleGenerator):
    """Caption compiler with optional real forced alignment.

    The historical class name is retained for compatibility. It does not claim
    to run Whisper: supplied timestamps are compiled into SRT. For local TTS
    voices, ``CAPTION_ALIGNMENT_PROVIDER=elevenlabs`` calls a real forced-
    alignment endpoint before word-level captions are burned.
    """

    def __init__(self, storage: StorageProvider, model_size: str = "base"):
        self.storage = storage
        self.model_size = model_size

    def _format_srt_time(self, seconds: float) -> str:
        """Formats seconds into SRT timestamp format: HH:MM:SS,mmm"""
        hrs = int(seconds // 3600)
        mins = int((seconds % 3600) // 60)
        secs = int(seconds % 60)
        millis = int((seconds * 1000) % 1000)
        return f"{hrs:02d}:{mins:02d}:{secs:02d},{millis:03d}"

    def timestamps_to_srt(self, word_timestamps: List[WordTimestamp]) -> str:
        """Assembles list of WordTimestamp objects into a formatted SRT subtitle string.

        Words are grouped into phrase-shaped cues: a cue closes at sentence
        punctuation, or once it reaches a readable width — instead of a hard
        every-N-words split that chops phrases mid-thought.
        """
        if not word_timestamps:
            return "1\n00:00:00,000 --> 00:00:03,000\n[Music]\n"

        max_words = 7
        max_chars = 34

        chunks: List[List[WordTimestamp]] = []
        current: List[WordTimestamp] = []
        current_len = 0
        for w in word_timestamps:
            word = w.word.strip()
            if current and (current_len + 1 + len(word) > max_chars or len(current) >= max_words):
                chunks.append(current)
                current, current_len = [], 0
            current.append(w)
            current_len += (1 if current_len else 0) + len(word)
            if word and word[-1] in ".!?;:" and len(current) >= 3:
                chunks.append(current)
                current, current_len = [], 0
        if current:
            # Avoid a dangling one-word cue: merge it into the previous chunk
            if len(current) == 1 and chunks:
                chunks[-1].extend(current)
            else:
                chunks.append(current)

        lines = []
        for idx, chunk in enumerate(chunks, 1):
            start = chunk[0].start_time
            end = chunk[-1].end_time
            start_str = self._format_srt_time(start)
            end_str = self._format_srt_time(end)
            text = " ".join(w.word for w in chunk)
            lines.append(f"{idx}\n{start_str} --> {end_str}\n{text}\n")

        return "\n".join(lines)

    async def force_align_audio(self, audio_path_local: str, transcript: str) -> List[WordTimestamp]:
        """Return real word timings for an audio file and its known transcript.

        This is deliberately opt-in: users who choose a local/free TTS lane
        can keep basic captions, or configure a paid alignment service to get
        frame-accurate animated captions. Failed alignment never replaces a
        successful video render with a caption-only failure.
        """
        if settings.CAPTION_ALIGNMENT_PROVIDER != "elevenlabs":
            return []
        if not settings.ELEVENLABS_API_KEY:
            raise AdapterUnavailableError(
                "ELEVENLABS_API_KEY is required for CAPTION_ALIGNMENT_PROVIDER=elevenlabs."
            )

        try:
            with open(audio_path_local, "rb") as audio_file:
                async with httpx.AsyncClient(timeout=120.0) as client:
                    response = await client.post(
                        "https://api.elevenlabs.io/v1/forced-alignment",
                        headers={"xi-api-key": settings.ELEVENLABS_API_KEY},
                        data={"text": transcript},
                        files={"file": ("voice.wav", audio_file, "audio/wav")},
                    )
        except OSError as exc:
            raise ExternalServiceError(f"Unable to read audio for forced alignment: {exc}")
        except httpx.RequestError as exc:
            raise ExternalServiceError(f"Forced alignment request failed: {exc}")

        if response.status_code != 200:
            raise ExternalServiceError(
                f"Forced alignment returned {response.status_code}",
                details={"response": response.text[:2000]},
            )

        try:
            words = response.json().get("words", [])
            return [
                WordTimestamp(
                    word=item["text"],
                    start_time=float(item["start"]),
                    end_time=float(item["end"]),
                )
                for item in words
                if item.get("text") and item.get("start") is not None and item.get("end") is not None
            ]
        except (TypeError, ValueError, KeyError) as exc:
            raise ExternalServiceError(f"Forced alignment returned malformed word timings: {exc}")

    async def compile_subtitles(self, request: SubtitleCompilationRequest) -> SubtitleCompilationResponse:
        """Formats word timestamps into SRT and uploads it immediately to the storage provider."""
        start_time = time.time()
        try:
            srt_content = self.timestamps_to_srt(request.word_timestamps)
            
            # Upload immediately to StorageProvider
            # If no storage_path is passed, generate a default one
            storage_path = f"test/subtitles/subtitles_{int(time.time())}.srt"
            buffer = BytesIO(srt_content.encode("utf-8"))
            uploaded_url = await self.storage.upload(storage_path, buffer, "text/plain")

            return SubtitleCompilationResponse(
                subtitle_url=uploaded_url,
                latency_seconds=round(time.time() - start_time, 3)
            )
        except Exception as e:
            logger.error(f"Failed compiling subtitles in WhisperAdapter: {e}")
            raise ExternalServiceError(f"Whisper compilation failed: {str(e)}")

    async def transcribe_audio_to_srt_url(
        self, 
        audio_path_local: str, 
        word_timestamps: List[WordTimestamp], 
        storage_path: str
    ) -> str:
        """Compile supplied, already-aligned words into SRT and upload it.

        ``audio_path_local`` remains part of the contract for a future local
        ASR adapter and documents that this SRT belongs to that rendered audio.
        """
        try:
            # Generate SRT contents from the synchronized word timestamps
            srt_content = self.timestamps_to_srt(word_timestamps)
            
            # Save and upload directly
            buffer = BytesIO(srt_content.encode("utf-8"))
            uploaded_url = await self.storage.upload(storage_path, buffer, "text/plain")
            return uploaded_url
        except Exception as e:
            logger.error(f"Whisper audio transcription failed: {e}")
            raise ExternalServiceError(f"Whisper audio transcription failed: {str(e)}")
