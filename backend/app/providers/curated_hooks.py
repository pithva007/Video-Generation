import time
from typing import List

from backend.app.models.hook import HookArchetype, HookSourceType
from backend.app.providers.hook_source import (
    HookPatternItem,
    HookSource,
    HookSourceRequest,
    HookSourceResponse,
)

# Durable short-form opening structures, expressed as slot templates.
#
# On the prior scores: these are HEURISTIC, not measured. They encode how
# reliably a structure survives contact with a cold audience across niches, and
# they exist only to give the ranker a sane starting order on day one. They are
# meant to be *overwritten* by first-party retention once a publish loop exists —
# see HookLibraryService.effective_score, which shrinks the prior toward measured
# win-rate as samples accumulate. Do not read them as performance data.
#
# Priors are held in a deliberately narrow 0.50–0.70 band. A wider spread would
# imply a precision we have not earned, and would let one guessed number
# permanently starve an untested archetype of impressions.
_CURATED_PATTERNS: List[HookPatternItem] = [
    # --- Curiosity gap: withhold the payoff the viewer showed up for. ---
    HookPatternItem(
        template="The real reason {subject} {surprising_outcome} isn't what you were told.",
        archetype=HookArchetype.CURIOSITY_GAP,
        source=HookSourceType.CURATED,
        prior_score=0.68,
        evidence_note="Curiosity gap is the workhorse of short-form: it opens a question the viewer must stay to close.",
    ),
    HookPatternItem(
        template="Everyone gets {subject} wrong. Here is what actually happens.",
        archetype=HookArchetype.CURIOSITY_GAP,
        source=HookSourceType.CURATED,
        prior_score=0.64,
        evidence_note="Pairs a curiosity gap with in-group flattery — the viewer is invited to be one of the few who know.",
    ),
    HookPatternItem(
        template="There is a reason nobody talks about {subject}.",
        archetype=HookArchetype.CURIOSITY_GAP,
        source=HookSourceType.CURATED,
        prior_score=0.60,
        evidence_note="Implied suppression raises stakes without asserting a falsifiable claim.",
    ),
    # --- Negativity bias: name the loss they are already taking. ---
    HookPatternItem(
        template="You are doing {activity} wrong, and it is costing you {stakes}.",
        archetype=HookArchetype.NEGATIVITY_BIAS,
        source=HookSourceType.CURATED,
        prior_score=0.70,
        evidence_note="Loss aversion outpulls equivalent gain framing; naming a live, ongoing cost blocks the scroll.",
    ),
    HookPatternItem(
        template="Stop {common_action}. It is quietly ruining your {valued_thing}.",
        archetype=HookArchetype.NEGATIVITY_BIAS,
        source=HookSourceType.CURATED,
        prior_score=0.66,
        evidence_note="Imperative opener plus an unnoticed harm — 'quietly' implies the viewer cannot self-diagnose.",
    ),
    HookPatternItem(
        template="{number} mistakes destroying your {valued_thing} right now.",
        archetype=HookArchetype.NEGATIVITY_BIAS,
        source=HookSourceType.CURATED,
        prior_score=0.62,
        evidence_note="Listicle framing sets an explicit runtime contract, which lifts completion rate.",
    ),
    # --- Contrarian: invert a belief the audience already holds. ---
    HookPatternItem(
        template="Everything you were taught about {subject} is backwards.",
        archetype=HookArchetype.CONTRARIAN,
        source=HookSourceType.CURATED,
        prior_score=0.65,
        evidence_note="Belief inversion forces a resolution: the viewer cannot leave holding both propositions.",
    ),
    HookPatternItem(
        template="{authority_group} has been wrong about {subject} for {time_period}.",
        archetype=HookArchetype.CONTRARIAN,
        source=HookSourceType.CURATED,
        prior_score=0.58,
        evidence_note="Strong pull, but demands real grounding — pair only with a researched, defensible claim.",
    ),
    # --- Stat shock: lead with a number that does not sound real. ---
    HookPatternItem(
        template="{shocking_number} of {group} have no idea this happens with {subject}.",
        archetype=HookArchetype.STAT_SHOCK,
        source=HookSourceType.CURATED,
        prior_score=0.63,
        evidence_note="Concrete numerals read as evidence and out-stop vague adjectives. Must map to a real research artifact.",
    ),
    HookPatternItem(
        template="{subject} costs you {shocking_number} a year, and you will never see the bill.",
        archetype=HookArchetype.STAT_SHOCK,
        source=HookSourceType.CURATED,
        prior_score=0.66,
        evidence_note="Compounds stat shock with a hidden, personally-borne loss.",
    ),
    # --- Direct callout: make scrolling past feel like ignoring your own name. ---
    HookPatternItem(
        template="If you {viewer_trait}, this changes how you see {subject}.",
        archetype=HookArchetype.DIRECT_CALLOUT,
        source=HookSourceType.CURATED,
        prior_score=0.67,
        evidence_note="Self-identification: the viewer must decide whether the trait applies, which is already engagement.",
    ),
    HookPatternItem(
        template="This is for the {group} who keep {viewer_behavior} and cannot work out why.",
        archetype=HookArchetype.DIRECT_CALLOUT,
        source=HookSourceType.CURATED,
        prior_score=0.64,
        evidence_note="Names an unresolved frustration the viewer already carries; the video promises the diagnosis.",
    ),
    # --- Open loop: promise a resolution that only lands at the end. ---
    HookPatternItem(
        template="By the end of this you will never look at {subject} the same way.",
        archetype=HookArchetype.OPEN_LOOP,
        source=HookSourceType.CURATED,
        prior_score=0.57,
        evidence_note="Explicit completion promise. Weakening through overuse — deploy sparingly and always pay it off.",
    ),
    HookPatternItem(
        template="I will show you {promise}, but first you need to understand {prerequisite}.",
        archetype=HookArchetype.OPEN_LOOP,
        source=HookSourceType.CURATED,
        prior_score=0.61,
        evidence_note="Deliberately defers the payoff, converting the body of the video into a prerequisite the viewer accepts.",
    ),
    # --- Authority leak: insider revealing what they "shouldn't". ---
    HookPatternItem(
        template="I spent {time_period} in {industry}. Here is what we never told you.",
        archetype=HookArchetype.AUTHORITY_LEAK,
        source=HookSourceType.CURATED,
        prior_score=0.69,
        evidence_note="Borrowed authority plus implied transgression. Only valid where the claimed credential is true.",
    ),
    HookPatternItem(
        template="{industry} would rather you never found out about {subject}.",
        archetype=HookArchetype.AUTHORITY_LEAK,
        source=HookSourceType.CURATED,
        prior_score=0.59,
        evidence_note="Adversarial framing. Drifts into conspiracy without grounding — require a research artifact behind it.",
    ),
]


class CuratedHookSource(HookSource):
    """The zero-dependency baseline corpus of hook structures.

    This is the source that lets hook conditioning work on day one, with no API
    key and no external call. Every other HookSource (Meta ad mining, first-party
    retention) layers evidence *on top of* this floor rather than replacing it —
    if the external sources are unreachable or unfunded, the planner still opens
    on a real structure instead of whatever the LLM improvises.
    """

    async def fetch_patterns(self, request: HookSourceRequest) -> HookSourceResponse:
        start = time.time()

        patterns = list(_CURATED_PATTERNS)
        if request.niche:
            # Curated patterns are niche-agnostic by construction, so we tag rather
            # than filter — dropping them on a niche miss would empty the corpus.
            patterns = [p.model_copy(update={"niche": request.niche}) for p in patterns]

        patterns.sort(key=lambda p: p.prior_score, reverse=True)
        return HookSourceResponse(
            patterns=patterns[: request.limit],
            latency_seconds=time.time() - start,
        )
