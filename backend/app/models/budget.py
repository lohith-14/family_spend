"""Monthly household budget ORM model preserving historical months."""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.base import MYSQL_TABLE_ARGS, TimestampMixin


class MonthlyBudget(TimestampMixin, Base):
    __tablename__ = "monthly_budgets"
    __table_args__ = (
        UniqueConstraint("family_id", "year", "month", name="uq_monthly_budget_family_period"),
        CheckConstraint("month >= 1 AND month <= 12", name="ck_monthly_budgets_month"),
        CheckConstraint("year >= 2000 AND year <= 2100", name="ck_monthly_budgets_year"),
        CheckConstraint("budget_amount > 0", name="ck_monthly_budgets_amount_positive"),
        Index("ix_monthly_budgets_family_year_month", "family_id", "year", "month"),
        MYSQL_TABLE_ARGS,
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    family_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("families.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    month: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    year: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    budget_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)

    family = relationship("Family", back_populates="budgets")
