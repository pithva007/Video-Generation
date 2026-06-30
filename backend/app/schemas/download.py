from datetime import datetime
from uuid import UUID
from pydantic import BaseModel

class DownloadResponse(BaseModel):
    project_id: UUID
    download_url: str
    expires_at: datetime
