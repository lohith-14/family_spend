"""Family management, invite codes, roles, and membership tests."""

from __future__ import annotations

from datetime import date

from fastapi.testclient import TestClient

from tests.conftest import (
    auth_headers,
    create_family_with_admin,
    join_family_member,
    register_user,
)


def test_create_and_join_family(client: TestClient):
    admin_auth, family = create_family_with_admin(client, name="Nair Household")
    assert family["family_name"] == "Nair Household"
    assert family["current_user_role"] == "admin"
    assert len(family["invite_code"]) == 8
    assert family["member_count"] == 1

    # Lowercase + spaces invite code works
    invite_with_spaces = f" {family['invite_code'].lower()} "
    member_auth, joined = join_family_member(
        client,
        invite_code=invite_with_spaces,
        member_name="Mother",
        member_email="mother@example.com",
    )
    assert joined["id"] == family["id"]
    assert joined["current_user_role"] == "member"
    assert joined["member_count"] == 2

    # List members
    members_resp = client.get(
        "/api/families/members",
        headers=auth_headers(member_auth["access_token"]),
    )
    assert members_resp.status_code == 200
    members = members_resp.json()
    assert len(members) == 2
    roles = {m["full_name"]: m["role"] for m in members}
    assert roles == {"Father": "admin", "Mother": "member"}

    # Admin cannot create a second family
    dup_create = client.post(
        "/api/families",
        json={"family_name": "Second Family"},
        headers=auth_headers(admin_auth["access_token"]),
    )
    assert dup_create.status_code == 409


def test_invalid_invite_code_rejected(client: TestClient):
    user = register_user(client, "Solo User", "solo@example.com")
    resp = client.post(
        "/api/families/join",
        json={"invite_code": "BADCODE9"},
        headers=auth_headers(user["access_token"]),
    )
    assert resp.status_code == 404


def test_family_settings_and_regenerate_invite_permissions(client: TestClient):
    admin_auth, family = create_family_with_admin(client)
    member_auth, _ = join_family_member(client, family["invite_code"])

    # Member cannot update settings or regenerate invite
    forbidden = client.put(
        "/api/families/settings",
        json={"family_name": "Hacked Name"},
        headers=auth_headers(member_auth["access_token"]),
    )
    assert forbidden.status_code == 403

    regen_forbidden = client.post(
        "/api/families/regenerate-invite",
        headers=auth_headers(member_auth["access_token"]),
    )
    assert regen_forbidden.status_code == 403

    # Admin succeeds
    updated = client.put(
        "/api/families/settings",
        json={"family_name": "Updated Sharma Home"},
        headers=auth_headers(admin_auth["access_token"]),
    )
    assert updated.status_code == 200
    assert updated.json()["family_name"] == "Updated Sharma Home"

    regen = client.post(
        "/api/families/regenerate-invite",
        headers=auth_headers(admin_auth["access_token"]),
    )
    assert regen.status_code == 200
    assert regen.json()["invite_code"] != family["invite_code"]


def test_remove_member_preserves_expense_history(client: TestClient):
    admin_auth, family = create_family_with_admin(client)
    member_auth, _ = join_family_member(client, family["invite_code"], "Son", "son@example.com")

    # Son adds an expense
    cats = client.get("/api/categories", headers=auth_headers(member_auth["access_token"])).json()
    exp = client.post(
        "/api/expenses",
        json={
            "amount": 500,
            "category_id": cats[0]["id"],
            "description": "Vegetables",
            "expense_date": date.today().isoformat(),
        },
        headers=auth_headers(member_auth["access_token"]),
    )
    assert exp.status_code == 201

    members = client.get(
        "/api/families/members",
        headers=auth_headers(admin_auth["access_token"]),
    ).json()
    son_member = next(m for m in members if m["full_name"] == "Son")
    admin_member = next(m for m in members if m["full_name"] == "Father")

    # Admin cannot remove self
    self_rm = client.delete(
        f"/api/families/members/{admin_member['id']}",
        headers=auth_headers(admin_auth["access_token"]),
    )
    assert self_rm.status_code == 400

    # Member cannot remove admin
    mem_rm = client.delete(
        f"/api/families/members/{admin_member['id']}",
        headers=auth_headers(member_auth["access_token"]),
    )
    assert mem_rm.status_code == 403

    # Admin removes son
    rm = client.delete(
        f"/api/families/members/{son_member['id']}",
        headers=auth_headers(admin_auth["access_token"]),
    )
    assert rm.status_code == 200

    # Historical expense remains intact with creator name
    fetched = client.get(
        f"/api/expenses/{exp.json()['id']}",
        headers=auth_headers(admin_auth["access_token"]),
    )
    assert fetched.status_code == 200
    assert fetched.json()["added_by_name"] == "Son"
