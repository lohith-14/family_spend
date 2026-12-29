"""Monthly budget management preserving historical monthly records."""

from __future__ import annotations

from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.budget import MonthlyBudget
from app.models.expense import Expense
from app.schemas.budget_analytics import (
    BudgetCreateRequest,
    BudgetStatusOut,
    BudgetUpdateRequest,
)
from app.services.notification_service import check_and_create_budget_notifications
from app.utils.constants import (
    BUDGET_EXCEEDED_THRESHOLD,
    BUDGET_MODERATE_THRESHOLD,
    BUDGET_STATUS_EXCEEDED,
    BUDGET_STATUS_MODERATE,
    BUDGET_STATUS_NO_BUDGET,
    BUDGET_STATUS_NORMAL,
    BUDGET_STATUS_WARNING,
    BUDGET_WARNING_THRESHOLD,
)
from app.utils.datetime_utils import month_date_range, utcnow
from app.utils.security import quantize_money


def classify_budget_status(has_budget: bool, utilization: Decimal) -> str:
    if not has_budget:
        return BUDGET_STATUS_NO_BUDGET
    if utilization > BUDGET_EXCEEDED_THRESHOLD:
        return BUDGET_STATUS_EXCEEDED
    if utilization >= BUDGET_WARNING_THRESHOLD:
        return BUDGET_STATUS_WARNING
    if utilization >= BUDGET_MODERATE_THRESHOLD:
        return BUDGET_STATUS_MODERATE
    return BUDGET_STATUS_NORMAL


def _sum_month_expenses(db: Session, family_id: int, year: int, month: int) -> Decimal:
    start_date, end_date = month_date_range(year, month)
    total = db.scalar(
        select(func.coalesce(func.sum(Expense.amount), 0)).where(
            Expense.family_id == family_id,
            Expense.is_deleted.is_(False),
            Expense.expense_date >= start_date,
            Expense.expense_date <= end_date,
        )
    )
    return quantize_money(total or 0)


def _build_budget_status(
    db: Session,
    family_id: int,
    year: int,
    month: int,
    budget: MonthlyBudget | None,
) -> BudgetStatusOut:
    total_dec = _sum_month_expenses(db, family_id, year, month)
    if budget is None:
        return BudgetStatusOut(
            id=None,
            family_id=family_id,
            month=month,
            year=year,
            budget_amount=0.0,
            total_expenses=float(total_dec),
            remaining_budget=float(-total_dec),
            utilization_percent=0.0,
            status=BUDGET_STATUS_NO_BUDGET,
            created_at=None,
            updated_at=None,
        )

    budget_dec = quantize_money(budget.budget_amount)
    remaining_dec = quantize_money(budget_dec - total_dec)
    utilization_dec = quantize_money((total_dec / budget_dec) * Decimal("100"))
    return BudgetStatusOut(
        id=budget.id,
        family_id=family_id,
        month=budget.month,
        year=budget.year,
        budget_amount=float(budget_dec),
        total_expenses=float(total_dec),
        remaining_budget=float(remaining_dec),
        utilization_percent=float(utilization_dec),
        status=classify_budget_status(True, utilization_dec),
        created_at=budget.created_at,
        updated_at=budget.updated_at,
    )


def create_budget(
    db: Session, family_id: int, payload: BudgetCreateRequest
) -> tuple[BudgetStatusOut, list[dict]]:
    existing = db.scalar(
        select(MonthlyBudget).where(
            MonthlyBudget.family_id == family_id,
            MonthlyBudget.year == payload.year,
            MonthlyBudget.month == payload.month,
        )
    )
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A budget for this month already exists. Use update instead.",
        )

    budget = MonthlyBudget(
        family_id=family_id,
        month=payload.month,
        year=payload.year,
        budget_amount=payload.budget_amount,
    )
    db.add(budget)
    db.flush()

    alerts = check_and_create_budget_notifications(
        db=db,
        family_id=family_id,
        year=payload.year,
        month=payload.month,
    )
    db.commit()
    db.refresh(budget)
    return _build_budget_status(db, family_id, budget.year, budget.month, budget), alerts


def update_budget(
    db: Session, family_id: int, budget_id: int, payload: BudgetUpdateRequest
) -> tuple[BudgetStatusOut, list[dict]]:
    budget = db.scalar(
        select(MonthlyBudget).where(
            MonthlyBudget.id == budget_id,
            MonthlyBudget.family_id == family_id,
        )
    )
    if budget is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Budget record not found.",
        )

    budget.budget_amount = payload.budget_amount
    db.add(budget)
    db.flush()

    alerts = check_and_create_budget_notifications(
        db=db,
        family_id=family_id,
        year=budget.year,
        month=budget.month,
    )
    db.commit()
    db.refresh(budget)
    return _build_budget_status(db, family_id, budget.year, budget.month, budget), alerts


def get_current_budget(
    db: Session,
    family_id: int,
    year: int | None = None,
    month: int | None = None,
) -> BudgetStatusOut:
    today = utcnow().date()
    target_year = year or today.year
    target_month = month or today.month
    budget = db.scalar(
        select(MonthlyBudget).where(
            MonthlyBudget.family_id == family_id,
            MonthlyBudget.year == target_year,
            MonthlyBudget.month == target_month,
        )
    )
    return _build_budget_status(db, family_id, target_year, target_month, budget)


def list_budget_history(db: Session, family_id: int) -> list[BudgetStatusOut]:
    budgets = db.scalars(
        select(MonthlyBudget)
        .where(MonthlyBudget.family_id == family_id)
        .order_by(MonthlyBudget.year.desc(), MonthlyBudget.month.desc())
    ).all()
    return [
        _build_budget_status(db, family_id, b.year, b.month, b)
        for b in budgets
    ]
