import uuid
from io import BytesIO
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, status
from sqlalchemy.orm import Session
from backend.app.schemas.upload import UploadResponse
from backend.app.schemas.download import DownloadResponse
from backend.app.models.user import User
from backend.app.models.project import Upload
from backend.app.repositories.upload import upload_repository
from backend.app.services.storage import StorageService
from backend.app.services.validation import ValidationService
from backend.app.api.dependencies import get_current_user, get_storage_service, get_validation_service, get_db

router = APIRouter(prefix="/storage", tags=["storage"])

@router.post("/upload", response_model=UploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_file(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    storage_service: StorageService = Depends(get_storage_service),
    validation_service: ValidationService = Depends(get_validation_service),
    db: Session = Depends(get_db)
) -> UploadResponse:
    """Uploads a visual or audio asset overlay to local/cloud S3 storage, checking sizes."""
    # Read file buffer to measure size
    contents = await file.read()
    size_bytes = len(contents)
    
    # Enforce size and type constraints
    validation_service.validate_uploaded_file(size_bytes, file.content_type or "")

    # Generate distinct file key
    file_ext = file.filename.split(".")[-1] if "." in (file.filename or "") else "bin"
    file_key = f"uploads/{current_user.id}/{uuid.uuid4()}.{file_ext}"
    
    # Send binary to storage provider
    await storage_service.upload_asset(
        file_path=file_key,
        data=BytesIO(contents),
        content_type=file.content_type or "application/octet-stream"
    )

    # Save details to DB Upload record
    db_upload = upload_repository.create(
        db,
        obj_in={
            "user_id": current_user.id,
            "file_name": file.filename or "unknown",
            "file_path": file_key,
            "content_type": file.content_type or "application/octet-stream",
            "size_bytes": size_bytes
        }
    )

    return db_upload

@router.get("/download/{upload_id}", response_model=DownloadResponse)
async def get_download_link(
    upload_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    storage_service: StorageService = Depends(get_storage_service),
    db: Session = Depends(get_db)
) -> DownloadResponse:
    """Generates an expiring presigned storage URL to retrieve user uploaded asset."""
    upload_record = upload_repository.get(db, upload_id)
    if not upload_record or str(upload_record.user_id) != str(current_user.id) or upload_record.is_deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Asset upload record not found."
        )

    # Generate expiring link
    url = await storage_service.generate_download_url(upload_record.file_path, expiration_seconds=3600)
    
    from datetime import datetime, timezone, timedelta
    return DownloadResponse(
        project_id=upload_record.id,  # Map upload ID as key identifier
        download_url=url,
        expires_at=datetime.now(timezone.utc) + timedelta(hours=1)
    )
