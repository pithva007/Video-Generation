import uuid
from datetime import datetime, timezone
from enum import Enum

from sqlalchemy import Boolean, Column, DateTime, Float, Integer, String, Text, Enum as SQLEnum
from sqlalchemy.dialects.postgresql import UUID

from backend.app.models.base import Base


class HookArchetype(str, Enum):
    """The psychological lever a hook pulls in the first ~3 seconds.

    These are retention mechanisms, not topics — the planner re-skins the same
    archetype per niche. Deliberately kept small: a long tail of near-duplicate
    archetypes dilutes the LLM's choice without adding signal.
    """

    CURIOSITY_GAP = "curiosity_gap"  # withhold the payoff the viewer showed up for
    NEGATIVITY_BIAS = "negativity_bias"  # name a mistake/loss they are already making
    CONTRARIAN = "contrarian"  # invert a belief the audience holds
    STAT_SHOCK = "stat_shock"  # lead with a number that does not sound real
    DIRECT_CALLOUT = "direct_callout"  # name the exact viewer, so scrolling feels like ignoring
    OPEN_LOOP = "open_loop"  # promise a resolution that only lands at the end
    AUTHORITY_LEAK = "authority_leak"  # insider revealing what they "shouldn't"


class HookSourceType(str, Enum):
    """Where a pattern's evidence came from, which sets how far to trust it.

    CURATED
        An established copywriting structure. No per-instance evidence — it earns
        its prior from being a durable form, not from measured performance.
    META_AD_LIBRARY
        Mined from live ads in Meta's public Ad Library. The evidence is LONGEVITY:
        an advertiser still paying to run a creative after N days is the strongest
        *public* proxy that it converts. It is NOT a virality metric — Meta's API
        exposes no clicks, CTR, or watch-time for commercial ads, and only returns
        commercial ads at all for EU/UK `ad_reached_countries`.
    FIRST_PARTY
        Measured against retention on our own published videos. The only source
        that can ever prove a hook works for OUR audience. Inert until a
        publish + analytics loop exists.
    """

    CURATED = "curated"
    META_AD_LIBRARY = "meta_ad_library"
    FIRST_PARTY = "first_party"


class HookPattern(Base):
    """A reusable opening structure, plus the record of why we believe it works.

    Stores the *pattern*, never a verbatim script: `template` carries {slot}
    placeholders the planner fills per topic. Lifting a competitor's line
    word-for-word is both a legal risk and a retention dead-end — the structure
    is the part that transfers across niches.
    """

    __tablename__ = "hook_patterns"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    template = Column(Text, nullable=False)
    # values_callable pins the stored string to the member's VALUE ("curiosity_gap"),
    # not its NAME ("CURIOSITY_GAP"), which is what SQLAlchemy would otherwise persist.
    # The distinction is invisible until something writes the column outside the ORM —
    # e.g. the seed in migration 006 — at which point the two disagree and every read
    # blows up on a LookupError. It also keeps the DB readable and matches the value the
    # LLM sees in the planner prompt.
    archetype = Column(
        SQLEnum(HookArchetype, name="hook_archetype_enum", values_callable=lambda e: [m.value for m in e]),
        nullable=False,
        index=True,
    )
    source = Column(
        SQLEnum(HookSourceType, name="hook_source_enum", values_callable=lambda e: [m.value for m in e]),
        nullable=False,
        index=True,
    )

    # Provenance, so any ranking decision can be audited back to an observation.
    source_ref = Column(String(1024), nullable=True)  # e.g. a Meta ad_archive_id
    evidence_note = Column(Text, nullable=True)  # human-readable "why we trust this"
    days_running = Column(Integer, nullable=True)  # Meta longevity proxy; NULL when curated

    # Ranking inputs. prior_score carries a pattern before it has any first-party
    # evidence; times_used/times_won accumulate only once a publish loop exists,
    # at which point measured win-rate progressively overrides the prior.
    prior_score = Column(Float, nullable=False, default=0.5)
    times_used = Column(Integer, nullable=False, default=0)
    times_won = Column(Integer, nullable=False, default=0)

    niche = Column(String(100), nullable=True, index=True)  # NULL = applies to any topic
    is_active = Column(Boolean, nullable=False, default=True, index=True)

    # Dedupes across repeated source refreshes: re-mining Meta must upsert, not pile up.
    content_hash = Column(String(64), nullable=False, unique=True, index=True)

    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
