import pytest
from sqlalchemy.orm import Session
from backend.app.services.auth import AuthenticationService
from backend.app.exceptions.custom_exceptions import AuthenticationError

def test_user_registration_and_login(db_session: Session):
    service = AuthenticationService(db_session)
    
    # 1. Register User
    user = service.register_user(
        email="test_auth@domain.com",
        plain_password="secure_password_123"
    )
    assert user.email == "test_auth@domain.com"
    assert user.is_active is True
    assert user.settings is not None

    # 2. Authenticate Success
    auth_user = service.authenticate_user(
        email="test_auth@domain.com",
        plain_password="secure_password_123"
    )
    assert auth_user.id == user.id

    # 3. Authenticate Failure
    with pytest.raises(AuthenticationError):
        service.authenticate_user(
            email="test_auth@domain.com",
            plain_password="wrong_password"
        )


def test_token_issuance_and_refresh(db_session: Session):
    service = AuthenticationService(db_session)
    user = service.register_user(
        email="token_test@domain.com",
        plain_password="secure_password_123"
    )

    # Issue Tokens
    access_token, refresh_token = service.create_tokens(user.id)
    assert access_token is not None
    assert refresh_token is not None

    # Verify Access Token
    verified_user = service.verify_access_token(access_token)
    assert verified_user.id == user.id

    # Refresh Token
    new_access = service.refresh_access_token(refresh_token)
    assert new_access is not None
    assert new_access != access_token

    # Verify Refreshed Access Token
    refreshed_user = service.verify_access_token(new_access)
    assert refreshed_user.id == user.id
