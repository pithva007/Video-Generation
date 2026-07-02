from typing import List
from fastapi import APIRouter, Depends, status
from backend.app.schemas.workspace import WorkspaceCreate, WorkspaceResponse
from backend.app.services.workspace import WorkspaceService
from backend.app.models.user import User
from backend.app.api.dependencies import get_current_user, get_workspace_service

router = APIRouter(prefix="/workspaces", tags=["workspaces"])

@router.post("", response_model=WorkspaceResponse, status_code=status.HTTP_201_CREATED)
async def create_workspace(
    payload: WorkspaceCreate,
    current_user: User = Depends(get_current_user),
    workspace_service: WorkspaceService = Depends(get_workspace_service),
) -> WorkspaceResponse:
    """Creates a new workspace (with backing organization) owned by the current user."""
    return workspace_service.create_workspace(user_id=str(current_user.id), name=payload.name)

@router.get("", response_model=List[WorkspaceResponse])
async def list_workspaces(
    current_user: User = Depends(get_current_user),
    workspace_service: WorkspaceService = Depends(get_workspace_service),
) -> List[WorkspaceResponse]:
    """Lists workspaces the current user is a member of."""
    return workspace_service.list_workspaces_for_user(user_id=str(current_user.id))
