"""Expense CRUD, pagination, filtering, search, and permission checks."""

from __future__ import annotations

import math
from datetime import date
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import asc, desc, func, select
from sqlalchemy.orm import Session

from app.models.category import Category
from app.models.expense import Expense
from app.models.family import FamilyMember
from app.models.user import User
from app.schemas.common import PaginatedResponse
from app.schemas.expense import ExpenseCreateRequest, ExpenseOut, ExpenseUpdateRequest
from app.services.category_service import get_accessible_category
from app.services.notification_service import (
    check_and_create_budget_notifications,
    notify_family_members,
)
from app.utils.constants import NOTIF_EXPENSE_ADDED, ROLE_ADMIN
from app.utils.security import quantize_money


def _serialize_expense(
    expense: Expense,
    added_by_name: str,
    category_name: str,
    category_icon: str,
    viewer_membership: FamilyMember,
) -> ExpenseOut:
    is_owner = expense.user_id == viewer_membership.user_id
    is_admin = viewer_membership.role == ROLE_ADMIN
    can_modify = is_owner or is_admin
    return ExpenseOut(
        id=expense.id,
        family_id=expense.family_id,
        user_id=expense.user_id,
        added_by_name=added_by_name,
        category_id=expense.category_id,
        category_name=category_name,
        category_icon=category_icon,
        amount=float(quantize_money(expense.amount)),
        description=expense.description,
        expense_date=expense.expense_date,
        created_at=expense.created_at,
        updated_at=expense.updated_at,
        can_edit=can_modify,
        can_delete=can_modify,
    )


def _format_amount_inr(amount: Decimal) -> str:
    if amount == int(amount):
        return f"₹{int(amount):,}"
    return f"₹{amount:,.2f}"


def create_expense(
    db: Session,
    user: User,
    membership: FamilyMember,
    payload: ExpenseCreateRequest,
) -> tuple[ExpenseOut, dict, list[dict]]:
    category = get_accessible_category(db, membership.family_id, payload.category_id)

    expense = Expense(
        family_id=membership.family_id,
        user_id=user.id,
        category_id=category.id,
        amount=payload.amount,
        description=payload.description,
        expense_date=payload.expense_date,
        is_deleted=False,
    )
    db.add(expense)
    db.flush()

    desc_text = payload.description or category.category_name.lower()
    notify_family_members(
        db=db,
        family_id=membership.family_id,
        title=f"New {category.category_name} expense",
        message=f"{user.full_name} added {_format_amount_inr(payload.amount)} for {desc_text}.",
        notification_type=NOTIF_EXPENSE_ADDED,
        exclude_user_id=user.id,
    )

    budget_alerts = check_and_create_budget_notifications(
        db=db,
        family_id=membership.family_id,
        year=payload.expense_date.year,
        month=payload.expense_date.month,
    )

    db.commit()
    db.refresh(expense)

    expense_out = _serialize_expense(
        expense=expense,
        added_by_name=user.full_name,
        category_name=category.category_name,
        category_icon=category.icon,
        viewer_membership=membership,
    )
    event_data = {
        "expense_id": expense.id,
        "amount": expense_out.amount,
        "category": category.category_name,
        "category_id": category.id,
        "description": expense.description,
        "expense_date": expense.expense_date.isoformat(),
        "created_by": user.full_name,
        "user_id": user.id,
    }
    return expense_out, event_data, budget_alerts


def get_expense(
    db: Session,
    membership: FamilyMember,
    expense_id: int,
) -> ExpenseOut:
    row = db.execute(
        select(Expense, User.full_name, Category.category_name, Category.icon)
        .join(User, User.id == Expense.user_id)
        .join(Category, Category.id == Expense.category_id)
        .where(
            Expense.id == expense_id,
            Expense.family_id == membership.family_id,
            Expense.is_deleted.is_(False),
        )
    ).first()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Expense not found.",
        )
    expense, user_name, cat_name, cat_icon = row
    return _serialize_expense(expense, user_name, cat_name, cat_icon, membership)


def list_expenses(
    db: Session,
    membership: FamilyMember,
    search: str | None = None,
    category_id: int | None = None,
    member_user_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    min_amount: Decimal | None = None,
    max_amount: Decimal | None = None,
    sort: str = "newest",
    page: int = 1,
    page_size: int = 20,
) -> PaginatedResponse[ExpenseOut]:
    conditions = [
        Expense.family_id == membership.family_id,
        Expense.is_deleted.is_(False),
    ]
    if search:
        term = f"%{search.strip().lower()}%"
        conditions.append(func.lower(func.coalesce(Expense.description, "")).like(term))
    if category_id is not None:
        conditions.append(Expense.category_id == category_id)
    if member_user_id is not None:
        conditions.append(Expense.user_id == member_user_id)
    if date_from is not None:
        conditions.append(Expense.expense_date >= date_from)
    if date_to is not None:
        conditions.append(Expense.expense_date <= date_to)
    if min_amount is not None:
        conditions.append(Expense.amount >= quantize_money(min_amount))
    if max_amount is not None:
        conditions.append(Expense.amount <= quantize_money(max_amount))

    total = db.scalar(select(func.count(Expense.id)).where(*conditions)) or 0
    order_clause = (
        (asc(Expense.expense_date), asc(Expense.id))
        if sort == "oldest"
        else (desc(Expense.expense_date), desc(Expense.id))
    )

    offset = (page - 1) * page_size
    rows = db.execute(
        select(Expense, User.full_name, Category.category_name, Category.icon)
        .join(User, User.id == Expense.user_id)
        .join(Category, Category.id == Expense.category_id)
        .where(*conditions)
        .order_by(*order_clause)
        .offset(offset)
        .limit(page_size)
    ).all()

    items = [
        _serialize_expense(expense, user_name, cat_name, cat_icon, membership)
        for expense, user_name, cat_name, cat_icon in rows
    ]
    total_pages = max(1, math.ceil(total / page_size)) if total > 0 else 1
    return PaginatedResponse(
        items=items,
        total=int(total),
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


def update_expense(
    db: Session,
    membership: FamilyMember,
    expense_id: int,
    payload: ExpenseUpdateRequest,
) -> tuple[ExpenseOut, dict, list[dict]]:
    expense = db.scalar(
        select(Expense).where(
            Expense.id == expense_id,
            Expense.family_id == membership.family_id,
            Expense.is_deleted.is_(False),
        )
    )
    if expense is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Expense not found.",
        )

    if membership.role != ROLE_ADMIN and expense.user_id != membership.user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only edit your own expenses.",
        )

    provided_fields = payload.model_fields_set
    if "category_id" in provided_fields and payload.category_id is not None:
        get_accessible_category(db, membership.family_id, payload.category_id)
        expense.category_id = payload.category_id
    if "amount" in provided_fields and payload.amount is not None:
        expense.amount = payload.amount
    if "description" in provided_fields:
        expense.description = payload.description
    if "expense_date" in provided_fields and payload.expense_date is not None:
        expense.expense_date = payload.expense_date

    # Always preserve original expense.user_id (creator)
    db.add(expense)
    db.flush()

    budget_alerts = check_and_create_budget_notifications(
        db=db,
        family_id=membership.family_id,
        year=expense.expense_date.year,
        month=expense.expense_date.month,
    )
    db.commit()
    db.refresh(expense)

    creator = db.get(User, expense.user_id)
    category = db.get(Category, expense.category_id)
    creator_name = creator.full_name if creator else "Unknown"
    cat_name = category.category_name if category else "Others"
    cat_icon = category.icon if category else "more_horiz"

    expense_out = _serialize_expense(expense, creator_name, cat_name, cat_icon, membership)
    event_data = {
        "expense_id": expense.id,
        "amount": expense_out.amount,
        "category": cat_name,
        "category_id": expense.category_id,
        "description": expense.description,
        "expense_date": expense.expense_date.isoformat(),
        "created_by": creator_name,
        "user_id": expense.user_id,
    }
    return expense_out, event_data, budget_alerts


def delete_expense(
    db: Session,
    membership: FamilyMember,
    expense_id: int,
) -> dict:
    expense = db.scalar(
        select(Expense).where(
            Expense.id == expense_id,
            Expense.family_id == membership.family_id,
            Expense.is_deleted.is_(False),
        )
    )
    if expense is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Expense not found.",
        )

    if membership.role != ROLE_ADMIN and expense.user_id != membership.user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You can only delete your own expenses.",
        )

    expense.is_deleted = True
    db.add(expense)
    db.commit()

    return {
        "expense_id": expense.id,
        "expense_date": expense.expense_date.isoformat(),
        "user_id": expense.user_id,
    }
