"""Authentication and user profile endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.middleware.auth import get_current_user
from app.middleware.rate_limit import auth_rate_limit
from app.models.user import User
from app.schemas.auth import (
    AuthTokenResponse,
    ChangePasswordRequest,
    ForgotPasswordRequest,
    ForgotPasswordResponse,
    LoginRequest,
    LogoutRequest,
    ProfileUpdateRequest,
    RefreshRequest,
    RegisterRequest,
    ResetPasswordRequest,
    UserOut,
)
from app.schemas.common import MessageResponse
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post(
    "/register",
    response_model=AuthTokenResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(auth_rate_limit)],
)
def register(payload: RegisterRequest, db: Session = Depends(get_db)) -> AuthTokenResponse:
    return auth_service.register_user(db, payload)


@router.post(
    "/login",
    response_model=AuthTokenResponse,
    dependencies=[Depends(auth_rate_limit)],
)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> AuthTokenResponse:
    return auth_service.authenticate_user(db, payload)


@router.post(
    "/refresh",
    response_model=AuthTokenResponse,
    dependencies=[Depends(auth_rate_limit)],
)
def refresh_token(payload: RefreshRequest, db: Session = Depends(get_db)) -> AuthTokenResponse:
    return auth_service.refresh_access_token(db, payload.refresh_token)


@router.post("/logout", response_model=MessageResponse)
def logout(
    payload: LogoutRequest | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    auth_service.logout_user(
        db=db,
        user=current_user,
        raw_refresh_token=payload.refresh_token if payload else None,
        revoke_all=payload.revoke_all if payload else False,
    )
    return MessageResponse(message="Logged out successfully.")


@router.get("/me", response_model=UserOut)
def get_me(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserOut:
    return auth_service.build_user_out(db, current_user)


@router.put("/profile", response_model=UserOut)
def update_profile(
    payload: ProfileUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserOut:
    return auth_service.update_profile(db, current_user, payload)


@router.post(
    "/forgot-password",
    response_model=ForgotPasswordResponse,
    dependencies=[Depends(auth_rate_limit)],
)
def forgot_password(
    payload: ForgotPasswordRequest,
    db: Session = Depends(get_db),
) -> ForgotPasswordResponse:
    return auth_service.request_password_reset(db, payload.email)


@router.post(
    "/reset-password",
    response_model=MessageResponse,
    dependencies=[Depends(auth_rate_limit)],
)
def reset_password(
    payload: ResetPasswordRequest,
    db: Session = Depends(get_db),
) -> MessageResponse:
    auth_service.confirm_password_reset(db, payload)
    return MessageResponse(message="Password has been reset successfully. Please log in again.")


@router.post("/change-password", response_model=AuthTokenResponse)
def change_password(
    payload: ChangePasswordRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AuthTokenResponse:
    return auth_service.change_password(db, current_user, payload)
