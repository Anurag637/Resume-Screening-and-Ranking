"""SaaS subscription tiers, quotas, and feature entitlements (single source of truth)."""

from __future__ import annotations

from typing import Any

PLAN_ORDER = ("free", "pro", "enterprise")

PLANS: dict[str, dict[str, Any]] = {
    "free": {
        "id": "free",
        "name": "Starter (Free)",
        "tagline": "For solo recruiters & portfolio demos",
        "price_usd": 0,
        "price_inr": 0,
        "price_paise": 0,
        "runs_per_month": 5,
        "max_resumes_per_run": 10,
        "max_templates": 5,
        "max_members": 1,
        "max_api_keys": 0,
        "blind_mode": True,
        "ai_briefs": True,
        "allowed_exports": ["csv", "html", "json"],
        "features": [
            "5 screening runs / month",
            "Up to 10 resumes per run",
            "5 custom JD templates",
            "Blind Screening Mode",
            "CSV, HTML & JSON exports",
        ],
    },
    "pro": {
        "id": "pro",
        "name": "Pro",
        "tagline": "For growing hiring teams & agencies",
        "price_usd": 29,
        "price_inr": 2499,
        "price_paise": 249900,
        "runs_per_month": 60,
        "max_resumes_per_run": 50,
        "max_templates": 50,
        "max_members": 5,
        "max_api_keys": 5,
        "blind_mode": True,
        "ai_briefs": True,
        "allowed_exports": ["csv", "html", "json", "xlsx", "pdf"],
        "features": [
            "60 screening runs / month",
            "Up to 50 resumes per run",
            "50 custom JD templates",
            "All exports incl. Excel (.xlsx) & Executive PDF",
            "Up to 5 workspace members & RBAC",
            "Developer API keys (5 active)",
        ],
    },
    "enterprise": {
        "id": "enterprise",
        "name": "Enterprise",
        "tagline": "For high-volume recruiting operations",
        "price_usd": 99,
        "price_inr": 7999,
        "price_paise": 799900,
        "runs_per_month": 10_000,
        "max_resumes_per_run": 100,
        "max_templates": 500,
        "max_members": 25,
        "max_api_keys": 25,
        "blind_mode": True,
        "ai_briefs": True,
        "allowed_exports": ["csv", "html", "json", "xlsx", "pdf"],
        "features": [
            "10,000 screening runs / month",
            "Up to 100 resumes per run",
            "500 custom JD templates",
            "All export formats & full audit trail",
            "Up to 25 team members & RBAC",
            "25 Developer API keys",
        ],
    },
}


def get_plan(plan_id: str | None) -> dict[str, Any]:
    return PLANS.get((plan_id or "free").lower(), PLANS["free"])


def list_plans() -> list[dict[str, Any]]:
    return [PLANS[pid] for pid in PLAN_ORDER]
