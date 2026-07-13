import json
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from backend.app.core.config import settings
from backend.app.exceptions.custom_exceptions import AdapterUnavailableError, ExternalServiceError
from backend.app.models.hook import HookArchetype, HookSourceType
from backend.app.providers.hook_source import HookSourceRequest
from backend.app.providers.llm import LLMCompletionResponse
from backend.app.providers.meta_ad_library import (
    MetaAdLibraryHookSource,
    _longevity_to_prior,
    _opening_line,
)


def _llm_returning(patterns) -> AsyncMock:
    llm = AsyncMock()
    llm.complete.return_value = LLMCompletionResponse(
        content=json.dumps({"patterns": patterns}),
        raw_response={},
        prompt_tokens=1,
        completion_tokens=1,
        latency_seconds=0.0,
    )
    return llm


def _ad(ad_id: str, days_ago: int, body: str = "Stop overpaying for car insurance. Most drivers do.") -> dict:
    start = datetime.now(timezone.utc) - timedelta(days=days_ago)
    return {
        "id": ad_id,
        "ad_creative_bodies": [body],
        "ad_delivery_start_time": start.isoformat().replace("+00:00", "Z"),
        "page_name": "Some Advertiser",
    }


def _mock_graph(ads):
    """Patches the Graph API call to return `ads` without touching the network."""
    return patch.object(MetaAdLibraryHookSource, "_search_ads", AsyncMock(return_value=ads))


# --- longevity scoring -----------------------------------------------------

def test_longevity_prior_is_floored_at_the_minimum_bar():
    assert _longevity_to_prior(settings.META_MIN_DAYS_RUNNING) == pytest.approx(0.55)
    assert _longevity_to_prior(1) == pytest.approx(0.55)


def test_longevity_prior_rises_with_run_length():
    assert _longevity_to_prior(30) < _longevity_to_prior(90) < _longevity_to_prior(300)


def test_longevity_prior_never_reaches_certainty():
    """Longevity is a proxy, not proof. A mined ad must stay beatable by real retention data."""
    assert _longevity_to_prior(100_000) <= 0.85


# --- opening extraction ----------------------------------------------------

def test_opening_line_takes_only_the_first_beat():
    """Only the first sentence hooks; the rest is the pitch, which does not transfer."""
    assert _opening_line("You are losing money. Buy our thing now. Limited offer!") == "You are losing money."


# --- configuration guards --------------------------------------------------

@pytest.mark.asyncio
async def test_missing_token_is_unavailable_not_a_crash():
    source = MetaAdLibraryHookSource(llm=AsyncMock(), access_token=None)
    with pytest.raises(AdapterUnavailableError, match="META_ACCESS_TOKEN"):
        await source.fetch_patterns(HookSourceRequest(search_terms=["insurance"]))


@pytest.mark.asyncio
async def test_mining_without_search_terms_is_rejected():
    source = MetaAdLibraryHookSource(llm=AsyncMock(), access_token="tok")
    with pytest.raises(AdapterUnavailableError, match="search_terms"):
        await source.fetch_patterns(HookSourceRequest(search_terms=[]))


@pytest.mark.asyncio
async def test_graph_400_explains_the_eu_only_restriction():
    """A bare '400' sends people hunting; the EU/UK restriction is the usual cause."""
    source = MetaAdLibraryHookSource(llm=AsyncMock(), access_token="tok")

    request = httpx.Request("GET", "https://graph.facebook.com/v21.0/ads_archive")
    response = httpx.Response(400, text='{"error":{"message":"Invalid parameter"}}', request=request)

    with patch("httpx.AsyncClient.get", AsyncMock(return_value=response)):
        with pytest.raises(ExternalServiceError, match="EU/UK"):
            await source.fetch_patterns(HookSourceRequest(search_terms=["insurance"]))


# --- longevity filtering ---------------------------------------------------

@pytest.mark.asyncio
async def test_ads_below_the_longevity_bar_are_discarded():
    """A 3-day-old ad is not a winner — it is merely not switched off yet."""
    llm = _llm_returning([])
    source = MetaAdLibraryHookSource(llm=llm, access_token="tok")

    with _mock_graph([_ad("fresh", days_ago=3)]):
        result = await source.fetch_patterns(HookSourceRequest(search_terms=["insurance"]))

    assert result.patterns == []
    llm.complete.assert_not_called(), "no survivors should mean no LLM spend"


@pytest.mark.asyncio
async def test_ad_being_wound_down_uses_its_fixed_run_length():
    """An ad with a stop date is no longer an advertiser actively choosing it."""
    source = MetaAdLibraryHookSource(llm=AsyncMock(), access_token="tok")

    start = datetime.now(timezone.utc) - timedelta(days=100)
    stopped = datetime.now(timezone.utc) - timedelta(days=95)
    ad = {
        "id": "x",
        "ad_creative_bodies": ["Body"],
        "ad_delivery_start_time": start.isoformat().replace("+00:00", "Z"),
        "ad_delivery_stop_time": stopped.isoformat().replace("+00:00", "Z"),
    }

    assert source._days_running(ad) == 5, "run length must be measured to the stop date, not to today"


# --- abstraction safety ----------------------------------------------------

@pytest.mark.asyncio
async def test_verbatim_ad_copy_is_never_stored():
    """The core safety property: a template with no {slots} is un-abstracted competitor copy."""
    llm = _llm_returning(
        [
            {
                "source_id": "ad1",
                "template": "Stop overpaying for car insurance.",  # verbatim — no slots
                "archetype": "negativity_bias",
                "rationale": "loss",
            },
            {
                "source_id": "ad1",
                "template": "Stop overpaying for {product}.",  # properly abstracted
                "archetype": "negativity_bias",
                "rationale": "loss",
            },
        ]
    )
    source = MetaAdLibraryHookSource(llm=llm, access_token="tok")

    with _mock_graph([_ad("ad1", days_ago=90)]):
        result = await source.fetch_patterns(HookSourceRequest(search_terms=["insurance"]))

    templates = [p.template for p in result.patterns]
    assert templates == ["Stop overpaying for {product}."]
    assert "Stop overpaying for car insurance." not in templates


@pytest.mark.asyncio
async def test_unknown_archetype_is_discarded():
    llm = _llm_returning(
        [{"source_id": "ad1", "template": "A {thing}.", "archetype": "hallucinated_archetype", "rationale": "x"}]
    )
    source = MetaAdLibraryHookSource(llm=llm, access_token="tok")

    with _mock_graph([_ad("ad1", days_ago=90)]):
        result = await source.fetch_patterns(HookSourceRequest(search_terms=["insurance"]))

    assert result.patterns == []


@pytest.mark.asyncio
async def test_malformed_llm_output_surfaces_as_service_error():
    llm = AsyncMock()
    llm.complete.return_value = LLMCompletionResponse(
        content="not json at all",
        raw_response={},
        prompt_tokens=1,
        completion_tokens=1,
        latency_seconds=0.0,
    )
    source = MetaAdLibraryHookSource(llm=llm, access_token="tok")

    with _mock_graph([_ad("ad1", days_ago=90)]):
        with pytest.raises(ExternalServiceError, match="unusable output"):
            await source.fetch_patterns(HookSourceRequest(search_terms=["insurance"]))


# --- happy path ------------------------------------------------------------

@pytest.mark.asyncio
async def test_long_running_ad_becomes_a_scored_pattern():
    llm = _llm_returning(
        [
            {
                "source_id": "ad_long",
                "template": "Stop {common_action}. It is costing you {stakes}.",
                "archetype": "negativity_bias",
                "rationale": "Names an ongoing unnoticed loss.",
            }
        ]
    )
    source = MetaAdLibraryHookSource(llm=llm, access_token="tok")

    with _mock_graph([_ad("ad_long", days_ago=200)]):
        result = await source.fetch_patterns(HookSourceRequest(search_terms=["insurance"], niche="finance"))

    assert len(result.patterns) == 1
    p = result.patterns[0]
    assert p.source == HookSourceType.META_AD_LIBRARY
    assert p.archetype == HookArchetype.NEGATIVITY_BIAS
    assert p.days_running == 200
    assert p.source_ref == "ad_long"
    assert p.niche == "finance"
    # 200 days is strong evidence, so it should outscore the minimum bar comfortably.
    assert p.prior_score > _longevity_to_prior(settings.META_MIN_DAYS_RUNNING)
