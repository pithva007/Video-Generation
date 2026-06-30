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
