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
    resolve_user_tier,
    stage_label_from_job_ref,
)
from core.financials import TIER_MARKUPS, job_credits_billed
from core.cost_router import RoutedCharge, route

logger = logging.getLogger("core.economy_settlement")


def _route_pipeline_job_units(
    unit_costs: list[dict[str, Any]],
    pipeline_job_id: str,
) -> RoutedCharge:
    """Route one job's provider rows through the product rules it executed.

    ``media_restyle`` is deliberately a mixed product: converted stills use
    the one-credit-per-twenty loss-leader, while the dependent clip rerenders
    use the normal provider-cost rule.  Both children share one usage attempt
    and one hold, so aggregating their rows under ``rule="job"`` erases that
    boundary and overcharges the restyled stills.

    The restyle handler stamps both ``generation_stage=restyle`` and
    ``handler=restyle_image`` into the durable token-usage metadata.  Accept
    either marker so rows written by the first revision-aware deployment are
    still classified after a rolling deploy.  The special split is scoped to
    the exact queue operation; the same metadata on any other job retains the
    ordinary job rule.
    """
    job_ref = str(pipeline_job_id or "").strip()
    job_key = job_ref.split(":", 1)[1] if ":" in job_ref else job_ref
    if job_key != "media_restyle":
        return route(unit_costs, rule="job")

    def is_restyle_unit(row: dict[str, Any]) -> bool:
        metadata = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
        generation_stage = str(metadata.get("generation_stage") or "").strip().lower()
        handler = str(metadata.get("handler") or "").strip().lower()
        return generation_stage == "restyle" or handler == "restyle_image"

    restyle_units = [row for row in unit_costs if is_restyle_unit(row)]
    if not restyle_units:
        return route(unit_costs, rule="job")

    dependent_units = [row for row in unit_costs if not is_restyle_unit(row)]
    restyle_charge = route(
        restyle_units,
        rule="restyle",
        image_count=len(restyle_units),
    )
    dependent_charge = route(dependent_units, rule="job")
    component_bases = [restyle_charge.basis]
    if dependent_units:
        component_bases.append(dependent_charge.basis)
    basis = component_bases[0] if len(set(component_bases)) == 1 else "mixed"

    return RoutedCharge(
        credits=restyle_charge.credits + dependent_charge.credits,
        billable_usd=restyle_charge.billable_usd + dependent_charge.billable_usd,
        basis=basis,  # type: ignore[arg-type] - assembled from CostBasis values
        rule="media_restyle",
        priced_rows=restyle_charge.priced_rows + dependent_charge.priced_rows,
        unpriced_rows=restyle_charge.unpriced_rows + dependent_charge.unpriced_rows,
        media_units=restyle_charge.media_units + dependent_charge.media_units,
        exact_credits=restyle_charge.exact_credits + dependent_charge.exact_credits,
        detail={
            "restyleImageCount": len(restyle_units),
            "components": {
                "restyle": restyle_charge.as_dict(),
                "dependentMedia": dependent_charge.as_dict(),
            },
        },
    )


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
    expected_authoring_revision: str | None = None,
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

    expected_revision = str(expected_authoring_revision or "").strip()
    hold_revision = str(hold.get("authoring_revision") or "").strip()
    if expected_revision and hold_revision != expected_revision:
        logger.error(
            "settle_job_revision_mismatch hold=%s job=%s hold_revision=%s expected_revision=%s; releasing stale hold",
            hold_id,
            pipeline_job_id,
            hold_revision or "legacy",
            expected_revision,
        )
        released = await release_hold(
            hold_id,
            pipeline_job_id,
            usage_job_id=usage_job_id,
        )
        return {
            "hold_id": hold_id,
            "pipeline_job_id": pipeline_job_id,
            "revision_mismatch": True,
            "hold_authoring_revision": hold_revision or None,
            "expected_authoring_revision": expected_revision,
            "released": bool(released),
        }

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
        routed = _route_pipeline_job_units(unit_costs, pipeline_job_id)
        actual_base_cost = routed.billable_usd
        actual_credits = routed.credits

    if durable_outputs_only:
        try:
            total_attempt_cost = await persistence.sum_job_total_api_cost(cost_reference)
            platform_loss_usd = max(0.0, float(total_attempt_cost) - actual_base_cost)
        except Exception as exc:  # noqa: BLE001 - best-effort loss accounting
            logger.debug("settle_job_total_sum_failed hold=%s err=%s", hold_id, exc)
            platform_loss_usd = 0.0

    billing_mode = str(hold.get("billing_mode") or "legacy_prepaid").strip()
    postpaid = billing_mode == "postpaid_meter"

    # Production commits meter/hold + wallet + ledger in one DB transaction. Keep
    # the filtered-PATCH path for older schemas and lightweight test doubles.
    atomic = hasattr(persistence, "settle_hold_atomic")
    try:
        if postpaid:
            postpaid_settle = getattr(persistence, "settle_postpaid_meter_atomic", None)
            if not callable(postpaid_settle):
                raise RuntimeError("postpaid_settlement_rpc_unavailable")
            transition = await postpaid_settle(
                hold_id,
                actual_cost_usd=actual_base_cost,
                settled_credits=actual_credits,
                description=(
                    f"Charge for completed durable output from {stage_label_from_job_ref(pipeline_job_id)}"
                    if durable_outputs_only
                    else f"Charge for completed {stage_label_from_job_ref(pipeline_job_id)}"
                ),
                metadata={
                    "usage_job_id": usage_job_id,
                    "durable_outputs_only": durable_outputs_only,
                    "cost_route": routed.as_dict() if routed is not None else None,
                },
            )
            flipped = bool(transition and transition.get("transitioned"))
        elif atomic:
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

    if not postpaid and not atomic and actual_credits < held_credits:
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
    elif not postpaid and not atomic and actual_credits > held_credits:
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
        "billing_mode": billing_mode,
        "refunded": 0 if postpaid else max(0, held_credits - actual_credits),
        "overage": 0 if postpaid else max(0, actual_credits - held_credits),
    }


async def settle_postpaid_usage_job(
    user_id: str,
    pipeline_job_id: str,
    *,
    usage_job_id: str,
) -> dict[str, Any] | None:
    """Charge a completed usage attempt without a hold or meter row.

    The database applies only the delta not already charged for this usage-job
    id, so worker retries and duplicate completion delivery are idempotent.
    """
    if not economy_enabled():
        return None
    persistence = get_economy_persistence()
    if persistence is None:
        return None
    rows = await persistence.list_usage_unit_costs(usage_job_id)
    # Media rows settle individually after their durable artifact is written.
    # Excluding leased rows here prevents the terminal job callback from
    # charging the same provider call a second time.
    postpaid_job_rows = [
        row for row in rows if not str(row.get("billing_item_id") or "").strip()
    ]
    routed = _route_pipeline_job_units(postpaid_job_rows, pipeline_job_id)
    tier_id, markup_rate = await resolve_user_tier(user_id)
    project_id = str(pipeline_job_id or "").split(":", 1)[0].strip()
    settlement = await persistence.apply_incremental_charge(
        user_id=user_id,
        usage_job_id=usage_job_id,
        project_id=project_id,
        total_credits_now=routed.credits,
        description=f"Charge for completed {stage_label_from_job_ref(pipeline_job_id)}",
        metadata={
            "pipeline_job_id": pipeline_job_id,
            "billable_usd": routed.billable_usd,
            "cost_basis": routed.basis,
            "usage_row_count": len(postpaid_job_rows),
            "media_item_rows_excluded": len(rows) - len(postpaid_job_rows),
            "billing_mode": "postpaid_usage",
        },
        tier_id=tier_id,
        markup_rate=markup_rate,
    )
    # The wallet RPC reports credit deltas only. Preserve the cost router's
    # provider-cost evidence in the response so progressive events and run
    # summaries do not silently record a $0 actual cost after a real debit.
    return {**(settlement or {}),
        "usage_job_id": usage_job_id,
        "billable_usd": routed.billable_usd,
        "actual_base_cost_usd": routed.billable_usd,
        "cost_route": routed.as_dict(),
    }


async def release_hold(
    hold_id: str,
    pipeline_job_id: str,
    *,
    usage_job_id: str | None = None,
    expected_authoring_revision: str | None = None,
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
    if not hold:
        return None
    hold_status = str(hold.get("status") or "").strip().lower()
    if hold_status == "released":
        # Idempotent recovery acknowledgement: there is no longer an active
        # reservation to strand, so a fence-owned terminal writer may safely
        # continue even if an earlier retry completed the transition.
        return {
            "hold_id": hold_id,
            "pipeline_job_id": pipeline_job_id,
            "released_credits": 0.0,
            "platform_loss_usd": 0.0,
            "usage_job_id": usage_job_id,
            "already_transitioned": True,
            "hold_status": hold_status,
        }
    if hold_status != "held":
        return None

    expected_revision = str(expected_authoring_revision or "").strip()
    hold_revision = str(hold.get("authoring_revision") or "").strip()
    if expected_revision and hold_revision != expected_revision:
        logger.warning(
            "release_hold_revision_mismatch hold=%s job=%s hold_revision=%s expected_revision=%s",
            hold_id,
            pipeline_job_id,
            hold_revision or "legacy",
            expected_revision,
        )

    user_id = str(hold["user_id"])
    tier_id = str(hold.get("tier_id") or "payg")
    held_credits = float(hold.get("hold_credits") or 0)
    billing_mode = str(hold.get("billing_mode") or "legacy_prepaid").strip()
    postpaid = billing_mode == "postpaid_meter"

    try:
        platform_loss_usd = await persistence.sum_job_total_api_cost(
            str(usage_job_id or "").strip() or pipeline_job_id
        )
    except Exception as exc:  # pragma: no cover - best-effort
        logger.debug("release_hold_loss_sum_failed hold=%s err=%s", hold_id, exc)
        platform_loss_usd = 0.0

    atomic = hasattr(persistence, "settle_hold_atomic")
    try:
        if postpaid:
            postpaid_settle = getattr(persistence, "settle_postpaid_meter_atomic", None)
            if not callable(postpaid_settle):
                raise RuntimeError("postpaid_settlement_rpc_unavailable")
            transition = await postpaid_settle(
                hold_id,
                actual_cost_usd=0,
                settled_credits=0,
                release=True,
                description=f"Closed uncharged meter for {stage_label_from_job_ref(pipeline_job_id)}",
                metadata={
                    "usage_job_id": usage_job_id,
                    "platform_loss_usd": platform_loss_usd,
                },
            )
            flipped = bool(transition and transition.get("transitioned"))
        elif atomic:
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

    if not postpaid and not atomic and held_credits > 0:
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
        "released_credits": 0.0 if postpaid else held_credits,
        "billing_mode": billing_mode,
        "platform_loss_usd": platform_loss_usd,
        "usage_job_id": usage_job_id,
    }


async def settle_failed_job(
    hold_id: str,
    pipeline_job_id: str,
    *,
    usage_job_id: str | None,
    expected_authoring_revision: str | None = None,
) -> dict[str, Any] | None:
    """Settle durable outputs from a failed attempt; refund everything else."""
    return await settle_job(
        hold_id,
        pipeline_job_id,
        usage_job_id=usage_job_id,
        durable_outputs_only=True,
        expected_authoring_revision=expected_authoring_revision,
    )


async def finalize_job_billing(
    hold_id: str | None = None,
    pipeline_job_id: str = "",
    *,
    usage_job_id: str | None = None,
    durable_outputs_only: bool = False,
    expected_authoring_revision: str | None = None,
    project_id: str | None = None,
    **_ignored: Any,
) -> dict[str, Any] | None:
    """Compatibility alias for settle_job / settle_failed_job.

    Older worker call sites imported this name. Extra kwargs such as
    ``project_id`` are accepted and ignored.
    """
    del project_id, _ignored
    resolved = str(hold_id or "").strip()
    if not resolved:
        return None
    if durable_outputs_only:
        return await settle_failed_job(
            resolved,
            pipeline_job_id,
            usage_job_id=usage_job_id,
            expected_authoring_revision=expected_authoring_revision,
        )
    return await settle_job(
        resolved,
        pipeline_job_id,
        usage_job_id=usage_job_id,
        expected_authoring_revision=expected_authoring_revision,
    )
