import time
import logging
from io import BytesIO
from typing import List, Optional
from backend.app.providers.subtitle import SubtitleGenerator, SubtitleCompilationRequest, SubtitleCompilationResponse
from backend.app.providers.speech import WordTimestamp
from backend.app.providers.storage import StorageProvider
from backend.app.exceptions.custom_exceptions import ExternalServiceError, AdapterUnavailableError
from backend.app.core.config import settings

logger = logging.getLogger(__name__)

class WhisperAdapter(SubtitleGenerator):
    """Concrete SubtitleGenerator adapter using Whisper/word-timestamps to format and save SRT subtitles."""
    
    _model_cache = None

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

    async def compile_subtitles(self, request: SubtitleCompilationRequest) -> SubtitleCompilationResponse:
        """Formats word timestamps into SRT and uploads it immediately to the storage provider."""
        # Lazy model loading mock or configure
        if WhisperAdapter._model_cache is None:
            logger.info(f"Lazily loading Whisper model ({self.model_size}) into worker memory...")
            WhisperAdapter._model_cache = f"whisper_{self.model_size}_weights"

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
        """Simulates transcribing the final mixed audio track using Whisper and returns the uploaded SRT URL."""
        if WhisperAdapter._model_cache is None:
            logger.info(f"Lazily loading Whisper model ({self.model_size}) into worker memory...")
            WhisperAdapter._model_cache = f"whisper_{self.model_size}_weights"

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
