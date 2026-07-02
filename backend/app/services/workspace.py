from typing import List
from sqlalchemy import select
from sqlalchemy.orm import Session
from backend.app.models.workspace import Workspace, WorkspaceMembership, WorkspaceRole
from backend.app.repositories.workspace import (
    organization_repository,
    workspace_repository,
    workspace_membership_repository,
)
from backend.app.repositories.audit_log import audit_log_repository


class WorkspaceService:
    """Service responsible for orchestrating Workspace/Organization creation and membership scoping."""

    def __init__(self, db: Session):
        self.db = db

    def create_workspace(self, user_id: str, name: str) -> Workspace:
        """Creates an Organization + Workspace pair and grants the creator OWNER membership."""
        organization = organization_repository.create(self.db, obj_in={"name": name})
        workspace = workspace_repository.create(
            self.db,
            obj_in={"organization_id": organization.id, "name": name},
        )
        workspace_membership_repository.create(
            self.db,
            obj_in={
                "workspace_id": workspace.id,
                "user_id": user_id,
                "role": WorkspaceRole.OWNER,
            },
        )
        audit_log_repository.create(
            self.db,
            obj_in={
                "user_id": user_id,
                "action": "WORKSPACE_CREATED",
                "resource_type": "WORKSPACE",
                "resource_id": str(workspace.id),
            },
        )
        return workspace

    def list_workspaces_for_user(self, user_id: str) -> List[Workspace]:
        """Lists all workspaces the given user is a member of."""
        stmt = (
            select(Workspace)
            .join(WorkspaceMembership, WorkspaceMembership.workspace_id == Workspace.id)
            .where(WorkspaceMembership.user_id == user_id, Workspace.is_deleted == False)
        )
        return list(self.db.execute(stmt).scalars().all())
