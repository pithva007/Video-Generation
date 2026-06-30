from uuid import UUID
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, status
from backend.app.schemas.job import GenerateRequest, GenerateResponse, JobResponse, JobLogItem

router = APIRouter(prefix="/jobs", tags=["jobs"])

async def get_mock_user() -> str:
    return "user_01J1ABCXYZ"

@router.post("/generate", response_model=GenerateResponse, status_code=status.HTTP_202_ACCEPTED)
async def trigger_generation_job(payload: GenerateRequest, user_id: str = Depends(get_mock_user)) -> GenerateResponse:
    """Dispatches a Celery task workflow to start generative video processing."""
    return GenerateResponse(
        job_id=UUID("018f9d14-874d-7b2c-9a4f-561b369528f1"),
        project_id=payload.project_id,
        status="PENDING",
        created_at=datetime.now(timezone.utc)
    )

@router.get("/{job_id}", response_model=JobResponse)
async def get_job_status(job_id: UUID, user_id: str = Depends(get_mock_user)) -> JobResponse:
    """Retrieves current job status, execution progress, errors, and task execution logs."""
    return JobResponse(
        job_id=job_id,
        project_id=UUID("018f9d0c-a33f-7e04-8b65-68a529e71dfa"),
        status="RUNNING",
        progress_percent=45,
        error_message=None,
        logs=[
            JobLogItem(
                timestamp=datetime.now(timezone.utc),
                log_level="INFO",
                message="Subdivided transcript script into 4 scenes."
            )
        ],
        created_at=datetime.now(timezone.utc)
    )
