"""Notification creation, budget threshold alerts, and retrieval service."""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models.budget import MonthlyBudget
from app.models.expense import Expense
from app.models.family import FamilyMember
from app.models.notification import Notification
from app.schemas.budget_analytics import NotificationListOut, NotificationOut
from app.utils.constants import (
    BUDGET_EXCEEDED_THRESHOLD,
    BUDGET_WARNING_THRESHOLD,
    NOTIF_BUDGET_EXCEEDED,
    NOTIF_BUDGET_WARNING,
)
from app.utils.datetime_utils import month_date_range
from app.utils.security import quantize_money


def notify_family_members(
    db: Session,
    family_id: int,
    title: str,
    message: str,
    notification_type: str,
    exclude_user_id: int | None = None,
) -> list[Notification]:
    """Insert a family-specific notification row per recipient member."""
    member_user_ids = db.scalars(
        select(FamilyMember.user_id).where(FamilyMember.family_id == family_id)
    ).all()

    created: list[Notification] = []
    for uid in member_user_ids:
        if exclude_user_id is not None and uid == exclude_user_id:
            continue
        notif = Notification(
            family_id=family_id,
            user_id=uid,
            title=title,
            message=message,
            notification_type=notification_type,
            is_read=False,
        )
        db.add(notif)
        created.append(notif)
    return created


def check_and_create_budget_notifications(
    db: Session,
    family_id: int,
    year: int,
    month: int,
) -> list[dict]:
    """Emit deduplicated 80% warning / 100% exceeded notifications for a month."""
    budget = db.scalar(
        select(MonthlyBudget).where(
            MonthlyBudget.family_id == family_id,
            MonthlyBudget.year == year,
            MonthlyBudget.month == month,
        )
    )
    if budget is None or budget.budget_amount <= Decimal("0.00"):
        return []

    start_date, end_date = month_date_range(year, month)
    total = db.scalar(
        select(func.coalesce(func.sum(Expense.amount), 0)).where(
            Expense.family_id == family_id,
            Expense.is_deleted.is_(False),
            Expense.expense_date >= start_date,
            Expense.expense_date <= end_date,
        )
    )
    total_dec = quantize_money(total or 0)
    budget_dec = quantize_money(budget.budget_amount)
    utilization = (total_dec / budget_dec) * Decimal("100")

    events: list[dict] = []
    period_label = f"{start_date.strftime('%B')} {year}"
    period_marker = f"({period_label})"

    if utilization > BUDGET_EXCEEDED_THRESHOLD:
        notif_type = NOTIF_BUDGET_EXCEEDED
        already_sent = db.scalar(
            select(func.count(Notification.id)).where(
                Notification.family_id == family_id,
                Notification.notification_type == notif_type,
                Notification.title.contains(period_marker),
            )
        )
        if not already_sent:
            title = f"Budget exceeded {period_marker}"
            message = (
                f"Household spending reached ₹{total_dec:,.2f}, exceeding the "
                f"₹{budget_dec:,.2f} budget ({utilization:.1f}%)."
            )
            notify_family_members(
                db=db,
                family_id=family_id,
                title=title,
                message=message,
                notification_type=notif_type,
            )
            events.append(
                {
                    "title": title,
                    "message": message,
                    "notification_type": notif_type,
                }
            )
    elif utilization >= BUDGET_WARNING_THRESHOLD:
        notif_type = NOTIF_BUDGET_WARNING
        already_sent = db.scalar(
            select(func.count(Notification.id)).where(
                Notification.family_id == family_id,
                Notification.notification_type == notif_type,
                Notification.title.contains(period_marker),
            )
        )
        if not already_sent:
            title = f"Budget reached 80% {period_marker}"
            message = (
                f"Household spending is at ₹{total_dec:,.2f} of ₹{budget_dec:,.2f} "
                f"({utilization:.1f}% utilized)."
            )
            notify_family_members(
                db=db,
                family_id=family_id,
                title=title,
                message=message,
                notification_type=notif_type,
            )
            events.append(
                {
                    "title": title,
                    "message": message,
                    "notification_type": notif_type,
                }
            )

    return events


def list_notifications(
    db: Session,
    family_id: int,
    user_id: int,
    limit: int = 50,
    unread_only: bool = False,
) -> NotificationListOut:
    filters = [
        Notification.family_id == family_id,
        Notification.user_id == user_id,
    ]
    if unread_only:
        filters.append(Notification.is_read.is_(False))

    items = db.scalars(
        select(Notification)
        .where(*filters)
        .order_by(Notification.created_at.desc(), Notification.id.desc())
        .limit(limit)
    ).all()

    total = db.scalar(
        select(func.count(Notification.id)).where(
            Notification.family_id == family_id,
            Notification.user_id == user_id,
        )
    ) or 0
    unread_count = db.scalar(
        select(func.count(Notification.id)).where(
            Notification.family_id == family_id,
            Notification.user_id == user_id,
            Notification.is_read.is_(False),
        )
    ) or 0

    return NotificationListOut(
        items=[NotificationOut.model_validate(item) for item in items],
        unread_count=int(unread_count),
        total=int(total),
    )


def mark_notification_read(
    db: Session,
    family_id: int,
    user_id: int,
    notification_id: int,
) -> NotificationOut | None:
    notif = db.scalar(
        select(Notification).where(
            Notification.id == notification_id,
            Notification.family_id == family_id,
            Notification.user_id == user_id,
        )
    )
    if notif is None:
        return None
    notif.is_read = True
    db.add(notif)
    db.commit()
    db.refresh(notif)
    return NotificationOut.model_validate(notif)


def mark_all_notifications_read(db: Session, family_id: int, user_id: int) -> int:
    result = db.execute(
        update(Notification)
        .where(
            Notification.family_id == family_id,
            Notification.user_id == user_id,
            Notification.is_read.is_(False),
        )
        .values(is_read=True)
    )
    db.commit()
    return int(result.rowcount or 0)
