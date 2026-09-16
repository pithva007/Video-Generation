from abc import ABC, abstractmethod
from typing import Optional
from pydantic import BaseModel

class VideoGenerationRequest(BaseModel):
    prompt: str
    negative_prompt: str = ""
    aspect_ratio: str = "9:16"
    duration_seconds: float = 3.0
    frame_rate: int = 24
    seed: int = -1
    storage_path: Optional[str] = None
    image_url: Optional[str] = None  # source frame for image-to-video / Ken Burns lanes
    scene_index: Optional[int] = None  # position in the timeline; lets motion adapters vary per scene
    variation_key: Optional[str] = None  # stable project/campaign variation identity for motion diversity

class VideoGenerationResponse(BaseModel):
    video_url: str  # S3 URL of the generated video segment
    generation_id: str
    seed: int
    duration_seconds: float
    latency_seconds: float

class VideoGenerator(ABC):
    """Abstract interface defining operations for Text-to-Video AI generators."""

    @abstractmethod
    async def generate_video(self, request: VideoGenerationRequest) -> VideoGenerationResponse:
        """Synthesizes a short video segment based on prompt descriptions.

        Args:
            request: Configuration request parameters.

        Returns:
            VideoGenerationResponse containing the saved asset URL and metadata.

        Raises:
            ProviderException: If inference fails or hardware execution timeout occurs.
        """
        pass
