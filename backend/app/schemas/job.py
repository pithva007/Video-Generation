from datetime import datetime
from typing import List, Optional
from uuid import UUID
from pydantic import BaseModel

class GenerateRequest(BaseModel):
    project_id: UUID


class GenerateResponse(BaseModel):
    job_id: UUID
    project_id: UUID
    status: str
    created_at: datetime


class JobLogItem(BaseModel):
    created_at: datetime
    log_level: str
    message: str

    class Config:
        from_attributes = True


class JobResponse(BaseModel):
    job_id: UUID
    project_id: UUID
    status: str
    progress_percent: int
    error_message: Optional[str] = None
    failure_stage: Optional[str] = None
    failure_reason: Optional[str] = None
    logs: List[JobLogItem]
    created_at: datetime

    class Config:
        from_attributes = True


class JobOutputResponse(BaseModel):
    """Signed output links for a completed generation job."""

    job_id: UUID
    video_url: str
    subtitle_url: Optional[str] = None
