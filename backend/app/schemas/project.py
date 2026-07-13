from datetime import datetime
from typing import Optional
from uuid import UUID
from pydantic import BaseModel, Field, field_validator

try:
    import bleach  # type: ignore[import-untyped]
    _BLEACH_AVAILABLE = True
except ImportError:
    _BLEACH_AVAILABLE = False


def _strip_html(value: str) -> str:
    """Remove all HTML tags from a string using bleach, falling back to a basic strip."""
    if _BLEACH_AVAILABLE:
        return bleach.clean(value, tags=[], strip=True)
    import re
    return re.sub(r"<[^>]+>", "", value)


class ProjectCreate(BaseModel):
    title: str = Field(..., max_length=100, description="Title of the short video project")
    script: str = Field(..., max_length=5000, description="Video narration script transcript")
    duration: float = Field(..., ge=5.0, le=180.0, description="Target duration in seconds")
    aspect_ratio: str = Field("9:16", description="Display layout: '9:16', '16:9', or '1:1'")
    style: str = Field("cinematic", description="Visual aesthetics style target")

    @field_validator("title", mode="before")
    @classmethod
    def sanitize_title(cls, val: str) -> str:
        return _strip_html(val)

    @field_validator("script", mode="before")
    @classmethod
    def sanitize_script(cls, val: str) -> str:
        return _strip_html(val)

    @field_validator("aspect_ratio")
    @classmethod
    def validate_ratio(cls, val: str) -> str:
        if val not in ["9:16", "16:9", "1:1"]:
            raise ValueError("Aspect ratio must be one of: '9:16', '16:9', '1:1'")
        return val


class ProjectUpdate(BaseModel):
    title: Optional[str] = Field(None, max_length=100)
    script: Optional[str] = Field(None, max_length=5000)
    duration: Optional[float] = Field(None, ge=5.0, le=180.0)
    aspect_ratio: Optional[str] = Field(None)
    style: Optional[str] = Field(None)

    @field_validator("title", mode="before")
    @classmethod
    def sanitize_title(cls, val: Optional[str]) -> Optional[str]:
        return _strip_html(val) if val is not None else val

    @field_validator("script", mode="before")
    @classmethod
    def sanitize_script(cls, val: Optional[str]) -> Optional[str]:
        return _strip_html(val) if val is not None else val

    @field_validator("aspect_ratio")
    @classmethod
    def validate_ratio(cls, val: Optional[str]) -> Optional[str]:
        if val is not None and val not in ["9:16", "16:9", "1:1"]:
            raise ValueError("Aspect ratio must be one of: '9:16', '16:9', '1:1'")
        return val


class ProjectResponse(BaseModel):
    id: UUID
    title: str
    script: str
    duration: float
    aspect_ratio: str
    style: str
    status: str
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class ProjectListItem(BaseModel):
    id: UUID
    title: str
    status: str
    created_at: datetime

    class Config:
        from_attributes = True


class PromoteRequest(BaseModel):
    lane: str = Field(
        default="i2v",
        description="Premium lane to re-render on. Only 'i2v' (image-to-video) today.",
    )


class PromoteResponse(BaseModel):
    """A promotion is a paid re-render, so the projected cost is returned up front."""

    job_id: UUID
    project_id: UUID
    lane: str
    projected_cost_usd: float
