"""Monthly budget, dashboard, analytics, and notification Pydantic schemas."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.utils.constants import MAX_EXPENSE_AMOUNT
from app.utils.security import quantize_money


# ---- Budgets ----
class BudgetCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    month: int = Field(..., ge=1, le=12)
    year: int = Field(..., ge=2000, le=2100)
    budget_amount: Decimal = Field(..., gt=0, le=MAX_EXPENSE_AMOUNT)

    @field_validator("budget_amount")
    @classmethod
    def round_budget(cls, value: Decimal) -> Decimal:
        rounded = quantize_money(value)
        if rounded <= Decimal("0.00"):
            raise ValueError("Budget amount must be greater than zero.")
        return rounded


class BudgetUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    budget_amount: Decimal = Field(..., gt=0, le=MAX_EXPENSE_AMOUNT)

    @field_validator("budget_amount")
    @classmethod
    def round_budget(cls, value: Decimal) -> Decimal:
        rounded = quantize_money(value)
        if rounded <= Decimal("0.00"):
            raise ValueError("Budget amount must be greater than zero.")
        return rounded


class BudgetStatusOut(BaseModel):
    id: int | None = None
    family_id: int
    month: int
    year: int
    budget_amount: float
    total_expenses: float
    remaining_budget: float
    utilization_percent: float
    status: str  # no_budget | normal | moderate | warning | exceeded
    created_at: datetime | None = None
    updated_at: datetime | None = None


# ---- Dashboard ----
class DashboardSummaryOut(BaseModel):
    month: int
    year: int
    monthly_budget: float
    total_expenses: float
    remaining_budget: float
    transaction_count: int
    utilization_percent: float
    budget_status: str
    has_budget: bool


class CategorySummaryItem(BaseModel):
    category_id: int
    category_name: str
    icon: str
    total_amount: float
    transaction_count: int
    percentage: float


class MemberSummaryItem(BaseModel):
    user_id: int
    full_name: str
    profile_image: str | None = None
    total_amount: float
    transaction_count: int
    percentage: float


# ---- Analytics ----
class MonthlyTrendPoint(BaseModel):
    year: int
    month: int
    label: str
    total_expenses: float
    budget_amount: float
    transaction_count: int


class DailySpendingPoint(BaseModel):
    day: int
    date: date
    label: str
    total_expenses: float
    transaction_count: int


class DailyAnalyticsOut(BaseModel):
    year: int
    month: int
    days_in_month: int
    total_expenses: float
    transaction_count: int
    daily_average: float
    highest_day: DailySpendingPoint | None = None
    days: list[DailySpendingPoint]


class WeeklySpendingPoint(BaseModel):
    week_number: int
    label: str
    start_date: date
    end_date: date
    total_expenses: float
    transaction_count: int
    percentage: float


class WeeklyAnalyticsOut(BaseModel):
    year: int
    month: int
    total_expenses: float
    transaction_count: int
    weekly_average: float
    highest_week: WeeklySpendingPoint | None = None
    weeks: list[WeeklySpendingPoint]


class MonthlyAnalyticsOut(BaseModel):
    start_date: date
    end_date: date
    total_expenses: float
    transaction_count: int
    average_per_transaction: float
    previous_period_total: float
    change_amount: float
    change_percent: float | None = None
    highest_category: CategorySummaryItem | None = None
    highest_member: MemberSummaryItem | None = None
    monthly_budget: float | None = None
    remaining_budget: float | None = None
    utilization_percent: float | None = None
    budget_status: str | None = None


# ---- Notifications ----
class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    family_id: int
    user_id: int
    title: str
    message: str
    notification_type: str
    is_read: bool
    created_at: datetime


class NotificationListOut(BaseModel):
    items: list[NotificationOut]
    unread_count: int
    total: int
