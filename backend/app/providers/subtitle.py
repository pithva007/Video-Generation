from abc import ABC, abstractmethod
from typing import List
from pydantic import BaseModel
from backend.app.providers.speech import WordTimestamp

class SubtitleStyle(BaseModel):
    font_family: str = "Impact"
    font_size: int = 24
    primary_color: str = "&H00FFFFFF"  # ASS format colors (Hex ABGR)
    stroke_color: str = "&H00000000"
    stroke_width: float = 2.0
    highlight_color: str = "&H0000FFFF"  # Highlight color for current word

class SubtitleCompilationRequest(BaseModel):
    word_timestamps: List[WordTimestamp]
    style: SubtitleStyle

class SubtitleCompilationResponse(BaseModel):
    subtitle_url: str  # S3 URL of the compiled subtitle asset (.ass / .srt)
    latency_seconds: float

class SubtitleGenerator(ABC):
    """Abstract interface defining operations for compiling dynamic caption tracks."""

    @abstractmethod
    async def compile_subtitles(self, request: SubtitleCompilationRequest) -> SubtitleCompilationResponse:
        """Transforms word sequences with timestamps into dynamic styled subtitle streams.

        Args:
            request: Configuration request parameters.

        Returns:
            SubtitleCompilationResponse detailing path to the generated ASS/SRT file.

        Raises:
            ProviderException: If compiler fails formatting constraints.
        """
        pass
