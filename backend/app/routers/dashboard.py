"""Dashboard summary endpoints powered by SQL aggregations."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.middleware.auth import get_current_membership
from app.models.family import FamilyMember
from app.schemas.budget_analytics import (
    CategorySummaryItem,
    DashboardSummaryOut,
    MemberSummaryItem,
)
from app.schemas.expense import ExpenseOut
from app.services import dashboard_service
from app.utils.datetime_utils import month_date_range, utcnow

router = APIRouter(prefix="/dashboard", tags=["Dashboard"])


@router.get("/summary", response_model=DashboardSummaryOut)
async def dashboard_summary(
    year: int | None = Query(default=None, ge=2000, le=2100),
    month: int | None = Query(default=None, ge=1, le=12),
    membership: FamilyMember = Depends(get_current_membership),
    db: Session = Depends(get_db),
) -> DashboardSummaryOut:
    return dashboard_service.get_dashboard_summary(db, membership.family_id, year, month)


@router.get("/category-summary", response_model=list[CategorySummaryItem])
async def dashboard_category_summary(
    year: int | None = Query(default=None, ge=2000, le=2100),
    month: int | None = Query(default=None, ge=1, le=12),
    membership: FamilyMember = Depends(get_current_membership),
    db: Session = Depends(get_db),
) -> list[CategorySummaryItem]:
    today = utcnow().date()
    start_date, end_date = month_date_range(year or today.year, month or today.month)
    return dashboard_service.get_category_breakdown(db, membership.family_id, start_date, end_date)


@router.get("/member-summary", response_model=list[MemberSummaryItem])
async def dashboard_member_summary(
    year: int | None = Query(default=None, ge=2000, le=2100),
    month: int | None = Query(default=None, ge=1, le=12),
    membership: FamilyMember = Depends(get_current_membership),
    db: Session = Depends(get_db),
) -> list[MemberSummaryItem]:
    today = utcnow().date()
    start_date, end_date = month_date_range(year or today.year, month or today.month)
    return dashboard_service.get_member_breakdown(db, membership.family_id, start_date, end_date)


@router.get("/recent-expenses", response_model=list[ExpenseOut])
async def dashboard_recent_expenses(
    limit: int = Query(default=10, ge=1, le=50),
    membership: FamilyMember = Depends(get_current_membership),
    db: Session = Depends(get_db),
) -> list[ExpenseOut]:
    return dashboard_service.get_recent_expenses(db, membership, limit=limit)
