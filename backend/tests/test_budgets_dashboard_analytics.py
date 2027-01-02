"""Budget calculations, history preservation, dashboard, and analytics tests."""

from __future__ import annotations

from datetime import date

from fastapi.testclient import TestClient

from app.utils.datetime_utils import shift_months
from tests.conftest import (
    auth_headers,
    create_family_with_admin,
    join_family_member,
)


def test_budget_thresholds_and_history_preservation(client: TestClient):
    admin_auth, family = create_family_with_admin(client)
    member_auth, _ = join_family_member(client, family["invite_code"])
    cats = client.get("/api/categories", headers=auth_headers(admin_auth["access_token"])).json()
    groc_id = next(c["id"] for c in cats if c["category_name"] == "Groceries")

    today = date.today()
    prev_y, prev_m = shift_months(today.year, today.month, -1)

    # Member cannot set budget
    assert (
        client.post(
            "/api/budgets",
            json={"year": today.year, "month": today.month, "budget_amount": 10000},
            headers=auth_headers(member_auth["access_token"]),
        ).status_code
        == 403
    )

    # Create previous month budget + current month budget
    b_prev = client.post(
        "/api/budgets",
        json={"year": prev_y, "month": prev_m, "budget_amount": 30000},
        headers=auth_headers(admin_auth["access_token"]),
    )
    assert b_prev.status_code == 201

    b_curr = client.post(
        "/api/budgets",
        json={"year": today.year, "month": today.month, "budget_amount": 10000},
        headers=auth_headers(admin_auth["access_token"]),
    )
    assert b_curr.status_code == 201
    curr_id = b_curr.json()["id"]
    assert b_curr.json()["status"] == "normal"

    # Duplicate budget for same month rejected
    assert (
        client.post(
            "/api/budgets",
            json={"year": today.year, "month": today.month, "budget_amount": 20000},
            headers=auth_headers(admin_auth["access_token"]),
        ).status_code
        == 409
    )

    # Add 5500 -> moderate (55%)
    client.post(
        "/api/expenses",
        json={"amount": 5500, "category_id": groc_id, "expense_date": today.isoformat()},
        headers=auth_headers(admin_auth["access_token"]),
    )
    s1 = client.get("/api/budgets/current", headers=auth_headers(admin_auth["access_token"])).json()
    assert s1["status"] == "moderate"
    assert s1["utilization_percent"] == 55.0
    assert s1["remaining_budget"] == 4500.0

    # Add 3000 -> warning (85%)
    client.post(
        "/api/expenses",
        json={"amount": 3000, "category_id": groc_id, "expense_date": today.isoformat()},
        headers=auth_headers(admin_auth["access_token"]),
    )
    s2 = client.get("/api/budgets/current", headers=auth_headers(admin_auth["access_token"])).json()
    assert s2["status"] == "warning"
    assert s2["utilization_percent"] == 85.0

    # Add 2000 -> exceeded (105%)
    client.post(
        "/api/expenses",
        json={"amount": 2000, "category_id": groc_id, "expense_date": today.isoformat()},
        headers=auth_headers(admin_auth["access_token"]),
    )
    s3 = client.get("/api/budgets/current", headers=auth_headers(admin_auth["access_token"])).json()
    assert s3["status"] == "exceeded"
    assert s3["remaining_budget"] == -500.0

    # Update current budget only; previous month untouched
    upd = client.put(
        f"/api/budgets/{curr_id}",
        json={"budget_amount": 25000},
        headers=auth_headers(admin_auth["access_token"]),
    )
    assert upd.status_code == 200
    assert upd.json()["status"] == "normal"

    history = client.get("/api/budgets/history", headers=auth_headers(admin_auth["access_token"])).json()
    assert len(history) == 2
    prev_entry = next(b for b in history if b["month"] == prev_m and b["year"] == prev_y)
    assert prev_entry["budget_amount"] == 30000.0


def test_dashboard_and_analytics_calculations(client: TestClient):
    admin_auth, family = create_family_with_admin(client)
    member_auth, _ = join_family_member(client, family["invite_code"], "Mother", "mom@example.com")
    cats = client.get("/api/categories", headers=auth_headers(admin_auth["access_token"])).json()
    groc_id = next(c["id"] for c in cats if c["category_name"] == "Groceries")
    med_id = next(c["id"] for c in cats if c["category_name"] == "Medical")

    # Seed previous month & current month (exact reproducible numbers)
    client.post(
        "/api/budgets",
        json={"year": 2026, "month": 12, "budget_amount": 40000},
        headers=auth_headers(admin_auth["access_token"]),
    )
    expenses = [
        (admin_auth, 10000, groc_id, "Nov groceries", "2026-11-10"),
        (admin_auth, 8000, groc_id, "Dec groceries", "2026-12-05"),
        (member_auth, 5000, med_id, "Clinic checkup", "2026-12-06"),
        (admin_auth, 2000, groc_id, "Monthly ration", "2026-12-12"),
    ]
    for auth, amt, cid, desc, d_str in expenses:
        assert (
            client.post(
                "/api/expenses",
                json={"amount": amt, "category_id": cid, "description": desc, "expense_date": d_str},
                headers=auth_headers(auth["access_token"]),
            ).status_code
            == 201
        )

    # Dashboard summary for 2026-12
    summary = client.get(
        "/api/dashboard/summary?year=2026&month=12",
        headers=auth_headers(admin_auth["access_token"]),
    ).json()
    assert summary["monthly_budget"] == 40000.0
    assert summary["total_expenses"] == 15000.0
    assert summary["remaining_budget"] == 25000.0
    assert summary["transaction_count"] == 3
    assert summary["utilization_percent"] == 37.5
    assert summary["budget_status"] == "normal"

    # Category summary
    cat_sum = client.get(
        "/api/dashboard/category-summary?year=2026&month=12",
        headers=auth_headers(admin_auth["access_token"]),
    ).json()
    assert cat_sum[0]["category_name"] == "Groceries"
    assert cat_sum[0]["total_amount"] == 10000.0
    assert cat_sum[1]["category_name"] == "Medical"
    assert cat_sum[1]["total_amount"] == 5000.0

    # Member summary
    mem_sum = client.get(
        "/api/dashboard/member-summary?year=2026&month=12",
        headers=auth_headers(admin_auth["access_token"]),
    ).json()
    assert mem_sum[0]["full_name"] == "Father"
    assert mem_sum[0]["total_amount"] == 10000.0
    assert mem_sum[1]["full_name"] == "Mother"
    assert mem_sum[1]["total_amount"] == 5000.0

    # Monthly analytics vs previous month (15000 vs 10000 = +50%)
    analytics = client.get(
        "/api/analytics/monthly?year=2026&month=12",
        headers=auth_headers(admin_auth["access_token"]),
    ).json()
    assert analytics["total_expenses"] == 15000.0
    assert analytics["previous_period_total"] == 10000.0
    assert analytics["change_amount"] == 5000.0
    assert analytics["change_percent"] == 50.0
    assert analytics["highest_category"]["category_name"] == "Groceries"
    assert analytics["highest_member"]["full_name"] == "Father"
    assert analytics["average_per_transaction"] == 5000.0

    # Trends (3 months ending Dec 2026)
    trends = client.get(
        "/api/analytics/trends?months=3&end_year=2026&end_month=12",
        headers=auth_headers(admin_auth["access_token"]),
    ).json()
    assert len(trends) == 3
    assert trends[0]["month"] == 10 and trends[0]["total_expenses"] == 0.0
    assert trends[1]["month"] == 11 and trends[1]["total_expenses"] == 10000.0
    assert trends[2]["month"] == 12 and trends[2]["total_expenses"] == 15000.0
    assert trends[2]["budget_amount"] == 40000.0

    # Custom date range
    custom = client.get(
        "/api/analytics/monthly?start_date=2026-12-01&end_date=2026-12-06",
        headers=auth_headers(admin_auth["access_token"]),
    ).json()
    assert custom["total_expenses"] == 13000.0
    assert custom["transaction_count"] == 2


def test_daily_and_weekly_analytics(client: TestClient):
    admin_auth, family = create_family_with_admin(client)
    cats = client.get("/api/categories", headers=auth_headers(admin_auth["access_token"])).json()
    groc_id = cats[0]["id"]

    # Add expenses across weeks 1, 2, and 5 of Jan 2027 (31 days -> 5 weeks)
    entries = [
        (500, "2027-01-02"),
        (1000, "2027-01-02"),
        (2000, "2027-01-10"),
        (750, "2027-01-30"),
    ]
    for amt, d_str in entries:
        resp = client.post(
            "/api/expenses",
            json={"amount": amt, "category_id": groc_id, "expense_date": d_str},
            headers=auth_headers(admin_auth["access_token"]),
        )
        assert resp.status_code == 201

    daily = client.get(
        "/api/analytics/daily?year=2027&month=1",
        headers=auth_headers(admin_auth["access_token"]),
    )
    assert daily.status_code == 200
    d_body = daily.json()
    assert d_body["days_in_month"] == 31
    assert len(d_body["days"]) == 31
    assert d_body["total_expenses"] == 4250.0
    assert d_body["transaction_count"] == 4
    assert d_body["days"][1]["day"] == 2 and d_body["days"][1]["total_expenses"] == 1500.0
    assert d_body["days"][1]["transaction_count"] == 2
    assert d_body["highest_day"]["day"] == 10 and d_body["highest_day"]["total_expenses"] == 2000.0

    weekly = client.get(
        "/api/analytics/weekly?year=2027&month=1",
        headers=auth_headers(admin_auth["access_token"]),
    )
    assert weekly.status_code == 200
    w_body = weekly.json()
    assert len(w_body["weeks"]) == 5
    assert w_body["total_expenses"] == 4250.0
    assert w_body["weeks"][0]["total_expenses"] == 1500.0
    assert w_body["weeks"][1]["total_expenses"] == 2000.0
    assert w_body["weeks"][4]["total_expenses"] == 750.0
    assert w_body["highest_week"]["week_number"] == 2
