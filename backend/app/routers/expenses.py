"""Expense CRUD endpoints with post-commit WebSocket broadcasting."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.middleware.auth import get_current_membership, get_current_user
from app.models.family import FamilyMember
from app.models.user import User
from app.schemas.common import MessageResponse, PaginatedResponse
from app.schemas.expense import ExpenseCreateRequest, ExpenseOut, ExpenseUpdateRequest
from app.services import expense_service
from app.utils.constants import (
    EVENT_EXPENSE_CREATED,
    EVENT_EXPENSE_DELETED,
    EVENT_EXPENSE_UPDATED,
    EVENT_NOTIFICATION_CREATED,
)
from app.websocket.manager import ws_manager

router = APIRouter(prefix="/expenses", tags=["Expenses"])


@router.post("", response_model=ExpenseOut, status_code=status.HTTP_201_CREATED)
async def create_expense(
    payload: ExpenseCreateRequest,
    current_user: User = Depends(get_current_user),
    membership: FamilyMember = Depends(get_current_membership),
    db: Session = Depends(get_db),
) -> ExpenseOut:
    expense_out, event_data, budget_alerts = expense_service.create_expense(
        db, current_user, membership, payload
    )
    await ws_manager.broadcast_to_family(
        family_id=membership.family_id,
        event=EVENT_EXPENSE_CREATED,
        data=event_data,
    )
    for alert in budget_alerts:
        await ws_manager.broadcast_to_family(
            family_id=membership.family_id,
            event=EVENT_NOTIFICATION_CREATED,
            data=alert,
        )
    return expense_out


@router.get("", response_model=PaginatedResponse[ExpenseOut])
async def list_expenses(
    search: str | None = Query(default=None, max_length=120),
    category_id: int | None = Query(default=None, gt=0),
    member_id: int | None = Query(default=None, gt=0, description="Filter by creator user_id"),
    date_from: date | None = Query(default=None),
    date_to: date | None = Query(default=None),
    min_amount: Decimal | None = Query(default=None, ge=0),
    max_amount: Decimal | None = Query(default=None, ge=0),
    sort: Literal["newest", "oldest"] = Query(default="newest"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    membership: FamilyMember = Depends(get_current_membership),
    db: Session = Depends(get_db),
) -> PaginatedResponse[ExpenseOut]:
    return expense_service.list_expenses(
        db=db,
        membership=membership,
        search=search,
        category_id=category_id,
        member_user_id=member_id,
        date_from=date_from,
        date_to=date_to,
        min_amount=min_amount,
        max_amount=max_amount,
        sort=sort,
        page=page,
        page_size=page_size,
    )


@router.get("/{expense_id}", response_model=ExpenseOut)
async def get_expense(
    expense_id: int,
    membership: FamilyMember = Depends(get_current_membership),
    db: Session = Depends(get_db),
) -> ExpenseOut:
    return expense_service.get_expense(db, membership, expense_id)


@router.put("/{expense_id}", response_model=ExpenseOut)
async def update_expense(
    expense_id: int,
    payload: ExpenseUpdateRequest,
    membership: FamilyMember = Depends(get_current_membership),
    db: Session = Depends(get_db),
) -> ExpenseOut:
    expense_out, event_data, budget_alerts = expense_service.update_expense(
        db, membership, expense_id, payload
    )
    await ws_manager.broadcast_to_family(
        family_id=membership.family_id,
        event=EVENT_EXPENSE_UPDATED,
        data=event_data,
    )
    for alert in budget_alerts:
        await ws_manager.broadcast_to_family(
            family_id=membership.family_id,
            event=EVENT_NOTIFICATION_CREATED,
            data=alert,
        )
    return expense_out


@router.delete("/{expense_id}", response_model=MessageResponse)
async def delete_expense(
    expense_id: int,
    membership: FamilyMember = Depends(get_current_membership),
    db: Session = Depends(get_db),
) -> MessageResponse:
    event_data = expense_service.delete_expense(db, membership, expense_id)
    await ws_manager.broadcast_to_family(
        family_id=membership.family_id,
        event=EVENT_EXPENSE_DELETED,
        data=event_data,
    )
    return MessageResponse(message="Expense deleted successfully.")
