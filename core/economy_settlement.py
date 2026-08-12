"""Post-job settlement — settles credit holds against actual API costs.

Called by the worker on job terminal status (success, failure, cancel).
"""
from __future__ import annotations

import inspect
import logging
from typing import Any

from persistence import get_economy_persistence
from core.economy import (
    economy_enabled,
    release_project_open_reserve,
    stage_label_from_job_ref,
)
from core.financials import TIER_MARKUPS, job_credits_billed
from core.cost_router import route

logger = logging.getLogger("core.economy_settlement")


def _accepts_since(method: Any) -> bool:
    """Whether *method* takes the settlement window's ``since`` parameter.

    Asked up front instead of catching ``TypeError`` from the call itself. A
    ``TypeError`` raised *inside* one of these cost readers is indistinguishable
    from a missing-parameter signature error at the call site, and the recovery
    for the latter -- retry without ``since`` -- reintroduces the unbounded read
    that re-bills every prior run of the same stage. That is precisely the
    overbilling this window exists to prevent, so it must never be reachable by
    accident. Inspecting the signature keeps genuine internal errors on the
    error path where they belong.
    """
    try:
        return "since" in inspect.signature(method).parameters
    except (TypeError, ValueError):  # builtins / C-implemented callables
        return False


async def settle_job(
    hold_id: str,
    pipeline_job_id: str,
    *,
    usage_job_id: str | None = None,
    durable_outputs_only: bool = False,
) -> dict[str, Any] | None:
    """Settle a held credit amount against **billable** job costs only.

    1. Look up the hold row.
    2. Sum billable API costs from the exact usage attempt when supplied.
    3. Sum platform-loss spend from failed/interrupted/canceled redos (not charged).
    4. Convert to credits at the financial-model ratio (uniform count,
       base markup baked in — core/financials.job_credits_billed).
    5. Compare to held amount; refund excess or debit overage.
    6. Mark hold as 'settled' with billable figures; log loss separately.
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
    markup_rate = float(hold.get("api_markup_rate") or TIER_MARKUPS["payg"])
    # Credits are whole units end to end. Holds are placed as integers; coerce
    # defensively so a legacy fractional row can't reintroduce float drift into
    # the refund/overage arithmetic below.
    held_credits = int(hold.get("hold_credits") or 0)
    # Only usage recorded from this hold onward belongs to this run. Holds are
    # keyed "{project_id}:{job_key}" and job_key is a stable per-phase string,
    # so an unbounded read matched every previous run of the same stage and
    # re-billed all of them -- "regenerate frames" charged for run 1 again on
    # run 2, and again on run 3, compounding. Missing created_at falls back to
    # the old unbounded behaviour rather than silently billing nothing.
    settle_since = str(hold.get("created_at") or "").strip() or None
    cost_reference = str(usage_job_id or "").strip() or pipeline_job_id

    _loss_kwargs = (
        {"since": settle_since}
        if not usage_job_id and _accepts_since(persistence.sum_job_loss_cost)
        else {}
    ) if not durable_outputs_only else {}
    try:
        platform_loss_usd = (
            await persistence.sum_job_loss_cost(
                cost_reference, **_loss_kwargs
            )
            if not durable_outputs_only
            else 0.0
        )
    except Exception as exc:  # noqa: BLE001 - best-effort loss accounting
        logger.debug("settle_job_loss_sum_failed hold=%s err=%s", hold_id, exc)
        platform_loss_usd = 0.0

    # Read request rows so settlement can sum their canonical cost. Failed
    # attempts are billable only for outputs that were durably uploaded.
    unit_costs: list[dict[str, Any]] | None = None
    if durable_outputs_only:
        durable_reader = getattr(persistence, "list_durable_usage_unit_costs", None)
        project_id = str(pipeline_job_id or "").split(":", 1)[0].strip()
        if callable(durable_reader) and usage_job_id and project_id:
            unit_costs = await durable_reader(usage_job_id, project_id)
        else:
            unit_costs = []
        if not unit_costs:
            return await release_hold(
                hold_id,
                pipeline_job_id,
                usage_job_id=usage_job_id,
            )
    elif usage_job_id and hasattr(persistence, "list_usage_unit_costs"):
        try:
            unit_costs = await persistence.list_usage_unit_costs(usage_job_id)
        except Exception as exc:  # noqa: BLE001 - defensive
            logger.warning("settle_job_exact_unit_costs_failed hold=%s err=%s", hold_id, exc)
            unit_costs = None
    elif hasattr(persistence, "list_job_unit_costs"):
        _unit_kwargs = (
            {"since": settle_since}
            if not usage_job_id and _accepts_since(persistence.list_job_unit_costs)
            else {}
        )
        try:
            unit_costs = await persistence.list_job_unit_costs(
                cost_reference, **_unit_kwargs
            )
        except Exception as exc:  # noqa: BLE001 - defensive
            logger.warning("settle_job_unit_costs_failed hold=%s err=%s", hold_id, exc)
            unit_costs = None

    routed = None
    if unit_costs is None:
        _sum_kwargs = (
            {"since": settle_since}
            if not usage_job_id and _accepts_since(persistence.sum_job_cost)
            else {}
        )
        # Deliberately NOT wrapped: this is the figure the wallet is charged
        # against. A failure here must abort settlement, not silently bill zero.
        actual_base_cost = await persistence.sum_job_cost(cost_reference, **_sum_kwargs)
        actual_credits = job_credits_billed(actual_base_cost) if actual_base_cost > 0 else 0
    else:
        # The cost router is the one production conversion from provider rows
        # to credits. It also distinguishes truly free work from unpriced work.
        routed = route(unit_costs, rule="job")
        actual_base_cost = routed.billable_usd
        actual_credits = routed.credits

    if durable_outputs_only:
        try:
            total_attempt_cost = await persistence.sum_job_total_api_cost(cost_reference)
            platform_loss_usd = max(0.0, float(total_attempt_cost) - actual_base_cost)
        except Exception as exc:  # noqa: BLE001 - best-effort loss accounting
            logger.debug("settle_job_total_sum_failed hold=%s err=%s", hold_id, exc)
            platform_loss_usd = 0.0

    # Production commits hold + wallet + ledger in one DB transaction. Keep
    # the filtered-PATCH path for older schemas and lightweight test doubles.
    atomic = hasattr(persistence, "settle_hold_atomic")
    try:
        if atomic:
            transition = await persistence.settle_hold_atomic(
                hold_id,
                actual_cost_usd=actual_base_cost,
                settled_credits=actual_credits,
                description=(
                    f"Final charge for durable output from {stage_label_from_job_ref(pipeline_job_id)}"
                    if durable_outputs_only
                    else f"Final charge for {stage_label_from_job_ref(pipeline_job_id)}"
                ),
            )
            flipped = bool(transition and transition.get("transitioned"))
        else:
            flipped = await persistence.settle_hold(
                hold_id,
                actual_cost_usd=actual_base_cost,
                settled_credits=actual_credits,
            )
    except Exception as exc:
        logger.error(
            "settle_hold_update_failed hold=%s job=%s held=%.4f actual=%.4f err=%s "
            "(wallet untouched; re-run settlement once the write path is healthy)",
            hold_id, pipeline_job_id, held_credits, actual_credits, exc,
        )
        return None
    if not flipped:
        logger.info(
            "settle_hold_already_transitioned hold=%s job=%s (another actor settled or released it)",
            hold_id, pipeline_job_id,
        )
        return None

    if not atomic and actual_credits < held_credits:
        refund = held_credits - actual_credits
        try:
            await persistence.credit_credits(
                user_id,
                refund,
                "hold_release",
                reference_id=pipeline_job_id,
                reference_kind="pipeline_job",
                tier_id=tier_id,
                description=f"Refund — unused hold returned ({stage_label_from_job_ref(pipeline_job_id)})",
            )
        except Exception as exc:
            logger.error(
                "settle_job_refund_failed hold=%s user=%s credits=%.4f err=%s "
                "(hold is settled; replay this refund manually)",
                hold_id, user_id, held_credits - actual_credits, exc,
            )
    elif not atomic and actual_credits > held_credits:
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
                description=f"Final charge — {stage_label_from_job_ref(pipeline_job_id)} used more than held",
            )
        except Exception as exc:
            logger.warning("settle_job_overage_failed hold=%s err=%s", hold_id, exc)

    # No separate "marker" ledger row: the job_hold debit plus the
    # hold_release refund (or job_settle overage) already net out to the
    # billable charge. Error-recovery API spend is logged as platform loss
    # (not charged to the user) for admin cost accounting.

    # The project-open reserve is a gate on starting, not a sale. Once a real
    # job has billed actual usage, the reserve has served its purpose and must
    # go back -- otherwise the user pays the open fee AND their usage.
    if actual_credits > 0:
        project_id = str(pipeline_job_id or "").split(":", 1)[0].strip()
        if project_id:
            try:
                await release_project_open_reserve(project_id)
            except Exception as exc:  # noqa: BLE001 - never fail a settlement on this
                logger.warning(
                    "settle_job_open_reserve_release_failed job=%s err=%s",
                    pipeline_job_id,
                    exc,
                )

    if platform_loss_usd > 0:
        logger.warning(
            "economy_platform_loss hold=%s job=%s loss_usd=%.6f billable_usd=%.6f "
            "(error-recovery redos / interrupted attempts — not charged to user)",
            hold_id,
            pipeline_job_id,
            platform_loss_usd,
            actual_base_cost,
        )
    logger.info(
        "economy_settle_job hold=%s job=%s held=%.4f actual=%.4f base_cost=%.4f platform_loss=%.4f",
        hold_id,
        pipeline_job_id,
        held_credits,
        actual_credits,
        actual_base_cost,
        platform_loss_usd,
    )
    return {
        "hold_id": hold_id,
        "pipeline_job_id": pipeline_job_id,
        "held_credits": held_credits,
        "actual_credits": actual_credits,
        "actual_base_cost_usd": actual_base_cost,
        "platform_loss_usd": platform_loss_usd,
        "usage_job_id": usage_job_id,
        "durable_outputs_only": durable_outputs_only,
        "cost_route": routed.as_dict() if routed is not None else None,
        "refunded": max(0, held_credits - actual_credits),
        "overage": max(0, actual_credits - held_credits),
    }


async def release_hold(
    hold_id: str,
    pipeline_job_id: str,
    *,
    usage_job_id: str | None = None,
) -> dict[str, Any] | None:
    """Release a hold back to the wallet on job failure/cancel. No credits consumed.

    Any API spend already recorded for the run is platform loss (user not charged).
    """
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

    try:
        platform_loss_usd = await persistence.sum_job_total_api_cost(
            str(usage_job_id or "").strip() or pipeline_job_id
        )
    except Exception as exc:  # pragma: no cover - best-effort
        logger.debug("release_hold_loss_sum_failed hold=%s err=%s", hold_id, exc)
        platform_loss_usd = 0.0

    atomic = hasattr(persistence, "settle_hold_atomic")
    try:
        if atomic:
            transition = await persistence.settle_hold_atomic(
                hold_id,
                actual_cost_usd=0,
                settled_credits=0,
                release=True,
                description=f"Refund for canceled {stage_label_from_job_ref(pipeline_job_id)}",
            )
            flipped = bool(transition and transition.get("transitioned"))
        else:
            flipped = await persistence.release_hold(hold_id)
    except Exception as exc:
        logger.error(
            "release_hold_update_failed hold=%s job=%s credits=%.4f err=%s "
            "(wallet untouched; re-run the release once the write path is healthy)",
            hold_id, pipeline_job_id, held_credits, exc,
        )
        return None
    if not flipped:
        logger.info(
            "release_hold_already_transitioned hold=%s job=%s (another actor settled or released it)",
            hold_id, pipeline_job_id,
        )
        return None

    if not atomic and held_credits > 0:
        try:
            await persistence.credit_credits(
                user_id,
                held_credits,
                "hold_release",
                reference_id=pipeline_job_id,
                reference_kind="pipeline_job",
                tier_id=tier_id,
                description=f"Refund — {stage_label_from_job_ref(pipeline_job_id)} cancelled or failed, nothing charged",
                metadata={
                    "platform_loss_usd": platform_loss_usd,
                    "cost_class": "platform_loss",
                },
            )
        except Exception as exc:
            logger.error(
                "release_hold_credit_failed hold=%s user=%s credits=%.4f err=%s "
                "(hold is released; replay this refund manually)",
                hold_id, user_id, held_credits, exc,
            )

    if platform_loss_usd > 0:
        logger.warning(
            "economy_platform_loss hold=%s job=%s loss_usd=%.6f "
            "(failed/canceled job — hold released, user not charged)",
            hold_id,
            pipeline_job_id,
            platform_loss_usd,
        )
    logger.info(
        "economy_release_hold hold=%s job=%s credits=%.4f platform_loss=%.4f",
        hold_id,
        pipeline_job_id,
        held_credits,
        platform_loss_usd,
    )
    return {
        "hold_id": hold_id,
        "pipeline_job_id": pipeline_job_id,
        "released_credits": held_credits,
        "platform_loss_usd": platform_loss_usd,
        "usage_job_id": usage_job_id,
    }


async def settle_failed_job(
    hold_id: str,
    pipeline_job_id: str,
    *,
    usage_job_id: str | None,
) -> dict[str, Any] | None:
    """Settle durable outputs from a failed attempt; refund everything else."""
    return await settle_job(
        hold_id,
        pipeline_job_id,
        usage_job_id=usage_job_id,
        durable_outputs_only=True,
    )
