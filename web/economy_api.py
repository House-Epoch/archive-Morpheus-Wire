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
from core.economy_subscriptions import cancel, subscribe

logger = logging.getLogger("web.economy_api")

router = APIRouter(prefix="/api/economy", tags=["economy"])


def _bearer_user_id(request: Request) -> str:
    """Extract user_id from the gateway-forwarded header."""
    user_id = request.headers.get("x-morpheuswire-user-id", "").strip()
    if not user_id:
        raise HTTPException(status_code=401, detail="Missing user identity")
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
    user_id = _bearer_user_id(request)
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


@router.get("/transactions")
async def list_transactions(
    request: Request,
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    kind: str | None = Query(default=None),
) -> JSONResponse:
    """Paginated ledger history for the viewer."""
    user_id = _bearer_user_id(request)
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
    user_id = _bearer_user_id(request)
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


@router.post("/subscribe")
async def subscribe_endpoint(request: Request) -> JSONResponse:
    """Start or change a subscription (Stripe integration deferred)."""
    user_id = _bearer_user_id(request)
    body = await request.json()
    tier_id = str(body.get("tier_id") or "").strip()
    if not tier_id:
        raise HTTPException(status_code=400, detail="tier_id is required")
    sub = await subscribe(user_id, tier_id)
    if sub is None:
        raise HTTPException(status_code=503, detail="Economy service unavailable")
    return JSONResponse(content=sub)


@router.post("/cancel-subscription")
async def cancel_subscription_endpoint(request: Request) -> JSONResponse:
    """Cancel the active subscription."""
    user_id = _bearer_user_id(request)
    sub = await cancel(user_id)
    if sub is None:
        raise HTTPException(status_code=404, detail="No active subscription found")
    return JSONResponse(content={"cancelled": True, "subscription_id": sub.get("id")})


@router.post("/purchase-pack")
async def purchase_pack(request: Request) -> JSONResponse:
    """Buy a credit pack (Stripe deferred — currently admin-granted)."""
    user_id = _bearer_user_id(request)
    body = await request.json()
    pack_id = str(body.get("pack_id") or "").strip()
    if not pack_id:
        raise HTTPException(status_code=400, detail="pack_id is required")

    persistence = get_economy_persistence()
    if persistence is None:
        raise HTTPException(status_code=503, detail="Economy service unavailable")

    pack = await persistence.get_credit_pack(pack_id)
    if not pack or not pack.get("active"):
        raise HTTPException(status_code=404, detail=f"Credit pack '{pack_id}' not found")

    credits = float(pack.get("credits") or 0)
    if credits <= 0:
        raise HTTPException(status_code=400, detail="Invalid credit pack")

    # TODO: Stripe charge goes here in Phase 2
    await persistence.credit_credits(
        user_id,
        credits,
        "pack_purchase",
        reference_id=pack_id,
        reference_kind="credit_pack",
        description=f"Purchased {pack.get('name', pack_id)} pack",
    )

    wallet = await persistence.get_wallet(user_id)
    return JSONResponse(content={
        "purchased": True,
        "pack_id": pack_id,
        "credits_added": credits,
        "new_balance": float(wallet.get("balance_credits") or 0) if wallet else credits,
    })
