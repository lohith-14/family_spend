"""Analytics and reporting endpoints with flexible date periods."""

from __future__ import annotations

from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.middleware.auth import get_current_membership
from app.models.family import FamilyMember
from app.schemas.budget_analytics import (
    CategorySummaryItem,
    DailyAnalyticsOut,
    MemberSummaryItem,
    MonthlyAnalyticsOut,
    MonthlyTrendPoint,
    WeeklyAnalyticsOut,
)
from app.services import analytics_service, dashboard_service
from app.utils.datetime_utils import month_date_range, shift_months, utcnow

router = APIRouter(prefix="/analytics", tags=["Analytics"])

PeriodPreset = Literal[
    "current_month",
    "previous_month",
    "last_3_months",
    "last_6_months",
    "current_year",
    "custom",
]


def _resolve_date_range(
    period: PeriodPreset | None,
    year: int | None,
    month: int | None,
    start_date: date | None,
    end_date: date | None,
) -> tuple[date, date]:
    today = utcnow().date()
    if start_date is not None or end_date is not None:
        if start_date is None or end_date is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Both start_date and end_date are required for custom ranges.",
            )
        if start_date > end_date:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="start_date must be on or before end_date.",
            )
        return start_date, end_date

    if year is not None or month is not None:
        return month_date_range(year or today.year, month or today.month)

    preset = period or "current_month"
    if preset == "current_month":
        return month_date_range(today.year, today.month)
    if preset == "previous_month":
        py, pm = shift_months(today.year, today.month, -1)
        return month_date_range(py, pm)
    if preset == "last_3_months":
        sy, sm = shift_months(today.year, today.month, -2)
        s, _ = month_date_range(sy, sm)
        _, e = month_date_range(today.year, today.month)
        return s, e
    if preset == "last_6_months":
        sy, sm = shift_months(today.year, today.month, -5)
        s, _ = month_date_range(sy, sm)
        _, e = month_date_range(today.year, today.month)
        return s, e
    if preset == "current_year":
        return date(today.year, 1, 1), date(today.year, 12, 31)

    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="Provide start_date and end_date for custom period.",
    )


@router.get("/monthly", response_model=MonthlyAnalyticsOut)
async def monthly_analytics(
    period: PeriodPreset | None = Query(default=None),
    year: int | None = Query(default=None, ge=2000, le=2100),
    month: int | None = Query(default=None, ge=1, le=12),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    membership: FamilyMember = Depends(get_current_membership),
    db: Session = Depends(get_db),
) -> MonthlyAnalyticsOut:
    range_start, range_end = _resolve_date_range(period, year, month, start_date, end_date)
    return analytics_service.get_period_analytics(
        db, membership.family_id, range_start, range_end
    )


@router.get("/categories", response_model=list[CategorySummaryItem])
async def category_analytics(
    period: PeriodPreset | None = Query(default=None),
    year: int | None = Query(default=None, ge=2000, le=2100),
    month: int | None = Query(default=None, ge=1, le=12),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    membership: FamilyMember = Depends(get_current_membership),
    db: Session = Depends(get_db),
) -> list[CategorySummaryItem]:
    range_start, range_end = _resolve_date_range(period, year, month, start_date, end_date)
    return dashboard_service.get_category_breakdown(
        db, membership.family_id, range_start, range_end
    )


@router.get("/members", response_model=list[MemberSummaryItem])
async def member_analytics(
    period: PeriodPreset | None = Query(default=None),
    year: int | None = Query(default=None, ge=2000, le=2100),
    month: int | None = Query(default=None, ge=1, le=12),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    membership: FamilyMember = Depends(get_current_membership),
    db: Session = Depends(get_db),
) -> list[MemberSummaryItem]:
    range_start, range_end = _resolve_date_range(period, year, month, start_date, end_date)
    return dashboard_service.get_member_breakdown(
        db, membership.family_id, range_start, range_end
    )


@router.get("/trends", response_model=list[MonthlyTrendPoint])
async def spending_trends(
    months: int = Query(default=6, ge=2, le=24),
    end_year: int | None = Query(default=None, ge=2000, le=2100),
    end_month: int | None = Query(default=None, ge=1, le=12),
    membership: FamilyMember = Depends(get_current_membership),
    db: Session = Depends(get_db),
) -> list[MonthlyTrendPoint]:
    return analytics_service.get_monthly_trends(
        db, membership.family_id, months=months, end_year=end_year, end_month=end_month
    )


@router.get("/daily", response_model=DailyAnalyticsOut)
async def daily_analytics(
    year: int | None = Query(default=None, ge=2000, le=2100),
    month: int | None = Query(default=None, ge=1, le=12),
    membership: FamilyMember = Depends(get_current_membership),
    db: Session = Depends(get_db),
) -> DailyAnalyticsOut:
    today = utcnow().date()
    return analytics_service.get_daily_analytics(
        db, membership.family_id, year or today.year, month or today.month
    )


@router.get("/weekly", response_model=WeeklyAnalyticsOut)
async def weekly_analytics(
    year: int | None = Query(default=None, ge=2000, le=2100),
    month: int | None = Query(default=None, ge=1, le=12),
    membership: FamilyMember = Depends(get_current_membership),
    db: Session = Depends(get_db),
) -> WeeklyAnalyticsOut:
    today = utcnow().date()
    return analytics_service.get_weekly_analytics(
        db, membership.family_id, year or today.year, month or today.month
    )
