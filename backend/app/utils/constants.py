"""Application constants shared across backend modules."""

from __future__ import annotations

from decimal import Decimal

# Roles
ROLE_ADMIN = "admin"
ROLE_MEMBER = "member"
VALID_ROLES = frozenset({ROLE_ADMIN, ROLE_MEMBER})

# Default expense categories seeded into categories table (family_id=NULL)
DEFAULT_CATEGORIES: tuple[tuple[str, str], ...] = (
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
)

# Budget utilization thresholds (percentage)
BUDGET_MODERATE_THRESHOLD = Decimal("50.00")
BUDGET_WARNING_THRESHOLD = Decimal("80.00")
BUDGET_EXCEEDED_THRESHOLD = Decimal("100.00")

# Budget status labels
BUDGET_STATUS_NO_BUDGET = "no_budget"
BUDGET_STATUS_NORMAL = "normal"
BUDGET_STATUS_MODERATE = "moderate"
BUDGET_STATUS_WARNING = "warning"
BUDGET_STATUS_EXCEEDED = "exceeded"

# WebSocket event names
EVENT_EXPENSE_CREATED = "expense_created"
EVENT_EXPENSE_UPDATED = "expense_updated"
EVENT_EXPENSE_DELETED = "expense_deleted"
EVENT_BUDGET_UPDATED = "budget_updated"
EVENT_MEMBER_JOINED = "member_joined"
EVENT_MEMBER_REMOVED = "member_removed"
EVENT_FAMILY_UPDATED = "family_updated"
EVENT_CATEGORY_CREATED = "category_created"
EVENT_NOTIFICATION_CREATED = "notification_created"
EVENT_PONG = "pong"

# Notification types
NOTIF_EXPENSE_ADDED = "expense_added"
NOTIF_BUDGET_WARNING = "budget_warning"
NOTIF_BUDGET_EXCEEDED = "budget_exceeded"
NOTIF_MEMBER_JOINED = "member_joined"
NOTIF_MEMBER_REMOVED = "member_removed"

# Monetary precision
MONEY_QUANT = Decimal("0.01")
MAX_EXPENSE_AMOUNT = Decimal("9999999999.99")
