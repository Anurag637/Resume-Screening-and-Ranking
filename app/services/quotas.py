"""Server-side SaaS quota and feature entitlement enforcement."""

from __future__ import annotations

from fastapi import HTTPException

from app.core.plans import get_plan
from app.core.schemas import AuthContext
from app.services.storage import StorageRepository


def _upgrade_error(message: str, required_plan: str = "pro", code: str = "quota_exceeded") -> HTTPException:
    return HTTPException(
        status_code=402,
        detail={
            "code": code,
            "message": message,
            "required_plan": required_plan,
        },
    )


def check_run_quota(repo: StorageRepository, ctx: AuthContext, incoming_resume_count: int) -> None:
    plan = get_plan(ctx.plan_id)
    usage = repo.get_monthly_usage(ctx.org_id)

    if usage["runs_used"] >= plan["runs_per_month"]:
        raise _upgrade_error(
            f"Monthly screening limit reached ({usage['runs_used']}/{plan['runs_per_month']} runs on {plan['name']}). "
            "Upgrade to Pro for 60 runs/month.",
            required_plan="pro" if ctx.plan_id == "free" else "enterprise",
        )

    if incoming_resume_count > plan["max_resumes_per_run"]:
        raise _upgrade_error(
            f"Your {plan['name']} plan allows up to {plan['max_resumes_per_run']} resumes per run "
            f"(you submitted {incoming_resume_count}). Upgrade to process larger batches.",
            required_plan="pro" if ctx.plan_id == "free" else "enterprise",
        )


def check_template_quota(repo: StorageRepository, ctx: AuthContext) -> None:
    plan = get_plan(ctx.plan_id)
    cnt = repo.count_templates(ctx.org_id)
    if cnt >= plan["max_templates"]:
        raise _upgrade_error(
            f"Template limit reached ({cnt}/{plan['max_templates']} on {plan['name']}). Upgrade to add more.",
            required_plan="pro" if ctx.plan_id == "free" else "enterprise",
        )


def check_export_entitlement(ctx: AuthContext, fmt: str) -> None:
    plan = get_plan(ctx.plan_id)
    if fmt.lower() not in plan["allowed_exports"]:
        raise _upgrade_error(
            f"{fmt.upper()} exports require the Pro plan or higher.",
            required_plan="pro",
            code="feature_locked",
        )


def check_member_quota(repo: StorageRepository, ctx: AuthContext) -> None:
    plan = get_plan(ctx.plan_id)
    current = repo.count_members(ctx.org_id)
    pending = len(repo.list_pending_invites(ctx.org_id))
    if current + pending >= plan["max_members"]:
        raise _upgrade_error(
            f"Seat limit reached ({current} active, {pending} pending on {plan['name']}). Upgrade to invite teammates.",
            required_plan="pro" if ctx.plan_id == "free" else "enterprise",
        )


def check_api_key_quota(repo: StorageRepository, ctx: AuthContext) -> None:
    plan = get_plan(ctx.plan_id)
    if plan["max_api_keys"] <= 0:
        raise _upgrade_error(
            "Developer API keys are available on Pro and Enterprise plans.",
            required_plan="pro",
            code="feature_locked",
        )
    cnt = repo.count_api_keys(ctx.org_id)
    if cnt >= plan["max_api_keys"]:
        raise _upgrade_error(
            f"API key limit reached ({cnt}/{plan['max_api_keys']} on {plan['name']}). Revoke a key or upgrade.",
            required_plan="enterprise",
        )
