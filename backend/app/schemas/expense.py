"""Expense Pydantic schemas."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.utils.constants import MAX_EXPENSE_AMOUNT
from app.utils.security import quantize_money


class ExpenseCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount: Decimal = Field(..., gt=0, le=MAX_EXPENSE_AMOUNT)
    category_id: int = Field(..., gt=0)
    description: str | None = Field(default=None, max_length=500)
    expense_date: date

    @field_validator("amount")
    @classmethod
    def round_amount(cls, value: Decimal) -> Decimal:
        rounded = quantize_money(value)
        if rounded <= Decimal("0.00"):
            raise ValueError("Amount must be greater than zero.")
        return rounded

    @field_validator("description")
    @classmethod
    def clean_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class ExpenseUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount: Decimal | None = Field(default=None, gt=0, le=MAX_EXPENSE_AMOUNT)
    category_id: int | None = Field(default=None, gt=0)
    description: str | None = Field(default=None, max_length=500)
    expense_date: date | None = None

    @field_validator("amount")
    @classmethod
    def round_amount(cls, value: Decimal | None) -> Decimal | None:
        if value is None:
            return None
        rounded = quantize_money(value)
        if rounded <= Decimal("0.00"):
            raise ValueError("Amount must be greater than zero.")
        return rounded

    @field_validator("description")
    @classmethod
    def clean_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class ExpenseOut(BaseModel):
    id: int
    family_id: int
    user_id: int
    added_by_name: str
    category_id: int
    category_name: str
    category_icon: str
    amount: float
    description: str | None = None
    expense_date: date
    created_at: datetime
    updated_at: datetime
    can_edit: bool = False
    can_delete: bool = False
