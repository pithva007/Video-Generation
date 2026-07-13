import logging
from typing import Dict, List, Optional

from sqlalchemy.orm import Session

from backend.app.models.hook import HookArchetype, HookPattern, HookSourceType
from backend.app.providers.curated_hooks import CuratedHookSource
from backend.app.providers.hook_source import HookSource, HookSourceRequest

logger = logging.getLogger(__name__)

# Pseudo-count for the prior. effective_score starts at prior_score and only
# migrates toward the measured win-rate once real samples land, so a pattern that
# happened to win its first outing cannot leapfrog the whole corpus on n=1.
# Higher K = slower to trust first-party data. 8 means roughly a dozen uses
# before measurement dominates the guess.
_PRIOR_WEIGHT = 8.0


class HookLibraryService:
    """Ranks hook patterns and renders them into the planner's prompt.

    The ranking has to stay honest about a hard asymmetry: the curated priors are
    *guesses*, while first-party win-rate is *evidence*. effective_score therefore
    shrinks the prior toward measured performance as samples accumulate, rather
    than treating a hand-written 0.68 as if it were data.
    """

    def __init__(self, db: Session):
        self.db = db

    def effective_score(self, pattern: HookPattern) -> float:
        """Blends the hand-set prior with measured win-rate, weighted by sample size.

        With zero uses this returns prior_score exactly. As times_used grows, the
        prior's influence decays and the observed win-rate takes over. This is what
        lets the corpus start useful on day one and become *correct* later, without
        a schema change when the publish loop lands.

        Args:
            pattern: The pattern to score.

        Returns:
            A score in [0.0, 1.0].
        """
        numerator = (pattern.prior_score * _PRIOR_WEIGHT) + pattern.times_won
        denominator = _PRIOR_WEIGHT + pattern.times_used
        return numerator / denominator

    async def seed_from_source(self, source: Optional[HookSource] = None, niche: Optional[str] = None) -> int:
        """Idempotently upserts patterns from a source into the corpus.

        Keyed on content_hash, so re-running against a live source (e.g. re-mining
        Meta weekly) refreshes evidence on existing rows instead of piling up
        near-duplicates. Accumulated first-party counters are never clobbered by a
        refresh — only the evidence fields are.

        Args:
            source: The HookSource to mine. Defaults to the curated corpus.
            niche: Optional niche to scope the mining to.

        Returns:
            The number of patterns newly inserted (updates are not counted).
        """
        source = source or CuratedHookSource()
        response = await source.fetch_patterns(HookSourceRequest(niche=niche, limit=100))

        inserted = 0
        for item in response.patterns:
            existing = self.db.query(HookPattern).filter_by(content_hash=item.content_hash).first()
            if existing:
                # Refresh evidence only. times_used/times_won are earned, not re-seeded.
                existing.evidence_note = item.evidence_note
                existing.days_running = item.days_running
                existing.source_ref = item.source_ref
                continue

            self.db.add(
                HookPattern(
                    template=item.template,
                    archetype=item.archetype,
                    source=item.source,
                    prior_score=item.prior_score,
                    source_ref=item.source_ref,
                    evidence_note=item.evidence_note,
                    days_running=item.days_running,
                    niche=item.niche,
                    content_hash=item.content_hash,
                )
            )
            inserted += 1

        self.db.commit()
        logger.info(
            "hook_corpus_seeded",
            extra={"source": source.__class__.__name__, "inserted": inserted, "seen": len(response.patterns)},
        )
        return inserted

    def select_for_topic(self, niche: Optional[str] = None, limit: int = 6) -> List[HookPattern]:
        """Picks the strongest patterns, spread across archetypes.

        Naive top-N by score collapses onto one or two archetypes (negativity bias
        and curiosity gap dominate the priors), which would hand the LLM six
        rephrasings of the same lever and no real choice. Instead we take the best
        pattern from each archetype first, then backfill by score — so the planner
        always sees genuinely different mechanisms and can pick what fits the topic.

        Args:
            niche: Restrict to this niche plus niche-agnostic patterns.
            limit: Maximum patterns to return.

        Returns:
            Patterns ordered strongest-first, archetype-diverse.
        """
        query = self.db.query(HookPattern).filter(HookPattern.is_active.is_(True))
        if niche:
            query = query.filter((HookPattern.niche == niche) | (HookPattern.niche.is_(None)))

        candidates = sorted(query.all(), key=self.effective_score, reverse=True)
        if not candidates:
            return []

        best_per_archetype: Dict[HookArchetype, HookPattern] = {}
        for pattern in candidates:
            best_per_archetype.setdefault(pattern.archetype, pattern)

        selected = sorted(best_per_archetype.values(), key=self.effective_score, reverse=True)[:limit]

        if len(selected) < limit:
            chosen_ids = {p.id for p in selected}
            for pattern in candidates:
                if len(selected) >= limit:
                    break
                if pattern.id not in chosen_ids:
                    selected.append(pattern)

        return selected

    def format_for_prompt(self, patterns: List[HookPattern]) -> str:
        """Renders patterns into the block injected at {hook_patterns} in the planner prompt.

        Carries the evidence note through to the LLM on purpose: told *why* a
        structure works, the model adapts the mechanism to the topic instead of
        pattern-matching the surface wording of the template.

        Args:
            patterns: Patterns to render.

        Returns:
            A newline-delimited block, or an explicit "none" marker the prompt can reason about.
        """
        if not patterns:
            return "None available — write the strongest hook you can for this topic."

        lines = []
        for pattern in patterns:
            evidence = pattern.evidence_note or ""
            if pattern.source == HookSourceType.META_AD_LIBRARY and pattern.days_running:
                evidence = f"{evidence} (observed running {pattern.days_running} days on Meta)".strip()
            lines.append(f'- [{pattern.archetype.value}] "{pattern.template}" — {evidence}')

        return "\n".join(lines)

    def record_usage(self, pattern: HookPattern) -> None:
        """Marks a pattern as used, so win-rate has a denominator once results land.

        Called at plan time. The matching times_won increment has no caller yet:
        it needs a publish + analytics loop to define what "won" means (retention
        above a baseline). Counting uses now means that loop can be switched on
        later against real history rather than starting from zero.

        Args:
            pattern: The pattern the planner selected.
        """
        pattern.times_used += 1
        self.db.commit()
