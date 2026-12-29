"""Cryptographic helpers: Argon2id password hashing, JWT tokens, and safe codes."""

from __future__ import annotations

import hashlib
import secrets
import string
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerifyMismatchError

from app.config import get_settings
from app.utils.constants import MONEY_QUANT
from app.utils.datetime_utils import utcnow

# OWASP-aligned Argon2id defaults (memory=64 MiB, time=3, parallelism=4)
_password_hasher = PasswordHasher()

# Unambiguous invite code alphabet (no 0/O, 1/I/L)
_INVITE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a plaintext password against an Argon2id hash."""
    try:
        return _password_hasher.verify(password_hash, password)
    except (VerifyMismatchError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    """Check whether a stored Argon2id hash should be upgraded."""
    try:
        return _password_hasher.check_needs_rehash(password_hash)
    except InvalidHashError:
        return True


def hash_opaque_token(token: str) -> str:
    """Return SHA-256 hex digest of a high-entropy opaque token for DB storage."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def generate_opaque_token(nbytes: int = 32) -> str:
    """Generate a URL-safe cryptographically secure random token."""
    return secrets.token_urlsafe(nbytes)


def generate_invite_code(length: int = 8) -> str:
    """Generate an easy-to-type uppercase alphanumeric family invitation code."""
    return "".join(secrets.choice(_INVITE_ALPHABET) for _ in range(length))


def create_access_token(user_id: int, token_version: int) -> str:
    """Create a short-lived signed JWT access token."""
    settings = get_settings()
    now = utcnow()
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "type": "access",
        "ver": token_version,
        "jti": secrets.token_hex(12),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)).timestamp()),
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> dict[str, Any]:
    """Decode and validate a JWT access token. Raises jwt.PyJWTError on failure."""
    settings = get_settings()
    payload = jwt.decode(
        token,
        settings.JWT_SECRET_KEY,
        algorithms=[settings.JWT_ALGORITHM],
        options={"require": ["sub", "type", "ver", "exp", "iat"]},
    )
    if payload.get("type") != "access":
        raise jwt.InvalidTokenError("Invalid token type.")
    return payload


def quantize_money(value: Decimal | int | float | str) -> Decimal:
    """Convert numeric input to Decimal rounded to 2 decimal places."""
    if isinstance(value, Decimal):
        return value.quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)
    return Decimal(str(value)).quantize(MONEY_QUANT, rounding=ROUND_HALF_UP)


def validate_password_strength(password: str) -> str:
    """Enforce reasonable password complexity."""
    if len(password) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    if len(password) > 128:
        raise ValueError("Password must be at most 128 characters long.")
    has_upper = any(ch.isupper() for ch in password)
    has_lower = any(ch.islower() for ch in password)
    has_digit = any(ch.isdigit() for ch in password)
    if not (has_upper and has_lower and has_digit):
        raise ValueError(
            "Password must contain at least one uppercase letter, "
            "one lowercase letter, and one digit."
        )
    return password


def is_safe_code_format(code: str) -> bool:
    """Quick character check for invitation code input."""
    allowed = set(string.ascii_uppercase + string.digits)
    return 6 <= len(code) <= 16 and all(ch in allowed for ch in code)
