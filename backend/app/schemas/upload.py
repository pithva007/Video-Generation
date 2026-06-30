from datetime import datetime
from uuid import UUID
from pydantic import BaseModel

class UploadResponse(BaseModel):
    id: UUID
    file_name: str
    file_path: str
    content_type: str
    size_bytes: int
    created_at: datetime

    class Config:
        from_attributes = True
