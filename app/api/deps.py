"""FastAPI repository injection and authentication / RBAC dependencies."""

from __future__ import annotations

from collections.abc import Callable

from fastapi import Depends, HTTPException, Request

from app.core.config import settings
from app.core.schemas import AuthContext
from app.core.security import decode_access_token, has_min_role
from app.services.storage import StorageRepository

_repo: StorageRepository | None = None


def get_repo() -> StorageRepository:
    global _repo
    if _repo is None:
        _repo = StorageRepository()
    return _repo


def set_repo(repo: StorageRepository) -> None:
    """Allow tests to inject an isolated temporary database repository."""
    global _repo
    _repo = repo


def _extract_auth(request: Request) -> AuthContext | None:
    repo = get_repo()

    # 1. Developer API Key (X-API-Key)
    api_key = request.headers.get("x-api-key")
    if api_key and api_key.startswith("trp_live_"):
        return repo.authenticate_api_key(api_key)

    # 2. Bearer JWT header
    auth_header = request.headers.get("authorization", "")
    token = ""
    if auth_header.lower().startswith("bearer "):
        token = auth_header[7:].strip()
    elif settings.session_cookie_name in request.cookies:
        token = request.cookies.get(settings.session_cookie_name, "")

    if not token:
        return None
    claims = decode_access_token(token)
    if not claims:
        return None
    return repo.get_auth_context_for_user(str(claims["sub"]), auth_via="session")


def get_current_user(request: Request) -> AuthContext:
    ctx = _extract_auth(request)
    if not ctx:
        raise HTTPException(
            status_code=401,
            detail="Authentication required. Please sign in or provide a valid API key.",
        )
    return ctx


def get_optional_user(request: Request) -> AuthContext | None:
    return _extract_auth(request)


def require_role(min_role: str) -> Callable[[AuthContext], AuthContext]:
    def _checker(ctx: AuthContext = Depends(get_current_user)) -> AuthContext:
        if not has_min_role(ctx.role, min_role):
            raise HTTPException(
                status_code=403,
                detail=f"This action requires the '{min_role}' role or higher.",
            )
        return ctx

    return _checker
