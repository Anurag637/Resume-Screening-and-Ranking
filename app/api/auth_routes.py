"""Authentication (Email & Password), Workspace, Usage, Team, API Keys, and Audit Log endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Response

from app.api.deps import get_current_user, get_optional_user, get_repo, require_role
from app.core.config import settings
from app.core.schemas import (
    ApiKeyCreateRequest,
    AuthContext,
    ChangePasswordRequest,
    InviteCreateRequest,
    LoginRequest,
    ProfileUpdateRequest,
    RegisterRequest,
)
from app.core.security import (
    clear_session_cookie,
    create_access_token,
    set_session_cookie,
    verify_password,
)

router = APIRouter(prefix="/api", tags=["Auth & Workspace"])


def _user_payload(ctx: AuthContext) -> dict[str, Any]:
    return {
        "user_id": ctx.user_id,
        "email": ctx.email,
        "full_name": ctx.full_name,
        "role": ctx.role,
        "org_id": ctx.org_id,
        "org_name": ctx.org_name,
        "org_slug": ctx.org_slug,
        "auth_via": ctx.auth_via,
    }


# ---------------------------------------------------------------------------
# Email Authentication
# ---------------------------------------------------------------------------


@router.get("/auth/me")
def auth_me(ctx: AuthContext | None = Depends(get_optional_user)) -> dict[str, Any]:
    if not ctx:
        return {"authenticated": False, "user": None}
    repo = get_repo()
    return {
        "authenticated": True,
        "user": _user_payload(ctx),
        "usage": repo.get_monthly_usage(ctx.org_id),
    }


@router.post("/auth/register", status_code=201)
def register(req: RegisterRequest, response: Response) -> dict[str, Any]:
    repo = get_repo()
    if "@" not in req.email or "." not in req.email.split("@")[-1]:
        raise HTTPException(status_code=400, detail="Please enter a valid email address.")
    try:
        ctx = repo.register_user(
            full_name=req.full_name,
            email=req.email,
            password=req.password,
            workspace_name=req.workspace_name,
            invite_token=req.invite_token,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    token = create_access_token(user_id=ctx.user_id, org_id=ctx.org_id, role=ctx.role)
    set_session_cookie(response, token)
    return {
        "authenticated": True,
        "access_token": token,
        "user": _user_payload(ctx),
        "usage": repo.get_monthly_usage(ctx.org_id),
    }


@router.post("/auth/login")
def login(req: LoginRequest, response: Response) -> dict[str, Any]:
    repo = get_repo()
    row = repo.get_user_by_email(req.email)
    if not row or not verify_password(req.password, row["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid email or password.")

    ctx = repo.get_auth_context_for_user(row["id"])
    if not ctx:
        raise HTTPException(status_code=401, detail="Account workspace not found.")

    repo.record_login(ctx.user_id, ctx.org_id, ctx.email)
    token = create_access_token(user_id=ctx.user_id, org_id=ctx.org_id, role=ctx.role)
    set_session_cookie(response, token)
    return {
        "authenticated": True,
        "access_token": token,
        "user": _user_payload(ctx),
        "usage": repo.get_monthly_usage(ctx.org_id),
    }


@router.post("/auth/logout")
def logout(response: Response) -> dict[str, bool]:
    clear_session_cookie(response)
    return {"logged_out": True}


@router.patch("/auth/me")
def update_me(req: ProfileUpdateRequest, ctx: AuthContext = Depends(get_current_user)) -> dict[str, Any]:
    repo = get_repo()
    updated = repo.update_profile(ctx, full_name=req.full_name, workspace_name=req.workspace_name)
    repo.log_audit(ctx.org_id, "workspace.profile_updated", "Updated profile/workspace name", actor=ctx)
    return {"user": _user_payload(updated)}


@router.post("/auth/change-password")
def change_password(req: ChangePasswordRequest, ctx: AuthContext = Depends(get_current_user)) -> dict[str, bool]:
    repo = get_repo()
    row = repo.get_user_by_email(ctx.email)
    if not row or not verify_password(req.current_password, row["password_hash"]):
        raise HTTPException(status_code=400, detail="Current password is incorrect.")
    repo.update_password(ctx.user_id, req.new_password)
    repo.log_audit(ctx.org_id, "auth.password_changed", "Password updated", actor=ctx)
    return {"updated": True}


# ---------------------------------------------------------------------------
# Workspace Usage Summary (100% Free — No Limits or Billing)
# ---------------------------------------------------------------------------


@router.get("/usage")
def workspace_usage(ctx: AuthContext = Depends(get_current_user)) -> dict[str, Any]:
    return {"usage": get_repo().get_monthly_usage(ctx.org_id)}


# ---------------------------------------------------------------------------
# Team Members & Invites
# ---------------------------------------------------------------------------


@router.get("/team/members")
def get_team(ctx: AuthContext = Depends(get_current_user)) -> dict[str, Any]:
    repo = get_repo()
    return {
        "members": repo.list_members(ctx.org_id),
        "pending_invites": repo.list_pending_invites(ctx.org_id),
    }


@router.post("/team/invite", status_code=201)
def invite_member(
    req: InviteCreateRequest,
    ctx: AuthContext = Depends(require_role("admin")),
) -> dict[str, Any]:
    if req.role.value == "owner":
        raise HTTPException(status_code=400, detail="Cannot invite a second workspace owner.")
    repo = get_repo()
    try:
        inv = repo.create_invite(ctx.org_id, ctx.user_id, req.email, req.role.value)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    inv["invite_url"] = f"{settings.app_public_url.rstrip('/')}/?invite={inv['invite_token']}"
    repo.log_audit(ctx.org_id, "team.invited", f"Invited {req.email} as {req.role.value}", actor=ctx)
    return inv


@router.delete("/team/invites/{invite_id}")
def revoke_invite(
    invite_id: str,
    ctx: AuthContext = Depends(require_role("admin")),
) -> dict[str, bool]:
    repo = get_repo()
    if not repo.revoke_invite(ctx.org_id, invite_id):
        raise HTTPException(status_code=404, detail="Invite not found.")
    repo.log_audit(ctx.org_id, "team.invite_revoked", invite_id, actor=ctx)
    return {"revoked": True}


@router.delete("/team/members/{member_id}")
def remove_member(
    member_id: str,
    ctx: AuthContext = Depends(require_role("admin")),
) -> dict[str, bool]:
    repo = get_repo()
    try:
        deleted = repo.remove_member(ctx.org_id, member_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not deleted:
        raise HTTPException(status_code=404, detail="Member not found.")
    repo.log_audit(ctx.org_id, "team.member_removed", member_id, actor=ctx)
    return {"removed": True}


# ---------------------------------------------------------------------------
# Developer API Keys
# ---------------------------------------------------------------------------


@router.get("/keys")
def list_keys(ctx: AuthContext = Depends(require_role("admin"))) -> dict[str, Any]:
    return {"keys": get_repo().list_api_keys(ctx.org_id)}


@router.post("/keys", status_code=201)
def create_key(
    req: ApiKeyCreateRequest,
    ctx: AuthContext = Depends(require_role("admin")),
) -> dict[str, Any]:
    repo = get_repo()
    key = repo.create_api_key(ctx.org_id, ctx.user_id, req.name)
    repo.log_audit(ctx.org_id, "apikey.created", f"Created API key '{req.name}'", actor=ctx)
    return key


@router.delete("/keys/{key_id}")
def delete_key(
    key_id: str,
    ctx: AuthContext = Depends(require_role("admin")),
) -> dict[str, bool]:
    repo = get_repo()
    if not repo.revoke_api_key(ctx.org_id, key_id):
        raise HTTPException(status_code=404, detail="API key not found.")
    repo.log_audit(ctx.org_id, "apikey.revoked", key_id, actor=ctx)
    return {"revoked": True}


# ---------------------------------------------------------------------------
# Audit Logs
# ---------------------------------------------------------------------------


@router.get("/audit-logs")
def get_audit_logs(ctx: AuthContext = Depends(require_role("admin"))) -> dict[str, Any]:
    return {"logs": get_repo().list_audit_logs(ctx.org_id, limit=80)}
