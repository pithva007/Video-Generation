from typing import List, Optional
from sqlalchemy.orm import Session
from backend.app.models.project import Project
from backend.app.repositories.project import project_repository
from backend.app.repositories.audit_log import audit_log_repository
from backend.app.exceptions.custom_exceptions import NotFoundError

class ProjectService:
    """Service responsible for orchestrating Project workspace CRUD operations with workspace scoping."""

    def __init__(self, db: Session):
        self.db = db

    async def create_project(
        self, 
        user_id: str, 
        workspace_id: str,
        title: str, 
        script: str, 
        duration: float, 
        aspect_ratio: str, 
        style: str
    ) -> Project:
        """Instantiates a new video generation workspace linked to a workspace."""
        project = project_repository.create(
            self.db,
            obj_in={
                "user_id": user_id,
                "workspace_id": workspace_id,
                "title": title,
                "script": script,
                "duration": duration,
                "aspect_ratio": aspect_ratio,
                "style": style,
                "status": "DRAFT"
            }
        )
        
        # Log auditable action
        audit_log_repository.create(
            self.db,
            obj_in={
                "user_id": user_id,
                "action": "PROJECT_CREATED",
                "resource_type": "PROJECT",
                "resource_id": str(project.id)
            }
        )
        return project

    async def get_project(self, project_id: str, workspace_id: str) -> Project:
        """Retrieves a project workspace if belonging to the active workspace, else throws NotFoundError."""
        project = project_repository.get(self.db, project_id)
        if not project or str(project.workspace_id) != str(workspace_id) or project.is_deleted:
            raise NotFoundError("Project not found.")
        return project

    async def list_projects(
        self, 
        workspace_id: str, 
        skip: int = 0, 
        limit: int = 100, 
        search: Optional[str] = None
    ) -> List[Project]:
        """Queries multiple project workspaces within a workspace, supporting searching."""
        filters = {"workspace_id": workspace_id}
        return project_repository.get_multi(
            self.db,
            skip=skip,
            limit=limit,
            filters=filters,
            search_query=search,
            search_fields=["title", "script"]
        )

    async def update_project(
        self, 
        project_id: str, 
        workspace_id: str,
        user_id: str, 
        update_data: dict
    ) -> Project:
        """Modifies settings or contents of a project workspace."""
        project = await self.get_project(project_id, workspace_id)
        updated_project = project_repository.update(
            self.db,
            db_obj=project,
            obj_in=update_data
        )

        # Log change
        audit_log_repository.create(
            self.db,
            obj_in={
                "user_id": user_id,
                "action": "PROJECT_UPDATED",
                "resource_type": "PROJECT",
                "resource_id": str(project.id),
                "meta_data": {"changed_fields": list(update_data.keys())}
            }
        )
        return updated_project

    async def delete_project(self, project_id: str, workspace_id: str, user_id: str) -> bool:
        """Soft-deletes the project workspace and registers auditable cleanup events."""
        project = await self.get_project(project_id, workspace_id)
        project_repository.soft_delete(self.db, id=project.id)

        # Log delete
        audit_log_repository.create(
            self.db,
            obj_in={
                "user_id": user_id,
                "action": "PROJECT_DELETED",
                "resource_type": "PROJECT",
                "resource_id": str(project.id)
            }
        )
        return True
