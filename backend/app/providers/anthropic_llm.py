import time
import logging
from typing import Any, Dict
import httpx
from backend.app.providers.llm import LLMProvider, LLMCompletionRequest, LLMCompletionResponse
from backend.app.exceptions.custom_exceptions import ExternalServiceError
from backend.app.core.config import settings

logger = logging.getLogger(__name__)

class AnthropicLLMProvider(LLMProvider):
    """Concrete LLM Provider connecting to Anthropic's Claude messages API."""

    def __init__(self, api_key: str = settings.ANTHROPIC_API_KEY, model_name: str = "claude-3-5-sonnet-20240620"):
        self.api_key = api_key
        self.model_name = model_name
        self.api_url = "https://api.anthropic.com/v1/messages"

    async def complete(self, request: LLMCompletionRequest) -> LLMCompletionResponse:
        if not self.api_key:
            # Fallback for testing environments when keys are not seeded
            logger.warning("Anthropic API Key not set. Returning stub mock response.")
            return LLMCompletionResponse(
                content='{"queries": ["Mock search query"], "focus_points": ["Mock focus"], "facts": [], "keywords": ["mock"]}',
                raw_response={"mock": True},
                prompt_tokens=10,
                completion_tokens=10,
                latency_seconds=0.1
            )

        headers = {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }

        # Build message payload
        data = {
            "model": self.model_name,
            "max_tokens": request.max_tokens,
            "temperature": request.temperature,
            "system": request.system_prompt,
            "messages": [
                {"role": "user", "content": request.user_prompt}
            ]
        }

        start_time = time.time()
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(self.api_url, headers=headers, json=data)
                
            latency = time.time() - start_time
            
            if response.status_code != 200:
                logger.error(f"Anthropic API error: {response.status_code} - {response.text}")
                raise ExternalServiceError(
                    message=f"Anthropic API returned status {response.status_code}",
                    details={"response": response.text}
                )

            res_json = response.json()
            content = ""
            for item in res_json.get("content", []):
                if item.get("type") == "text":
                    content += item.get("text", "")

            usage = res_json.get("usage", {})
            prompt_tokens = usage.get("input_tokens", 0)
            completion_tokens = usage.get("output_tokens", 0)

            return LLMCompletionResponse(
                content=content,
                raw_response=res_json,
                prompt_tokens=prompt_tokens,
                completion_tokens=completion_tokens,
                latency_seconds=round(latency, 3)
            )

        except httpx.RequestError as exc:
            logger.error(f"Network request to Anthropic failed: {exc}")
            raise ExternalServiceError(
                message=f"Network error calling Anthropic API: {str(exc)}"
            )
