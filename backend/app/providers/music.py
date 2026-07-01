from abc import ABC, abstractmethod
from typing import Optional
from pydantic import BaseModel

class MusicGenerationRequest(BaseModel):
    prompt: str
    duration_seconds: float
    tempo_bpm: int = 120
    storage_path: Optional[str] = None

class MusicGenerationResponse(BaseModel):
    audio_url: str  # S3 URL of the synthesized audio track (MP3/WAV)
    generation_id: str
    duration_seconds: float
    latency_seconds: float

class MusicGenerator(ABC):
    """Abstract interface defining AI audio/music synthesis operations."""

    @abstractmethod
    async def generate_music(self, request: MusicGenerationRequest) -> MusicGenerationResponse:
        """Synthesizes high-fidelity backing tracks.

        Args:
            request: Configuration request parameters.

        Returns:
            MusicGenerationResponse containing track audio URI.

        Raises:
            ProviderException: If synthesis service encounters resource exhaustions.
        """
        pass
