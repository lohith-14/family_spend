"""Monthly household budget endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.middleware.auth import get_current_membership, require_family_admin
from app.models.family import FamilyMember
from app.schemas.budget_analytics import (
    BudgetCreateRequest,
    BudgetStatusOut,
    BudgetUpdateRequest,
)
from app.services import budget_service
from app.utils.constants import EVENT_BUDGET_UPDATED, EVENT_NOTIFICATION_CREATED
from app.websocket.manager import ws_manager

router = APIRouter(prefix="/budgets", tags=["Budgets"])


@router.post("", response_model=BudgetStatusOut, status_code=status.HTTP_201_CREATED)
async def create_budget(
    payload: BudgetCreateRequest,
    admin_membership: FamilyMember = Depends(require_family_admin),
    db: Session = Depends(get_db),
) -> BudgetStatusOut:
    budget_out, alerts = budget_service.create_budget(db, admin_membership.family_id, payload)
    await ws_manager.broadcast_to_family(
        family_id=admin_membership.family_id,
        event=EVENT_BUDGET_UPDATED,
        data={
            "budget_id": budget_out.id,
            "month": budget_out.month,
            "year": budget_out.year,
            "budget_amount": budget_out.budget_amount,
            "utilization_percent": budget_out.utilization_percent,
            "status": budget_out.status,
        },
    )
    for alert in alerts:
        await ws_manager.broadcast_to_family(
            family_id=admin_membership.family_id,
            event=EVENT_NOTIFICATION_CREATED,
            data=alert,
        )
    return budget_out


@router.get("/current", response_model=BudgetStatusOut)
async def get_current_budget(
    year: int | None = Query(default=None, ge=2000, le=2100),
    month: int | None = Query(default=None, ge=1, le=12),
    membership: FamilyMember = Depends(get_current_membership),
    db: Session = Depends(get_db),
) -> BudgetStatusOut:
    return budget_service.get_current_budget(db, membership.family_id, year, month)


@router.get("/history", response_model=list[BudgetStatusOut])
async def get_budget_history(
    membership: FamilyMember = Depends(get_current_membership),
    db: Session = Depends(get_db),
) -> list[BudgetStatusOut]:
    return budget_service.list_budget_history(db, membership.family_id)


@router.put("/{budget_id}", response_model=BudgetStatusOut)
async def update_budget(
    budget_id: int,
    payload: BudgetUpdateRequest,
    admin_membership: FamilyMember = Depends(require_family_admin),
    db: Session = Depends(get_db),
) -> BudgetStatusOut:
    budget_out, alerts = budget_service.update_budget(
        db, admin_membership.family_id, budget_id, payload
    )
    await ws_manager.broadcast_to_family(
        family_id=admin_membership.family_id,
        event=EVENT_BUDGET_UPDATED,
        data={
            "budget_id": budget_out.id,
            "month": budget_out.month,
            "year": budget_out.year,
            "budget_amount": budget_out.budget_amount,
            "utilization_percent": budget_out.utilization_percent,
            "status": budget_out.status,
        },
    )
    for alert in alerts:
        await ws_manager.broadcast_to_family(
            family_id=admin_membership.family_id,
            event=EVENT_NOTIFICATION_CREATED,
            data=alert,
        )
    return budget_out
