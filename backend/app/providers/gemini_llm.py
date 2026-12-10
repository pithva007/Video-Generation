"""Google Gemini text LLM adapter (Task 4).

Implements LLMProvider against the Gemini generateContent API. Used as a
fallback behind Groq (see FallbackLLMProvider) so the multi-variation script
generator keeps working when Groq's 12k-TPM free tier 429s. Text and image
quotas are billed independently — a key whose IMAGE quota is zero may still
have text budget (verify per key; this machine's key currently has a zero
free-tier text quota too, which is exactly why the fallback CHAIN, not Gemini
alone, is the deliverable).
"""
import logging
import time

import httpx

from backend.app.core.config import settings
from backend.app.exceptions.custom_exceptions import ExternalServiceError
from backend.app.providers.llm import LLMCompletionRequest, LLMCompletionResponse, LLMProvider

logger = logging.getLogger(__name__)

# Use v1 API for stable models like gemini-1.5-flash
GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1"


class GeminiLLMProvider(LLMProvider):
    """Concrete LLMProvider for Gemini text generation via generateContent."""

    def __init__(self, api_key: str = settings.GEMINI_API_KEY, model_name: str = settings.GEMINI_TEXT_MODEL):
        self.api_key = api_key
        self.model_name = model_name

    async def complete(self, request: LLMCompletionRequest) -> LLMCompletionResponse:
        if not self.api_key:
            raise ExternalServiceError("GEMINI_API_KEY is not configured.")

        # Gemini has no separate system role; prepend it as a systemInstruction.
        body = {
            "contents": [{"role": "user", "parts": [{"text": request.user_prompt}]}],
            "generationConfig": {
                "temperature": request.temperature,
                "maxOutputTokens": request.max_tokens,
            },
        }
        if request.system_prompt:
            body["systemInstruction"] = {"parts": [{"text": request.system_prompt}]}
        if request.response_format == "json":
            body["generationConfig"]["response_mime_type"] = "application/json"
        if request.stop_sequences:
            body["generationConfig"]["stopSequences"] = request.stop_sequences

        url = f"{GEMINI_API_BASE}/models/{self.model_name}:generateContent"
        start = time.time()
        try:
            async with httpx.AsyncClient(timeout=60.0) as client:
                res = await client.post(
                    url,
                    headers={"x-goog-api-key": self.api_key, "Content-Type": "application/json"},
                    json=body,
                )
        except httpx.RequestError as exc:
            logger.error(f"Network request to Gemini failed: {exc}")
            raise ExternalServiceError(f"Network error calling Gemini API: {exc}")

        if res.status_code != 200:
            logger.error(f"Gemini API error: {res.status_code} - {res.text[:500]}")
            raise ExternalServiceError(
                message=f"Gemini API returned status {res.status_code}",
                details={"response": res.text[:2000]},
            )

        res_json = res.json()
        content = ""
        try:
            parts = res_json["candidates"][0]["content"]["parts"]
            content = "".join(p.get("text", "") for p in parts)
        except (KeyError, IndexError, TypeError):
            # A 200 with no text part means a safety block or an empty finish —
            # surface it so the fallback chain can move to the next provider.
            raise ExternalServiceError(
                "Gemini returned no text content (possible safety block or empty finish).",
                details={"response": str(res_json)[:1000]},
            )

        usage = res_json.get("usageMetadata", {})
        return LLMCompletionResponse(
            content=content,
            raw_response=res_json,
            prompt_tokens=usage.get("promptTokenCount", 0),
            completion_tokens=usage.get("candidatesTokenCount", 0),
            latency_seconds=round(time.time() - start, 3),
        )
