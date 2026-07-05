import time
import logging
import asyncio
from abc import ABC, abstractmethod
from typing import List
import httpx
from pydantic import BaseModel
from backend.app.exceptions.custom_exceptions import ExternalServiceError
from backend.app.core.config import settings

logger = logging.getLogger(__name__)

class AssetSourceItem(BaseModel):
    title: str
    url: str
    asset_type: str  # "image" or "video_clip"
    source_url: str
    license_status: str  # e.g., "licensed" or "public_domain"
    width: int
    height: int


class AssetSourceRequest(BaseModel):
    keywords: List[str]
    max_results_per_keyword: int = 3
    orientation: str = ""  # "portrait" | "landscape" | "square" — matches project aspect


class AssetSourceResponse(BaseModel):
    assets: List[AssetSourceItem]
    latency_seconds: float


class AssetSourceProvider(ABC):
    """Abstract interface defining licensed stock media discovery operations."""

    @abstractmethod
    async def find_assets(self, request: AssetSourceRequest) -> AssetSourceResponse:
        """Queries stock media endpoints for licensed visual assets matching keyword queries.

        Raises:
            ProviderException: If connection or credentials authentication fails.
        """
        pass


class PexelsAssetSourceProvider(AssetSourceProvider):
    """Concrete AssetSourceProvider mapping search queries to the Pexels stock media API."""

    def __init__(self, api_key: str = settings.PEXELS_API_KEY):
        self.api_key = api_key
        self.photo_search_url = "https://api.pexels.com/v1/search"
        self.video_search_url = "https://api.pexels.com/videos/search"

    async def _search_keyword_photos(self, client: httpx.AsyncClient, keyword: str, limit: int, orientation: str = "") -> List[AssetSourceItem]:
        """Queries Pexels photo search endpoint."""
        if not self.api_key:
            logger.warning("Pexels API Key missing. Returning mock image asset.")
            return [
                AssetSourceItem(
                    title=f"Mock Stock Photo for {keyword}",
                    url="https://images.pexels.com/photos/1263349/pexels-photo-1263349.jpeg",
                    asset_type="image",
                    source_url="https://images.pexels.com/photos/1263349/pexels-photo-1263349.jpeg",
                    license_status="licensed",
                    width=1920,
                    height=1080
                )
            ]

        headers = {"Authorization": self.api_key}
        params = {"query": keyword, "per_page": limit}
        if orientation:
            params["orientation"] = orientation

        try:
            response = await client.get(self.photo_search_url, headers=headers, params=params)
            if response.status_code != 200:
                logger.error(f"Pexels Photos returned status {response.status_code}: {response.text}")
                return []

            data = response.json()
            items = []
            for photo in data.get("photos", []):
                # Pexels license is always confirmed licensed
                items.append(
                    AssetSourceItem(
                        title=f"Pexels Image: {photo.get('alt', keyword)}",
                        url=photo.get("src", {}).get("original", ""),
                        asset_type="image",
                        source_url=photo.get("url", ""),
                        license_status="licensed",
                        width=photo.get("width", 0),
                        height=photo.get("height", 0)
                    )
                )
            return items
        except Exception as e:
            logger.error(f"Error calling Pexels photos for '{keyword}': {e}")
            return []

    async def _search_keyword_videos(self, client: httpx.AsyncClient, keyword: str, limit: int, orientation: str = "") -> List[AssetSourceItem]:
        """Queries Pexels video search endpoint."""
        if not self.api_key:
            logger.warning("Pexels API Key missing. Returning mock video asset.")
            return [
                AssetSourceItem(
                    title=f"Mock Stock Video for {keyword}",
                    url="https://player.vimeo.com/external/371433846.sd.mp4",
                    asset_type="video_clip",
                    source_url="https://player.vimeo.com/external/371433846.sd.mp4",
                    license_status="licensed",
                    width=1920,
                    height=1080
                )
            ]

        headers = {"Authorization": self.api_key}
        params = {"query": keyword, "per_page": limit}
        if orientation:
            params["orientation"] = orientation

        try:
            response = await client.get(self.video_search_url, headers=headers, params=params)
            if response.status_code != 200:
                logger.error(f"Pexels Videos returned status {response.status_code}: {response.text}")
                return []

            data = response.json()
            items = []
            for video in data.get("videos", []):
                # Pick the highest-resolution rendition that stays within
                # 1080p-class bounds — files[0] is an arbitrary (often tiny
                # 360p) rendition.
                files = video.get("video_files", [])
                download_url = ""
                if files:
                    def _rendition_rank(f: dict) -> int:
                        w, h = f.get("width") or 0, f.get("height") or 0
                        pixels = w * h
                        return pixels if max(w, h) <= 2048 else -pixels
                    best = max(files, key=_rendition_rank)
                    download_url = best.get("link", "")

                items.append(
                    AssetSourceItem(
                        title=f"Pexels Video: {keyword}",
                        url=download_url,
                        asset_type="video_clip",
                        source_url=video.get("url", ""),
                        license_status="licensed",
                        width=video.get("width", 0),
                        height=video.get("height", 0)
                    )
                )
            return items
        except Exception as e:
            logger.error(f"Error calling Pexels videos for '{keyword}': {e}")
            return []

    async def find_assets(self, request: AssetSourceRequest) -> AssetSourceResponse:
        from backend.app.services.circuit_breaker import CircuitBreaker
        breaker = CircuitBreaker()

        async def _execute() -> AssetSourceResponse:
            start_time = time.time()
            results = []

            async with httpx.AsyncClient(timeout=15.0) as client:
                tasks = []
                for kw in request.keywords:
                    tasks.append(self._search_keyword_photos(client, kw, request.max_results_per_keyword, request.orientation))
                    tasks.append(self._search_keyword_videos(client, kw, request.max_results_per_keyword, request.orientation))
                
                task_outputs = await asyncio.gather(*tasks, return_exceptions=True)
                for out in task_outputs:
                    if isinstance(out, Exception):
                        logger.error(f"Pexels query task error: {out}")
                        raise out
                    results.extend(out)

            # Filter duplicates by url
            unique_assets = {}
            for item in results:
                if item.url and item.url not in unique_assets:
                    unique_assets[item.url] = item

            latency = time.time() - start_time
            return AssetSourceResponse(
                assets=list(unique_assets.values()),
                latency_seconds=round(latency, 3)
            )

        return await breaker.call("pexels", _execute)
