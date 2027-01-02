"""Expense CRUD, categories, filtering, search, pagination, and soft delete tests."""

from __future__ import annotations

from datetime import date, timedelta

from fastapi.testclient import TestClient

from tests.conftest import (
    auth_headers,
    create_family_with_admin,
    join_family_member,
)


def test_default_and_custom_categories(client: TestClient):
    admin_auth, family = create_family_with_admin(client)
    member_auth, _ = join_family_member(client, family["invite_code"])

    cats = client.get("/api/categories", headers=auth_headers(admin_auth["access_token"]))
    assert cats.status_code == 200
    names = [c["category_name"] for c in cats.json()]
    assert names == [
        "Groceries",
        "Vegetables & Fruits",
        "Meat & Eggs",
        "Medical",
        "Shopping",
        "Phone & Wi-Fi",
        "Utilities (Power & Gas)",
        "Travel & Fuel",
        "Rent",
        "Entertainment",
        "Others",
    ]

    # Member CAN create custom category
    mem_create = client.post(
        "/api/categories",
        json={"category_name": "Pets", "icon": "pets"},
        headers=auth_headers(member_auth["access_token"]),
    )
    assert mem_create.status_code == 201
    custom_id = mem_create.json()["id"]

    # Member cannot delete custom category (admin-only)
    mem_delete = client.delete(
        f"/api/categories/{custom_id}",
        headers=auth_headers(member_auth["access_token"]),
    )
    assert mem_delete.status_code == 403

    # Duplicate rejected (case-insensitive)
    dup = client.post(
        "/api/categories",
        json={"category_name": "groceries", "icon": "shopping_basket"},
        headers=auth_headers(admin_auth["access_token"]),
    )
    assert dup.status_code == 409

    # Admin deletes unused custom category
    deleted = client.delete(
        f"/api/categories/{custom_id}",
        headers=auth_headers(admin_auth["access_token"]),
    )
    assert deleted.status_code == 200


def test_expense_crud_permissions_and_soft_delete(client: TestClient):
    admin_auth, family = create_family_with_admin(client)
    member1_auth, _ = join_family_member(client, family["invite_code"], "Mother", "mom@example.com")
    member2_auth, _ = join_family_member(client, family["invite_code"], "Son", "son@example.com")

    cats = client.get("/api/categories", headers=auth_headers(admin_auth["access_token"])).json()
    groceries_id = next(c["id"] for c in cats if c["category_name"] == "Groceries")
    veg_id = next(c["id"] for c in cats if c["category_name"] == "Vegetables & Fruits")

    # Reject attempting to inject family_id in body
    tamper = client.post(
        "/api/expenses",
        json={
            "amount": 100,
            "category_id": groceries_id,
            "expense_date": date.today().isoformat(),
            "family_id": 9999,
        },
        headers=auth_headers(member1_auth["access_token"]),
    )
    assert tamper.status_code == 422

    # Mother creates an expense
    exp = client.post(
        "/api/expenses",
        json={
            "amount": 1250.50,
            "category_id": groceries_id,
            "description": "Weekly vegetables and milk",
            "expense_date": date.today().isoformat(),
        },
        headers=auth_headers(member1_auth["access_token"]),
    )
    assert exp.status_code == 201
    exp_id = exp.json()["id"]
    assert exp.json()["added_by_name"] == "Mother"
    assert exp.json()["amount"] == 1250.5

    # Son cannot edit or delete Mother's expense
    assert (
        client.put(
            f"/api/expenses/{exp_id}",
            json={"amount": 10},
            headers=auth_headers(member2_auth["access_token"]),
        ).status_code
        == 403
    )
    assert (
        client.delete(
            f"/api/expenses/{exp_id}",
            headers=auth_headers(member2_auth["access_token"]),
        ).status_code
        == 403
    )

    # Admin CAN edit Mother's expense, retaining original creator!
    edited = client.put(
        f"/api/expenses/{exp_id}",
        json={"amount": 1400.25, "category_id": veg_id, "description": "Groceries & snacks"},
        headers=auth_headers(admin_auth["access_token"]),
    )
    assert edited.status_code == 200
    assert edited.json()["amount"] == 1400.25
    assert edited.json()["added_by_name"] == "Mother"
    assert edited.json()["user_id"] == member1_auth["user"]["id"]
    assert edited.json()["category_name"] == "Vegetables & Fruits"

    # Admin soft-deletes expense
    del_resp = client.delete(
        f"/api/expenses/{exp_id}",
        headers=auth_headers(admin_auth["access_token"]),
    )
    assert del_resp.status_code == 200

    # Soft-deleted expense is gone from GET and list
    assert (
        client.get(
            f"/api/expenses/{exp_id}",
            headers=auth_headers(admin_auth["access_token"]),
        ).status_code
        == 404
    )
    listing = client.get(
        "/api/expenses",
        headers=auth_headers(admin_auth["access_token"]),
    ).json()
    assert listing["total"] == 0


def test_expense_filtering_search_sort_and_pagination(client: TestClient):
    admin_auth, family = create_family_with_admin(client)
    member_auth, _ = join_family_member(client, family["invite_code"], "Mother", "mom@example.com")
    cats = client.get("/api/categories", headers=auth_headers(admin_auth["access_token"])).json()
    groc_id = next(c["id"] for c in cats if c["category_name"] == "Groceries")
    util_id = next(c["id"] for c in cats if c["category_name"] == "Utilities (Power & Gas)")

    today = date.today()
    items = [
        (admin_auth, 500, groc_id, "Rice bag", today - timedelta(days=2)),
        (member_auth, 2000, util_id, "Monthly power bill", today - timedelta(days=1)),
        (admin_auth, 350, groc_id, "Organic milk", today),
        (member_auth, 1200, groc_id, "Fruit basket", today),
    ]
    for auth, amt, cid, desc, d in items:
        assert (
            client.post(
                "/api/expenses",
                json={"amount": amt, "category_id": cid, "description": desc, "expense_date": d.isoformat()},
                headers=auth_headers(auth["access_token"]),
            ).status_code
            == 201
        )

    # Search
    searched = client.get(
        "/api/expenses?search=milk",
        headers=auth_headers(admin_auth["access_token"]),
    ).json()
    assert searched["total"] == 1
    assert searched["items"][0]["description"] == "Organic milk"

    # Filter category + amount range
    filtered = client.get(
        f"/api/expenses?category_id={groc_id}&min_amount=400&max_amount=1500",
        headers=auth_headers(admin_auth["access_token"]),
    ).json()
    assert filtered["total"] == 2

    # Filter member
    by_member = client.get(
        f"/api/expenses?member_id={member_auth['user']['id']}",
        headers=auth_headers(admin_auth["access_token"]),
    ).json()
    assert by_member["total"] == 2

    # Pagination + sort oldest
    page1 = client.get(
        "/api/expenses?sort=oldest&page=1&page_size=2",
        headers=auth_headers(admin_auth["access_token"]),
    ).json()
    assert page1["total"] == 4
    assert page1["total_pages"] == 2
    assert page1["items"][0]["description"] == "Rice bag"

    page2 = client.get(
        "/api/expenses?sort=oldest&page=2&page_size=2",
        headers=auth_headers(admin_auth["access_token"]),
    ).json()
    assert len(page2["items"]) == 2
