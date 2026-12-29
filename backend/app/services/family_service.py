"""Family creation, invitation codes, membership, and settings service."""

from __future__ import annotations

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.family import Family, FamilyMember
from app.models.user import User
from app.schemas.family import (
    FamilyCreateRequest,
    FamilyJoinRequest,
    FamilyMemberOut,
    FamilyOut,
    FamilySettingsUpdateRequest,
)
from app.services.notification_service import notify_family_members
from app.utils.constants import NOTIF_MEMBER_JOINED, NOTIF_MEMBER_REMOVED, ROLE_ADMIN, ROLE_MEMBER
from app.utils.security import generate_invite_code


def _generate_unique_invite_code(db: Session) -> str:
    for _ in range(20):
        code = generate_invite_code(8)
        exists = db.scalar(select(Family.id).where(Family.invite_code == code))
        if exists is None:
            return code
    raise HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail="Could not generate a unique invitation code.",
    )


def build_family_out(db: Session, family: Family, current_user_role: str) -> FamilyOut:
    member_count = db.scalar(
        select(func.count(FamilyMember.id)).where(FamilyMember.family_id == family.id)
    ) or 0
    return FamilyOut(
        id=family.id,
        family_name=family.family_name,
        invite_code=family.invite_code,
        created_by=family.created_by,
        member_count=int(member_count),
        current_user_role=current_user_role,
        created_at=family.created_at,
        updated_at=family.updated_at,
    )


def create_family(db: Session, user: User, payload: FamilyCreateRequest) -> FamilyOut:
    existing = db.scalar(select(FamilyMember).where(FamilyMember.user_id == user.id))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You already belong to a family.",
        )

    family = Family(
        family_name=payload.family_name,
        invite_code=_generate_unique_invite_code(db),
        created_by=user.id,
    )
    db.add(family)
    db.flush()

    membership = FamilyMember(
        family_id=family.id,
        user_id=user.id,
        role=ROLE_ADMIN,
    )
    db.add(membership)
    db.commit()
    db.refresh(family)
    return build_family_out(db, family, ROLE_ADMIN)


def join_family(
    db: Session, user: User, payload: FamilyJoinRequest
) -> tuple[FamilyOut, dict]:
    existing = db.scalar(select(FamilyMember).where(FamilyMember.user_id == user.id))
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You already belong to a family.",
        )

    family = db.scalar(select(Family).where(Family.invite_code == payload.invite_code))
    if family is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invalid invitation code.",
        )

    membership = FamilyMember(
        family_id=family.id,
        user_id=user.id,
        role=ROLE_MEMBER,
    )
    db.add(membership)
    db.flush()

    notify_family_members(
        db=db,
        family_id=family.id,
        title="New member joined",
        message=f"{user.full_name} joined {family.family_name}.",
        notification_type=NOTIF_MEMBER_JOINED,
        exclude_user_id=user.id,
    )

    db.commit()
    db.refresh(family)
    db.refresh(membership)

    event_data = {
        "member_id": membership.id,
        "user_id": user.id,
        "full_name": user.full_name,
        "role": membership.role,
    }
    return build_family_out(db, family, ROLE_MEMBER), event_data


def get_current_family(db: Session, membership: FamilyMember) -> FamilyOut:
    family = db.get(Family, membership.family_id)
    if family is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Family not found.",
        )
    return build_family_out(db, family, membership.role)


def list_family_members(db: Session, family_id: int) -> list[FamilyMemberOut]:
    rows = db.execute(
        select(FamilyMember, User)
        .join(User, User.id == FamilyMember.user_id)
        .where(FamilyMember.family_id == family_id)
        .order_by(FamilyMember.role.asc(), FamilyMember.joined_at.asc())
    ).all()
    return [
        FamilyMemberOut(
            id=member.id,
            user_id=user.id,
            full_name=user.full_name,
            email=user.email,
            profile_image=user.profile_image,
            role=member.role,
            joined_at=member.joined_at,
        )
        for member, user in rows
    ]


def update_family_settings(
    db: Session, membership: FamilyMember, payload: FamilySettingsUpdateRequest
) -> FamilyOut:
    family = db.get(Family, membership.family_id)
    if family is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Family not found.",
        )
    family.family_name = payload.family_name
    db.add(family)
    db.commit()
    db.refresh(family)
    return build_family_out(db, family, membership.role)


def regenerate_invite_code(db: Session, membership: FamilyMember) -> FamilyOut:
    family = db.get(Family, membership.family_id)
    if family is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Family not found.",
        )
    family.invite_code = _generate_unique_invite_code(db)
    db.add(family)
    db.commit()
    db.refresh(family)
    return build_family_out(db, family, membership.role)


def remove_family_member(
    db: Session, admin_membership: FamilyMember, member_id: int
) -> dict:
    """Remove a member strictly within the admin's own family."""
    target = db.scalar(
        select(FamilyMember).where(
            FamilyMember.id == member_id,
            FamilyMember.family_id == admin_membership.family_id,
        )
    )
    if target is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Family member not found.",
        )
    if target.id == admin_membership.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Administrators cannot remove themselves from the family.",
        )

    removed_user = db.get(User, target.user_id)
    removed_name = removed_user.full_name if removed_user else "Member"
    removed_user_id = target.user_id

    db.delete(target)
    db.flush()

    notify_family_members(
        db=db,
        family_id=admin_membership.family_id,
        title="Member removed",
        message=f"{removed_name} was removed from the family.",
        notification_type=NOTIF_MEMBER_REMOVED,
        exclude_user_id=admin_membership.user_id,
    )
    db.commit()

    return {
        "member_id": member_id,
        "user_id": removed_user_id,
        "full_name": removed_name,
    }
