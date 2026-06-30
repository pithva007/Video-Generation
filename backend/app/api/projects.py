from uuid import UUID
from typing import List
from datetime import datetime, timezone, timedelta
from fastapi import APIRouter, Depends, HTTPException, status
from backend.app.schemas.project import ProjectCreate, ProjectResponse, ProjectListItem
from backend.app.schemas.download import DownloadResponse

router = APIRouter(prefix="/projects", tags=["projects"])

# Mock database dependencies or auth dependencies for architecture validation
async def get_mock_user() -> str:
    return "user_01J1ABCXYZ"

@router.post("", response_model=ProjectResponse, status_code=status.HTTP_201_CREATED)
async def create_project(payload: ProjectCreate, user_id: str = Depends(get_mock_user)) -> ProjectResponse:
    """Creates a new video project workspace with title and script."""
    # Architectural shell returned for validation
    return ProjectResponse(
        id=UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfa"),
        title=payload.title,
        script=payload.script,
        duration=payload.duration,
        aspect_ratio=payload.aspect_ratio,
        style=payload.style,
        status="DRAFT",
        created_at=datetime.now(timezone.utc),
        updated_at=datetime.now(timezone.utc)
    )

@router.get("", response_model=List[ProjectListItem])
async def list_projects(user_id: str = Depends(get_mock_user)) -> List[ProjectListItem]:
    """Retrieves all project workspaces owned by the authenticated user."""
    return [
        ProjectListItem(
            id=UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfa"),
            title="Quantum Computing Explained",
            status="DRAFT",
            created_at=datetime.now(timezone.utc)
        )
    ]

@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_project(project_id: UUID, user_id: str = Depends(get_mock_user)) -> None:
    """Deletes a project workspace and schedules cascading background file purges."""
    return

@router.get("/{project_id}/download", response_model=DownloadResponse)
async def get_project_download_link(project_id: UUID, user_id: str = Depends(get_mock_user)) -> DownloadResponse:
    """Generates a secure pre-signed expiring URL to retrieve the finalized video MP4."""
    # Dummy pre-signed URL for validation
    dummy_url = "https://video-generation-assets.s3.amazonaws.com/outputs/proj_final.mp4?expires=3600"
    return DownloadResponse(
        project_id=project_id,
        download_url=dummy_url,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1)
    )
