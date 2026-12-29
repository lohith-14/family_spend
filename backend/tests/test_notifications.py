"""In-app notification generation, deduplication, and read-status tests."""

from __future__ import annotations

from datetime import date

from fastapi.testclient import TestClient

from tests.conftest import (
    auth_headers,
    create_family_with_admin,
    join_family_member,
)


def test_notifications_flow_and_budget_deduplication(client: TestClient):
    admin_auth, family = create_family_with_admin(client)
    member_auth, _ = join_family_member(client, family["invite_code"], "Mother", "mom@example.com")
    cats = client.get("/api/categories", headers=auth_headers(admin_auth["access_token"])).json()
    groc_id = next(c["id"] for c in cats if c["category_name"] == "Groceries")

    # Father got "member_joined" notification
    admin_notifs = client.get(
        "/api/notifications",
        headers=auth_headers(admin_auth["access_token"]),
    ).json()
    assert admin_notifs["unread_count"] == 1
    assert admin_notifs["items"][0]["notification_type"] == "member_joined"

    # Set budget to 1000 for current month
    today = date.today()
    client.post(
        "/api/budgets",
        json={"year": today.year, "month": today.month, "budget_amount": 1000},
        headers=auth_headers(admin_auth["access_token"]),
    )

    # Mother adds 850 (crosses 80% warning threshold)
    client.post(
        "/api/expenses",
        json={"amount": 850, "category_id": groc_id, "description": "Vegetables", "expense_date": today.isoformat()},
        headers=auth_headers(member_auth["access_token"]),
    )
    # Mother adds another 50 (still 90% warning -> should NOT duplicate warning)
    client.post(
        "/api/expenses",
        json={"amount": 50, "category_id": groc_id, "description": "Milk", "expense_date": today.isoformat()},
        headers=auth_headers(member_auth["access_token"]),
    )
    # Mother adds 200 (110% -> exceeded alert)
    client.post(
        "/api/expenses",
        json={"amount": 200, "category_id": groc_id, "description": "Bread", "expense_date": today.isoformat()},
        headers=auth_headers(member_auth["access_token"]),
    )

    admin_notifs_after = client.get(
        "/api/notifications",
        headers=auth_headers(admin_auth["access_token"]),
    ).json()
    types = [n["notification_type"] for n in admin_notifs_after["items"]]
    assert types.count("budget_warning") == 1
    assert types.count("budget_exceeded") == 1
    assert types.count("expense_added") == 3

    # Mark one read, then mark all read
    first_id = admin_notifs_after["items"][0]["id"]
    mark_one = client.put(
        f"/api/notifications/{first_id}/read",
        headers=auth_headers(admin_auth["access_token"]),
    )
    assert mark_one.status_code == 200
    assert mark_one.json()["is_read"] is True

    mark_all = client.put(
        "/api/notifications/read-all",
        headers=auth_headers(admin_auth["access_token"]),
    )
    assert mark_all.status_code == 200
    final = client.get("/api/notifications", headers=auth_headers(admin_auth["access_token"])).json()
    assert final["unread_count"] == 0
