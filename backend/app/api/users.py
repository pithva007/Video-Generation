from fastapi import APIRouter, Depends
from backend.app.schemas.user import UserResponse, UserSettingsUpdate, SettingsSchema
from backend.app.services.user import UserService
from backend.app.models.user import User
from backend.app.api.dependencies import get_current_user, get_user_service

# Use empty prefix so endpoints map directly to /me and /me/settings under the v1 router group
router = APIRouter(prefix="", tags=["users"])

@router.get("/me", response_model=UserResponse)
async def get_me(current_user: User = Depends(get_current_user)) -> UserResponse:
    """Retrieves the authenticated user profile details and settings."""
    return current_user

@router.patch("/me/settings", response_model=SettingsSchema)
@router.patch("/me", response_model=SettingsSchema)  # Add alias to support direct PATCH /me
async def update_settings(
    payload: UserSettingsUpdate,
    current_user: User = Depends(get_current_user),
    user_service: UserService = Depends(get_user_service)
) -> SettingsSchema:
    """Updates global layout ratio and style default values for user workspace."""
    return user_service.update_user_settings(
        user_id=current_user.id,
        default_aspect_ratio=payload.default_aspect_ratio,
        default_style=payload.default_style
    )
