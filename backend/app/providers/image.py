from abc import ABC, abstractmethod
from typing import List, Optional
from pydantic import BaseModel

class ImageGenerationRequest(BaseModel):
    prompt: str
    negative_prompt: str = ""
    aspect_ratio: str = "9:16"  # 9:16, 16:9, 1:1
    seed: int = -1
    num_inference_steps: int = 28
    guidance_scale: float = 3.5
    storage_path: Optional[str] = None
    reference_image_urls: List[str] = []  # IdentityKit master image(s) for character-consistent generation

class ImageGenerationResponse(BaseModel):
    image_url: str  # S3 URL of the generated image
    generation_id: str
    seed: int
    latency_seconds: float

class ImageGenerator(ABC):
    """Abstract interface defining operations for Text-to-Image AI generators."""

    @abstractmethod
    async def generate_image(self, request: ImageGenerationRequest) -> ImageGenerationResponse:
        """Synthesizes an image based on prompt descriptions.

        Args:
            request: Configuration request parameters.

        Returns:
            ImageGenerationResponse containing the saved asset URL and metadata.

        Raises:
            ProviderException: If inference fails or safety filters trigger.
        """
        pass
