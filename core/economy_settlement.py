"""Post-job settlement — settles credit holds against actual API costs.

Called by the worker on job terminal status (success, failure, cancel).
"""
from __future__ import annotations

import logging
from typing import Any

from persistence import get_economy_persistence
from core.economy import economy_enabled

logger = logging.getLogger("core.economy_settlement")


async def settle_job(hold_id: str, pipeline_job_id: str) -> dict[str, Any] | None:
    """Settle a held credit amount against actual job costs.

    1. Look up the hold row.
    2. Sum actual API costs from token_usage rows for the job.
    3. Apply the tier markup: actual_cost * (1 + markup_rate).
    4. Compare to held amount.
    5. If actual < held: credit excess back to wallet.
    6. Mark hold as 'settled' with actual figures.
    """
    if not economy_enabled():
        return None

    persistence = get_economy_persistence()
    if persistence is None:
        return None

    hold = await persistence.get_hold(hold_id)
    if not hold or hold.get("status") != "held":
        logger.warning("settle_job_skip hold=%s status=%s", hold_id, hold.get("status") if hold else "missing")
        return None

    user_id = str(hold["user_id"])
    tier_id = str(hold.get("tier_id") or "payg")
    markup_rate = float(hold.get("api_markup_rate") or 0.75)
    held_credits = float(hold.get("hold_credits") or 0)

    actual_base_cost = await persistence.sum_job_cost(pipeline_job_id)
    actual_credits = actual_base_cost * (1.0 + markup_rate)

    if actual_credits < held_credits:
        refund = held_credits - actual_credits
        try:
            await persistence.credit_credits(
                user_id,
                refund,
                "hold_release",
                reference_id=pipeline_job_id,
                reference_kind="pipeline_job",
                tier_id=tier_id,
                description=f"Refund excess hold for job {pipeline_job_id}",
            )
        except Exception as exc:
            logger.warning("settle_job_refund_failed hold=%s err=%s", hold_id, exc)
    elif actual_credits > held_credits:
        overage = actual_credits - held_credits
        try:
            await persistence.debit_credits(
                user_id,
                overage,
                "job_settle",
                reference_id=pipeline_job_id,
                reference_kind="pipeline_job",
                tier_id=tier_id,
                markup_rate=markup_rate,
                description=f"Overage settlement for job {pipeline_job_id}",
            )
        except Exception as exc:
            logger.warning("settle_job_overage_failed hold=%s err=%s", hold_id, exc)

    try:
        await persistence.settle_hold(
            hold_id,
            actual_cost_usd=actual_base_cost,
            settled_credits=actual_credits,
        )
    except Exception as exc:
        logger.warning("settle_hold_update_failed hold=%s err=%s", hold_id, exc)

    # Write the settlement ledger row
    try:
        await persistence.debit_credits(
            user_id,
            0.01,  # nominal ledger marker
            "job_settle",
            reference_id=pipeline_job_id,
            reference_kind="pipeline_job",
            tier_id=tier_id,
            markup_rate=markup_rate,
            description=f"Settlement: actual=${actual_base_cost:.4f} markup={markup_rate} credits={actual_credits:.4f}",
            metadata={
                "hold_id": hold_id,
                "held_credits": held_credits,
                "actual_base_cost_usd": actual_base_cost,
                "actual_credits": actual_credits,
                "markup_rate": markup_rate,
            },
        )
    except Exception as _ledger_exc:
        logger.debug("settle_job_ledger_marker_failed hold=%s err=%s", hold_id, _ledger_exc)

    logger.info(
        "economy_settle_job hold=%s job=%s held=%.4f actual=%.4f base_cost=%.4f",
        hold_id, pipeline_job_id, held_credits, actual_credits, actual_base_cost,
    )
    return {
        "hold_id": hold_id,
        "pipeline_job_id": pipeline_job_id,
        "held_credits": held_credits,
        "actual_credits": actual_credits,
        "actual_base_cost_usd": actual_base_cost,
        "refunded": max(0, held_credits - actual_credits),
        "overage": max(0, actual_credits - held_credits),
    }


async def release_hold(hold_id: str, pipeline_job_id: str) -> dict[str, Any] | None:
    """Release a hold back to the wallet on job failure/cancel. No credits consumed."""
    if not economy_enabled():
        return None

    persistence = get_economy_persistence()
    if persistence is None:
        return None

    hold = await persistence.get_hold(hold_id)
    if not hold or hold.get("status") != "held":
        return None

    user_id = str(hold["user_id"])
    tier_id = str(hold.get("tier_id") or "payg")
    held_credits = float(hold.get("hold_credits") or 0)

    if held_credits > 0:
        try:
            await persistence.credit_credits(
                user_id,
                held_credits,
                "hold_release",
                reference_id=pipeline_job_id,
                reference_kind="pipeline_job",
                tier_id=tier_id,
                description=f"Released hold for cancelled/failed job {pipeline_job_id}",
            )
        except Exception as exc:
            logger.warning("release_hold_credit_failed hold=%s err=%s", hold_id, exc)

    try:
        await persistence.release_hold(hold_id)
    except Exception as exc:
        logger.warning("release_hold_update_failed hold=%s err=%s", hold_id, exc)

    logger.info("economy_release_hold hold=%s job=%s credits=%.4f", hold_id, pipeline_job_id, held_credits)
    return {
        "hold_id": hold_id,
        "pipeline_job_id": pipeline_job_id,
        "released_credits": held_credits,
    }
