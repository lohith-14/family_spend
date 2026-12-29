"""Family and FamilyMember ORM models."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base
from app.models.base import MYSQL_TABLE_ARGS, TimestampMixin, UTCDateTime
from app.utils.constants import ROLE_MEMBER
from app.utils.datetime_utils import utcnow


class Family(TimestampMixin, Base):
    __tablename__ = "families"
    __table_args__ = (MYSQL_TABLE_ARGS,)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    family_name: Mapped[str] = mapped_column(String(120), nullable=False)
    invite_code: Mapped[str] = mapped_column(String(16), nullable=False, unique=True, index=True)
    created_by: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    members = relationship(
        "FamilyMember",
        back_populates="family",
        cascade="all, delete-orphan",
    )
    categories = relationship(
        "Category",
        back_populates="family",
        cascade="all, delete-orphan",
    )
    expenses = relationship(
        "Expense",
        back_populates="family",
        cascade="all, delete-orphan",
    )
    budgets = relationship(
        "MonthlyBudget",
        back_populates="family",
        cascade="all, delete-orphan",
    )


class FamilyMember(Base):
    __tablename__ = "family_members"
    __table_args__ = (
        UniqueConstraint("family_id", "user_id", name="uq_family_member_pair"),
        UniqueConstraint("user_id", name="uq_family_member_single_active_user"),
        CheckConstraint("role IN ('admin', 'member')", name="ck_family_members_role"),
        Index("ix_family_members_family_role", "family_id", "role"),
        MYSQL_TABLE_ARGS,
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    family_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("families.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    role: Mapped[str] = mapped_column(String(20), nullable=False, default=ROLE_MEMBER)
    joined_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, nullable=False)

    family = relationship("Family", back_populates="members")
    user = relationship("User", back_populates="membership")
