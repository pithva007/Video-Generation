from io import BytesIO
from backend.app.providers.storage import StorageProvider

class StorageService:
    """Service governing high-level object storage uploads and pre-signed actions.

    Responsibilities:
        - Route uploads to appropriate buckets.
        - Generate dynamic, expiring download URLs.
        - Handle cleanup deletion triggers.
    """

    def __init__(self, storage_provider: StorageProvider):
        """Initializes StorageService with its low-level adapter dependency.

        Args:
            storage_provider: Injected storage adapter (MinIO, AWS S3, or Local Disk).
        """
        self.storage_provider = storage_provider

    async def upload_asset(self, data: BytesIO, path_key: str, content_type: str) -> str:
        """Uploads a byte stream payload to the configured storage provider.

        Args:
            data: Binary payload stream.
            path_key: Folder/key destination in the storage bucket.
            content_type: Content MIME type.

        Returns:
            The public URL of the uploaded asset.
        """
        return await self.storage_provider.upload_file(data, path_key, content_type)

    async def generate_expiring_link(self, file_key: str, expires_in: int = 3600) -> str:
        """Constructs a secured, temporary link to fetch private files.

        Args:
            file_key: Key of targeted asset.
            expires_in: Expiration period in seconds.

        Returns:
            A public temporary access link.
        """
        return await self.storage_provider.get_presigned_url(file_key, expires_in)
