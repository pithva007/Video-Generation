from io import BytesIO
from backend.app.providers.storage import StorageProvider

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
        """Generates a temporary access link for secure downloading."""
        return await self.storage_provider.generate_url(file_path, expiration_seconds)
