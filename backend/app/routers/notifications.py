"""In-app family notification endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.middleware.auth import get_current_membership
from app.models.family import FamilyMember
from app.schemas.budget_analytics import NotificationListOut, NotificationOut
from app.schemas.common import MessageResponse
from app.services import notification_service

router = APIRouter(prefix="/notifications", tags=["Notifications"])


@router.get("", response_model=NotificationListOut)
async def list_notifications(
    unread_only: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    membership: FamilyMember = Depends(get_current_membership),
    db: Session = Depends(get_db),
) -> NotificationListOut:
    return notification_service.list_notifications(
        db=db,
        family_id=membership.family_id,
        user_id=membership.user_id,
        limit=limit,
        unread_only=unread_only,
    )


@router.put("/read-all", response_model=MessageResponse)
async def mark_all_read(
    membership: FamilyMember = Depends(get_current_membership),
    db: Session = Depends(get_db),
) -> MessageResponse:
    updated = notification_service.mark_all_notifications_read(
        db=db,
        family_id=membership.family_id,
        user_id=membership.user_id,
    )
    return MessageResponse(message=f"Marked {updated} notification(s) as read.")


@router.put("/{notification_id}/read", response_model=NotificationOut)
async def mark_notification_read(
    notification_id: int,
    membership: FamilyMember = Depends(get_current_membership),
    db: Session = Depends(get_db),
) -> NotificationOut:
    notif = notification_service.mark_notification_read(
        db=db,
        family_id=membership.family_id,
        user_id=membership.user_id,
        notification_id=notification_id,
    )
    if notif is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Notification not found.",
        )
    return notif
