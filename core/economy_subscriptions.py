"""Subscription lifecycle — subscribe, upgrade, cancel, renew.

Stripe integration is deferred (Phase 2). Currently subscriptions are
admin-granted for internal testing.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from persistence import get_economy_persistence

logger = logging.getLogger("core.economy_subscriptions")


def _period_end(months: int = 1) -> str:
    now = datetime.now(timezone.utc)
    end = now + timedelta(days=30 * months)
    return end.isoformat()


async def subscribe(
    user_id: str,
    tier_id: str,
    *,
    stripe_subscription_id: str | None = None,
    stripe_customer_id: str | None = None,
) -> dict[str, Any] | None:
    """Create a subscription and grant initial credits."""
    persistence = get_economy_persistence()
    if persistence is None:
        return None

    tier = await persistence.get_subscription_tier(tier_id)
    if not tier:
        raise ValueError(f"Unknown tier: {tier_id}")

    sub = await persistence.create_subscription(
        user_id,
        tier_id,
        period_end=_period_end(),
        stripe_subscription_id=stripe_subscription_id,
        stripe_customer_id=stripe_customer_id,
    )

    included = float(tier.get("included_credits") or 0)
    if included > 0:
        await persistence.credit_credits(
            user_id,
            included,
            "subscription_grant",
            reference_id=str(sub.get("id") or ""),
            reference_kind="subscription",
            tier_id=tier_id,
            description=f"Monthly credit grant for {tier.get('name', tier_id)}",
        )

    logger.info("economy_subscribe user=%s tier=%s credits=%.2f", user_id, tier_id, included)
    return sub


async def cancel(user_id: str) -> dict[str, Any] | None:
    """Cancel the active subscription. Tier downgrades to PAYG at period end."""
    persistence = get_economy_persistence()
    if persistence is None:
        return None

    sub = await persistence.get_active_subscription(user_id)
    if not sub:
        return None

    rows = await persistence.cancel_subscription(str(sub["id"]))
    if not rows:
        # The row stopped being active between the read and the PATCH (a
        # concurrent cancel or a renewal state change). Nothing was changed.
        logger.warning(
            "economy_cancel_subscription_no_active_row user=%s sub=%s", user_id, sub["id"]
        )
        return None
    logger.info("economy_cancel_subscription user=%s sub=%s", user_id, sub["id"])
    return sub


async def renew(user_id: str) -> dict[str, Any] | None:
    """Renew: grant next month's credits. Called by cron/webhook."""
    persistence = get_economy_persistence()
    if persistence is None:
        return None

    sub = await persistence.get_active_subscription(user_id)
    if not sub:
        return None

    tier_id = str(sub.get("tier_id") or "payg")
    tier = await persistence.get_subscription_tier(tier_id)
    included = float(tier.get("included_credits") or 0) if tier else 0

    if included > 0:
        await persistence.credit_credits(
            user_id,
            included,
            "subscription_grant",
            reference_id=str(sub.get("id") or ""),
            reference_kind="subscription",
            tier_id=tier_id,
            description=f"Monthly renewal grant for {tier.get('name', tier_id) if tier else tier_id}",
        )

    logger.info("economy_renew user=%s tier=%s credits=%.2f", user_id, tier_id, included)
    return sub
