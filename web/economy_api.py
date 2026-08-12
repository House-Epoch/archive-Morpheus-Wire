"""Economy API — credit balance, tiers, packs, transactions, cost estimates.

Mounted into gateway_app.py as an APIRouter at /api/economy.
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse

from persistence import get_economy_persistence
from core.economy import (
    economy_enabled,
    estimate_base_cost_for_phases,
    estimate_job_cost,
    project_open_minimum_credits,
    resolve_user_tier,
    stage_label_from_job_ref,
    FALLBACK_MARKUP_RATES,
    PAYG_OPEN_FEES,
)
from core.financials import (
    USD_PER_CREDIT_PAYG,
    job_credits_exact,
    tier_credit_price,
)
from core.economy_subscriptions import cancel
from core import economy_orders
from core.payments import payments_enabled, stripe_publishable_key

logger = logging.getLogger("web.economy_api")

router = APIRouter(prefix="/api/economy", tags=["economy"])


async def _require_user(request: Request) -> str:
    """Resolve the authenticated user's id from the bearer token.

    Any signed-in user may purchase, so this validates the Supabase session
    directly (no console role gate). Lazy-imports the gateway auth helpers to
    avoid a circular import at module load.
    """
    from web.gateway_app import require_authenticated_user

    # Use the gateway's single auth dependency. Besides avoiding two token
    # implementations drifting apart, this preserves the loopback-only local
    # test door used to exercise the real web UI without production login.
    user = await require_authenticated_user(request)
    user_id = str((user or {}).get("id") or "").strip()
    if not user_id:
        raise HTTPException(status_code=401, detail="Unauthenticated")
    return user_id


@router.get("/tiers")
async def list_tiers() -> JSONResponse:
    """List subscription tiers (public, no auth required)."""
    persistence = get_economy_persistence()
    if persistence is None:
        return JSONResponse(content=[])
    tiers = await persistence.list_subscription_tiers(active_only=True)
    return JSONResponse(content=tiers)


@router.get("/packs")
async def list_packs(request: Request) -> JSONResponse:
    """List PAYG packs or authenticated subscriber-adjusted pack quotes."""
    persistence = get_economy_persistence()
    if persistence is None:
        return JSONResponse(content=[])
    packs = await persistence.list_credit_packs(active_only=True)
    user_id = (
        await _require_user(request)
        if str(request.headers.get("authorization") or "").strip()
        else None
    )
    pricing_tier_id = await economy_orders.resolve_credit_pack_tier(
        persistence,
        user_id,
    )
    return JSONResponse(content=[
        economy_orders.quote_credit_pack(pack, pricing_tier_id)
        for pack in packs
    ])


@router.get("/balance")
async def get_balance(request: Request) -> JSONResponse:
    """Get the viewer's wallet balance and current tier."""
    user_id = await _require_user(request)
    persistence = get_economy_persistence()
    if persistence is None:
        return JSONResponse(content={
            "balance_credits": 0,
            "tier_id": "payg",
            "markup_rate": FALLBACK_MARKUP_RATES["payg"],
        })

    wallet = await persistence.get_wallet(user_id)
    tier_id, markup_rate = await resolve_user_tier(user_id)
    return JSONResponse(content={
        "balance_credits": float(wallet.get("balance_credits") or 0) if wallet else 0,
        "lifetime_purchased": float(wallet.get("lifetime_purchased") or 0) if wallet else 0,
        "lifetime_spent": float(wallet.get("lifetime_spent") or 0) if wallet else 0,
        "lifetime_granted": float(wallet.get("lifetime_granted") or 0) if wallet else 0,
        "tier_id": tier_id,
        "markup_rate": markup_rate,
        # Credit<->USD translation at the viewer's tier (core/financials.py).
        "usd_per_credit": round(tier_credit_price(tier_id), 6),
        "usd_per_credit_payg": USD_PER_CREDIT_PAYG,
    })


@router.get("/subscription")
async def get_subscription(request: Request) -> JSONResponse:
    """Return the viewer's active subscription (if any)."""
    user_id = await _require_user(request)
    persistence = get_economy_persistence()
    if persistence is None:
        return JSONResponse(content=None)
    sub = await persistence.get_active_subscription(user_id)
    if not sub:
        return JSONResponse(content=None)
    return JSONResponse(content={
        "id": sub.get("id"),
        "tier_id": sub.get("tier_id"),
        "status": sub.get("status"),
        "current_period_start": sub.get("current_period_start"),
        "current_period_end": sub.get("current_period_end"),
        "stripe_subscription_id": sub.get("stripe_subscription_id"),
        "created_at": sub.get("created_at"),
    })


@router.get("/transactions")
async def list_transactions(
    request: Request,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    kind: str | None = Query(default=None),
) -> JSONResponse:
    """Paginated ledger history for the viewer.

    Rows are enriched with display fields so the UI never has to show raw
    job references: ``project_name`` (resolved from the reference id) and
    ``stage_label`` (human name for the worker job key). Raw columns are
    preserved for auditing.
    """
    user_id = await _require_user(request)
    persistence = get_economy_persistence()
    if persistence is None:
        return JSONResponse(content=[])
    rows = await persistence.list_transactions(user_id, limit=limit, offset=offset, kind=kind)

    # Resolve project names for job/project references in one lookup.
    project_ids: set[str] = set()
    for row in rows:
        ref_kind = str(row.get("reference_kind") or "")
        ref_id = str(row.get("reference_id") or "")
        if not ref_id:
            continue
        if ref_kind == "pipeline_job" and ":" in ref_id:
            project_ids.add(ref_id.split(":", 1)[0])
        elif ref_kind == "project":
            project_ids.add(ref_id)
    project_names: dict[str, str] = {}
    if project_ids:
        try:
            project_names = await persistence.get_project_names(sorted(project_ids))
        except Exception as exc:  # noqa: BLE001 - display sugar, never fatal
            logger.debug("txn_project_name_lookup_failed err=%s", exc)

    for row in rows:
        ref_kind = str(row.get("reference_kind") or "")
        ref_id = str(row.get("reference_id") or "")
        if ref_kind == "pipeline_job" and ":" in ref_id:
            project_id, _, _job_key = ref_id.partition(":")
            row["project_name"] = project_names.get(project_id)
            row["stage_label"] = stage_label_from_job_ref(ref_id)
        elif ref_kind == "project" and ref_id:
            row["project_name"] = project_names.get(ref_id)
    return JSONResponse(content=rows)


def _parse_iso(value: Any) -> datetime | None:
    try:
        text = str(value or "").strip()
        if not text:
            return None
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def _attribute_holds_to_usage_jobs(
    jobs: list[dict[str, Any]],
    holds: list[dict[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Match each wallet hold to the pipeline attempt that actually used it.

    Retries reuse ``project_id:run_id``, so a key-only newest-wins join assigns
    old charges to the wrong row. New jobs carry ``metadata.economy_hold_id``;
    legacy rows are matched one-to-one by the hold's active time window.
    """
    holds_by_id = {
        str(hold.get("id")): hold for hold in holds if hold.get("id")
    }
    holds_by_key: dict[str, list[dict[str, Any]]] = {}
    for hold in holds:
        key = str(hold.get("pipeline_job_id") or "")
        if key:
            holds_by_key.setdefault(key, []).append(hold)
    for candidates in holds_by_key.values():
        candidates.sort(
            key=lambda hold: _parse_iso(hold.get("created_at"))
            or datetime.min.replace(tzinfo=timezone.utc),
            reverse=True,
        )

    used: set[str] = set()
    matched: dict[str, dict[str, Any]] = {}
    for job in jobs:  # API order is newest attempt first.
        job_id = str(job.get("id") or "")
        if not job_id:
            continue
        metadata = job.get("metadata") if isinstance(job.get("metadata"), dict) else {}
        explicit_id = str(metadata.get("economy_hold_id") or "").strip()
        explicit = holds_by_id.get(explicit_id)
        if explicit is not None and explicit_id not in used:
            matched[job_id] = explicit
            used.add(explicit_id)
            continue

        key = f"{str(job.get('project_id') or '')}:{str(job.get('run_id') or '')}"
        started = _parse_iso(job.get("started_at"))
        candidates: list[dict[str, Any]] = []
        for hold in holds_by_key.get(key, []):
            hold_id = str(hold.get("id") or "")
            if not hold_id or hold_id in used:
                continue
            created = _parse_iso(hold.get("created_at"))
            settled = _parse_iso(hold.get("settled_at"))
            if started and created and created > started:
                continue
            if started and settled and started > settled:
                continue
            candidates.append(hold)
        if not candidates:
            continue
        # The nearest hold opened before this attempt is its reservation.
        hold = candidates[0]
        hold_id = str(hold.get("id") or "")
        matched[job_id] = hold
        used.add(hold_id)
    return matched


@router.get("/projects/{project_id}/spend")
async def project_credit_spend(request: Request, project_id: str) -> JSONResponse:
    """Net wallet transactions attributable to one project, without paging."""
    user_id = await _require_user(request)
    normalized_project_id = str(project_id or "").strip()
    if not normalized_project_id:
        raise HTTPException(status_code=400, detail="Project id is required")
    persistence = get_economy_persistence()
    if persistence is None:
        raise HTTPException(
            status_code=503,
            detail="Project credit accounting is temporarily unavailable",
        )
    result = await persistence.get_project_credit_spend(user_id, normalized_project_id)
    return JSONResponse(content={
        "project_id": normalized_project_id,
        "net_credits": round(float(result.get("net_credits") or 0), 4),
        "debited_credits": round(float(result.get("debited_credits") or 0), 4),
        "credited_credits": round(float(result.get("credited_credits") or 0), 4),
        "transaction_count": int(result.get("transaction_count") or 0),
    })


@router.get("/usage")
async def usage_history(
    request: Request,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> JSONResponse:
    """Per-job token usage + credit charges for the viewer's Usage panel.

    Joins three sources: usage_jobs (one row per pipeline run the worker
    opened), token_usage aggregates (calls/tokens/base cost per run), and
    credit_holds (what was actually held/settled in credits). Holds are keyed
    by "{project_id}:{job_key}" and usage_jobs carry run_id=job_key, which is
    the same join settlement uses.
    """
    user_id = await _require_user(request)
    tier_id, markup_rate = await resolve_user_tier(user_id)
    persistence = get_economy_persistence()
    empty_summary = {
        "month_jobs": 0,
        "month_credits": 0.0,
        "month_cost_usd": 0.0,
        "pending_credits": 0.0,
    }
    if persistence is None:
        return JSONResponse(content={
            "jobs": [], "summary": empty_summary,
            "tier_id": tier_id, "markup_rate": markup_rate, "has_more": False,
        })

    jobs = await persistence.list_usage_jobs_for_user(user_id, limit=limit, offset=offset)
    job_ids = [str(job.get("id")) for job in jobs if job.get("id")]
    totals = await persistence.sum_token_usage_by_job(job_ids)
    list_all_holds = getattr(persistence, "list_all_holds_for_user", None)
    holds = (
        await list_all_holds(user_id)
        if callable(list_all_holds)
        else await persistence.list_holds_for_user(user_id)
    )
    project_names = await persistence.get_project_names(
        list({str(job.get("project_id")) for job in jobs if job.get("project_id")})
    )

    holds_by_usage_job = _attribute_holds_to_usage_jobs(jobs, holds)

    entries: list[dict[str, Any]] = []
    for job in jobs:
        job_id = str(job.get("id"))
        project_id = str(job.get("project_id") or "")
        run_id = str(job.get("run_id") or "")
        agg = totals.get(job_id, {})
        hold = holds_by_usage_job.get(job_id)
        hold_status = str(hold.get("status")) if hold else None
        credits_charged: float | None = None
        if hold_status == "settled":
            credits_charged = float(hold.get("settled_credits") or 0)
        elif hold_status == "held":
            credits_charged = float(hold.get("hold_credits") or 0)
        elif hold_status == "released":
            credits_charged = 0.0
        cost_usd = float(agg.get("cost_usd") or 0.0)
        entries.append({
            "usage_job_id": job_id,
            "project_id": project_id,
            "project_name": project_names.get(project_id) or None,
            "job_key": run_id,
            "phase": job.get("phase"),
            "status": job.get("status"),
            "started_at": job.get("started_at"),
            "completed_at": job.get("completed_at"),
            "duration_ms": job.get("duration_ms"),
            "calls": int(agg.get("calls") or 0),
            "media_calls": int(agg.get("media_calls") or 0),
            "input_tokens": int(agg.get("input_tokens") or 0),
            "output_tokens": int(agg.get("output_tokens") or 0),
            "total_tokens": int(agg.get("total_tokens") or 0),
            "cost_usd": round(cost_usd, 4),
            "estimated_credits": round(job_credits_exact(cost_usd), 4),
            "credits_charged": round(credits_charged, 4) if credits_charged is not None else None,
            "hold_status": hold_status,
        })

    now = datetime.now(timezone.utc)
    summary = dict(empty_summary)
    for hold in holds:
        created = _parse_iso(hold.get("created_at"))
        in_month = bool(created and created.year == now.year and created.month == now.month)
        status = str(hold.get("status") or "")
        if status == "held":
            summary["pending_credits"] += float(hold.get("hold_credits") or 0)
        if not in_month:
            continue
        summary["month_jobs"] += 1
        if status == "settled":
            summary["month_credits"] += float(hold.get("settled_credits") or 0)
            summary["month_cost_usd"] += float(hold.get("actual_cost_usd") or 0)
        elif status == "held":
            summary["month_credits"] += float(hold.get("hold_credits") or 0)
    summary = {key: round(value, 4) if isinstance(value, float) else value for key, value in summary.items()}

    return JSONResponse(content={
        "jobs": entries,
        "summary": summary,
        "tier_id": tier_id,
        "markup_rate": markup_rate,
        "has_more": len(jobs) >= limit,
    })


@router.get("/estimate")
async def cost_estimate(
    request: Request,
    profile: str = Query(default="standard"),
    base_cost_usd: float | None = Query(default=None),
    phases: str | None = Query(default=None, description="Comma-separated pipeline phase numbers"),
) -> JSONResponse:
    """Pre-launch cost estimate at the viewer's tier, in credits and USD.

    Pass either an explicit ``base_cost_usd`` or a ``phases`` list (e.g.
    ``phases=1,2,3``) to size the estimate from the per-phase cost table the
    preflight gate itself uses.
    """
    user_id = await _require_user(request)
    tier_id, markup_rate = await resolve_user_tier(user_id)
    if base_cost_usd is None:
        phase_list: list[int] = []
        for part in (phases or "").split(","):
            part = part.strip()
            if part.isdigit():
                phase_list.append(int(part))
        base_cost_usd = estimate_base_cost_for_phases(phase_list)
    estimated = estimate_job_cost(base_cost_usd, markup_rate, tier_id=tier_id, project_profile=profile)
    usd_per_credit = tier_credit_price(tier_id)
    return JSONResponse(content={
        "tier_id": tier_id,
        "markup_rate": markup_rate,
        "base_cost_usd": round(base_cost_usd, 4),
        "estimated_credits": round(estimated, 4),
        "estimated_usd": round(estimated * usd_per_credit, 4),
        "usd_per_credit": round(usd_per_credit, 6),
        "open_fee": PAYG_OPEN_FEES.get(profile.lower(), 0) if tier_id == "payg" else 0,
        "profile": profile,
    })


@router.get("/config")
async def payment_config() -> JSONResponse:
    """Public payment + economy config for the browser (publishable key only)."""
    return JSONResponse(content={
        "enabled": payments_enabled(),
        "provider": "stripe",
        "publishable_key": stripe_publishable_key() if payments_enabled() else "",
        "economy_enabled": economy_enabled(),
        # Balance a wallet must SHOW to open a project. Nothing is taken.
        "project_open_minimum_credits": (
            project_open_minimum_credits() if economy_enabled() else 0
        ),
        # Deprecated alias, same number under the old key. A browser holding a
        # cached bundle still reads this one; drop it once those have rolled.
        "project_open_fee_credits": (
            project_open_minimum_credits() if economy_enabled() else 0
        ),
        "usd_per_credit_payg": USD_PER_CREDIT_PAYG,
    })


def _order_error_status(exc: economy_orders.OrderError) -> int:
    if isinstance(exc, economy_orders.OrderNotFound):
        return 404
    if isinstance(exc, economy_orders.OrderForbidden):
        return 403
    return 400


@router.post("/purchase-pack")
async def purchase_pack(request: Request) -> JSONResponse:
    """Open a checkout for a credit pack. Returns the embedded checkout secret."""
    user_id = await _require_user(request)
    body = await request.json()
    pack_id = str(body.get("pack_id") or "").strip()
    if not pack_id:
        raise HTTPException(status_code=400, detail="pack_id is required")
    try:
        result = await economy_orders.create_checkout_order(user_id, "pack", pack_id)
    except economy_orders.OrderError as exc:
        raise HTTPException(status_code=_order_error_status(exc), detail=str(exc)) from exc
    return JSONResponse(content=result)


@router.post("/subscribe")
async def subscribe_endpoint(request: Request) -> JSONResponse:
    """Open a checkout to start/upgrade a subscription. Returns checkout secret."""
    user_id = await _require_user(request)
    body = await request.json()
    tier_id = str(body.get("tier_id") or "").strip()
    if not tier_id:
        raise HTTPException(status_code=400, detail="tier_id is required")
    try:
        result = await economy_orders.create_checkout_order(user_id, "subscription", tier_id)
    except economy_orders.OrderError as exc:
        raise HTTPException(status_code=_order_error_status(exc), detail=str(exc)) from exc
    return JSONResponse(content=result)


@router.get("/orders/{order_id}")
async def get_order(order_id: str, request: Request) -> JSONResponse:
    """Poll an order's status; reconciles with the provider and fulfills if paid."""
    user_id = await _require_user(request)
    try:
        order = await economy_orders.get_order_status(user_id, order_id)
    except economy_orders.OrderError as exc:
        raise HTTPException(status_code=_order_error_status(exc), detail=str(exc)) from exc
    return JSONResponse(content={
        "order_id": str(order.get("id")),
        "status": order.get("status"),
        "order_type": order.get("order_type"),
        "target_id": order.get("target_id"),
        "credits_granted": order.get("credits_granted"),
        "failure_reason": order.get("failure_reason"),
    })


@router.post("/cancel-subscription")
async def cancel_subscription_endpoint(request: Request) -> JSONResponse:
    """Cancel the active subscription."""
    user_id = await _require_user(request)
    sub = await cancel(user_id)
    if sub is None:
        raise HTTPException(status_code=404, detail="No active subscription found")
    return JSONResponse(content={"cancelled": True, "subscription_id": sub.get("id")})


@router.post("/webhooks/stripe")
async def stripe_webhook(request: Request) -> JSONResponse:
    """Provider webhook receiver (production push path).

    No user auth — authenticity comes from the Stripe signature. In ephemeral
    environments without a public URL this is never called; fulfillment instead
    happens via order polling (GET /orders/{id}).
    """
    payload = await request.body()
    signature = request.headers.get("stripe-signature", "")
    try:
        result = await economy_orders.handle_webhook(payload, signature)
    except economy_orders.OrderError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return JSONResponse(content=result)
