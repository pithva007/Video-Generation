from backend.app.models.project import Upload
from backend.app.repositories.base import BaseRepository

class UploadRepository(BaseRepository[Upload]):
    """Repository handling custom queries and database operations for Upload records."""

    def __init__(self):
        super().__init__(Upload)

upload_repository = UploadRepository()
