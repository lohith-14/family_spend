"""SQL-aggregated dashboard summary service."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session

from app.models.budget import MonthlyBudget
from app.models.category import Category
from app.models.expense import Expense
from app.models.family import FamilyMember
from app.models.user import User
from app.schemas.budget_analytics import (
    CategorySummaryItem,
    DashboardSummaryOut,
    MemberSummaryItem,
)
from app.schemas.expense import ExpenseOut
from app.services.budget_service import classify_budget_status
from app.services.expense_service import _serialize_expense
from app.utils.datetime_utils import month_date_range, utcnow
from app.utils.security import quantize_money


def _resolve_period(
    year: int | None, month: int | None
) -> tuple[int, int, date, date]:
    today = utcnow().date()
    target_year = year or today.year
    target_month = month or today.month
    start_date, end_date = month_date_range(target_year, target_month)
    return target_year, target_month, start_date, end_date


def get_dashboard_summary(
    db: Session,
    family_id: int,
    year: int | None = None,
    month: int | None = None,
) -> DashboardSummaryOut:
    target_year, target_month, start_date, end_date = _resolve_period(year, month)

    row = db.execute(
        select(
            func.coalesce(func.sum(Expense.amount), 0),
            func.count(Expense.id),
        ).where(
            Expense.family_id == family_id,
            Expense.is_deleted.is_(False),
            Expense.expense_date >= start_date,
            Expense.expense_date <= end_date,
        )
    ).one()
    total_dec = quantize_money(row[0] or 0)
    tx_count = int(row[1] or 0)

    budget = db.scalar(
        select(MonthlyBudget).where(
            MonthlyBudget.family_id == family_id,
            MonthlyBudget.year == target_year,
            MonthlyBudget.month == target_month,
        )
    )
    has_budget = budget is not None
    budget_dec = quantize_money(budget.budget_amount) if budget else Decimal("0.00")
    remaining_dec = quantize_money(budget_dec - total_dec)
    utilization_dec = (
        quantize_money((total_dec / budget_dec) * Decimal("100"))
        if has_budget and budget_dec > Decimal("0.00")
        else Decimal("0.00")
    )

    return DashboardSummaryOut(
        month=target_month,
        year=target_year,
        monthly_budget=float(budget_dec),
        total_expenses=float(total_dec),
        remaining_budget=float(remaining_dec),
        transaction_count=tx_count,
        utilization_percent=float(utilization_dec),
        budget_status=classify_budget_status(has_budget, utilization_dec),
        has_budget=has_budget,
    )


def get_category_breakdown(
    db: Session,
    family_id: int,
    start_date: date,
    end_date: date,
) -> list[CategorySummaryItem]:
    rows = db.execute(
        select(
            Category.id,
            Category.category_name,
            Category.icon,
            func.coalesce(func.sum(Expense.amount), 0).label("total_amount"),
            func.count(Expense.id).label("tx_count"),
        )
        .join(Expense, Expense.category_id == Category.id)
        .where(
            Expense.family_id == family_id,
            Expense.is_deleted.is_(False),
            Expense.expense_date >= start_date,
            Expense.expense_date <= end_date,
        )
        .group_by(Category.id, Category.category_name, Category.icon)
        .order_by(desc("total_amount"))
    ).all()

    grand_total = sum((quantize_money(r[3] or 0) for r in rows), Decimal("0.00"))
    result: list[CategorySummaryItem] = []
    for cat_id, cat_name, cat_icon, total_raw, tx_count in rows:
        amount_dec = quantize_money(total_raw or 0)
        pct = (
            quantize_money((amount_dec / grand_total) * Decimal("100"))
            if grand_total > Decimal("0.00")
            else Decimal("0.00")
        )
        result.append(
            CategorySummaryItem(
                category_id=int(cat_id),
                category_name=cat_name,
                icon=cat_icon,
                total_amount=float(amount_dec),
                transaction_count=int(tx_count),
                percentage=float(pct),
            )
        )
    return result


def get_member_breakdown(
    db: Session,
    family_id: int,
    start_date: date,
    end_date: date,
) -> list[MemberSummaryItem]:
    rows = db.execute(
        select(
            User.id,
            User.full_name,
            User.profile_image,
            func.coalesce(func.sum(Expense.amount), 0).label("total_amount"),
            func.count(Expense.id).label("tx_count"),
        )
        .join(Expense, Expense.user_id == User.id)
        .where(
            Expense.family_id == family_id,
            Expense.is_deleted.is_(False),
            Expense.expense_date >= start_date,
            Expense.expense_date <= end_date,
        )
        .group_by(User.id, User.full_name, User.profile_image)
        .order_by(desc("total_amount"))
    ).all()

    grand_total = sum((quantize_money(r[3] or 0) for r in rows), Decimal("0.00"))
    result: list[MemberSummaryItem] = []
    for uid, full_name, profile_image, total_raw, tx_count in rows:
        amount_dec = quantize_money(total_raw or 0)
        pct = (
            quantize_money((amount_dec / grand_total) * Decimal("100"))
            if grand_total > Decimal("0.00")
            else Decimal("0.00")
        )
        result.append(
            MemberSummaryItem(
                user_id=int(uid),
                full_name=full_name,
                profile_image=profile_image,
                total_amount=float(amount_dec),
                transaction_count=int(tx_count),
                percentage=float(pct),
            )
        )
    return result


def get_recent_expenses(
    db: Session,
    membership: FamilyMember,
    limit: int = 10,
) -> list[ExpenseOut]:
    rows = db.execute(
        select(Expense, User.full_name, Category.category_name, Category.icon)
        .join(User, User.id == Expense.user_id)
        .join(Category, Category.id == Expense.category_id)
        .where(
            Expense.family_id == membership.family_id,
            Expense.is_deleted.is_(False),
        )
        .order_by(desc(Expense.expense_date), desc(Expense.id))
        .limit(limit)
    ).all()
    return [
        _serialize_expense(expense, user_name, cat_name, cat_icon, membership)
        for expense, user_name, cat_name, cat_icon in rows
    ]
