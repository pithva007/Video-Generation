from abc import ABC, abstractmethod
from typing import List
from pydantic import BaseModel

class ResearchRequest(BaseModel):
    queries: List[str]
    max_results_per_query: int = 5
    include_domains: List[str] = []

class ResearchItem(BaseModel):
    title: str
    url: str
    content: str
    score: float

class ResearchResponse(BaseModel):
    results: List[ResearchItem]
    latency_seconds: float

class ResearchProvider(ABC):
    """Abstract interface defining web search and factual research operations."""

    @abstractmethod
    async def perform_research(self, request: ResearchRequest) -> ResearchResponse:
        """Executes multi-query web searches and aggregates contextual summaries.

        Args:
            request: Configuration request parameters.

        Returns:
            ResearchResponse outlining matching URLs and text fragments.

        Raises:
            ProviderException: If search endpoints are unreachable or hit rate-limits.
        """
        pass
