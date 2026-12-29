"""Family creation, invitation, membership, and settings endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.middleware.auth import (
    get_current_membership,
    get_current_user,
    require_family_admin,
)
from app.models.family import FamilyMember
from app.models.user import User
from app.schemas.common import MessageResponse
from app.schemas.family import (
    FamilyCreateRequest,
    FamilyJoinRequest,
    FamilyMemberOut,
    FamilyOut,
    FamilySettingsUpdateRequest,
)
from app.services import family_service
from app.utils.constants import EVENT_FAMILY_UPDATED, EVENT_MEMBER_JOINED, EVENT_MEMBER_REMOVED
from app.websocket.manager import ws_manager

router = APIRouter(prefix="/families", tags=["Families"])


@router.post("", response_model=FamilyOut, status_code=status.HTTP_201_CREATED)
async def create_family(
    payload: FamilyCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FamilyOut:
    return family_service.create_family(db, current_user, payload)


@router.post("/join", response_model=FamilyOut)
async def join_family(
    payload: FamilyJoinRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FamilyOut:
    family_out, event_data = family_service.join_family(db, current_user, payload)
    await ws_manager.broadcast_to_family(
        family_id=family_out.id,
        event=EVENT_MEMBER_JOINED,
        data=event_data,
    )
    return family_out


@router.get("/current", response_model=FamilyOut)
async def get_current_family(
    membership: FamilyMember = Depends(get_current_membership),
    db: Session = Depends(get_db),
) -> FamilyOut:
    return family_service.get_current_family(db, membership)


@router.get("/members", response_model=list[FamilyMemberOut])
async def get_family_members(
    membership: FamilyMember = Depends(get_current_membership),
    db: Session = Depends(get_db),
) -> list[FamilyMemberOut]:
    return family_service.list_family_members(db, membership.family_id)


@router.put("/settings", response_model=FamilyOut)
async def update_family_settings(
    payload: FamilySettingsUpdateRequest,
    admin_membership: FamilyMember = Depends(require_family_admin),
    db: Session = Depends(get_db),
) -> FamilyOut:
    family_out = family_service.update_family_settings(db, admin_membership, payload)
    await ws_manager.broadcast_to_family(
        family_id=family_out.id,
        event=EVENT_FAMILY_UPDATED,
        data={"family_name": family_out.family_name},
    )
    return family_out


@router.post("/regenerate-invite", response_model=FamilyOut)
async def regenerate_invite_code(
    admin_membership: FamilyMember = Depends(require_family_admin),
    db: Session = Depends(get_db),
) -> FamilyOut:
    return family_service.regenerate_invite_code(db, admin_membership)


@router.delete("/members/{member_id}", response_model=MessageResponse)
async def remove_member(
    member_id: int,
    admin_membership: FamilyMember = Depends(require_family_admin),
    db: Session = Depends(get_db),
) -> MessageResponse:
    event_data = family_service.remove_family_member(db, admin_membership, member_id)
    await ws_manager.broadcast_to_family(
        family_id=admin_membership.family_id,
        event=EVENT_MEMBER_REMOVED,
        data=event_data,
    )
    await ws_manager.disconnect_user_from_family(
        family_id=admin_membership.family_id,
        user_id=event_data["user_id"],
    )
    return MessageResponse(message="Family member removed successfully.")
