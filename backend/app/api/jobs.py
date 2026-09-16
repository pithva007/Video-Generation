from uuid import UUID
from typing import List
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from backend.app.schemas.job import GenerateRequest, GenerateResponse, JobOutputResponse, JobResponse, JobLogItem
from backend.app.core.database import get_db
from backend.app.models.job import JobStatus
from backend.app.models.project import AssetType, GeneratedAsset
from backend.app.services.storage import StorageService
from backend.app.services.job import JobService
from backend.app.models.user import User
from backend.app.api.dependencies import get_active_workspace, get_current_user, get_job_service, get_storage_service

router = APIRouter(prefix="/jobs", tags=["jobs"])

_JOB_PROGRESS = {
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


def _progress_for(status_value: JobStatus) -> int:
    return _JOB_PROGRESS.get(status_value, 0)

@router.post("", response_model=GenerateResponse, status_code=status.HTTP_202_ACCEPTED)
async def trigger_generation_job(
    payload: GenerateRequest, 
    current_user: User = Depends(get_current_user),
    workspace_id: UUID = Depends(get_active_workspace),
    job_service: JobService = Depends(get_job_service)
) -> GenerateResponse:
    """Dispatches a Celery generation pipeline job linked to targeted project ID."""
    job = await job_service.create_and_start_job(
        project_id=str(payload.project_id),
        user_id=str(current_user.id),
        workspace_id=str(workspace_id)
    )
    return GenerateResponse(
        job_id=job.id,
        project_id=job.project_id,
        status=job.status.value,
        created_at=job.created_at
    )

@router.get("", response_model=List[JobResponse])
async def list_jobs(
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    workspace_id: UUID = Depends(get_active_workspace),
    job_service: JobService = Depends(get_job_service)
) -> List[JobResponse]:
    """Retrieves list profiles of all execution jobs registered under the workspace."""
    jobs = await job_service.list_jobs(str(workspace_id), skip=skip, limit=limit)
    
    response = []
    for job in jobs:
        progress = _progress_for(job.status)
        response.append(
            JobResponse(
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
        )
    return response

@router.get("/{job_id}", response_model=JobResponse)
async def get_job_status(
    job_id: UUID,
    current_user: User = Depends(get_current_user),
    workspace_id: UUID = Depends(get_active_workspace),
    job_service: JobService = Depends(get_job_service)
) -> JobResponse:
    """Retrieves progress logs and current state values of targeted job ID within the workspace."""
    job = await job_service.get_job(str(job_id), str(workspace_id))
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

@router.delete("/{job_id}", response_model=JobResponse)
async def cancel_job(
    job_id: UUID,
    current_user: User = Depends(get_current_user),
    workspace_id: UUID = Depends(get_active_workspace),
    job_service: JobService = Depends(get_job_service)
) -> JobResponse:
    """Terminates asynchronous execution worker queue task for job within the workspace."""
    job = await job_service.cancel_job(str(job_id), str(workspace_id))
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


@router.get("/{job_id}/output", response_model=JobOutputResponse)
async def get_job_output(
    job_id: UUID,
    current_user: User = Depends(get_current_user),
    workspace_id: UUID = Depends(get_active_workspace),
    job_service: JobService = Depends(get_job_service),
    storage_service: StorageService = Depends(get_storage_service),
    db: Session = Depends(get_db),
) -> JobOutputResponse:
    """Resolve the recorded final assets into short-lived download links."""
    job = await job_service.get_job(str(job_id), str(workspace_id))
    if job.status != JobStatus.COMPLETED:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Video render is not complete.")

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

    subtitle = (
        db.query(GeneratedAsset)
        .filter(
            GeneratedAsset.job_id == job.id,
            GeneratedAsset.scene_id.is_(None),
            GeneratedAsset.asset_type == AssetType.SUBTITLE_FILE,
            GeneratedAsset.generator_name == "whisper",
        )
        .order_by(GeneratedAsset.created_at.desc())
        .first()
    )
    return JobOutputResponse(
        job_id=job.id,
        video_url=await storage_service.generate_download_url(final_video.storage_path),
        subtitle_url=(await storage_service.generate_download_url(subtitle.storage_path)) if subtitle else None,
    )
