"""Ordered LLM fallback chain (Task 4).

Wraps several LLMProviders and tries them in order, advancing to the next on
quota/rate-limit/5xx/network failures. This is what keeps the multi-variation
script generator producing REAL distinct hooks when Groq's free tier 429s
(its variation prompt alone is ~8.7k tokens against a 12k-TPM limit) instead
of collapsing to the single "fallback" variation.
"""
import logging
from typing import List, Optional, Tuple

from backend.app.exceptions.custom_exceptions import ExternalServiceError
from backend.app.providers.llm import LLMCompletionRequest, LLMCompletionResponse, LLMProvider

logger = logging.getLogger(__name__)


class FallbackLLMProvider(LLMProvider):
    """Tries an ordered list of (name, provider) pairs, failing over on error.

    The first provider that returns a completion wins; its name is logged so
    ledgers/telemetry can see who served the call. Only when EVERY provider
    fails does the chain raise — the last error is preserved.
    """

    def __init__(self, providers: List[Tuple[str, LLMProvider]]):
        if not providers:
            raise ValueError("FallbackLLMProvider requires at least one provider.")
        self.providers = providers

    async def complete(self, request: LLMCompletionRequest) -> LLMCompletionResponse:
        last_error: Optional[Exception] = None
        for name, provider in self.providers:
            try:
                res = await provider.complete(request)
                logger.info(f"LLM call served by '{name}'.")
                return res
            except ExternalServiceError as exc:
                logger.warning(f"LLM provider '{name}' failed ({exc}); trying next in chain.")
                last_error = exc
                continue
            except Exception as exc:  # noqa: BLE001 — unknown provider bug shouldn't kill the chain
                logger.warning(f"LLM provider '{name}' raised unexpectedly ({exc}); trying next in chain.")
                last_error = exc
                continue

        raise ExternalServiceError(
            f"All LLM providers in the fallback chain failed. Last error: {last_error}"
        )


def build_llm_chain() -> LLMProvider:
    """Constructs the configured LLM chain from LLM_PROVIDER_ORDER.

    Each named provider is included only when instantiable/keyed; unknown
    names are skipped with a warning. Falls back to a bare Groq provider if
    the order resolves to nothing (preserves legacy behavior).
    """
    from backend.app.core.config import settings
    from backend.app.providers.groq_llm import GroqLLMProvider

    order = [p.strip().lower() for p in (settings.LLM_PROVIDER_ORDER or "groq").split(",") if p.strip()]
    chain: List[Tuple[str, LLMProvider]] = []
    for name in order:
        if name == "groq":
            chain.append(("groq", GroqLLMProvider()))
        elif name == "gemini":
            if settings.GEMINI_API_KEY:
                from backend.app.providers.gemini_llm import GeminiLLMProvider
                chain.append(("gemini", GeminiLLMProvider()))
            else:
                logger.info("LLM chain: skipping 'gemini' (GEMINI_API_KEY unset).")
        elif name == "anthropic":
            if settings.ANTHROPIC_API_KEY:
                from backend.app.providers.anthropic_llm import AnthropicLLMProvider
                chain.append(("anthropic", AnthropicLLMProvider()))
            else:
                logger.info("LLM chain: skipping 'anthropic' (ANTHROPIC_API_KEY unset).")
        else:
            logger.warning(f"LLM chain: unknown provider '{name}' in LLM_PROVIDER_ORDER; skipping.")

    if not chain:
        logger.warning("LLM_PROVIDER_ORDER resolved to no providers; defaulting to Groq only.")
        return GroqLLMProvider()
    if len(chain) == 1:
        return chain[0][1]  # no wrapper needed for a single provider
    return FallbackLLMProvider(chain)
