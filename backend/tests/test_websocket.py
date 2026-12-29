"""WebSocket authentication, heartbeat, real-time broadcasts, and room isolation tests."""

from __future__ import annotations

from datetime import date

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from tests.conftest import (
    auth_headers,
    create_family_with_admin,
    join_family_member,
    register_user,
)


def test_websocket_auth_rejection(client: TestClient):
    # Missing token
    with pytest.raises(WebSocketDisconnect) as exc_info:
        with client.websocket_connect("/ws/family"):
            pass
    assert exc_info.value.code == 4401

    # Invalid token
    with pytest.raises(WebSocketDisconnect) as exc_info2:
        with client.websocket_connect("/ws/family?token=not-a-valid-jwt"):
            pass
    assert exc_info2.value.code == 4401

    # Valid user without family membership
    solo = register_user(client, "Solo", "ws_solo@example.com")
    with pytest.raises(WebSocketDisconnect) as exc_info3:
        with client.websocket_connect(f"/ws/family?token={solo['access_token']}"):
            pass
    assert exc_info3.value.code == 4403


def test_websocket_realtime_sync_and_cross_family_isolation(client: TestClient):
    admin_a, fam_a = create_family_with_admin(
        client, name="Family A", admin_name="Alice", admin_email="alice@example.com"
    )
    member_a, _ = join_family_member(
        client, fam_a["invite_code"], member_name="Bob", member_email="bob@example.com"
    )
    admin_b, fam_b = create_family_with_admin(
        client, name="Family B", admin_name="Charlie", admin_email="charlie@example.com"
    )

    cats = client.get("/api/categories", headers=auth_headers(admin_a["access_token"])).json()
    groc_id = next(c["id"] for c in cats if c["category_name"] == "Groceries")

    with (
        client.websocket_connect(f"/ws/family?token={admin_a['access_token']}") as ws_alice,
        client.websocket_connect(f"/ws/family?token={member_a['access_token']}") as ws_bob,
        client.websocket_connect(f"/ws/family?token={admin_b['access_token']}") as ws_charlie,
    ):
        assert ws_alice.receive_json()["event"] == "connected"
        assert ws_bob.receive_json()["event"] == "connected"
        assert ws_charlie.receive_json()["event"] == "connected"

        # Heartbeat ping/pong
        ws_alice.send_json({"type": "ping"})
        assert ws_alice.receive_json()["event"] == "pong"

        # Alice creates an expense in Family A
        resp = client.post(
            "/api/expenses",
            json={
                "amount": 2000,
                "category_id": groc_id,
                "description": "Groceries",
                "expense_date": date.today().isoformat(),
            },
            headers=auth_headers(admin_a["access_token"]),
        )
        assert resp.status_code == 201
        exp_id = resp.json()["id"]

        ev_alice = ws_alice.receive_json()
        ev_bob = ws_bob.receive_json()
        assert ev_alice["event"] == "expense_created"
        assert ev_alice["family_id"] == fam_a["id"]
        assert ev_alice["data"]["expense_id"] == exp_id
        assert ev_alice["data"]["amount"] == 2000.0
        assert ev_alice["event_id"] == ev_bob["event_id"]

        # Update expense
        client.put(
            f"/api/expenses/{exp_id}",
            json={"amount": 2500},
            headers=auth_headers(admin_a["access_token"]),
        )
        assert ws_bob.receive_json()["event"] == "expense_updated"
        assert ws_alice.receive_json()["event"] == "expense_updated"

        # Delete expense
        client.delete(
            f"/api/expenses/{exp_id}",
            headers=auth_headers(admin_a["access_token"]),
        )
        assert ws_bob.receive_json()["event"] == "expense_deleted"
        assert ws_alice.receive_json()["event"] == "expense_deleted"

        # Family B creates its own budget -> Charlie receives ONLY Family B event (proving Family A never leaked!)
        today = date.today()
        client.post(
            "/api/budgets",
            json={"year": today.year, "month": today.month, "budget_amount": 50000},
            headers=auth_headers(admin_b["access_token"]),
        )
        ev_charlie = ws_charlie.receive_json()
        assert ev_charlie["event"] == "budget_updated"
        assert ev_charlie["family_id"] == fam_b["id"]
