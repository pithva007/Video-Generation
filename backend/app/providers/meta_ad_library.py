import json
import logging
import math
import re
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import httpx

from backend.app.core.config import settings
from backend.app.exceptions.custom_exceptions import AdapterUnavailableError, ExternalServiceError
from backend.app.models.hook import HookArchetype, HookSourceType
from backend.app.providers.hook_source import (
    HookPatternItem,
    HookSource,
    HookSourceRequest,
    HookSourceResponse,
)
from backend.app.providers.llm import LLMCompletionRequest, LLMProvider

logger = logging.getLogger(__name__)

META_GRAPH_BASE = "https://graph.facebook.com/v21.0"

# Longest run we treat as additional evidence. Past a year, "still running" stops
# discriminating — the ad is either evergreen or nobody has audited the account.
_LONGEVITY_CEILING_DAYS = 365
_PRIOR_FLOOR = 0.55
_PRIOR_CEILING = 0.85


def _longevity_to_prior(days_running: int) -> float:
    """Maps an ad's run length to a starting prior in [0.55, 0.85].

    Log-scaled on purpose: the gap between an ad surviving 30 days and one surviving
    60 is far more informative than the gap between 300 and 330. Early kill decisions
    are where advertisers actually separate winners from losers; past that the signal
    saturates.

    The ceiling is deliberately below 1.0. Longevity is a *proxy* — it says an
    advertiser keeps paying, not that the creative would hold a cold organic
    audience — so a mined pattern must never start out unbeatable by measured
    first-party retention.

    Args:
        days_running: Days the ad has been continuously live.

    Returns:
        A prior score in [0.55, 0.85].
    """
    floor_days = max(1, settings.META_MIN_DAYS_RUNNING)
    if days_running <= floor_days:
        return _PRIOR_FLOOR

    span = math.log(_LONGEVITY_CEILING_DAYS / floor_days)
    progress = math.log(days_running / floor_days) / span if span > 0 else 1.0
    return _PRIOR_FLOOR + (_PRIOR_CEILING - _PRIOR_FLOOR) * min(1.0, progress)


def _opening_line(body: str) -> str:
    """Takes the first sentence of an ad body — the part doing the hooking.

    Everything after the opening is the pitch, and the pitch does not transfer
    across topics. Only the first beat is worth mining.
    """
    cleaned = re.sub(r"\s+", " ", body).strip()
    match = re.split(r"(?<=[.!?])\s|\n", cleaned, maxsplit=1)
    opening = match[0] if match else cleaned
    return opening[:280]


class MetaAdLibraryHookSource(HookSource):
    """Mines reusable hook structures from long-running ads on Meta's public Ad Library.

    WHAT THIS SOURCE CAN AND CANNOT TELL YOU
    ----------------------------------------
    It CANNOT tell you what went viral, what got clicks, or what held watch-time.
    Meta's Ad Library API exposes none of those for commercial ads — they are private,
    and any adapter claiming otherwise is inventing them. Two further limits bite hard:

      1. `ad_type=ALL` (i.e. ordinary product ads) returns results ONLY when
         `ad_reached_countries` is an EU member state or the UK. Point it at the US
         and you will silently get political and social-issue ads instead.
      2. The free tier allows roughly 200 calls/hour.

    What it DOES give us is the ad creative plus its delivery dates. An advertiser
    who is still paying to run a creative months later has, in effect, run the A/B
    test for us and kept the winner. That LONGEVITY is the signal this adapter
    converts into a prior. It is a proxy for "this converts", not proof, and never
    a measure of virality.

    Mined copy is abstracted into {slot} templates by an LLM before storage. We never
    persist a competitor's verbatim ad copy: reusing it is a legal risk, and the
    wording would not transfer to another topic anyway. The structure is the asset.
    """

    def __init__(self, llm: LLMProvider, access_token: Optional[str] = None):
        self.llm = llm
        self.access_token = access_token or settings.META_ACCESS_TOKEN

    async def _search_ads(self, terms: List[str], limit: int) -> List[Dict[str, Any]]:
        """Queries the Ad Library archive for currently-active ads matching the terms."""
        params = {
            "access_token": self.access_token,
            "search_terms": " ".join(terms),
            "ad_type": "ALL",
            "ad_reached_countries": json.dumps(
                [c.strip() for c in settings.META_AD_LIBRARY_COUNTRIES.split(",") if c.strip()]
            ),
            "ad_active_status": "ACTIVE",
            "fields": "id,ad_creative_bodies,ad_delivery_start_time,ad_delivery_stop_time,page_name",
            "limit": min(limit, settings.META_AD_LIBRARY_PAGE_SIZE),
        }

        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                res = await client.get(f"{META_GRAPH_BASE}/ads_archive", params=params)
        except httpx.RequestError as exc:
            raise ExternalServiceError(f"Network error calling Meta Ad Library: {exc}")

        if res.status_code == 400:
            # Meta answers an unauthorized/misscoped query with a 400, not a 401 —
            # surface the body, because the usual cause is a non-EU country filter
            # or a token lacking ads_read, and a bare "400" sends people hunting.
            raise ExternalServiceError(
                "Meta Ad Library rejected the query (400). Common causes: the token lacks "
                "'ads_read', or META_AD_LIBRARY_COUNTRIES is not EU/UK (commercial ads are "
                "EU/UK-only).",
                details={"response": res.text[:2000]},
            )
        if res.status_code != 200:
            raise ExternalServiceError(
                f"Meta Ad Library returned {res.status_code}", details={"response": res.text[:2000]}
            )

        return res.json().get("data", [])

    def _days_running(self, ad: Dict[str, Any]) -> Optional[int]:
        raw_start = ad.get("ad_delivery_start_time")
        if not raw_start:
            return None
        try:
            start = datetime.fromisoformat(raw_start.replace("Z", "+00:00"))
        except ValueError:
            return None

        # An ad with a stop date already set is being wound down; its run length is
        # fixed and it is no longer evidence of an advertiser actively choosing it.
        raw_stop = ad.get("ad_delivery_stop_time")
        end = datetime.now(timezone.utc)
        if raw_stop:
            try:
                stop = datetime.fromisoformat(raw_stop.replace("Z", "+00:00"))
                end = min(end, stop)
            except ValueError:
                pass

        return max(0, (end - start).days)

    async def _abstract_to_patterns(self, survivors: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Turns raw ad openings into reusable {slot} templates via the LLM."""
        from backend.app.services.planner import get_prompt_templates

        sys_tmpl, user_tmpl = get_prompt_templates("hook_mining_prompt.md", "HOOK_MINING_SYSTEM_PROMPT")
        openings = "\n".join(f'- id: {s["id"]} | opening: "{s["opening"]}"' for s in survivors)

        res = await self.llm.complete(
            LLMCompletionRequest(
                system_prompt=sys_tmpl,
                user_prompt=user_tmpl.format(ad_openings=openings),
                temperature=0.2,
            )
        )
        return json.loads(res.content).get("patterns", [])

    async def fetch_patterns(self, request: HookSourceRequest) -> HookSourceResponse:
        if not self.access_token:
            raise AdapterUnavailableError("META_ACCESS_TOKEN is not configured.")
        if not request.search_terms:
            raise AdapterUnavailableError("MetaAdLibraryHookSource requires search_terms to mine against.")

        start = time.time()
        ads = await self._search_ads(request.search_terms, request.limit)

        # Keep only ads that have survived long enough for "still running" to mean
        # something. A 3-day-old ad is not a winner; it is merely not yet switched off.
        survivors = []
        for ad in ads:
            bodies = ad.get("ad_creative_bodies") or []
            days = self._days_running(ad)
            if not bodies or days is None or days < settings.META_MIN_DAYS_RUNNING:
                continue
            survivors.append({"id": ad["id"], "opening": _opening_line(bodies[0]), "days": days})

        if not survivors:
            logger.info(
                "hook_gap: no ads cleared the longevity bar",
                extra={"fetched": len(ads), "min_days": settings.META_MIN_DAYS_RUNNING},
            )
            return HookSourceResponse(patterns=[], latency_seconds=time.time() - start)

        try:
            abstracted = await self._abstract_to_patterns(survivors)
        except (json.JSONDecodeError, KeyError) as exc:
            raise ExternalServiceError(f"Hook mining LLM returned unusable output: {exc}")

        days_by_id = {s["id"]: s["days"] for s in survivors}
        valid_archetypes = {a.value for a in HookArchetype}

        patterns: List[HookPatternItem] = []
        for item in abstracted:
            archetype = str(item.get("archetype", "")).lower()
            template = item.get("template", "").strip()
            if archetype not in valid_archetypes or not template:
                continue

            # A "template" with no slots is verbatim ad copy that slipped through the
            # abstraction step. Storing it would republish a competitor's line and
            # would not transfer to another topic. Drop it.
            if "{" not in template:
                logger.warning(f"hook_mining: discarded un-abstracted template: {template[:80]!r}")
                continue

            days = days_by_id.get(str(item.get("source_id")), settings.META_MIN_DAYS_RUNNING)
            patterns.append(
                HookPatternItem(
                    template=template,
                    archetype=HookArchetype(archetype),
                    source=HookSourceType.META_AD_LIBRARY,
                    prior_score=_longevity_to_prior(days),
                    days_running=days,
                    source_ref=str(item.get("source_id")),
                    evidence_note=item.get("rationale"),
                    niche=request.niche,
                )
            )

        logger.info(
            "hook_mining_complete",
            extra={"fetched": len(ads), "survived_longevity": len(survivors), "patterns": len(patterns)},
        )
        return HookSourceResponse(patterns=patterns, latency_seconds=time.time() - start)
