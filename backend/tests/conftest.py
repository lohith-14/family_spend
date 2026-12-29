"""Shared pytest fixtures configuring an isolated SQLite database for backend tests."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

# Configure test environment BEFORE importing app modules
_TEST_DB_DIR = tempfile.mkdtemp(prefix="familyspend_test_")
_TEST_DB_PATH = Path(_TEST_DB_DIR) / "test.db"

os.environ["APP_ENV"] = "testing"
os.environ["DATABASE_URL"] = f"sqlite:///{_TEST_DB_PATH.as_posix()}"
os.environ["JWT_SECRET_KEY"] = "test-secret-key-for-familyspend-pytest-suite-1234567890"
os.environ["AUTO_CREATE_TABLES"] = "false"
os.environ["SEED_DEFAULT_CATEGORIES"] = "false"
os.environ["AUTH_RATE_LIMIT_MAX_REQUESTS"] = "100"
os.environ["AUTH_RATE_LIMIT_WINDOW_SECONDS"] = "60"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import app.models  # noqa: E402, F401
from app.database import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.middleware.rate_limit import rate_limiter  # noqa: E402
from app.services.category_service import seed_default_categories  # noqa: E402


@pytest.fixture(autouse=True)
def reset_database():
    """Recreate all tables and seed default categories cleanly for every test."""
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_default_categories(db)
    finally:
        db.close()
    rate_limiter.reset()
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def client() -> TestClient:
    with TestClient(app) as test_client:
        yield test_client


def register_user(
    client: TestClient,
    full_name: str,
    email: str,
    password: str = "StrongPass123",
) -> dict:
    resp = client.post(
        "/api/auth/register",
        json={
            "full_name": full_name,
            "email": email,
            "password": password,
            "confirm_password": password,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def create_family_with_admin(
    client: TestClient,
    name: str = "Sharma Family",
    admin_name: str = "Father",
    admin_email: str = "father@example.com",
) -> tuple[dict, dict]:
    auth = register_user(client, admin_name, admin_email)
    fam_resp = client.post(
        "/api/families",
        json={"family_name": name},
        headers=auth_headers(auth["access_token"]),
    )
    assert fam_resp.status_code == 201, fam_resp.text
    return auth, fam_resp.json()


def join_family_member(
    client: TestClient,
    invite_code: str,
    member_name: str = "Mother",
    member_email: str = "mother@example.com",
) -> tuple[dict, dict]:
    auth = register_user(client, member_name, member_email)
    fam_resp = client.post(
        "/api/families/join",
        json={"invite_code": invite_code},
        headers=auth_headers(auth["access_token"]),
    )
    assert fam_resp.status_code == 200, fam_resp.text
    return auth, fam_resp.json()
