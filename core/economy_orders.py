"""Payment order lifecycle — the seam between the payment provider and the
credit economy.

Flow:
    create_checkout_order  -> insert pending order, open provider checkout
    get_order_status       -> retrieve checkout, fulfill once paid (poll path)
    handle_webhook         -> verify provider event, fulfill once paid (push path)
    fulfill_order          -> idempotent: grant credits (pack) / start sub (tier)

The credit wallet/ledger and subscription tables never learn which provider was
used — only this module talks to ``core.payments``.
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any

from core import economy_subscriptions, email_notifications
from core.financials import SUBSCRIBER_TIERS, credit_pack_quote
from core.payments import CheckoutRequest, PaymentError, get_payment_gateway
from persistence import get_economy_persistence

logger = logging.getLogger("core.economy_orders")


class OrderError(RuntimeError):
    """Order could not be created or fulfilled."""


class OrderNotFound(OrderError):
    pass


class OrderForbidden(OrderError):
    pass


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


# Strong references to in-flight receipt tasks; asyncio only holds weak
# ones, so an unreferenced task can be GC'd mid-send.
_receipt_email_tasks: set[asyncio.Task] = set()


def _schedule_receipt_email(order_id: str, user_id: str, order: dict[str, Any]) -> None:
    """Send the purchase receipt off the request path.

    fulfill_order runs inside the Stripe webhook (and the status-poll)
    request, and the receipt involves up to two 10s outbound calls — the
    auth admin lookup and the Resend POST. Awaiting them inline could push
    webhook handling past Stripe's 30s abandon threshold on a degraded
    provider, recording the delivery as failed even though fulfillment
    succeeded. Fail-open stays absolute: the task swallows and logs.
    """

    async def _send() -> None:
        try:
            buyer_email = await email_notifications.resolve_user_email(user_id)
            if buyer_email:
                await email_notifications.send_purchase_receipt_email(
                    to=buyer_email, order=order
                )
        except Exception:
            logger.warning(
                "purchase_receipt_email_failed order=%s", order_id, exc_info=True
            )

    task = asyncio.create_task(_send())
    _receipt_email_tasks.add(task)
    task.add_done_callback(_receipt_email_tasks.discard)


def quote_credit_pack(pack: dict[str, Any], tier_id: str) -> dict[str, Any]:
    """Return one API/checkout pack row at the eligible tier rate."""
    base_credits = float(pack.get("credits") or 0)
    quote = credit_pack_quote(
        price_usd=float(pack.get("price_usd") or 0),
        base_credits=base_credits,
        tier_id=tier_id,
    )
    return {
        **pack,
        **quote,
        "base_credits": base_credits,
    }


async def resolve_credit_pack_tier(persistence: Any, user_id: str | None) -> str:
    """Only a current, paid subscription earns subscriber top-up pricing."""
    if not user_id:
        return "payg"
    sub = await persistence.get_active_subscription(user_id)
    if not sub or str(sub.get("status") or "") != "active":
        return "payg"
    tier_id = str(sub.get("tier_id") or "").strip().lower()
    if tier_id not in SUBSCRIBER_TIERS:
        return "payg"
    raw_end = str(sub.get("current_period_end") or "").strip()
    if not raw_end:
        return "payg"
    try:
        period_end = datetime.fromisoformat(raw_end.replace("Z", "+00:00"))
        if period_end.tzinfo is None:
            period_end = period_end.replace(tzinfo=timezone.utc)
    except ValueError:
        return "payg"
    return tier_id if period_end > datetime.now(timezone.utc) else "payg"


async def _resolve_target(
    persistence: Any,
    order_type: str,
    target_id: str,
    *,
    user_id: str,
) -> dict[str, Any]:
    """Return {amount_usd, credits, description, recurring} for a pack/tier."""
    if order_type == "pack":
        pack = await persistence.get_credit_pack(target_id)
        if not pack or not pack.get("active"):
            raise OrderNotFound(f"Credit pack '{target_id}' not found")
        pricing_tier_id = await resolve_credit_pack_tier(persistence, user_id)
        quoted_pack = quote_credit_pack(pack, pricing_tier_id)
        description = f"{pack.get('name', target_id)} credit pack"
        if pricing_tier_id != "payg":
            description += f" · {pricing_tier_id.title()} subscriber rate"
        return {
            "amount_usd": float(quoted_pack.get("price_usd") or 0),
            "credits": float(quoted_pack.get("credits") or 0),
            "description": description,
            "recurring": False,
            "metadata": {
                "pricing_tier_id": pricing_tier_id,
                "base_credits": float(quoted_pack.get("base_credits") or 0),
                "awarded_credits": float(quoted_pack.get("credits") or 0),
                "subscriber_discount_pct": float(
                    quoted_pack.get("subscriber_discount_pct") or 0
                ),
                "effective_price_per_credit_usd": float(
                    quoted_pack.get("effective_price_per_credit_usd") or 0
                ),
            },
        }
    if order_type == "subscription":
        tier = await persistence.get_subscription_tier(target_id)
        if not tier or not tier.get("active"):
            raise OrderNotFound(f"Subscription tier '{target_id}' not found")
        return {
            "amount_usd": float(tier.get("monthly_price_usd") or 0),
            "credits": float(tier.get("included_credits") or 0),
            "description": f"{tier.get('name', target_id)} plan",
            "recurring": True,
            "metadata": {},
        }
    raise OrderError(f"Unknown order type: {order_type}")


async def create_checkout_order(user_id: str, order_type: str, target_id: str) -> dict[str, Any]:
    """Create a pending order and open a provider checkout for it."""
    persistence = get_economy_persistence()
    gateway = get_payment_gateway()
    if persistence is None or gateway is None:
        raise OrderError("Payments are not configured")

    target = await _resolve_target(
        persistence,
        order_type,
        target_id,
        user_id=user_id,
    )
    if target["amount_usd"] <= 0:
        raise OrderError("This plan or pack is not purchasable")

    order = await persistence.create_payment_order(
        user_id,
        order_type,
        target_id,
        amount_usd=target["amount_usd"],
        credits=target["credits"],
        provider=gateway.name,
        metadata={
            "description": target["description"],
            **target["metadata"],
        },
    )
    order_id = str(order["id"])

    try:
        session = await gateway.create_checkout(
            CheckoutRequest(
                order_id=order_id,
                order_type=order_type,
                description=target["description"],
                amount_usd=target["amount_usd"],
                recurring=target["recurring"],
                metadata={
                    "target_id": target_id,
                    **target["metadata"],
                },
            )
        )
    except PaymentError as exc:
        await persistence.update_payment_order(
            order_id, {"status": "failed", "failure_reason": str(exc)}
        )
        raise OrderError(str(exc)) from exc

    await persistence.update_payment_order(
        order_id,
        {"status": "processing", "provider_session_id": session.session_id},
    )

    logger.info(
        "payment_order_created order=%s user=%s type=%s target=%s amount=%.2f",
        order_id, user_id, order_type, target_id, target["amount_usd"],
    )
    return {
        "order_id": order_id,
        "client_secret": session.client_secret,
        "checkout_url": session.url,
        "publishable_key": gateway.publishable_key,
        "amount_usd": target["amount_usd"],
        "credits": target["credits"],
        "status": "processing",
    }


async def fulfill_order(order_id: str) -> dict[str, Any]:
    """Grant what the order paid for. Safe to call more than once."""
    persistence = get_economy_persistence()
    if persistence is None:
        raise OrderError("Payments are not configured")

    order = await persistence.get_payment_order(order_id)
    if not order:
        raise OrderNotFound(f"Order '{order_id}' not found")
    if order.get("status") == "succeeded":
        return order  # already fulfilled — idempotent no-op

    user_id = str(order["user_id"])
    order_type = str(order["order_type"])
    target_id = str(order["target_id"])
    credits = float(order.get("credits") or 0)
    fulfillment_txn_id: str | None = None

    if order_type == "pack":
        order_metadata = order.get("metadata") or {}
        pricing_tier_id = str(order_metadata.get("pricing_tier_id") or "payg")
        txn = await persistence.credit_credits(
            user_id,
            credits,
            "pack_purchase",
            reference_id=order_id,
            reference_kind="payment_order",
            tier_id=pricing_tier_id,
            description=str(order_metadata.get("description") or "Credit pack purchase"),
            metadata={
                "pricing_tier_id": pricing_tier_id,
                "base_credits": order_metadata.get("base_credits"),
                "awarded_credits": credits,
                "subscriber_discount_pct": order_metadata.get(
                    "subscriber_discount_pct"
                ),
            },
        )
        fulfillment_txn_id = str(txn.get("id") or "") or None
    elif order_type == "subscription":
        sub = await economy_subscriptions.subscribe(
            user_id,
            target_id,
            stripe_subscription_id=order.get("provider_payment_id"),
            stripe_customer_id=order.get("provider_customer_id"),
        )
        fulfillment_txn_id = str(sub.get("id") or "") if sub else None
    else:
        raise OrderError(f"Unknown order type: {order_type}")

    updated = await persistence.update_payment_order(
        order_id,
        {
            "status": "succeeded",
            "credits_granted": credits,
            "fulfillment_txn_id": fulfillment_txn_id,
            "completed_at": _utc_now(),
        },
    )
    logger.info("payment_order_fulfilled order=%s user=%s credits=%.2f", order_id, user_id, credits)
    _schedule_receipt_email(order_id, user_id, updated or order)
    return updated


async def fail_order(order_id: str, reason: str) -> dict[str, Any] | None:
    persistence = get_economy_persistence()
    if persistence is None:
        return None
    order = await persistence.get_payment_order(order_id)
    if not order or order.get("status") in ("succeeded", "failed"):
        return order
    return await persistence.update_payment_order(
        order_id, {"status": "failed", "failure_reason": reason[:500]}
    )


async def get_order_status(user_id: str, order_id: str, *, sync: bool = True) -> dict[str, Any]:
    """Return the order; if still open, reconcile with the provider first."""
    persistence = get_economy_persistence()
    if persistence is None:
        raise OrderError("Payments are not configured")

    order = await persistence.get_payment_order(order_id)
    if not order:
        raise OrderNotFound(f"Order '{order_id}' not found")
    if str(order["user_id"]) != user_id:
        raise OrderForbidden("Order does not belong to the current user")

    if order.get("status") in ("succeeded", "failed", "cancelled"):
        return order

    gateway = get_payment_gateway()
    session_id = order.get("provider_session_id")
    if not (sync and gateway and session_id):
        return order

    status = await gateway.retrieve_checkout(str(session_id))
    if not status.paid:
        return order

    await persistence.update_payment_order(
        order_id,
        {
            "provider_payment_id": status.payment_id,
            "provider_customer_id": status.customer_id,
            "provider_fee_usd": status.provider_fee_usd,
            "net_revenue_usd": status.net_revenue_usd,
            "provider_balance_transaction_id": status.balance_transaction_id,
            "provider_invoice_id": status.invoice_id,
            "fee_reconciled_at": (
                _utc_now() if status.provider_fee_usd is not None else None
            ),
        },
    )
    return await fulfill_order(order_id)


async def handle_webhook(payload: bytes, signature: str) -> dict[str, Any]:
    """Verify a provider webhook and fulfill the referenced order if paid.

    Production path: requires a publicly reachable endpoint + webhook secret.
    """
    gateway = get_payment_gateway()
    persistence = get_economy_persistence()
    if gateway is None or persistence is None:
        raise OrderError("Payments are not configured")

    try:
        event = gateway.verify_webhook(payload, signature)
    except PaymentError as exc:
        # Keep provider failures behind the order boundary so the HTTP adapter
        # rejects malformed/forged webhook requests as a client error instead
        # of leaking an unhandled exception as a 500.
        raise OrderError(str(exc)) from exc
    if event.event_type != "checkout.session.completed" or not event.paid or not event.session_id:
        return {"received": True, "handled": False, "event_type": event.event_type}

    order = await persistence.get_payment_order_by_session(event.session_id)
    if not order:
        logger.warning("webhook_order_not_found session=%s", event.session_id)
        return {"received": True, "handled": False, "reason": "order_not_found"}
    if order.get("status") == "succeeded":
        return {"received": True, "handled": True, "order_id": order["id"]}

    await persistence.update_payment_order(
        str(order["id"]),
        {
            "provider_payment_id": event.payment_id,
            "provider_customer_id": event.customer_id,
        },
    )
    await fulfill_order(str(order["id"]))
    return {"received": True, "handled": True, "order_id": order["id"]}


__all__ = [
    "create_checkout_order",
    "fulfill_order",
    "fail_order",
    "get_order_status",
    "handle_webhook",
    "OrderError",
    "OrderNotFound",
    "OrderForbidden",
]
