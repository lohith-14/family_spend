"""Category seeding and family custom category management."""

from __future__ import annotations

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.category import Category
from app.models.expense import Expense
from app.schemas.category import CategoryCreateRequest, CategoryOut
from app.utils.constants import DEFAULT_CATEGORIES


def seed_default_categories(db: Session) -> int:
    """Idempotently ensure the 12 default categories exist (family_id=NULL)."""
    existing_names = {
        name.lower()
        for name in db.scalars(
            select(Category.category_name).where(Category.family_id.is_(None))
        ).all()
    }
    inserted = 0
    for name, icon in DEFAULT_CATEGORIES:
        if name.lower() not in existing_names:
            db.add(
                Category(
                    family_id=None,
                    category_name=name,
                    icon=icon,
                    is_default=True,
                )
            )
            inserted += 1
    if inserted:
        db.commit()
    return inserted


def list_categories(db: Session, family_id: int) -> list[CategoryOut]:
    """Return global default categories in curated order, then custom categories."""
    categories = db.scalars(
        select(Category)
        .where(or_(Category.family_id.is_(None), Category.family_id == family_id))
        .order_by(Category.is_default.desc(), Category.id.asc())
    ).all()
    order_index = {name.lower(): idx for idx, (name, _icon) in enumerate(DEFAULT_CATEGORIES)}

    def _sort_key(cat: Category) -> tuple[int, int, str]:
        if cat.is_default:
            idx = order_index.get(cat.category_name.lower(), len(order_index))
            return (0, idx, cat.category_name.lower())
        if cat.family_id is None:
            # Legacy default retained solely because existing expenses reference it
            return (2, 0, cat.category_name.lower())
        return (1, 0, cat.category_name.lower())

    sorted_categories = sorted(categories, key=_sort_key)
    return [CategoryOut.model_validate(cat) for cat in sorted_categories]


def get_accessible_category(db: Session, family_id: int, category_id: int) -> Category:
    """Fetch a category only if it is a default or belongs to the caller's family."""
    category = db.scalar(
        select(Category).where(
            Category.id == category_id,
            or_(Category.family_id.is_(None), Category.family_id == family_id),
        )
    )
    if category is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Category not found.",
        )
    return category


def create_custom_category(
    db: Session, family_id: int, payload: CategoryCreateRequest
) -> CategoryOut:
    duplicate = db.scalar(
        select(Category).where(
            or_(Category.family_id.is_(None), Category.family_id == family_id),
            func.lower(Category.category_name) == payload.category_name.lower(),
        )
    )
    if duplicate is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A category with this name already exists.",
        )

    category = Category(
        family_id=family_id,
        category_name=payload.category_name,
        icon=payload.icon,
        is_default=False,
    )
    db.add(category)
    db.commit()
    db.refresh(category)
    return CategoryOut.model_validate(category)


def delete_custom_category(db: Session, family_id: int, category_id: int) -> None:
    category = db.scalar(
        select(Category).where(
            Category.id == category_id,
            Category.family_id == family_id,
            Category.is_default.is_(False),
        )
    )
    if category is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Custom category not found.",
        )
    in_use = db.scalar(
        select(func.count(Expense.id)).where(
            Expense.family_id == family_id,
            Expense.category_id == category_id,
            Expense.is_deleted.is_(False),
        )
    )
    if in_use:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot delete a category that is currently used by expenses.",
        )
    # Check soft-deleted references too (FK ON DELETE RESTRICT)
    any_ref = db.scalar(
        select(func.count(Expense.id)).where(Expense.category_id == category_id)
    )
    if any_ref:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Category is referenced by historical expenses and cannot be removed.",
        )

    db.delete(category)
    db.commit()
