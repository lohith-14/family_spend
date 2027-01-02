"""Backend SQL-aggregated analytics and trend reporting service."""

from __future__ import annotations

import calendar
from datetime import date
from decimal import Decimal

from sqlalchemy import extract, func, select
from sqlalchemy.orm import Session

from app.models.budget import MonthlyBudget
from app.models.expense import Expense
from app.schemas.budget_analytics import (
    DailyAnalyticsOut,
    DailySpendingPoint,
    MonthlyAnalyticsOut,
    MonthlyTrendPoint,
    WeeklyAnalyticsOut,
    WeeklySpendingPoint,
)
from app.services.budget_service import classify_budget_status
from app.services.dashboard_service import get_category_breakdown, get_member_breakdown
from app.utils.datetime_utils import (
    month_date_range,
    previous_period_range,
    shift_months,
    utcnow,
)
from app.utils.security import quantize_money


def _is_full_single_month(start_date: date, end_date: date) -> bool:
    if start_date.year != end_date.year or start_date.month != end_date.month:
        return False
    expected_start, expected_end = month_date_range(start_date.year, start_date.month)
    return start_date == expected_start and end_date == expected_end


def get_period_analytics(
    db: Session,
    family_id: int,
    start_date: date,
    end_date: date,
) -> MonthlyAnalyticsOut:
    # Current period totals
    totals_row = db.execute(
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
    total_dec = quantize_money(totals_row[0] or 0)
    tx_count = int(totals_row[1] or 0)
    avg_dec = (
        quantize_money(total_dec / Decimal(tx_count))
        if tx_count > 0
        else Decimal("0.00")
    )

    # Previous period comparison (calendar month if single full month, else equal duration)
    if _is_full_single_month(start_date, end_date):
        prev_year, prev_month = shift_months(start_date.year, start_date.month, -1)
        prev_start, prev_end = month_date_range(prev_year, prev_month)
    else:
        prev_start, prev_end = previous_period_range(start_date, end_date)

    prev_total_raw = db.scalar(
        select(func.coalesce(func.sum(Expense.amount), 0)).where(
            Expense.family_id == family_id,
            Expense.is_deleted.is_(False),
            Expense.expense_date >= prev_start,
            Expense.expense_date <= prev_end,
        )
    )
    prev_total_dec = quantize_money(prev_total_raw or 0)
    change_amount_dec = quantize_money(total_dec - prev_total_dec)
    change_percent: float | None = None
    if prev_total_dec > Decimal("0.00"):
        change_percent = float(
            quantize_money((change_amount_dec / prev_total_dec) * Decimal("100"))
        )

    categories = get_category_breakdown(db, family_id, start_date, end_date)
    members = get_member_breakdown(db, family_id, start_date, end_date)

    # Include budget comparison if the period maps to a single calendar month
    monthly_budget: float | None = None
    remaining_budget: float | None = None
    utilization_percent: float | None = None
    budget_status: str | None = None
    if _is_full_single_month(start_date, end_date):
        budget = db.scalar(
            select(MonthlyBudget).where(
                MonthlyBudget.family_id == family_id,
                MonthlyBudget.year == start_date.year,
                MonthlyBudget.month == start_date.month,
            )
        )
        if budget is not None:
            b_dec = quantize_money(budget.budget_amount)
            u_dec = quantize_money((total_dec / b_dec) * Decimal("100"))
            monthly_budget = float(b_dec)
            remaining_budget = float(quantize_money(b_dec - total_dec))
            utilization_percent = float(u_dec)
            budget_status = classify_budget_status(True, u_dec)

    return MonthlyAnalyticsOut(
        start_date=start_date,
        end_date=end_date,
        total_expenses=float(total_dec),
        transaction_count=tx_count,
        average_per_transaction=float(avg_dec),
        previous_period_total=float(prev_total_dec),
        change_amount=float(change_amount_dec),
        change_percent=change_percent,
        highest_category=categories[0] if categories else None,
        highest_member=members[0] if members else None,
        monthly_budget=monthly_budget,
        remaining_budget=remaining_budget,
        utilization_percent=utilization_percent,
        budget_status=budget_status,
    )


def get_monthly_trends(
    db: Session,
    family_id: int,
    months: int = 6,
    end_year: int | None = None,
    end_month: int | None = None,
) -> list[MonthlyTrendPoint]:
    today = utcnow().date()
    ref_year = end_year or today.year
    ref_month = end_month or today.month

    periods: list[tuple[int, int]] = [
        shift_months(ref_year, ref_month, offset)
        for offset in range(-(months - 1), 1)
    ]
    range_start, _ = month_date_range(periods[0][0], periods[0][1])
    _, range_end = month_date_range(periods[-1][0], periods[-1][1])

    expense_rows = db.execute(
        select(
            extract("year", Expense.expense_date).label("yr"),
            extract("month", Expense.expense_date).label("mo"),
            func.coalesce(func.sum(Expense.amount), 0).label("total"),
            func.count(Expense.id).label("cnt"),
        )
        .where(
            Expense.family_id == family_id,
            Expense.is_deleted.is_(False),
            Expense.expense_date >= range_start,
            Expense.expense_date <= range_end,
        )
        .group_by("yr", "mo")
    ).all()

    expense_map: dict[tuple[int, int], tuple[Decimal, int]] = {
        (int(yr), int(mo)): (quantize_money(total or 0), int(cnt or 0))
        for yr, mo, total, cnt in expense_rows
    }

    budget_rows = db.scalars(
        select(MonthlyBudget).where(
            MonthlyBudget.family_id == family_id,
            MonthlyBudget.year >= periods[0][0],
            MonthlyBudget.year <= periods[-1][0],
        )
    ).all()
    budget_map: dict[tuple[int, int], Decimal] = {
        (b.year, b.month): quantize_money(b.budget_amount) for b in budget_rows
    }

    trend_points: list[MonthlyTrendPoint] = []
    for yr, mo in periods:
        total_dec, cnt = expense_map.get((yr, mo), (Decimal("0.00"), 0))
        budget_dec = budget_map.get((yr, mo), Decimal("0.00"))
        label = date(yr, mo, 1).strftime("%b %Y")
        trend_points.append(
            MonthlyTrendPoint(
                year=yr,
                month=mo,
                label=label,
                total_expenses=float(total_dec),
                budget_amount=float(budget_dec),
                transaction_count=cnt,
            )
        )
    return trend_points


def get_daily_analytics(
    db: Session,
    family_id: int,
    year: int,
    month: int,
) -> DailyAnalyticsOut:
    start_date, end_date = month_date_range(year, month)
    days_in_month = calendar.monthrange(year, month)[1]

    rows = db.execute(
        select(
            Expense.expense_date,
            func.coalesce(func.sum(Expense.amount), 0).label("total"),
            func.count(Expense.id).label("cnt"),
        )
        .where(
            Expense.family_id == family_id,
            Expense.is_deleted.is_(False),
            Expense.expense_date >= start_date,
            Expense.expense_date <= end_date,
        )
        .group_by(Expense.expense_date)
    ).all()

    day_map: dict[int, tuple[Decimal, int]] = {
        exp_date.day: (quantize_money(total or 0), int(cnt or 0))
        for exp_date, total, cnt in rows
    }

    points: list[DailySpendingPoint] = []
    grand_total = Decimal("0.00")
    total_tx = 0
    highest_day: DailySpendingPoint | None = None

    for day_num in range(1, days_in_month + 1):
        d = date(year, month, day_num)
        amt_dec, cnt = day_map.get(day_num, (Decimal("0.00"), 0))
        grand_total += amt_dec
        total_tx += cnt
        point = DailySpendingPoint(
            day=day_num,
            date=d,
            label=d.strftime("%d %b (%a)"),
            total_expenses=float(amt_dec),
            transaction_count=cnt,
        )
        points.append(point)
        if amt_dec > Decimal("0.00") and (
            highest_day is None or point.total_expenses > highest_day.total_expenses
        ):
            highest_day = point

    daily_avg = quantize_money(grand_total / Decimal(days_in_month))
    return DailyAnalyticsOut(
        year=year,
        month=month,
        days_in_month=days_in_month,
        total_expenses=float(quantize_money(grand_total)),
        transaction_count=total_tx,
        daily_average=float(daily_avg),
        highest_day=highest_day,
        days=points,
    )


def get_weekly_analytics(
    db: Session,
    family_id: int,
    year: int,
    month: int,
) -> WeeklyAnalyticsOut:
    daily = get_daily_analytics(db, family_id, year, month)
    month_abbr = date(year, month, 1).strftime("%b")
    days_in_month = daily.days_in_month
    grand_total = quantize_money(daily.total_expenses)

    # Intuitive calendar-week buckets: 1-7, 8-14, 15-21, 22-28, 29-end
    week_ranges: list[tuple[int, int]] = []
    start = 1
    while start <= days_in_month:
        end = min(start + 6, days_in_month)
        week_ranges.append((start, end))
        start = end + 1

    weeks: list[WeeklySpendingPoint] = []
    highest_week: WeeklySpendingPoint | None = None
    for idx, (s_day, e_day) in enumerate(week_ranges, start=1):
        slice_points = daily.days[s_day - 1 : e_day]
        wk_total = sum((quantize_money(p.total_expenses) for p in slice_points), Decimal("0.00"))
        wk_tx = sum(p.transaction_count for p in slice_points)
        pct = (
            quantize_money((wk_total / grand_total) * Decimal("100"))
            if grand_total > Decimal("0.00")
            else Decimal("0.00")
        )
        point = WeeklySpendingPoint(
            week_number=idx,
            label=f"Week {idx} ({s_day}–{e_day} {month_abbr})",
            start_date=date(year, month, s_day),
            end_date=date(year, month, e_day),
            total_expenses=float(wk_total),
            transaction_count=wk_tx,
            percentage=float(pct),
        )
        weeks.append(point)
        if wk_total > Decimal("0.00") and (
            highest_week is None or point.total_expenses > highest_week.total_expenses
        ):
            highest_week = point

    weekly_avg = (
        quantize_money(grand_total / Decimal(len(weeks)))
        if weeks
        else Decimal("0.00")
    )
    return WeeklyAnalyticsOut(
        year=year,
        month=month,
        total_expenses=float(grand_total),
        transaction_count=daily.transaction_count,
        weekly_average=float(weekly_avg),
        highest_week=highest_week,
        weeks=weeks,
    )
