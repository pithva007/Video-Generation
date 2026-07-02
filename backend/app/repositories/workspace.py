from backend.app.models.workspace import Organization, Workspace, WorkspaceMembership
from backend.app.repositories.base import BaseRepository

class OrganizationRepository(BaseRepository[Organization]):
    """Repository handling custom queries and database operations for Organization records."""

    def __init__(self):
        super().__init__(Organization)

class WorkspaceRepository(BaseRepository[Workspace]):
    """Repository handling custom queries and database operations for Workspace records."""

    def __init__(self):
        super().__init__(Workspace)

class WorkspaceMembershipRepository(BaseRepository[WorkspaceMembership]):
    """Repository handling custom queries and database operations for WorkspaceMembership records."""

    def __init__(self):
        super().__init__(WorkspaceMembership)

organization_repository = OrganizationRepository()
workspace_repository = WorkspaceRepository()
workspace_membership_repository = WorkspaceMembershipRepository()
