"""Economy engine — tier resolution, markup calculation, cost estimation,
and the pre-flight credit gate that wraps the existing quota system.

This module intentionally avoids FastAPI dependencies so it can be called
from the gateway, workers, and background tasks alike.
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Any

from persistence import get_economy_persistence

logger = logging.getLogger("core.economy")

ECONOMY_ENABLED_ENV = "MORPHEUSWIRE_ECONOMY_ENABLED"
ECONOMY_AUDIT_MODE_ENV = "MORPHEUSWIRE_ECONOMY_AUDIT_MODE"
HOLD_BUFFER_PERCENT_ENV = "MORPHEUSWIRE_HOLD_BUFFER_PERCENT"
DEFAULT_TRIAL_CREDITS_ENV = "MORPHEUSWIRE_DEFAULT_TRIAL_CREDITS"
TRIAL_FRAME_CAP_ENV = "MORPHEUSWIRE_TRIAL_FRAME_CAP"

PAYG_OPEN_FEES: dict[str, float] = {
    "micro": 3.99,
    "light": 7.99,
    "standard": 14.99,
    "heavy": 29.99,
}

FALLBACK_MARKUP_RATES: dict[str, float] = {
    "payg": 0.75,
    "trial": 0.75,
    "starter": 0.50,
    "creator": 0.35,
    "pro": 0.25,
}


def economy_enabled() -> bool:
    return os.getenv(ECONOMY_ENABLED_ENV, "false").strip().lower() in ("1", "true", "yes")


def economy_audit_mode() -> bool:
    return os.getenv(ECONOMY_AUDIT_MODE_ENV, "true").strip().lower() in ("1", "true", "yes")


def hold_buffer_percent() -> float:
    try:
        return max(0.0, float(os.getenv(HOLD_BUFFER_PERCENT_ENV) or 0.20))
    except (TypeError, ValueError):
        return 0.20


def default_trial_credits() -> float:
    try:
        return max(0.0, float(os.getenv(DEFAULT_TRIAL_CREDITS_ENV) or 5.0))
    except (TypeError, ValueError):
        return 5.0


def trial_frame_cap() -> int:
    try:
        return max(1, int(os.getenv(TRIAL_FRAME_CAP_ENV) or 30))
    except (TypeError, ValueError):
        return 30


@dataclass(slots=True)
class EconomyPreflightResult:
    allowed: bool
    reason: str
    tier_id: str
    markup_rate: float
    estimated_cost_credits: float
    hold_id: str | None
    balance_credits: float
    audit_only: bool

    def as_dict(self) -> dict[str, Any]:
        return {
            "allowed": self.allowed,
            "reason": self.reason,
            "tier_id": self.tier_id,
            "markup_rate": self.markup_rate,
            "estimated_cost_credits": round(self.estimated_cost_credits, 4),
            "hold_id": self.hold_id,
            "balance_credits": round(self.balance_credits, 4),
            "audit_only": self.audit_only,
        }


async def resolve_user_tier(user_id: str) -> tuple[str, float]:
    """Resolve the user's subscription tier and markup rate.

    Returns (tier_id, markup_rate). Falls back to 'payg' with 75% markup.
    """
    persistence = get_economy_persistence()
    if persistence is None:
        return "payg", FALLBACK_MARKUP_RATES["payg"]

    sub = await persistence.get_active_subscription(user_id)
    if sub:
        tier_id = str(sub.get("tier_id") or "payg")
        tier = await persistence.get_subscription_tier(tier_id)
        if tier:
            return tier_id, float(tier.get("api_markup_rate") or FALLBACK_MARKUP_RATES.get(tier_id, 0.75))
        return tier_id, FALLBACK_MARKUP_RATES.get(tier_id, 0.75)

    return "payg", FALLBACK_MARKUP_RATES["payg"]


def estimate_job_cost(
    base_api_cost_usd: float,
    markup_rate: float,
    *,
    tier_id: str = "payg",
    project_profile: str | None = None,
) -> float:
    """Estimate job cost in credits: base_cost * (1 + markup) + open_fee."""
    marked_up = base_api_cost_usd * (1.0 + markup_rate)
    open_fee = 0.0
    if tier_id == "payg" and project_profile:
        open_fee = PAYG_OPEN_FEES.get(project_profile.lower(), 0.0)
    return marked_up + open_fee


async def economy_preflight_gate(
    user_id: str,
    pipeline_job_id: str,
    *,
    estimated_base_cost_usd: float = 0.0,
    project_profile: str | None = None,
) -> EconomyPreflightResult:
    """Pre-flight credit gate: estimate cost, check balance, place hold.

    When the economy is disabled or in audit mode, the gate logs what it
    would do but does not block.
    """
    if not economy_enabled():
        return EconomyPreflightResult(
            allowed=True,
            reason="economy_disabled",
            tier_id="payg",
            markup_rate=0.75,
            estimated_cost_credits=0.0,
            hold_id=None,
            balance_credits=0.0,
            audit_only=True,
        )

    audit_only = economy_audit_mode()
    persistence = get_economy_persistence()
    if persistence is None:
        return EconomyPreflightResult(
            allowed=True,
            reason="persistence_unavailable",
            tier_id="payg",
            markup_rate=0.75,
            estimated_cost_credits=0.0,
            hold_id=None,
            balance_credits=0.0,
            audit_only=True,
        )

    tier_id, markup_rate = await resolve_user_tier(user_id)
    estimated_credits = estimate_job_cost(
        estimated_base_cost_usd,
        markup_rate,
        tier_id=tier_id,
        project_profile=project_profile,
    )
    buffer = hold_buffer_percent()
    hold_amount = estimated_credits * (1.0 + buffer)

    wallet = await persistence.get_wallet(user_id)
    balance = float(wallet.get("balance_credits") or 0) if wallet else 0.0

    if hold_amount > 0 and balance < hold_amount:
        reason = "insufficient_credits"
        logger.warning(
            "economy_preflight_blocked user=%s tier=%s balance=%.4f required=%.4f audit=%s",
            user_id, tier_id, balance, hold_amount, audit_only,
        )
        if audit_only:
            return EconomyPreflightResult(
                allowed=True,
                reason=f"audit:{reason}",
                tier_id=tier_id,
                markup_rate=markup_rate,
                estimated_cost_credits=estimated_credits,
                hold_id=None,
                balance_credits=balance,
                audit_only=True,
            )
        return EconomyPreflightResult(
            allowed=False,
            reason=reason,
            tier_id=tier_id,
            markup_rate=markup_rate,
            estimated_cost_credits=estimated_credits,
            hold_id=None,
            balance_credits=balance,
            audit_only=False,
        )

    hold_id: str | None = None
    if hold_amount > 0:
        try:
            txn = await persistence.debit_credits(
                user_id,
                hold_amount,
                "job_hold",
                reference_id=pipeline_job_id,
                reference_kind="pipeline_job",
                tier_id=tier_id,
                markup_rate=markup_rate,
                description=f"Pre-flight hold for job {pipeline_job_id}",
            )
            hold_row = await persistence.create_hold(
                user_id=user_id,
                pipeline_job_id=pipeline_job_id,
                hold_credits=hold_amount,
                estimated_cost_usd=estimated_base_cost_usd,
                tier_id=tier_id,
                api_markup_rate=markup_rate,
            )
            hold_id = str(hold_row.get("id") or "")
            wallet = await persistence.get_wallet(user_id)
            balance = float(wallet.get("balance_credits") or 0) if wallet else 0.0
        except Exception as exc:
            logger.warning(
                "economy_preflight_hold_failed user=%s job=%s err=%s",
                user_id, pipeline_job_id, exc,
            )
            if not audit_only:
                return EconomyPreflightResult(
                    allowed=False,
                    reason="hold_failed",
                    tier_id=tier_id,
                    markup_rate=markup_rate,
                    estimated_cost_credits=estimated_credits,
                    hold_id=None,
                    balance_credits=balance,
                    audit_only=False,
                )

    return EconomyPreflightResult(
        allowed=True,
        reason="hold_placed" if hold_id else "no_hold_needed",
        tier_id=tier_id,
        markup_rate=markup_rate,
        estimated_cost_credits=estimated_credits,
        hold_id=hold_id,
        balance_credits=balance,
        audit_only=audit_only,
    )


async def grant_trial_credits(user_id: str) -> dict[str, Any] | None:
    """Grant default trial credits to a user's wallet. Idempotent via upsert."""
    persistence = get_economy_persistence()
    if persistence is None:
        return None
    credits = default_trial_credits()
    if credits <= 0:
        return None
    try:
        return await persistence.credit_credits(
            user_id,
            credits,
            "trial_grant",
            tier_id="trial",
            description=f"Trial credit grant: ${credits:.2f}",
        )
    except Exception as exc:
        logger.warning("grant_trial_credits_failed user=%s err=%s", user_id, exc)
        return None
