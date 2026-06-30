from uuid import UUID
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status, Query
from backend.app.schemas.project import ProjectCreate, ProjectUpdate, ProjectResponse, ProjectListItem
from backend.app.schemas.download import DownloadResponse
from backend.app.services.project import ProjectService
from backend.app.services.storage import StorageService
from backend.app.models.user import User
from backend.app.api.dependencies import get_current_user, get_project_service, get_storage_service, get_active_workspace

router = APIRouter(prefix="/projects", tags=["projects"])

@router.post("", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
async def create_project(
    payload: ProjectCreate, 
    current_user: User = Depends(get_current_user),
    workspace_id: UUID = Depends(get_active_workspace),
    project_service: ProjectService = Depends(get_project_service)
) -> ProjectResponse:
    """Instantiates a new short-form video generation project workspace scoped to the active workspace."""
    return await project_service.create_project(
        user_id=str(current_user.id),
        workspace_id=str(workspace_id),
        title=payload.title,
        script=payload.script,
        duration=payload.duration,
        aspect_ratio=payload.aspect_ratio,
        style=payload.style
    )

@router.get("", response_model=List[ProjectListItem])
async def list_projects(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
    search: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    workspace_id: UUID = Depends(get_active_workspace),
    project_service: ProjectService = Depends(get_project_service)
) -> List[ProjectListItem]:
    """Retrieves list profiles of projects within the active workspace with search and pagination."""
    return await project_service.list_projects(
        workspace_id=str(workspace_id),
        skip=skip,
        limit=limit,
        search=search
    )

@router.get("/{project_id}", response_model=ProjectResponse)
async def get_project(
    project_id: UUID,
    current_user: User = Depends(get_current_user),
    workspace_id: UUID = Depends(get_active_workspace),
    project_service: ProjectService = Depends(get_project_service)
) -> ProjectResponse:
    """Retrieves full config and status values for a project ID within the active workspace."""
    return await project_service.get_project(str(project_id), str(workspace_id))

@router.patch("/{project_id}", response_model=ProjectResponse)
async def update_project(
    project_id: UUID,
    payload: ProjectUpdate,
    current_user: User = Depends(get_current_user),
    workspace_id: UUID = Depends(get_active_workspace),
    project_service: ProjectService = Depends(get_project_service)
) -> ProjectResponse:
    """Updates config details (aspect ratio, title, script) of workspace project."""
    update_data = payload.dict(exclude_unset=True)
    if not update_data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No update parameters provided."
        )
    return await project_service.update_project(
        project_id=str(project_id),
        workspace_id=str(workspace_id),
        user_id=str(current_user.id),
        update_data=update_data
    )

@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_project(
    project_id: UUID,
    current_user: User = Depends(get_current_user),
    workspace_id: UUID = Depends(get_active_workspace),
    project_service: ProjectService = Depends(get_project_service)
) -> None:
    """Soft-deletes target project workspace, purging subsequent records."""
    await project_service.delete_project(str(project_id), str(workspace_id), str(current_user.id))

@router.get("/{project_id}/download", response_model=DownloadResponse)
async def get_project_download_link(
    project_id: UUID,
    current_user: User = Depends(get_current_user),
    workspace_id: UUID = Depends(get_active_workspace),
    project_service: ProjectService = Depends(get_project_service),
    storage_service: StorageService = Depends(get_storage_service)
) -> DownloadResponse:
    """Generates an expiring presigned storage URL to fetch completed MP4 file."""
    project = await project_service.get_project(str(project_id), str(workspace_id))
    if project.status != "RENDERED":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Video has not been successfully compiled yet."
        )
    
    # Resolve presigned link
    file_key = f"outputs/{project.id}_final.mp4"
    from datetime import datetime, timezone, timedelta
    url = await storage_service.generate_download_url(file_key, expiration_seconds=3600)
    
    return DownloadResponse(
        project_id=project.id,
        download_url=url,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1)
    )
