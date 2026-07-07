"""Task 4 units: Gemini text adapter + the ordered LLM fallback chain."""
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest

from backend.app.core.config import settings
from backend.app.exceptions.custom_exceptions import ExternalServiceError
from backend.app.providers.fallback_llm import FallbackLLMProvider, build_llm_chain
from backend.app.providers.gemini_llm import GeminiLLMProvider
from backend.app.providers.groq_llm import GroqLLMProvider
from backend.app.providers.llm import LLMCompletionRequest, LLMCompletionResponse


def _request(**overrides):
    defaults = dict(system_prompt="You are a scriptwriter.", user_prompt="Write 3 hooks about bees.",
                    temperature=0.9, max_tokens=2048, response_format="json")
    defaults.update(overrides)
    return LLMCompletionRequest(**defaults)


def _gemini_ok(text='[{"hook_label":"curiosity_gap"}]', prompt_tokens=120, completion_tokens=60):
    return MagicMock(
        status_code=200,
        text="ok",
        json=MagicMock(return_value={
            "candidates": [{"content": {"parts": [{"text": text}]}}],
            "usageMetadata": {"promptTokenCount": prompt_tokens, "candidatesTokenCount": completion_tokens},
        }),
    )


def _reply(content):
    return LLMCompletionResponse(content=content, raw_response={}, prompt_tokens=1, completion_tokens=1, latency_seconds=0.1)


# --------------------------------------------------------------------------
# Gemini adapter
# --------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_gemini_requires_key():
    with pytest.raises(ExternalServiceError, match="not configured"):
        await GeminiLLMProvider(api_key=None).complete(_request())


@pytest.mark.asyncio
async def test_gemini_success_maps_content_and_usage():
    provider = GeminiLLMProvider(api_key="gk", model_name="gemini-2.0-flash")
    with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=_gemini_ok())) as mock_post:
        res = await provider.complete(_request())

    assert res.content == '[{"hook_label":"curiosity_gap"}]'
    assert res.prompt_tokens == 120 and res.completion_tokens == 60
    url = mock_post.await_args.args[0]
    assert url.endswith("/models/gemini-2.0-flash:generateContent")
    headers = mock_post.await_args.kwargs["headers"]
    assert headers["x-goog-api-key"] == "gk"  # header auth, verified live
    body = mock_post.await_args.kwargs["json"]
    # system prompt becomes systemInstruction; json mode sets response_mime_type
    assert body["systemInstruction"]["parts"][0]["text"] == "You are a scriptwriter."
    assert body["generationConfig"]["response_mime_type"] == "application/json"
    assert body["generationConfig"]["maxOutputTokens"] == 2048


@pytest.mark.asyncio
async def test_gemini_text_mode_omits_json_mime():
    provider = GeminiLLMProvider(api_key="gk")
    with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=_gemini_ok(text="plain"))) as mock_post:
        res = await provider.complete(_request(response_format="text"))
    assert res.content == "plain"
    assert "response_mime_type" not in mock_post.await_args.kwargs["json"]["generationConfig"]


@pytest.mark.asyncio
async def test_gemini_429_and_safety_block_and_network_raise():
    provider = GeminiLLMProvider(api_key="gk")
    quota = MagicMock(status_code=429, text="limit: 0")
    with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=quota)):
        with pytest.raises(ExternalServiceError, match="429"):
            await provider.complete(_request())

    # 200 but no text part → safety block shape
    blocked = MagicMock(status_code=200, text="", json=MagicMock(return_value={"candidates": [{}]}))
    with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=blocked)):
        with pytest.raises(ExternalServiceError, match="no text content"):
            await provider.complete(_request())

    with patch("httpx.AsyncClient.post", new=AsyncMock(side_effect=httpx.ConnectError("net"))):
        with pytest.raises(ExternalServiceError, match="Network error"):
            await provider.complete(_request())


# --------------------------------------------------------------------------
# fallback chain
# --------------------------------------------------------------------------

def test_fallback_requires_providers():
    with pytest.raises(ValueError):
        FallbackLLMProvider([])


@pytest.mark.asyncio
async def test_fallback_returns_first_success_without_calling_rest():
    p1, p2 = MagicMock(), MagicMock()
    p1.complete = AsyncMock(return_value=_reply("from groq"))
    p2.complete = AsyncMock(return_value=_reply("from gemini"))
    chain = FallbackLLMProvider([("groq", p1), ("gemini", p2)])
    res = await chain.complete(_request())
    assert res.content == "from groq"
    p2.complete.assert_not_awaited()


@pytest.mark.asyncio
async def test_fallback_advances_past_429_to_next_provider():
    groq, gemini = MagicMock(), MagicMock()
    groq.complete = AsyncMock(side_effect=ExternalServiceError("Groq API returned status 429"))
    gemini.complete = AsyncMock(return_value=_reply("gemini saved it"))
    chain = FallbackLLMProvider([("groq", groq), ("gemini", gemini)])
    res = await chain.complete(_request())
    assert res.content == "gemini saved it"
    groq.complete.assert_awaited_once()
    gemini.complete.assert_awaited_once()


@pytest.mark.asyncio
async def test_fallback_tolerates_unexpected_provider_error():
    bad, good = MagicMock(), MagicMock()
    bad.complete = AsyncMock(side_effect=RuntimeError("provider bug"))
    good.complete = AsyncMock(return_value=_reply("ok"))
    chain = FallbackLLMProvider([("bad", bad), ("good", good)])
    assert (await chain.complete(_request())).content == "ok"


@pytest.mark.asyncio
async def test_fallback_all_fail_raises_with_last_error():
    a, b = MagicMock(), MagicMock()
    a.complete = AsyncMock(side_effect=ExternalServiceError("groq down"))
    b.complete = AsyncMock(side_effect=ExternalServiceError("gemini down"))
    chain = FallbackLLMProvider([("groq", a), ("gemini", b)])
    with pytest.raises(ExternalServiceError, match="All LLM providers.*gemini down"):
        await chain.complete(_request())


# --------------------------------------------------------------------------
# build_llm_chain factory
# --------------------------------------------------------------------------

def _groq_ok(content='{"ok":true}'):
    return MagicMock(
        status_code=200, text="ok",
        json=MagicMock(return_value={
            "choices": [{"message": {"content": content}}],
            "usage": {"prompt_tokens": 5, "completion_tokens": 5},
        }),
    )


@pytest.mark.asyncio
async def test_groq_json_mode_injects_json_word_when_absent():
    # regression: Groq 400s in JSON mode unless the word "json" appears in the
    # messages. Keyword-extraction prompts don't contain it → must be injected.
    provider = GroqLLMProvider(api_key="gk")
    req = LLMCompletionRequest(
        system_prompt="Extract keywords.", user_prompt="Topic: honey bees",
        temperature=0.5, max_tokens=512, response_format="json",
    )
    with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=_groq_ok())) as mock_post:
        await provider.complete(req)
    sys_msg = mock_post.await_args.kwargs["json"]["messages"][0]["content"]
    assert "json" in sys_msg.lower()
    assert mock_post.await_args.kwargs["json"]["response_format"] == {"type": "json_object"}


@pytest.mark.asyncio
async def test_groq_json_mode_leaves_prompt_untouched_when_word_present():
    provider = GroqLLMProvider(api_key="gk")
    req = LLMCompletionRequest(
        system_prompt="Return a JSON array of hooks.", user_prompt="bees",
        temperature=0.5, max_tokens=512, response_format="json",
    )
    with patch("httpx.AsyncClient.post", new=AsyncMock(return_value=_groq_ok())) as mock_post:
        await provider.complete(req)
    sys_msg = mock_post.await_args.kwargs["json"]["messages"][0]["content"]
    assert sys_msg == "Return a JSON array of hooks."  # no injected suffix


def test_build_chain_groq_gemini_when_key_present():
    with patch.object(settings, "LLM_PROVIDER_ORDER", "groq,gemini"), \
         patch.object(settings, "GEMINI_API_KEY", "gk"):
        chain = build_llm_chain()
    assert isinstance(chain, FallbackLLMProvider)
    assert [n for n, _ in chain.providers] == ["groq", "gemini"]


def test_build_chain_skips_gemini_without_key_and_returns_single_groq():
    with patch.object(settings, "LLM_PROVIDER_ORDER", "groq,gemini"), \
         patch.object(settings, "GEMINI_API_KEY", None):
        chain = build_llm_chain()
    # only groq remains → bare provider, no wrapper
    assert isinstance(chain, GroqLLMProvider)


def test_build_chain_unknown_provider_skipped_defaults_to_groq():
    with patch.object(settings, "LLM_PROVIDER_ORDER", "nonsense"):
        chain = build_llm_chain()
    assert isinstance(chain, GroqLLMProvider)


def test_build_chain_includes_anthropic_when_keyed():
    with patch.object(settings, "LLM_PROVIDER_ORDER", "groq,anthropic"), \
         patch.object(settings, "ANTHROPIC_API_KEY", "ak"):
        chain = build_llm_chain()
    assert isinstance(chain, FallbackLLMProvider)
    assert [n for n, _ in chain.providers] == ["groq", "anthropic"]
