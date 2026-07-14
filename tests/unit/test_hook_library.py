import json
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from sqlalchemy.orm import Session

from backend.app.models.hook import HookArchetype, HookPattern, HookSourceType
from backend.app.models.job import Job, JobStatus
from backend.app.models.project import Project
from backend.app.providers import LLMCompletionResponse
from backend.app.providers.curated_hooks import CuratedHookSource
from backend.app.providers.hook_source import (
    HookPatternItem,
    HookSource,
    HookSourceRequest,
    HookSourceResponse,
    hook_content_hash,
)
from backend.app.services.hook_library import HookLibraryService
from backend.app.services.planner import PlannerService


def _pattern(**kwargs) -> HookPattern:
    defaults = dict(
        template="A {slot} template.",
        archetype=HookArchetype.CURIOSITY_GAP,
        source=HookSourceType.CURATED,
        prior_score=0.5,
        times_used=0,
        times_won=0,
        is_active=True,
    )
    defaults.update(kwargs)
    defaults.setdefault("content_hash", hook_content_hash(defaults["template"]))
    return HookPattern(**defaults)


# --- schema / migration agreement ------------------------------------------

@pytest.mark.parametrize(
    "column,enum_cls",
    [("archetype", HookArchetype), ("source", HookSourceType)],
)
def test_enum_columns_persist_values_not_member_names(column, enum_cls):
    """The ORM must store the member VALUE ("curiosity_gap"), not its NAME.

    SQLAlchemy persists the NAME by default. That is invisible while everything goes
    through the ORM, and it detonates the moment something writes the column from
    outside it — which migration 006 does, seeding the curated corpus with .value.
    The two then disagree and every subsequent read dies on LookupError.

    Caught only by running the real migration against Postgres; the suite's SQLite
    create_all + ORM-seeded fixtures agree with themselves either way.
    """
    col_type = HookPattern.__table__.c[column].type
    assert set(col_type.enums) == {m.value for m in enum_cls}, (
        f"{column} column would persist member names, not values; migration 006 seeds values"
    )


def test_curated_seed_values_are_all_loadable_archetypes():
    """Every value the migration writes must map back to a member the ORM can hydrate."""
    from backend.app.providers.curated_hooks import _CURATED_PATTERNS

    for p in _CURATED_PATTERNS:
        assert HookArchetype(p.archetype.value) is p.archetype
        assert HookSourceType(p.source.value) is p.source


# --- content hashing -------------------------------------------------------

def test_content_hash_ignores_slot_naming_and_whitespace():
    """Two patterns differing only in slot name or spacing are the same pattern."""
    a = hook_content_hash("You are doing {activity} wrong.")
    b = hook_content_hash("You  are doing {thing}   WRONG.")
    assert a == b


def test_content_hash_separates_genuinely_different_patterns():
    assert hook_content_hash("Stop {x} now.") != hook_content_hash("Start {x} now.")


# --- scoring ---------------------------------------------------------------

def test_effective_score_with_no_samples_is_exactly_the_prior(db_session: Session):
    """A pattern nobody has used yet must score at its prior, not above or below it."""
    svc = HookLibraryService(db_session)
    p = _pattern(prior_score=0.68, times_used=0, times_won=0)
    assert svc.effective_score(p) == pytest.approx(0.68)


def test_effective_score_migrates_toward_measured_win_rate(db_session: Session):
    """As real samples accumulate, evidence must progressively override the guessed prior."""
    svc = HookLibraryService(db_session)

    # A weak prior that in fact wins every time it is used.
    few = _pattern(prior_score=0.2, times_used=4, times_won=4)
    many = _pattern(prior_score=0.2, times_used=200, times_won=200)

    score_few = svc.effective_score(few)
    score_many = svc.effective_score(many)

    assert score_few > 0.2, "even a handful of wins should pull the score above the prior"
    assert score_many > score_few, "more evidence must move the score further from the prior"
    assert score_many == pytest.approx(1.0, abs=0.05), "with heavy evidence, measurement should dominate"


def test_effective_score_resists_a_single_lucky_win(db_session: Session):
    """n=1 must not let a pattern leapfrog the corpus — that is how a fluke becomes doctrine."""
    svc = HookLibraryService(db_session)
    lucky = _pattern(prior_score=0.1, times_used=1, times_won=1)
    established = _pattern(prior_score=0.7, times_used=0, times_won=0)

    assert svc.effective_score(lucky) < svc.effective_score(established)


# --- seeding ---------------------------------------------------------------

@pytest.mark.asyncio
async def test_seed_from_curated_source_populates_corpus(db_session: Session):
    svc = HookLibraryService(db_session)
    inserted = await svc.seed_from_source(CuratedHookSource())

    assert inserted > 0
    rows = db_session.query(HookPattern).all()
    assert len(rows) == inserted
    assert {r.source for r in rows} == {HookSourceType.CURATED}


@pytest.mark.asyncio
async def test_reseeding_is_idempotent(db_session: Session):
    """Re-mining a source must upsert, not pile up near-duplicates."""
    svc = HookLibraryService(db_session)

    first = await svc.seed_from_source(CuratedHookSource())
    second = await svc.seed_from_source(CuratedHookSource())

    assert first > 0
    assert second == 0, "second seed inserted new rows; content_hash dedupe is broken"
    assert db_session.query(HookPattern).count() == first


@pytest.mark.asyncio
async def test_refresh_preserves_earned_counters(db_session: Session):
    """Usage history is earned. A source refresh may update evidence but must never reset it."""
    svc = HookLibraryService(db_session)
    await svc.seed_from_source(CuratedHookSource())

    p = db_session.query(HookPattern).first()
    p.times_used = 17
    p.times_won = 9
    db_session.commit()

    await svc.seed_from_source(CuratedHookSource())

    db_session.refresh(p)
    assert p.times_used == 17
    assert p.times_won == 9


@pytest.mark.asyncio
async def test_seed_refreshes_evidence_from_source(db_session: Session):
    """A live source (e.g. Meta) re-reporting longevity must update the evidence on the row."""

    class _Stub(HookSource):
        def __init__(self, days):
            self.days = days

        async def fetch_patterns(self, request):
            return HookSourceResponse(
                patterns=[
                    HookPatternItem(
                        template="Stop {common_action} immediately.",
                        archetype=HookArchetype.NEGATIVITY_BIAS,
                        source=HookSourceType.META_AD_LIBRARY,
                        days_running=self.days,
                        evidence_note="still running",
                        source_ref="ad_123",
                    )
                ]
            )

    svc = HookLibraryService(db_session)
    await svc.seed_from_source(_Stub(days=30))
    await svc.seed_from_source(_Stub(days=95))

    rows = db_session.query(HookPattern).filter_by(source=HookSourceType.META_AD_LIBRARY).all()
    assert len(rows) == 1, "the same ad re-mined later must not create a second row"
    assert rows[0].days_running == 95, "refreshed longevity evidence was not written back"


# --- selection -------------------------------------------------------------

def test_select_for_topic_is_archetype_diverse(db_session: Session):
    """Top-N by score alone collapses onto one lever and gives the LLM no real choice."""
    svc = HookLibraryService(db_session)

    # Five high-scoring curiosity gaps, one lower-scoring negativity bias.
    for i in range(5):
        db_session.add(_pattern(template=f"Curiosity {i} about {{subject}}.", prior_score=0.9))
    db_session.add(
        _pattern(
            template="You are losing {stakes} right now.",
            archetype=HookArchetype.NEGATIVITY_BIAS,
            prior_score=0.4,
        )
    )
    db_session.commit()

    selected = svc.select_for_topic(limit=2)
    archetypes = {p.archetype for p in selected}

    assert len(selected) == 2
    assert HookArchetype.NEGATIVITY_BIAS in archetypes, (
        "selection returned only the dominant archetype; the planner needs distinct mechanisms"
    )


def test_select_for_topic_orders_strongest_first(db_session: Session):
    svc = HookLibraryService(db_session)
    db_session.add(_pattern(template="Weak {subject}.", archetype=HookArchetype.OPEN_LOOP, prior_score=0.3))
    db_session.add(_pattern(template="Strong {subject}.", archetype=HookArchetype.STAT_SHOCK, prior_score=0.9))
    db_session.commit()

    selected = svc.select_for_topic(limit=2)
    assert selected[0].archetype == HookArchetype.STAT_SHOCK


def test_select_for_topic_excludes_inactive(db_session: Session):
    svc = HookLibraryService(db_session)
    db_session.add(_pattern(template="Retired {subject}.", prior_score=0.99, is_active=False))
    db_session.commit()

    assert svc.select_for_topic(limit=5) == []


def test_select_on_empty_corpus_returns_empty(db_session: Session):
    assert HookLibraryService(db_session).select_for_topic() == []


# --- prompt rendering ------------------------------------------------------

def test_format_for_prompt_carries_archetype_and_evidence(db_session: Session):
    svc = HookLibraryService(db_session)
    p = _pattern(
        template="Stop {common_action}.",
        archetype=HookArchetype.NEGATIVITY_BIAS,
        evidence_note="Loss aversion outpulls gain framing.",
    )

    rendered = svc.format_for_prompt([p])

    assert "negativity_bias" in rendered
    assert "Stop {common_action}." in rendered
    assert "Loss aversion" in rendered


def test_format_for_prompt_surfaces_meta_longevity(db_session: Session):
    """Longevity is the whole reason to trust a mined ad — it has to reach the LLM."""
    svc = HookLibraryService(db_session)
    p = _pattern(
        template="Everyone gets {subject} wrong.",
        source=HookSourceType.META_AD_LIBRARY,
        days_running=94,
        evidence_note="Live ad",
    )

    assert "94 days" in svc.format_for_prompt([p])


def test_format_for_prompt_on_empty_corpus_is_explicit(db_session: Session):
    """The prompt must degrade to an instruction the LLM can act on, not an empty block."""
    rendered = HookLibraryService(db_session).format_for_prompt([])
    assert rendered.strip()
    assert "{" not in rendered, "an empty corpus must not leak an unfilled slot into the prompt"


# --- usage accounting ------------------------------------------------------

def test_record_usage_increments_denominator(db_session: Session):
    svc = HookLibraryService(db_session)
    p = _pattern()
    db_session.add(p)
    db_session.commit()

    svc.record_usage(p)
    svc.record_usage(p)

    db_session.refresh(p)
    assert p.times_used == 2


# --- planner integration ---------------------------------------------------

def _seed_job(db_session: Session) -> Job:
    project_id = UUID("0a8f9d0c-a33f-7e04-8b65-68a529e71d01")
    job_id = UUID("0a8f9d0c-a33f-7e04-8b65-68a529e71d02")
    project = Project(
        id=project_id,
        user_id=UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfa"),
        workspace_id=UUID("028f9d0c-a33f-7e04-8b65-68a529e71dfb"),
        title="Compound interest",
        script="Most people lose money to fees they never see. Here is how.",
        duration=6.0,
        aspect_ratio="9:16",
        style="cinematic",
    )
    job = Job(id=job_id, project_id=project_id, workspace_id=project.workspace_id, status=JobStatus.RESEARCH_COMPLETE)
    db_session.add_all([project, job])
    db_session.commit()
    return job


@pytest.mark.asyncio
async def test_planner_injects_hook_patterns_and_attributes_the_choice(db_session: Session):
    """End to end: the corpus reaches the prompt, and the LLM's pick is recorded against it."""
    job = _seed_job(db_session)

    svc = HookLibraryService(db_session)
    await svc.seed_from_source(CuratedHookSource())

    llm = AsyncMock()
    llm.complete.return_value = LLMCompletionResponse(
        content=json.dumps(
            {
                "scenes": [
                    {
                        "scene_index": 0,
                        "scene_type": "hook",
                        "hook_archetype": "negativity_bias",
                        "script_excerpt": "Most people lose money to fees.",
                        "narration_text": "You are losing money to fees you never see.",
                        "visual_description": "Bank statement",
                        "duration_seconds": 3.0,
                        "subtitle_overlay": "Hidden fees",
                    },
                    {
                        "scene_index": 1,
                        "scene_type": "body",
                        "script_excerpt": "Here is how.",
                        "narration_text": "Here is how it happens.",
                        "visual_description": "Chart",
                        "duration_seconds": 3.0,
                        "subtitle_overlay": "How",
                    },
                ]
            }
        ),
        raw_response={},
        prompt_tokens=10,
        completion_tokens=10,
        latency_seconds=0.1,
    )

    planner = PlannerService(db_session, llm)
    await planner.plan_and_persist_scenes(str(job.id))

    # The FIRST call is the scene breakdown; later calls are asset decomposition, which
    # is a separate stage with its own prompt. Reading call_args (the last call) would
    # inspect the wrong one.
    sent_prompt = llm.complete.call_args_list[0].args[0].user_prompt
    assert "Proven Hook Patterns" in sent_prompt
    assert "negativity_bias" in sent_prompt, "the corpus never reached the planner prompt"

    chosen = (
        db_session.query(HookPattern)
        .filter_by(archetype=HookArchetype.NEGATIVITY_BIAS)
        .order_by(HookPattern.prior_score.desc())
        .first()
    )
    assert chosen.times_used == 1, "the LLM's hook choice was not attributed back to the corpus"

    project = db_session.get(Project, job.project_id)
    assert project.hook_label == "negativity_bias"


def test_plan_cache_key_changes_when_the_corpus_changes(db_session: Session):
    """A refreshed corpus must invalidate cached plans, or we keep serving hooks we abandoned."""
    planner = PlannerService(db_session, AsyncMock())

    key_a = planner._hash_plan_key("T", "S", "cinematic", "- [curiosity_gap] old pattern")
    key_b = planner._hash_plan_key("T", "S", "cinematic", "- [negativity_bias] new pattern")

    assert key_a != key_b
