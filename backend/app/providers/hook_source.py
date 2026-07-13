import hashlib
import re
from abc import ABC, abstractmethod
from typing import List, Optional

from pydantic import BaseModel, Field

from backend.app.models.hook import HookArchetype, HookSourceType


def hook_content_hash(template: str) -> str:
    """Stable identity for a pattern, so re-mining a source upserts instead of duplicating.

    Normalizes case, collapses whitespace, and strips the {slot} placeholders before
    hashing: two patterns that differ only in slot naming are the same pattern.

    Args:
        template: The raw hook template string.

    Returns:
        A hex SHA-256 digest of the normalized template.
    """
    normalized = re.sub(r"\{[a-z_]+\}", "{}", template.lower())
    normalized = re.sub(r"\s+", " ", normalized).strip()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


class HookPatternItem(BaseModel):
    """One hook pattern as returned by a source, before it is persisted."""

    template: str
    archetype: HookArchetype
    source: HookSourceType
    prior_score: float = Field(default=0.5, ge=0.0, le=1.0)
    source_ref: Optional[str] = None
    evidence_note: Optional[str] = None
    days_running: Optional[int] = None
    niche: Optional[str] = None

    @property
    def content_hash(self) -> str:
        return hook_content_hash(self.template)


class HookSourceRequest(BaseModel):
    """Query parameters for mining hook patterns from a source."""

    niche: Optional[str] = None
    search_terms: List[str] = Field(default_factory=list)
    limit: int = 25


class HookSourceResponse(BaseModel):
    patterns: List[HookPatternItem]
    latency_seconds: float = 0.0


class HookSource(ABC):
    """Abstract interface for anything that can supply evidence-backed hook patterns.

    Implementations differ enormously in the *strength* of evidence they carry —
    a curated structure and a Meta ad that has been running for 90 days are not
    equally trustworthy — so every item must report its `source` and populate
    `evidence_note`. Ranking downstream is only defensible if provenance survives.
    """

    @abstractmethod
    async def fetch_patterns(self, request: HookSourceRequest) -> HookSourceResponse:
        """Retrieves candidate hook patterns from the underlying source.

        Args:
            request: Niche and search terms to scope the mining.

        Returns:
            HookSourceResponse carrying the candidate patterns.

        Raises:
            AdapterUnavailableError: If the source is not configured (e.g. missing key).
            ExternalServiceError: If the source is unreachable or rejects the query.
        """
        pass
