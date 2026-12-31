"""SaaS Auth, Workspace, Team, Billing, API Keys, and Audit Log endpoints."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.api.deps import get_current_user, get_optional_user, get_repo, require_role
from app.core.config import settings
from app.core.plans import get_plan, list_plans
from app.core.schemas import (
    ApiKeyCreateRequest,
    AuthContext,
    ChangePasswordRequest,
    CheckoutRequest,
    DevPlanSwitchRequest,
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
from app.services.billing import create_razorpay_checkout_order, process_razorpay_webhook
from app.services.quotas import check_api_key_quota, check_member_quota

router = APIRouter(prefix="/api", tags=["SaaS Auth & Workspace"])


def _user_payload(ctx: AuthContext) -> dict[str, Any]:
    plan = get_plan(ctx.plan_id)
    return {
        "user_id": ctx.user_id,
        "email": ctx.email,
        "full_name": ctx.full_name,
        "role": ctx.role,
        "org_id": ctx.org_id,
        "org_name": ctx.org_name,
        "org_slug": ctx.org_slug,
        "plan_id": ctx.plan_id,
        "plan_name": plan["name"],
        "auth_via": ctx.auth_via,
        "limits": {
            "runs_per_month": plan["runs_per_month"],
            "max_resumes_per_run": plan["max_resumes_per_run"],
            "max_templates": plan["max_templates"],
            "max_members": plan["max_members"],
            "max_api_keys": plan["max_api_keys"],
            "allowed_exports": plan["allowed_exports"],
        },
    }


# ---------------------------------------------------------------------------
# Authentication
# ---------------------------------------------------------------------------


@router.get("/auth/me")
def auth_me(ctx: AuthContext | None = Depends(get_optional_user)) -> dict[str, Any]:
    if not ctx:
        return {
            "authenticated": False,
            "user": None,
            "billing_enabled": settings.billing_enabled,
            "dev_plan_switch": settings.dev_allow_plan_switch,
        }
    repo = get_repo()
    return {
        "authenticated": True,
        "user": _user_payload(ctx),
        "usage": repo.get_monthly_usage(ctx.org_id),
        "billing_enabled": settings.billing_enabled,
        "dev_plan_switch": settings.dev_allow_plan_switch,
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
# Billing & Subscriptions
# ---------------------------------------------------------------------------


@router.get("/billing/plans")
def billing_plans() -> dict[str, Any]:
    return {
        "plans": list_plans(),
        "billing_enabled": settings.billing_enabled,
        "dev_plan_switch": settings.dev_allow_plan_switch,
    }


@router.get("/billing/subscription")
def billing_subscription(ctx: AuthContext = Depends(get_current_user)) -> dict[str, Any]:
    repo = get_repo()
    return {
        "plan": get_plan(ctx.plan_id),
        "usage": repo.get_monthly_usage(ctx.org_id),
        "plans": list_plans(),
        "billing_enabled": settings.billing_enabled,
        "dev_plan_switch": settings.dev_allow_plan_switch,
    }


@router.post("/billing/checkout")
def billing_checkout(
    req: CheckoutRequest,
    ctx: AuthContext = Depends(require_role("admin")),
) -> dict[str, Any]:
    repo = get_repo()
    try:
        order = create_razorpay_checkout_order(repo, org_id=ctx.org_id, plan_id=req.plan_id)
        repo.log_audit(ctx.org_id, "billing.checkout_started", f"Plan {req.plan_id}", actor=ctx)
        return order
    except RuntimeError as exc:
        raise HTTPException(status_code=501, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Billing provider error: {exc}") from exc


@router.post("/billing/webhook")
async def billing_webhook(request: Request) -> dict[str, Any]:
    raw_body = await request.body()
    sig = request.headers.get("x-razorpay-signature", "")
    try:
        payload = json.loads(raw_body.decode("utf-8")) if raw_body else {}
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail="Invalid JSON webhook payload.") from exc

    repo = get_repo()
    try:
        _ok, msg = process_razorpay_webhook(repo, raw_body=raw_body, signature=sig, payload=payload)
        return {"received": True, "message": msg}
    except RuntimeError as exc:
        raise HTTPException(status_code=501, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc


@router.post("/billing/dev-switch")
def dev_switch_plan(
    req: DevPlanSwitchRequest,
    ctx: AuthContext = Depends(require_role("owner")),
) -> dict[str, Any]:
    if not settings.dev_allow_plan_switch:
        raise HTTPException(
            status_code=403,
            detail="Plan switching without payment checkout is disabled (DEV_ALLOW_PLAN_SWITCH=false).",
        )
    repo = get_repo()
    repo.set_org_plan(ctx.org_id, req.plan_id)
    repo.log_audit(ctx.org_id, "billing.dev_switch", f"Switched plan to {req.plan_id}", actor=ctx)
    updated = repo.get_auth_context_for_user(ctx.user_id, ctx.auth_via)
    return {"user": _user_payload(updated), "plan": get_plan(req.plan_id)}


# ---------------------------------------------------------------------------
# Team Members & Invites
# ---------------------------------------------------------------------------


@router.get("/team/members")
def get_team(ctx: AuthContext = Depends(get_current_user)) -> dict[str, Any]:
    repo = get_repo()
    return {
        "members": repo.list_members(ctx.org_id),
        "pending_invites": repo.list_pending_invites(ctx.org_id),
        "seat_limit": get_plan(ctx.plan_id)["max_members"],
    }


@router.post("/team/invite", status_code=201)
def invite_member(
    req: InviteCreateRequest,
    ctx: AuthContext = Depends(require_role("admin")),
) -> dict[str, Any]:
    if req.role.value == "owner":
        raise HTTPException(status_code=400, detail="Cannot invite a second workspace owner.")
    repo = get_repo()
    check_member_quota(repo, ctx)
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
    repo = get_repo()
    return {
        "keys": repo.list_api_keys(ctx.org_id),
        "limit": get_plan(ctx.plan_id)["max_api_keys"],
    }


@router.post("/keys", status_code=201)
def create_key(
    req: ApiKeyCreateRequest,
    ctx: AuthContext = Depends(require_role("admin")),
) -> dict[str, Any]:
    repo = get_repo()
    check_api_key_quota(repo, ctx)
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
    repo = get_repo()
    return {"logs": repo.list_audit_logs(ctx.org_id, limit=80)}
