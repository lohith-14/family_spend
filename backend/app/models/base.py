"""Shared ORM column helpers and mixins for UTC timestamps and MySQL options."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, TypeDecorator
from sqlalchemy.orm import Mapped, mapped_column

from app.utils.datetime_utils import ensure_utc, utcnow

MYSQL_TABLE_ARGS = {
    "mysql_engine": "InnoDB",
    "mysql_charset": "utf8mb4",
    "mysql_collate": "utf8mb4_unicode_ci",
}


class UTCDateTime(TypeDecorator):
    """Stores UTC datetimes consistently across MySQL 8+ and SQLite."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect):
        if value is None:
            return None
        utc_val = ensure_utc(value)
        if dialect.name == "mysql":
            # MySQL DATETIME stores naive wall-clock values; session time_zone is +00:00
            return utc_val.replace(tzinfo=None)
        return utc_val

    def process_result_value(self, value: datetime | None, dialect):
        return ensure_utc(value)


class TimestampMixin:
    """UTC created_at and updated_at columns."""

    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime,
        default=utcnow,
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime,
        default=utcnow,
        onupdate=utcnow,
        nullable=False,
    )
