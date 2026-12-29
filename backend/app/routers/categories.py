"""Expense category endpoints (12 defaults + admin custom categories)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.middleware.auth import get_current_membership, require_family_admin
from app.models.family import FamilyMember
from app.schemas.category import CategoryCreateRequest, CategoryOut
from app.schemas.common import MessageResponse
from app.services import category_service
from app.utils.constants import EVENT_CATEGORY_CREATED
from app.websocket.manager import ws_manager

router = APIRouter(prefix="/categories", tags=["Categories"])


@router.get("", response_model=list[CategoryOut])
async def list_categories(
    membership: FamilyMember = Depends(get_current_membership),
    db: Session = Depends(get_db),
) -> list[CategoryOut]:
    return category_service.list_categories(db, membership.family_id)


@router.post("", response_model=CategoryOut, status_code=status.HTTP_201_CREATED)
async def create_category(
    payload: CategoryCreateRequest,
    admin_membership: FamilyMember = Depends(require_family_admin),
    db: Session = Depends(get_db),
) -> CategoryOut:
    category = category_service.create_custom_category(db, admin_membership.family_id, payload)
    await ws_manager.broadcast_to_family(
        family_id=admin_membership.family_id,
        event=EVENT_CATEGORY_CREATED,
        data={
            "category_id": category.id,
            "category_name": category.category_name,
            "icon": category.icon,
        },
    )
    return category


@router.delete("/{category_id}", response_model=MessageResponse)
async def delete_category(
    category_id: int,
    admin_membership: FamilyMember = Depends(require_family_admin),
    db: Session = Depends(get_db),
) -> MessageResponse:
    category_service.delete_custom_category(db, admin_membership.family_id, category_id)
    return MessageResponse(message="Custom category deleted successfully.")
