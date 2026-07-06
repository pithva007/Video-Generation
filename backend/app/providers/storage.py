from abc import ABC, abstractmethod
from io import BytesIO

class StorageProvider(ABC):
    """Abstract interface for local or cloud-based object storage services."""

    @abstractmethod
    async def upload(self, file_path: str, data: BytesIO, content_type: str) -> str:
        """Uploads binary file payload to the storage provider.

        Args:
            file_path: Relative or absolute path key.
            data: Binary payload stream.
            content_type: Standard MIME type.

        Returns:
            The public URL or file path of the uploaded asset.
        """
        pass

    @abstractmethod
    async def download(self, file_path: str) -> BytesIO:
        """Downloads binary file payload from the storage provider.

        Args:
            file_path: Target path key.

        Returns:
            A BytesIO stream containing the file contents.
        """
        pass

    @abstractmethod
    async def delete(self, file_path: str) -> None:
        """Deletes the target file from storage.

        Args:
            file_path: Key of file to delete.
        """
        pass

    @abstractmethod
    async def exists(self, file_path: str) -> bool:
        """Checks if a file exists in the storage registry.

        Args:
            file_path: Key of target file.

        Returns:
            True if the file exists, otherwise False.
        """
        pass

    @abstractmethod
    async def generate_url(self, file_path: str, expiration_seconds: int = 3600) -> str:
        """Generates a secure, temporary, expiring download link for the resource.

        Args:
            file_path: Target resource key.
            expiration_seconds: Link validity window in seconds.

        Returns:
            A pre-signed HTTP URL string.
        """
        pass


async def store_bytes(storage, file_path: str, data: bytes, content_type: str) -> str:
    """Uploads raw bytes through either a StorageProvider or a StorageService.

    Adapters receive whichever of the two the caller has on hand; the
    interfaces differ (upload vs upload_asset, BytesIO payloads), so this
    shim normalizes both.

    Args:
        storage: A StorageProvider or services.storage.StorageService.
        file_path: Relative storage path key.
        data: Raw binary payload.
        content_type: Standard MIME type.

    Returns:
        The URL or path returned by the underlying storage.
    """
    buf = BytesIO(data)
    if hasattr(storage, "upload_asset"):
        return await storage.upload_asset(file_path=file_path, data=buf, content_type=content_type)
    return await storage.upload(file_path, buf, content_type)


async def fetch_bytes(storage, file_path: str) -> bytes:
    """Downloads raw bytes through either a StorageProvider or a StorageService.

    Args:
        storage: A StorageProvider or services.storage.StorageService.
        file_path: Relative storage path key.

    Returns:
        The file contents as raw bytes.
    """
    if hasattr(storage, "download_asset"):
        res = await storage.download_asset(file_path)
    else:
        res = await storage.download(file_path)
    return res.getvalue() if hasattr(res, "getvalue") else res
