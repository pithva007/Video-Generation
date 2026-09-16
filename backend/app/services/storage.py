from io import BytesIO
from backend.app.providers.storage import StorageProvider

import redis
from backend.app.core.config import settings

try:
    redis_client = redis.from_url(settings.REDIS_URL, decode_responses=True)
except Exception:
    redis_client = None

class StorageService:
    """Service responsible for orchestrating file actions using the active storage provider."""

    def __init__(self, storage_provider: StorageProvider):
        self.storage_provider = storage_provider

    async def upload_asset(self, file_path: str, data: BytesIO, content_type: str) -> str:
        """Saves an asset payload and returns its resource URL."""
        return await self.storage_provider.upload(file_path, data, content_type)

    async def download_asset(self, file_path: str) -> BytesIO:
        """Retrieves asset binary payloads from storage."""
        return await self.storage_provider.download(file_path)

    async def delete_asset(self, file_path: str) -> None:
        """Deletes an asset from storage."""
        await self.storage_provider.delete(file_path)

    async def asset_exists(self, file_path: str) -> bool:
        """Checks if a file exists in the storage provider."""
        return await self.storage_provider.exists(file_path)

    async def generate_download_url(self, file_path: str, expiration_seconds: int = 3600) -> str:
        """Generates a temporary access link for secure downloading, cached in Redis for 80% of TTL."""
        # Historical rows may contain an already-resolved provider URL. New
        # pipeline writes store object keys, but keeping this compatibility path
        # avoids breaking videos rendered before the key-only contract.
        if file_path.startswith(("http://", "https://", "file://")):
            return file_path
        cache_key = f"presigned:{file_path}"
        if redis_client:
            try:
                cached_url = redis_client.get(cache_key)
                if cached_url:
                    return cached_url
            except Exception:
                pass

        url = await self.storage_provider.generate_url(file_path, expiration_seconds)

        if redis_client:
            try:
                ttl = int(expiration_seconds * 0.8)
                if ttl > 0:
                    redis_client.setex(cache_key, ttl, url)
            except Exception:
                pass

        return url
