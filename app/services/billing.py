"""Razorpay billing order creation and webhook verification service."""

from __future__ import annotations

from typing import Any

from app.core.config import settings
from app.core.plans import get_plan
from app.core.security import verify_razorpay_signature
from app.services.storage import StorageRepository


def create_razorpay_checkout_order(
    repo: StorageRepository,
    *,
    org_id: str,
    plan_id: str,
) -> dict[str, Any]:
    """Create a real Razorpay order when credentials are configured."""
    if not settings.billing_enabled:
        raise RuntimeError(
            "Billing gateway is not configured on this server. "
            "Set RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET, and RAZORPAY_WEBHOOK_SECRET in your environment."
        )

    plan = get_plan(plan_id)
    amount = int(plan["price_paise"])
    if amount <= 0:
        raise ValueError("Selected plan does not require checkout.")

    import razorpay

    client = razorpay.Client(auth=(settings.razorpay_key_id, settings.razorpay_key_secret))
    order = client.order.create(
        {
            "amount": amount,
            "currency": "INR",
            "receipt": f"trp_{org_id[-8:]}_{plan_id}",
            "notes": {"org_id": org_id, "plan_id": plan_id},
        }
    )
    order_id = str(order["id"])
    repo.create_billing_order(order_id=order_id, org_id=org_id, plan_id=plan_id, amount_paise=amount)
    return {
        "order_id": order_id,
        "amount_paise": amount,
        "currency": "INR",
        "key_id": settings.razorpay_key_id,
        "plan_id": plan_id,
        "plan_name": plan["name"],
    }


def process_razorpay_webhook(
    repo: StorageRepository,
    *,
    raw_body: bytes,
    signature: str,
    payload: dict[str, Any],
) -> tuple[bool, str]:
    """Verify HMAC-SHA256 webhook signature and apply idempotent plan upgrade."""
    if not settings.razorpay_webhook_secret:
        raise RuntimeError("RAZORPAY_WEBHOOK_SECRET is not configured.")
    if not verify_razorpay_signature(raw_body, signature, settings.razorpay_webhook_secret):
        raise PermissionError("Invalid Razorpay webhook signature.")

    event = str(payload.get("event", ""))
    if event in ("payment.captured", "order.paid"):
        entity = (
            payload.get("payload", {}).get("payment", {}).get("entity")
            or payload.get("payload", {}).get("order", {}).get("entity")
            or {}
        )
        order_id = entity.get("order_id") or entity.get("id")
        if order_id:
            org_id = repo.mark_billing_order_paid(str(order_id))
            if org_id:
                return True, f"Order {order_id} processed for {org_id}."
    return True, f"Event '{event}' acknowledged."
