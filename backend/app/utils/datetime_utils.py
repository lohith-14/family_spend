"""UTC datetime and calendar range helpers."""

from __future__ import annotations

import calendar
from datetime import date, datetime, timezone


def utcnow() -> datetime:
    """Return timezone-aware current UTC datetime."""
    return datetime.now(timezone.utc)


def ensure_utc(dt: datetime | None) -> datetime | None:
    """Normalize a datetime value to timezone-aware UTC (handles SQLite naive values)."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def month_date_range(year: int, month: int) -> tuple[date, date]:
    """Return (first_day, last_day) inclusive for the given year and month."""
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, 1), date(year, month, last_day)


def shift_months(year: int, month: int, delta: int) -> tuple[int, int]:
    """Shift (year, month) by delta months (positive or negative)."""
    total = (year * 12 + (month - 1)) + delta
    new_year, new_month_idx = divmod(total, 12)
    return new_year, new_month_idx + 1


def previous_period_range(start_date: date, end_date: date) -> tuple[date, date]:
    """Return a comparison range of equal length immediately preceding start_date."""
    from datetime import timedelta

    duration_days = (end_date - start_date).days + 1
    prev_end = start_date - timedelta(days=1)
    prev_start = prev_end - timedelta(days=duration_days - 1)
    return prev_start, prev_end
