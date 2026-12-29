"""Authentication, JWT, token rotation, password reset, and rate limit tests."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import get_settings
from app.middleware.rate_limit import rate_limiter
from tests.conftest import auth_headers, register_user


def test_register_and_get_me(client: TestClient):
    data = register_user(client, "Aarav Patel", "AARAV@Example.com")
    assert data["token_type"] == "bearer"
    assert data["user"]["email"] == "aarav@example.com"
    assert "password_hash" not in data["user"]

    me = client.get("/api/auth/me", headers=auth_headers(data["access_token"]))
    assert me.status_code == 200
    assert me.json()["full_name"] == "Aarav Patel"


def test_register_duplicate_email_rejected(client: TestClient):
    register_user(client, "User One", "dup@example.com")
    resp = client.post(
        "/api/auth/register",
        json={
            "full_name": "User Two",
            "email": "dup@example.com",
            "password": "StrongPass123",
            "confirm_password": "StrongPass123",
        },
    )
    assert resp.status_code == 409


def test_register_validation_errors(client: TestClient):
    # Mismatched passwords
    resp = client.post(
        "/api/auth/register",
        json={
            "full_name": "Bad Pass",
            "email": "bad1@example.com",
            "password": "StrongPass123",
            "confirm_password": "OtherPass123",
        },
    )
    assert resp.status_code == 422

    # Weak password
    resp2 = client.post(
        "/api/auth/register",
        json={
            "full_name": "Weak Pass",
            "email": "bad2@example.com",
            "password": "weakpassword",
            "confirm_password": "weakpassword",
        },
    )
    assert resp2.status_code == 422

    # Invalid email
    resp3 = client.post(
        "/api/auth/register",
        json={
            "full_name": "Bad Email",
            "email": "not-an-email",
            "password": "StrongPass123",
            "confirm_password": "StrongPass123",
        },
    )
    assert resp3.status_code == 422


def test_login_and_invalid_credentials(client: TestClient):
    register_user(client, "Maya Rao", "maya@example.com", "StrongPass123")

    ok = client.post(
        "/api/auth/login",
        json={"email": "maya@example.com", "password": "StrongPass123"},
    )
    assert ok.status_code == 200
    assert ok.json()["access_token"]

    bad_pw = client.post(
        "/api/auth/login",
        json={"email": "maya@example.com", "password": "WrongPassword1"},
    )
    assert bad_pw.status_code == 401

    bad_email = client.post(
        "/api/auth/login",
        json={"email": "nobody@example.com", "password": "StrongPass123"},
    )
    assert bad_email.status_code == 401


def test_refresh_token_rotation_and_logout(client: TestClient):
    data = register_user(client, "Rohan Verma", "rohan@example.com")
    old_refresh = data["refresh_token"]

    refreshed = client.post("/api/auth/refresh", json={"refresh_token": old_refresh})
    assert refreshed.status_code == 200
    new_data = refreshed.json()
    assert new_data["refresh_token"] != old_refresh

    # Old refresh token cannot be reused
    reused = client.post("/api/auth/refresh", json={"refresh_token": old_refresh})
    assert reused.status_code == 401

    # Logout revokes all tokens when revoke_all=True
    out = client.post(
        "/api/auth/logout",
        json={"refresh_token": new_data["refresh_token"], "revoke_all": True},
        headers=auth_headers(new_data["access_token"]),
    )
    assert out.status_code == 200

    # Access token is now rejected due to bumped token_version
    me = client.get("/api/auth/me", headers=auth_headers(new_data["access_token"]))
    assert me.status_code == 401


def test_password_reset_and_change_password(client: TestClient):
    data = register_user(client, "Neha Iyer", "neha@example.com", "OldPass123")

    # Unknown email returns same 200 generic response without token
    unknown = client.post("/api/auth/forgot-password", json={"email": "ghost@example.com"})
    assert unknown.status_code == 200
    assert unknown.json()["reset_token"] is None

    forgot = client.post("/api/auth/forgot-password", json={"email": "neha@example.com"})
    assert forgot.status_code == 200
    token = forgot.json()["reset_token"]
    assert token is not None

    reset = client.post(
        "/api/auth/reset-password",
        json={
            "token": token,
            "new_password": "NewPass456",
            "confirm_password": "NewPass456",
        },
    )
    assert reset.status_code == 200

    # Old access token invalidated
    me = client.get("/api/auth/me", headers=auth_headers(data["access_token"]))
    assert me.status_code == 401

    # Token cannot be reused
    reuse = client.post(
        "/api/auth/reset-password",
        json={
            "token": token,
            "new_password": "AnotherPass789",
            "confirm_password": "AnotherPass789",
        },
    )
    assert reuse.status_code == 400

    # Login with new password works
    login_resp = client.post(
        "/api/auth/login",
        json={"email": "neha@example.com", "password": "NewPass456"},
    )
    assert login_resp.status_code == 200
    new_access = login_resp.json()["access_token"]

    # Change password
    changed = client.post(
        "/api/auth/change-password",
        json={
            "current_password": "NewPass456",
            "new_password": "FinalPass789",
            "confirm_password": "FinalPass789",
        },
        headers=auth_headers(new_access),
    )
    assert changed.status_code == 200
    assert client.get("/api/auth/me", headers=auth_headers(changed.json()["access_token"])).status_code == 200


def test_profile_update(client: TestClient):
    data = register_user(client, "Priya K", "priya@example.com")
    resp = client.put(
        "/api/auth/profile",
        json={"full_name": "Priya Kulkarni", "profile_image": "https://example.com/avatar.png"},
        headers=auth_headers(data["access_token"]),
    )
    assert resp.status_code == 200
    assert resp.json()["full_name"] == "Priya Kulkarni"
    assert resp.json()["profile_image"] == "https://example.com/avatar.png"


def test_auth_rate_limiting(client: TestClient, monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "AUTH_RATE_LIMIT_MAX_REQUESTS", 3)
    rate_limiter.reset()

    for _ in range(3):
        resp = client.post(
            "/api/auth/login",
            json={"email": "nobody@example.com", "password": "WrongPassword1"},
        )
        assert resp.status_code == 401

    limited = client.post(
        "/api/auth/login",
        json={"email": "nobody@example.com", "password": "WrongPassword1"},
    )
    assert limited.status_code == 429
    assert "retry-after" in {k.lower() for k in limited.headers.keys()}
