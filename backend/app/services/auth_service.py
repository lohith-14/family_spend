"""Authentication, token rotation, password reset, and profile service."""

from __future__ import annotations

from datetime import timedelta

from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.family import Family, FamilyMember
from app.models.user import PasswordResetToken, RefreshToken, User
from app.schemas.auth import (
    AuthTokenResponse,
    ChangePasswordRequest,
    ForgotPasswordResponse,
    LoginRequest,
    ProfileUpdateRequest,
    RegisterRequest,
    ResetPasswordRequest,
    UserOut,
)
from app.utils.datetime_utils import ensure_utc, utcnow
from app.utils.security import (
    create_access_token,
    generate_opaque_token,
    hash_opaque_token,
    hash_password,
    needs_rehash,
    verify_password,
)


def build_user_out(db: Session, user: User) -> UserOut:
    """Serialize a User along with active family metadata if present."""
    membership = db.scalar(select(FamilyMember).where(FamilyMember.user_id == user.id))
    family_id: int | None = None
    family_name: str | None = None
    role: str | None = None
    if membership is not None:
        family = db.get(Family, membership.family_id)
        if family is not None:
            family_id = family.id
            family_name = family.family_name
            role = membership.role
    return UserOut(
        id=user.id,
        full_name=user.full_name,
        email=user.email,
        profile_image=user.profile_image,
        is_active=user.is_active,
        family_id=family_id,
        family_name=family_name,
        role=role,
        created_at=user.created_at,
    )


def _issue_token_pair(db: Session, user: User) -> AuthTokenResponse:
    """Create a fresh access JWT and persisted rotating refresh token."""
    settings = get_settings()
    access_token = create_access_token(user_id=user.id, token_version=user.token_version)
    raw_refresh = generate_opaque_token(48)
    refresh_record = RefreshToken(
        user_id=user.id,
        token_hash=hash_opaque_token(raw_refresh),
        expires_at=utcnow() + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
    )
    db.add(refresh_record)
    db.commit()
    db.refresh(user)
    return AuthTokenResponse(
        access_token=access_token,
        refresh_token=raw_refresh,
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user=build_user_out(db, user),
    )


def _revoke_all_user_tokens(db: Session, user: User) -> None:
    """Invalidate all active refresh tokens and bump token_version for access JWTs."""
    now = utcnow()
    db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    user.token_version += 1


def register_user(db: Session, payload: RegisterRequest) -> AuthTokenResponse:
    existing = db.scalar(select(User).where(User.email == payload.email))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    user = User(
        full_name=payload.full_name,
        email=payload.email,
        password_hash=hash_password(payload.password),
        is_active=True,
        token_version=1,
    )
    db.add(user)
    db.flush()
    return _issue_token_pair(db, user)


def authenticate_user(db: Session, payload: LoginRequest) -> AuthTokenResponse:
    user = db.scalar(select(User).where(User.email == payload.email))
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account has been deactivated.",
        )
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(payload.password)
        db.add(user)
    return _issue_token_pair(db, user)


def refresh_access_token(db: Session, raw_refresh_token: str) -> AuthTokenResponse:
    token_hash = hash_opaque_token(raw_refresh_token)
    record = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == token_hash))
    now = utcnow()
    if record is None or record.revoked_at is not None or ensure_utc(record.expires_at) <= now:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token.",
        )

    user = db.get(User, record.user_id)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Account is unavailable.",
        )

    # Rotate refresh token
    record.revoked_at = now
    db.add(record)
    return _issue_token_pair(db, user)


def logout_user(
    db: Session,
    user: User,
    raw_refresh_token: str | None = None,
    revoke_all: bool = False,
) -> None:
    if revoke_all:
        _revoke_all_user_tokens(db, user)
    elif raw_refresh_token:
        token_hash = hash_opaque_token(raw_refresh_token)
        record = db.scalar(
            select(RefreshToken).where(
                RefreshToken.token_hash == token_hash,
                RefreshToken.user_id == user.id,
            )
        )
        if record is not None and record.revoked_at is None:
            record.revoked_at = utcnow()
            db.add(record)
    else:
        # Revoke all tokens when client logs out without specifying a refresh token
        _revoke_all_user_tokens(db, user)
    db.commit()


def request_password_reset(db: Session, email: str) -> ForgotPasswordResponse:
    """Create a short-lived password reset token without revealing account existence."""
    settings = get_settings()
    generic_message = (
        "If an account exists for that email, password reset instructions have been issued."
    )
    user = db.scalar(select(User).where(User.email == email))
    if user is None or not user.is_active:
        return ForgotPasswordResponse(message=generic_message)

    # Invalidate older unused reset tokens for this user
    now = utcnow()
    db.execute(
        update(PasswordResetToken)
        .where(PasswordResetToken.user_id == user.id, PasswordResetToken.used_at.is_(None))
        .values(used_at=now)
    )

    raw_token = generate_opaque_token(32)
    reset_record = PasswordResetToken(
        user_id=user.id,
        token_hash=hash_opaque_token(raw_token),
        expires_at=now + timedelta(minutes=settings.PASSWORD_RESET_EXPIRE_MINUTES),
    )
    db.add(reset_record)
    db.commit()

    # Never expose reset tokens in production; return only for dev/testing when SMTP is unconfigured
    expose_for_dev = settings.APP_ENV in {"development", "testing"} and not settings.SMTP_HOST
    return ForgotPasswordResponse(
        message=generic_message,
        reset_token=raw_token if expose_for_dev else None,
    )


def confirm_password_reset(db: Session, payload: ResetPasswordRequest) -> None:
    token_hash = hash_opaque_token(payload.token)
    record = db.scalar(
        select(PasswordResetToken).where(PasswordResetToken.token_hash == token_hash)
    )
    now = utcnow()
    if record is None or record.used_at is not None or ensure_utc(record.expires_at) <= now:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired password reset token.",
        )

    user = db.get(User, record.user_id)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unable to reset password for this account.",
        )

    user.password_hash = hash_password(payload.new_password)
    record.used_at = now
    _revoke_all_user_tokens(db, user)
    db.add(user)
    db.add(record)
    db.commit()


def change_password(
    db: Session, user: User, payload: ChangePasswordRequest
) -> AuthTokenResponse:
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect.",
        )
    if payload.current_password == payload.new_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password must be different from your current password.",
        )
    user.password_hash = hash_password(payload.new_password)
    _revoke_all_user_tokens(db, user)
    db.add(user)
    return _issue_token_pair(db, user)


def update_profile(db: Session, user: User, payload: ProfileUpdateRequest) -> UserOut:
    user.full_name = payload.full_name
    if payload.profile_image is not None:
        user.profile_image = payload.profile_image.strip() or None
    db.add(user)
    db.commit()
    db.refresh(user)
    return build_user_out(db, user)
