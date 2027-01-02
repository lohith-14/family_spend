"""Update default categories to the curated 11-item household list safely.

Renames semantically equivalent categories in place to preserve all existing
expense foreign keys, inserts newly added defaults idempotently, and deletes
unused legacy defaults. Any legacy category still referenced by historical
expenses is preserved with is_default=False so no data is ever lost.

Revision ID: 0002_update_default_categories
Revises: 0001_initial_schema
Create Date: 2027-01-02 00:00:00
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002_update_default_categories"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

RENAMES = [
    ("Healthcare", "Medical", "medical_services"),
    ("Internet & Mobile", "Phone & Wi-Fi", "wifi"),
    ("Electricity", "Utilities (Power & Gas)", "bolt"),
    ("Transportation", "Travel & Fuel", "local_gas_station"),
]

NEW_DEFAULTS = [
    ("Groceries", "shopping_basket"),
    ("Vegetables & Fruits", "eco"),
    ("Meat & Eggs", "set_meal"),
    ("Medical", "medical_services"),
    ("Shopping", "shopping_bag"),
    ("Phone & Wi-Fi", "wifi"),
    ("Utilities (Power & Gas)", "bolt"),
    ("Travel & Fuel", "local_gas_station"),
    ("Rent", "home"),
    ("Entertainment", "movie"),
    ("Others", "more_horiz"),
]

LEGACY_TO_RETIRE = ["Food & Dining", "Water", "Education"]


def upgrade() -> None:
    conn = op.get_bind()
    now = datetime.now(timezone.utc)
    if conn.dialect.name == "mysql":
        now = now.replace(tzinfo=None)

    # 1. Rename matching default categories in place (keeps all expense links intact)
    for old_name, new_name, new_icon in RENAMES:
        new_exists = conn.execute(
            sa.text(
                "SELECT id FROM categories WHERE family_id IS NULL AND LOWER(category_name) = LOWER(:name)"
            ),
            {"name": new_name},
        ).fetchone()
        if new_exists is None:
            conn.execute(
                sa.text(
                    "UPDATE categories SET category_name = :new_name, icon = :icon, is_default = :is_def "
                    "WHERE family_id IS NULL AND LOWER(category_name) = LOWER(:old_name)"
                ),
                {"new_name": new_name, "icon": new_icon, "is_def": True, "old_name": old_name},
            )

    # 2. Insert any missing categories from the curated 11 defaults
    for name, icon in NEW_DEFAULTS:
        existing = conn.execute(
            sa.text(
                "SELECT id FROM categories WHERE family_id IS NULL AND LOWER(category_name) = LOWER(:name)"
            ),
            {"name": name},
        ).fetchone()
        if existing is None:
            conn.execute(
                sa.text(
                    "INSERT INTO categories (family_id, category_name, icon, is_default, created_at) "
                    "VALUES (NULL, :name, :icon, :is_def, :created_at)"
                ),
                {"name": name, "icon": icon, "is_def": True, "created_at": now},
            )
        else:
            conn.execute(
                sa.text(
                    "UPDATE categories SET icon = :icon, is_default = :is_def WHERE id = :id"
                ),
                {"icon": icon, "is_def": True, "id": existing[0]},
            )

    # 3. Retire unused legacy defaults; retain referenced ones with is_default=False
    for legacy_name in LEGACY_TO_RETIRE:
        row = conn.execute(
            sa.text(
                "SELECT id FROM categories WHERE family_id IS NULL AND LOWER(category_name) = LOWER(:name)"
            ),
            {"name": legacy_name},
        ).fetchone()
        if row is None:
            continue
        cat_id = row[0]
        ref_count = conn.execute(
            sa.text("SELECT COUNT(*) FROM expenses WHERE category_id = :cid"),
            {"cid": cat_id},
        ).scalar() or 0
        if ref_count == 0:
            conn.execute(sa.text("DELETE FROM categories WHERE id = :cid"), {"cid": cat_id})
        else:
            conn.execute(
                sa.text("UPDATE categories SET is_default = :is_def WHERE id = :cid"),
                {"is_def": False, "cid": cat_id},
            )


def downgrade() -> None:
    conn = op.get_bind()
    reverse_renames = [
        ("Medical", "Healthcare", "medical_services"),
        ("Phone & Wi-Fi", "Internet & Mobile", "wifi"),
        ("Utilities (Power & Gas)", "Electricity", "bolt"),
        ("Travel & Fuel", "Transportation", "directions_car"),
    ]
    for curr_name, old_name, old_icon in reverse_renames:
        old_exists = conn.execute(
            sa.text(
                "SELECT id FROM categories WHERE family_id IS NULL AND LOWER(category_name) = LOWER(:name)"
            ),
            {"name": old_name},
        ).fetchone()
        if old_exists is None:
            conn.execute(
                sa.text(
                    "UPDATE categories SET category_name = :old_name, icon = :icon, is_default = :is_def "
                    "WHERE family_id IS NULL AND LOWER(category_name) = LOWER(:curr_name)"
                ),
                {"old_name": old_name, "icon": old_icon, "is_def": True, "curr_name": curr_name},
            )
    for legacy_name in LEGACY_TO_RETIRE:
        conn.execute(
            sa.text(
                "UPDATE categories SET is_default = :is_def "
                "WHERE family_id IS NULL AND LOWER(category_name) = LOWER(:name)"
            ),
            {"is_def": True, "name": legacy_name},
        )
