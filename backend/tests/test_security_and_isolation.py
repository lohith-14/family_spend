"""Cross-family isolation, unauthorized access, and health check tests."""

from __future__ import annotations

from datetime import date

from fastapi.testclient import TestClient

from tests.conftest import auth_headers, create_family_with_admin, register_user


def test_health_endpoint(client: TestClient):
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "healthy"
    assert body["database"] == "connected"


def test_unauthenticated_and_no_family_access_blocked(client: TestClient):
    assert client.get("/api/expenses").status_code == 401
    assert client.get("/api/families/current").status_code == 401
    assert client.get("/api/dashboard/summary").status_code == 401
    assert client.get("/api/budgets/current").status_code == 401
    assert client.get("/api/notifications").status_code == 401

    solo = register_user(client, "No Family", "nofam@example.com")
    assert client.get("/api/expenses", headers=auth_headers(solo["access_token"])).status_code == 403
    assert client.get("/api/families/current", headers=auth_headers(solo["access_token"])).status_code == 403


def test_strict_cross_family_data_isolation(client: TestClient):
    admin_a, fam_a = create_family_with_admin(
        client, name="Alpha", admin_name="Alpha Admin", admin_email="alpha@example.com"
    )
    admin_b, _ = create_family_with_admin(
        client, name="Beta", admin_name="Beta Admin", admin_email="beta@example.com"
    )

    # Family A creates custom category, expense, and budget
    cat_a = client.post(
        "/api/categories",
        json={"category_name": "Alpha Private", "icon": "lock"},
        headers=auth_headers(admin_a["access_token"]),
    ).json()
    today = date.today()
    exp_a = client.post(
        "/api/expenses",
        json={
            "amount": 9999,
            "category_id": cat_a["id"],
            "description": "Secret expense",
            "expense_date": today.isoformat(),
        },
        headers=auth_headers(admin_a["access_token"]),
    ).json()
    budget_a = client.post(
        "/api/budgets",
        json={"year": today.year, "month": today.month, "budget_amount": 50000},
        headers=auth_headers(admin_a["access_token"]),
    ).json()
    members_a = client.get(
        "/api/families/members",
        headers=auth_headers(admin_a["access_token"]),
    ).json()

    headers_b = auth_headers(admin_b["access_token"])

    # Family B cannot view, edit, or delete Family A's expense
    assert client.get(f"/api/expenses/{exp_a['id']}", headers=headers_b).status_code == 404
    assert client.put(f"/api/expenses/{exp_a['id']}", json={"amount": 1}, headers=headers_b).status_code == 404
    assert client.delete(f"/api/expenses/{exp_a['id']}", headers=headers_b).status_code == 404

    # Family B cannot use or delete Family A's custom category
    assert (
        client.post(
            "/api/expenses",
            json={"amount": 100, "category_id": cat_a["id"], "expense_date": today.isoformat()},
            headers=headers_b,
        ).status_code
        == 404
    )
    assert client.delete(f"/api/categories/{cat_a['id']}", headers=headers_b).status_code == 404

    # Family B cannot modify Family A's budget
    assert (
        client.put(
            f"/api/budgets/{budget_a['id']}",
            json={"budget_amount": 1},
            headers=headers_b,
        ).status_code
        == 404
    )

    # Family B cannot remove Family A's member
    assert (
        client.delete(
            f"/api/families/members/{members_a[0]['id']}",
            headers=headers_b,
        ).status_code
        == 404
    )

    # Family B dashboard & expense list are completely empty
    assert client.get("/api/expenses", headers=headers_b).json()["total"] == 0
    assert client.get("/api/dashboard/summary", headers=headers_b).json()["total_expenses"] == 0.0
    assert client.get("/api/families/current", headers=headers_b).json()["id"] != fam_a["id"]
