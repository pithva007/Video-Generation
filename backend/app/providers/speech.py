from abc import ABC, abstractmethod
from typing import List, Optional
from pydantic import BaseModel

class WordTimestamp(BaseModel):
    word: str
    start_time: float
    end_time: float

class SpeechGenerationRequest(BaseModel):
    text: str
    voice_profile_id: str
    speed_factor: float = 1.0
    storage_path: Optional[str] = None

class SpeechGenerationResponse(BaseModel):
    audio_url: str  # S3 URL of the generated audio (WAV/MP3)
    generation_id: str
    duration_seconds: float
    word_timestamps: List[WordTimestamp]
    latency_seconds: float

class SpeechGenerator(ABC):
    """Abstract interface defining Text-to-Speech (TTS) operations."""

    @abstractmethod
    async def generate_speech(self, request: SpeechGenerationRequest) -> SpeechGenerationResponse:
        """Synthesizes human speech from script text.

        Args:
            request: Configuration request parameters.

        Returns:
            SpeechGenerationResponse containing output audio URI and word alignments.

        Raises:
            ProviderException: If voice model fails or inputs exceed text boundaries.
        """
        pass
