from datetime import datetime
from uuid import UUID
from pydantic import BaseModel, Field

class SettingsSchema(BaseModel):
    default_aspect_ratio: str
    default_style: str
    updated_at: datetime

    class Config:
        from_attributes = True


class UserResponse(BaseModel):
    id: UUID
    email: str
    is_active: bool
    created_at: datetime
    settings: SettingsSchema

    class Config:
        from_attributes = True


class UserSettingsUpdate(BaseModel):
    default_aspect_ratio: str = Field("9:16", description="Aspect ratio: '9:16', '16:9', '1:1'")
    default_style: str = Field("cinematic", description="Default style target")
