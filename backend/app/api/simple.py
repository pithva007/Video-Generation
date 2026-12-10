"""
Simplified no-auth API endpoints for quick video generation without user accounts.
This module provides a streamlined interface that automatically creates/reuses a default workspace.
"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import List
from backend.app.core.database import get_db
from backend.app.schemas.project import ProjectCreate, ProjectResponse
from backend.app.schemas.job import GenerateRequest, GenerateResponse, JobResponse, JobLogItem
from backend.app.services.project import ProjectService
from backend.app.services.job import JobService
from backend.app.services.workspace import WorkspaceService
from backend.app.services.user import UserService
from backend.app.api.dependencies import get_project_service, get_job_service, get_workspace_service, get_user_service
from backend.app.models.job import JobStatus
from uuid import UUID

router = APIRouter(prefix="/simple", tags=["simple"])

DEFAULT_USER_EMAIL = "demo@localhost"
DEFAULT_USER_PASSWORD = "demo123"
DEFAULT_WORKSPACE_NAME = "Default Workspace"


def get_or_create_default_workspace(db: Session) -> tuple[str, str]:
    """
    Gets or creates a default user and workspace for no-auth mode.
    Returns: (user_id, workspace_id)
    """
    from backend.app.repositories.user import user_repository
    from backend.app.repositories.workspace import workspace_repository
    from backend.app.models.workspace import WorkspaceMembership, WorkspaceRole
    from backend.app.models.user import User
    from sqlalchemy import select
    
    # Get or create default user
    user = user_repository.get_by_email(db, DEFAULT_USER_EMAIL)
    if not user:
        # Create default user
        from backend.app.core.security import get_password_hash
        user = User(
            email=DEFAULT_USER_EMAIL,
            hashed_password=get_password_hash(DEFAULT_USER_PASSWORD),
            is_active=True
        )
        db.add(user)
        db.commit()
        db.refresh(user)
    
    # Find user's workspace
    stmt = select(WorkspaceMembership).where(
        WorkspaceMembership.user_id == user.id,
        WorkspaceMembership.role == WorkspaceRole.OWNER
    )
    membership = db.execute(stmt).scalar_one_or_none()
    
    if membership:
        workspace_id = str(membership.workspace_id)
    else:
        # Create default workspace
        from backend.app.services.workspace import WorkspaceService
        workspace_service = WorkspaceService(db)
        workspace = workspace_service.create_workspace(
            user_id=str(user.id),
            name=DEFAULT_WORKSPACE_NAME
        )
        workspace_id = workspace.id
    
    return str(user.id), workspace_id


def _progress_for(job_status: JobStatus) -> int:
    """Calculate progress percentage from job status."""
    progress_map = {
        JobStatus.CREATED: 0,
        JobStatus.QUEUED: 5,
        JobStatus.RESEARCHING: 15,
        JobStatus.RESEARCH_COMPLETE: 25,
        JobStatus.PLANNING: 35,
        JobStatus.PLANNING_COMPLETE: 45,
        JobStatus.GENERATING_ASSETS: 60,
        JobStatus.ASSETS_COMPLETE: 80,
        JobStatus.RENDERING: 90,
        JobStatus.COMPLETED: 100,
        JobStatus.FAILED: 0,
        JobStatus.CANCELLED: 0,
    }
    return progress_map.get(job_status, 0)


@router.get("/projects", response_model=List[ProjectResponse])
async def list_projects_simple(
    project_service: ProjectService = Depends(get_project_service),
    db: Session = Depends(get_db)
) -> List[ProjectResponse]:
    """
    Lists all projects for the default workspace without requiring authentication.
    """
    user_id, workspace_id = get_or_create_default_workspace(db)
    
    projects = await project_service.get_workspace_projects(workspace_id)
    return projects


@router.post("/projects", response_model=ProjectResponse)
async def create_project_simple(
    payload: ProjectCreate,
    project_service: ProjectService = Depends(get_project_service),
    db: Session = Depends(get_db)
) -> ProjectResponse:
    """
    Creates a project without requiring authentication.
    Automatically uses a default workspace.
    """
    user_id, workspace_id = get_or_create_default_workspace(db)
    
    return await project_service.create_project(
        user_id=user_id,
        workspace_id=workspace_id,
        title=payload.title,
        script=payload.script,
        duration=payload.duration,
        aspect_ratio=payload.aspect_ratio,
        style=payload.style
    )


@router.post("/jobs", response_model=GenerateResponse)
async def create_job_simple(
    payload: GenerateRequest,
    job_service: JobService = Depends(get_job_service),
    db: Session = Depends(get_db)
) -> GenerateResponse:
    """
    Triggers a video generation job without requiring authentication.
    Automatically uses a default workspace.
    """
    user_id, workspace_id = get_or_create_default_workspace(db)
    
    job = await job_service.create_and_start_job(
        project_id=str(payload.project_id),
        user_id=user_id,
        workspace_id=workspace_id
    )
    
    return GenerateResponse(
        job_id=job.id,
        project_id=job.project_id,
        status=job.status.value,
        created_at=job.created_at
    )


@router.get("/jobs/{job_id}", response_model=JobResponse)
async def get_job_simple(
    job_id: UUID,
    job_service: JobService = Depends(get_job_service),
    db: Session = Depends(get_db)
) -> JobResponse:
    """
    Gets job status without requiring authentication.
    Returns job progress, logs, and status.
    """
    user_id, workspace_id = get_or_create_default_workspace(db)
    
    job = await job_service.get_job(str(job_id), workspace_id)
    progress = _progress_for(job.status)
    
    return JobResponse(
        job_id=job.id,
        project_id=job.project_id,
        status=job.status.value,
        progress_percent=progress,
        error_message=job.error_message,
        failure_stage=job.failure_stage,
        failure_reason=job.failure_reason,
        logs=[JobLogItem.model_validate(log) for log in job.job_logs],
        created_at=job.created_at
    )



@router.get("/jobs/{job_id}/video")
@router.head("/jobs/{job_id}/video")
async def download_job_video(
    job_id: UUID,
    job_service: JobService = Depends(get_job_service),
    db: Session = Depends(get_db)
):
    """
    Directly downloads the final video file without authentication.
    Returns the video file as a streaming response.
    Supports both GET and HEAD methods for video player compatibility.
    """
    from fastapi.responses import StreamingResponse, Response
    from fastapi import Request
    from backend.app.api.dependencies import get_storage_provider
    from backend.app.models.project import AssetType, GeneratedAsset
    
    user_id, workspace_id = get_or_create_default_workspace(db)
    
    job = await job_service.get_job(str(job_id), workspace_id)
    if job.status != JobStatus.COMPLETED:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Video render is not complete.")

    # Get final video asset
    final_video = (
        db.query(GeneratedAsset)
        .filter(
            GeneratedAsset.job_id == job.id,
            GeneratedAsset.scene_id.is_(None),
            GeneratedAsset.asset_type == AssetType.VIDEO_CLIP,
            GeneratedAsset.generator_name == "ffmpeg",
        )
        .order_by(GeneratedAsset.created_at.desc())
        .first()
    )
    if not final_video:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Final video asset not found.")

    # Download video from storage
    storage = get_storage_provider()
    video_buffer = await storage.download(final_video.storage_path)
    video_buffer.seek(0)
    
    # Get file size
    video_buffer.seek(0, 2)  # Seek to end
    file_size = video_buffer.tell()
    video_buffer.seek(0)  # Seek back to start
    
    return StreamingResponse(
        video_buffer,
        media_type="video/mp4",
        headers={
            "Content-Disposition": f'inline; filename="video_{job_id}.mp4"',
            "Access-Control-Allow-Origin": "*",
            "Accept-Ranges": "bytes",
            "Content-Length": str(file_size),
            "Cache-Control": "public, max-age=3600"
        }
    )
