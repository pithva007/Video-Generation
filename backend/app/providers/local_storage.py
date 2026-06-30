import os
import shutil
from io import BytesIO
from backend.app.providers.storage import StorageProvider
from backend.app.exceptions.custom_exceptions import StorageError

class LocalStorageProvider(StorageProvider):
    """LocalStorageProvider that reads/writes files directly to the local host filesystem."""

    def __init__(self, base_directory: str = "./storage"):
        self.base_directory = base_directory

    def _resolve_path(self, file_path: str) -> str:
        # Prevent path traversal attacks
        clean_path = os.path.normpath(file_path).lstrip("/")
        return os.path.abspath(os.path.join(self.base_directory, clean_path))

    async def upload(self, file_path: str, data: BytesIO, content_type: str) -> str:
        try:
            full_path = self._resolve_path(file_path)
            os.makedirs(os.path.dirname(full_path), exist_ok=True)
            
            with open(full_path, "wb") as f:
                f.write(data.getvalue())
            return f"file://{full_path}"
        except Exception as e:
            raise StorageError(f"Failed to upload file to local storage: {e}")

    async def download(self, file_path: str) -> BytesIO:
        try:
            full_path = self._resolve_path(file_path)
            if not os.path.exists(full_path):
                raise FileNotFoundError(f"Local file not found at {full_path}")
            
            with open(full_path, "rb") as f:
                return BytesIO(f.read())
        except Exception as e:
            raise StorageError(f"Failed to download file from local storage: {e}")

    async def delete(self, file_path: str) -> None:
        try:
            full_path = self._resolve_path(file_path)
            if os.path.exists(full_path):
                os.remove(full_path)
        except Exception as e:
            raise StorageError(f"Failed to delete local file: {e}")

    async def exists(self, file_path: str) -> bool:
        try:
            full_path = self._resolve_path(file_path)
            return os.path.exists(full_path)
        except Exception:
            return False

    async def generate_url(self, file_path: str, expiration_seconds: int = 3600) -> str:
        # For local file simulation, just return the file path url
        full_path = self._resolve_path(file_path)
        return f"file://{full_path}"
