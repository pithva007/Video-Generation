import time
import logging
import asyncio
from typing import List
import httpx
from backend.app.providers.research import ResearchProvider, ResearchRequest, ResearchResponse, ResearchItem
from backend.app.exceptions.custom_exceptions import ExternalServiceError
from backend.app.core.config import settings

logger = logging.getLogger(__name__)

class TavilyResearchProvider(ResearchProvider):
    """Concrete Research Provider implementing subject web search via Tavily API."""

    def __init__(self, api_key: str = settings.TAVILY_API_KEY):
        self.api_key = api_key
        self.api_url = "https://api.tavily.com/search"

    async def _search_single_query(self, client: httpx.AsyncClient, query: str, max_results: int) -> List[ResearchItem]:
        """Queries Tavily search endpoint for a single query string."""
        if not self.api_key:
            logger.warning(f"Tavily API Key missing. Returning stub results for query: '{query}'")
            return [
                ResearchItem(
                    title=f"Factual Source for {query}",
                    url="https://en.wikipedia.org/wiki/Cricket",
                    content="Cricket is a bat-and-ball game played between two teams of eleven players.",
                    score=0.95
                )
            ]

        payload = {
            "api_key": self.api_key,
            "query": query,
            "max_results": max_results,
            "include_raw_content": False
        }

        try:
            response = await client.post(self.api_url, json=payload)
            if response.status_code != 200:
                logger.error(f"Tavily API returned status {response.status_code}: {response.text}")
                return []

            data = response.json()
            items = []
            for res in data.get("results", []):
                url = res.get("url")
                if not url:
                    # Log rejection of results missing a source URL
                    logger.warning(f"Rejected search result snippet from Tavily: missing source URL. Result title: {res.get('title')}")
                    continue

                items.append(
                    ResearchItem(
                        title=res.get("title", "Untitled Source"),
                        url=url,
                        content=res.get("content", ""),
                        score=res.get("score", 0.0)
                    )
                )
            return items

        except Exception as e:
            logger.error(f"Error querying Tavily search for query '{query}': {e}")
            return []

    async def perform_research(self, request: ResearchRequest) -> ResearchResponse:
        from backend.app.services.circuit_breaker import CircuitBreaker
        breaker = CircuitBreaker()

        async def _execute() -> ResearchResponse:
            start_time = time.time()
            results = []

            async with httpx.AsyncClient(timeout=15.0) as client:
                tasks = [
                    self._search_single_query(client, q, request.max_results_per_query)
                    for q in request.queries
                ]
                
                # Execute queries in parallel
                task_outputs = await asyncio.gather(*tasks, return_exceptions=True)
                
                for out in task_outputs:
                    if isinstance(out, Exception):
                        logger.error(f"Research query execution exception: {out}")
                        raise out
                    results.extend(out)

            # De-duplicate results by URL
            unique_results = {}
            for item in results:
                if item.url not in unique_results:
                    unique_results[item.url] = item

            latency = time.time() - start_time
            return ResearchResponse(
                results=list(unique_results.values()),
                latency_seconds=round(latency, 3)
            )

        return await breaker.call("tavily", _execute)
