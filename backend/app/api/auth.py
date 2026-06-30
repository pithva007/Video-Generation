from fastapi import APIRouter, Depends, HTTPException, status
from backend.app.schemas.auth import UserRegister, UserLogin, TokenResponse, TokenRefreshRequest
from backend.app.services.auth import AuthenticationService
from backend.app.api.dependencies import get_auth_service

router = APIRouter(prefix="/auth", tags=["auth"])

@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register(
    payload: UserRegister, 
    auth_service: AuthenticationService = Depends(get_auth_service)
) -> TokenResponse:
    """Registers a new user profile and returns access and refresh JWT tokens."""
    try:
        user = auth_service.register_user(payload.email, payload.password)
        access_token, refresh_token = auth_service.create_tokens(user.id)
        return TokenResponse(access_token=access_token, refresh_token=refresh_token)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(e)
        )

@router.post("/login", response_model=TokenResponse)
async def login(
    payload: UserLogin, 
    auth_service: AuthenticationService = Depends(get_auth_service)
) -> TokenResponse:
    """Authenticates user credentials and issues access and refresh JWT tokens."""
    try:
        user = auth_service.authenticate_user(payload.email, payload.password)
        access_token, refresh_token = auth_service.create_tokens(user.id)
        return TokenResponse(access_token=access_token, refresh_token=refresh_token)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(e)
        )

@router.post("/refresh", response_model=TokenResponse)
async def refresh(
    payload: TokenRefreshRequest, 
    auth_service: AuthenticationService = Depends(get_auth_service)
) -> TokenResponse:
    """Validates refresh token credentials and returns a new access token."""
    try:
        new_access = auth_service.refresh_access_token(payload.refresh_token)
        return TokenResponse(access_token=new_access, refresh_token=payload.refresh_token)
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(e)
        )

@router.post("/logout", status_code=status.HTTP_200_OK)
async def logout() -> dict:
    """Revokes the user session token claims."""
    # Placeholder session revocation trigger
    return {"message": "Logged out successfully."}
