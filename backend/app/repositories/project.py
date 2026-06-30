from backend.app.models.project import Project
from backend.app.repositories.base import BaseRepository

class ProjectRepository(BaseRepository[Project]):
    """Repository handling custom queries and database operations for Project records."""

    def __init__(self):
        super().__init__(Project)

project_repository = ProjectRepository()
