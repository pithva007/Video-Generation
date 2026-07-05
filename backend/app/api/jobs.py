from uuid import UUID
from typing import List
from fastapi import APIRouter, Depends, Query, status
from backend.app.schemas.job import GenerateRequest, GenerateResponse, JobResponse, JobLogItem
from backend.app.services.job import JobService
from backend.app.models.user import User
from backend.app.api.dependencies import get_current_user, get_job_service, get_active_workspace

router = APIRouter(prefix="/jobs", tags=["jobs"])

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
        progress = 100 if job.status == "completed" else (0 if job.status == "created" else 45)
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
    progress = 100 if job.status == "completed" else (0 if job.status == "created" else 45)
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
    progress = 100 if job.status == "completed" else (0 if job.status == "created" else 45)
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
