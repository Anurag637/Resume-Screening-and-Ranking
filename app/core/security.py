"""Authentication, bcrypt hashing, JWT sessions, API key tokens, and RBAC helpers."""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any

import bcrypt
import jwt
from fastapi import Response

from app.core.config import settings

ROLE_RANK: dict[str, int] = {
    "viewer": 1,
    "recruiter": 2,
    "admin": 3,
    "owner": 4,
}


def hash_password(password: str) -> str:
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))
    except (ValueError, TypeError):
        return False


def create_access_token(*, user_id: str, org_id: str, role: str) -> str:
    now = datetime.now(UTC)
    payload: dict[str, Any] = {
        "sub": user_id,
        "org": org_id,
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=settings.jwt_expire_hours)).timestamp()),
    }
    return jwt.encode(payload, settings.effective_jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict[str, Any] | None:
    try:
        data = jwt.decode(
            token,
            settings.effective_jwt_secret,
            algorithms=[settings.jwt_algorithm],
        )
        if not data.get("sub") or not data.get("org"):
            return None
        return data
    except jwt.PyJWTError:
        return None


def set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=settings.session_cookie_name,
        value=token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        max_age=settings.jwt_expire_hours * 3600,
        path="/",
    )


def clear_session_cookie(response: Response) -> None:
    response.delete_cookie(key=settings.session_cookie_name, path="/")


def generate_api_key() -> tuple[str, str, str]:
    """Return (raw_key, display_prefix, sha256_hash)."""
    raw = f"trp_live_{secrets.token_urlsafe(30)}"
    prefix = raw[:16] + "…"
    digest = hash_token(raw)
    return raw, prefix, digest


def generate_invite_token() -> tuple[str, str]:
    """Return (raw_token, sha256_hash)."""
    raw = f"inv_{secrets.token_urlsafe(24)}"
    return raw, hash_token(raw)


def hash_token(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def verify_razorpay_signature(body_bytes: bytes, signature: str, secret: str) -> bool:
    if not signature or not secret:
        return False
    expected = hmac.new(secret.encode("utf-8"), body_bytes, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature.strip())


def has_min_role(user_role: str, required_role: str) -> bool:
    return ROLE_RANK.get(user_role.lower(), 0) >= ROLE_RANK.get(required_role.lower(), 99)


def slugify_org(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", (name or "workspace").lower()).strip("-")
    base = base[:36] or "workspace"
    return f"{base}-{secrets.token_hex(3)}"
