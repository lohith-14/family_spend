"""FastAPI authentication and family-level authorization dependencies."""

from __future__ import annotations

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.family import FamilyMember
from app.models.user import User
from app.utils.constants import ROLE_ADMIN
from app.utils.security import decode_access_token

bearer_scheme = HTTPBearer(auto_error=False)


def _unauthorized(detail: str = "Could not validate credentials.") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_user_from_access_token(token: str, db: Session) -> User | None:
    """Validate a JWT access token and return the active User, or None if invalid."""
    try:
        payload = decode_access_token(token)
        user_id = int(payload["sub"])
        token_version = int(payload["ver"])
    except (jwt.PyJWTError, KeyError, TypeError, ValueError):
        return None

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        return None
    if user.token_version != token_version:
        return None
    return user


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Extract and validate the authenticated user from the Authorization Bearer header."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise _unauthorized("Authentication required.")

    user = get_user_from_access_token(credentials.credentials, db)
    if user is None:
        raise _unauthorized("Invalid or expired authentication token.")
    return user


def get_current_membership(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FamilyMember:
    """Return the authenticated user's active family membership or 403."""
    membership = db.scalar(
        select(FamilyMember).where(FamilyMember.user_id == current_user.id)
    )
    if membership is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You must create or join a family to access this resource.",
        )
    return membership


def require_family_admin(
    membership: FamilyMember = Depends(get_current_membership),
) -> FamilyMember:
    """Ensure the authenticated user is an admin of their current family."""
    if membership.role != ROLE_ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only family administrators can perform this action.",
        )
    return membership
