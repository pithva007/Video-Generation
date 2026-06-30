from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional
from pydantic import BaseModel

class LLMCompletionRequest(BaseModel):
    system_prompt: str
    user_prompt: str
    temperature: float = 0.7
    max_tokens: int = 2048
    response_format: Optional[str] = "json"  # json, text
    stop_sequences: Optional[List[str]] = None

class LLMCompletionResponse(BaseModel):
    content: str
    raw_response: Dict[str, Any]
    prompt_tokens: int
    completion_tokens: int
    latency_seconds: float

class LLMProvider(ABC):
    """Abstract interface defining operations for Large Language Models (LLM) providers."""

    @abstractmethod
    async def complete(self, request: LLMCompletionRequest) -> LLMCompletionResponse:
        """Sends a prompt to the LLM and returns the structured completion.

        Args:
            request: The parameterized LLM completion configuration request.

        Returns:
            An LLMCompletionResponse containing completed text, token metrics, and metadata.

        Raises:
            ProviderException: If communication or model inference fails.
        """
        pass
