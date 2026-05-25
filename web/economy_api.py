"""Economy API — credit balance, tiers, packs, transactions, cost estimates.

Mounted into gateway_app.py as an APIRouter at /api/economy.
"""
from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse

from persistence import get_economy_persistence
from core.economy import (
    economy_enabled,
    estimate_job_cost,
    resolve_user_tier,
    FALLBACK_MARKUP_RATES,
    PAYG_OPEN_FEES,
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
    from web.gateway_app import (
        SupabaseAuthTransientError,
        auth_enabled,
        bearer_token_from_request,
        fetch_supabase_user,
    )

    if not auth_enabled():
        raise HTTPException(status_code=503, detail="auth_not_configured")
    token = bearer_token_from_request(request)
    if not token:
        raise HTTPException(status_code=401, detail="Missing bearer token")
    try:
        user = await fetch_supabase_user(token)
    except SupabaseAuthTransientError as exc:
        raise HTTPException(
            status_code=503, detail="auth_backend_transient", headers={"Retry-After": "2"}
        ) from exc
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
async def list_packs() -> JSONResponse:
    """List credit packs (public, no auth required)."""
    persistence = get_economy_persistence()
    if persistence is None:
        return JSONResponse(content=[])
    packs = await persistence.list_credit_packs(active_only=True)
    return JSONResponse(content=packs)


@router.get("/balance")
async def get_balance(request: Request) -> JSONResponse:
    """Get the viewer's wallet balance and current tier."""
    user_id = await _require_user(request)
    persistence = get_economy_persistence()
    if persistence is None:
        return JSONResponse(content={"balance_credits": 0, "tier_id": "payg", "markup_rate": 0.75})

    wallet = await persistence.get_wallet(user_id)
    tier_id, markup_rate = await resolve_user_tier(user_id)
    return JSONResponse(content={
        "balance_credits": float(wallet.get("balance_credits") or 0) if wallet else 0,
        "lifetime_purchased": float(wallet.get("lifetime_purchased") or 0) if wallet else 0,
        "lifetime_spent": float(wallet.get("lifetime_spent") or 0) if wallet else 0,
        "lifetime_granted": float(wallet.get("lifetime_granted") or 0) if wallet else 0,
        "tier_id": tier_id,
        "markup_rate": markup_rate,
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
    """Paginated ledger history for the viewer."""
    user_id = await _require_user(request)
    persistence = get_economy_persistence()
    if persistence is None:
        return JSONResponse(content=[])
    rows = await persistence.list_transactions(user_id, limit=limit, offset=offset, kind=kind)
    return JSONResponse(content=rows)


@router.get("/estimate")
async def cost_estimate(
    request: Request,
    profile: str = Query(default="standard"),
    base_cost_usd: float = Query(default=0.50),
) -> JSONResponse:
    """Pre-launch cost estimate at the viewer's tier."""
    user_id = await _require_user(request)
    tier_id, markup_rate = await resolve_user_tier(user_id)
    estimated = estimate_job_cost(base_cost_usd, markup_rate, tier_id=tier_id, project_profile=profile)
    return JSONResponse(content={
        "tier_id": tier_id,
        "markup_rate": markup_rate,
        "base_cost_usd": base_cost_usd,
        "estimated_credits": round(estimated, 4),
        "open_fee": PAYG_OPEN_FEES.get(profile.lower(), 0) if tier_id == "payg" else 0,
        "profile": profile,
    })


@router.get("/config")
async def payment_config() -> JSONResponse:
    """Public payment config for the browser checkout (publishable key only)."""
    return JSONResponse(content={
        "enabled": payments_enabled(),
        "provider": "stripe",
        "publishable_key": stripe_publishable_key() if payments_enabled() else "",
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
