import time
import logging
import json
from backend.app.providers.llm import LLMProvider, LLMCompletionRequest, LLMCompletionResponse
from backend.app.exceptions.custom_exceptions import ExternalServiceError
from backend.app.core.config import settings

logger = logging.getLogger(__name__)


class GroqLLMProvider(LLMProvider):
    """Concrete LLM Provider connecting to Groq's OpenAI-compatible chat completions API."""

    def __init__(self, api_key: str = settings.GROQ_API_KEY, model_name: str = settings.GROQ_MODEL):
        self.api_key = api_key
        self.model_name = model_name
        self.api_url = "https://api.groq.com/openai/v1/chat/completions"

    async def complete(self, request: LLMCompletionRequest) -> LLMCompletionResponse:
        import httpx
        from backend.app.services.circuit_breaker import CircuitBreaker
        breaker = CircuitBreaker()

        async def _execute() -> LLMCompletionResponse:
            if not self.api_key:
                # Fallback for testing environments when keys are not seeded
                logger.warning("Groq API Key not set. Returning stub mock response.")

                prompt_str = (request.user_prompt or "") + (request.system_prompt or "")
                if "visual_prompt" in prompt_str or "camera_notes" in prompt_str or "scene_prompt.md" in prompt_str:
                    content = '{"visual_prompt": "cinematic visual details", "camera_notes": "smooth panning", "style_notes": "cinematic lighting", "linked_artifact_ids": []}'
                elif "scenes" in prompt_str or "breakdown" in prompt_str or "planner_prompt.md" in prompt_str:
                    content = '{"scenes": [{"scene_index": 0, "scene_type": "hook", "script_excerpt": "Test excerpt", "narration_text": "Script narration contents...", "visual_description": "A beautiful cinematic visual.", "duration_seconds": 15.0, "subtitle_overlay": "Overlay text"}]}'
                else:
                    content = '{"queries": ["Mock search query"], "focus_points": ["Mock focus"], "facts": [], "keywords": ["mock"]}'

                return LLMCompletionResponse(
                    content=content,
                    raw_response={"mock": True},
                    prompt_tokens=10,
                    completion_tokens=10,
                    latency_seconds=0.1
                )

            headers = {
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            }

            system_prompt = request.system_prompt or ""
            # Groq's JSON mode (response_format=json_object) hard-rejects (400)
            # any request whose messages don't contain the literal word "json".
            # Some prompts (e.g. keyword extraction) don't, so guarantee it.
            if request.response_format == "json" and "json" not in (
                system_prompt + (request.user_prompt or "")
            ).lower():
                system_prompt = (system_prompt + "\nRespond with a single valid JSON object.").strip()

            data = {
                "model": self.model_name,
                "max_tokens": request.max_tokens,
                "temperature": request.temperature,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": request.user_prompt},
                ],
            }
            if request.response_format == "json":
                data["response_format"] = {"type": "json_object"}
            if request.stop_sequences:
                data["stop"] = request.stop_sequences

            start_time = time.time()
            try:
                async with httpx.AsyncClient(timeout=60.0) as client:
                    response = await client.post(self.api_url, headers=headers, json=data)

                latency = time.time() - start_time

                if response.status_code != 200:
                    logger.error(f"Groq API error: {response.status_code} - {response.text}")
                    raise ExternalServiceError(
                        message=f"Groq API returned status {response.status_code}",
                        details={"response": response.text}
                    )

                res_json = response.json()
                choices = res_json.get("choices", [])
                content = ""
                if choices:
                    content = choices[0].get("message", {}).get("content", "") or ""

                usage = res_json.get("usage", {})
                prompt_tokens = usage.get("prompt_tokens", 0)
                completion_tokens = usage.get("completion_tokens", 0)

                return LLMCompletionResponse(
                    content=content,
                    raw_response=res_json,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=completion_tokens,
                    latency_seconds=round(latency, 3)
                )

            except httpx.RequestError as exc:
                logger.error(f"Network request to Groq failed: {exc}")
                raise ExternalServiceError(
                    message=f"Network error calling Groq API: {str(exc)}"
                )

        return await breaker.call("groq", _execute)
