from backend.app.models.project import GeneratedFile
from backend.app.repositories.base import BaseRepository

class GeneratedFileRepository(BaseRepository[GeneratedFile]):
    """Repository handling custom queries and database operations for GeneratedFile records."""

    def __init__(self):
        super().__init__(GeneratedFile)

generated_file_repository = GeneratedFileRepository()
