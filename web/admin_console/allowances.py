"""Admin Console credit / token allowance management.

Lets admin (and super-admin) viewers see every user's credit wallet and
grant or reclaim credits directly, outside the purchase flow. Grants land
in the same `morpheuswire_credit_transactions` ledger as purchases, with
kind `admin_grant` / `admin_adjust`, so the Wallet panel and settlement
math see them like any other credit movement.
"""

from __future__ import annotations

from typing import Any

import httpx
from fastapi import HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from web.admin_console.api import admin_router
from web.admin_console.auth import _require_admin_viewer
from web.admin_console.postgrest import (
    _pgrest_service_get,
    _pgrest_write,
    _service_headers,
    _service_role_config,
)
from web.admin_console.state import logger

TRANSACTION_COLUMNS = (
    "id,user_id,kind,credits,balance_after,reference_id,reference_kind,"
    "tier_id,description,created_at"
)
WALLET_COLUMNS = "user_id,balance_credits,lifetime_purchased,lifetime_spent,lifetime_granted,updated_at"


class AllowanceGrantRequest(BaseModel):
    user_id: str | None = Field(default=None, max_length=64)
    email: str | None = Field(default=None, max_length=320)
    credits: float
    description: str | None = Field(default=None, max_length=500)


async def _auth_users_page(page: int, per_page: int) -> list[dict[str, Any]]:
    url_base, _ = _service_role_config()
    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.get(
            f"{url_base}/auth/v1/admin/users",
            headers=_service_headers(),
            params={"page": str(page), "per_page": str(per_page)},
        )
    if response.status_code >= 400:
        logger.warning(
            "admin_allowances_auth_lookup_failed status=%s body=%s",
            response.status_code,
            response.text[:200],
        )
        return []
    try:
        payload = response.json()
    except ValueError:
        return []
    users = payload.get("users") if isinstance(payload, dict) else None
    return users if isinstance(users, list) else []


async def _auth_users_by_id() -> dict[str, dict[str, Any]]:
    """Map auth user id -> {email, last_sign_in_at}. Best-effort."""
    found: dict[str, dict[str, Any]] = {}
    page, per_page, max_pages = 1, 1000, 20
    while page <= max_pages:
        users = await _auth_users_page(page, per_page)
        if not users:
            break
        for row in users:
            if isinstance(row, dict) and row.get("id"):
                found[str(row["id"])] = row
        if len(users) < per_page:
            break
        page += 1
    return found


async def _resolve_user_id_by_email(email: str) -> str | None:
    normalized = email.strip().lower()
    if not normalized:
        return None
    for row in (await _auth_users_by_id()).values():
        if str(row.get("email") or "").strip().lower() == normalized:
            return str(row.get("id"))
    return None


@admin_router.get("/allowances")
async def list_allowances(request: Request, limit: int = Query(default=200, ge=1, le=500)) -> JSONResponse:
    """Every credit wallet with the owning user's email and active tier."""
    await _require_admin_viewer(request)

    wallets = await _pgrest_service_get(
        "morpheuswire_credit_wallets",
        params={
            "select": "user_id,balance_credits,lifetime_purchased,lifetime_spent,lifetime_granted,updated_at",
            "order": "updated_at.desc",
            "limit": str(limit),
        },
    )
    subs = await _pgrest_service_get(
        "morpheuswire_user_subscriptions",
        params={"select": "user_id,tier_id,status", "status": "eq.active"},
    )
    tier_by_user = {str(row.get("user_id")): row.get("tier_id") for row in subs if isinstance(row, dict)}

    users = await _auth_users_by_id()
    allowances = []
    for wallet in wallets:
        if not isinstance(wallet, dict):
            continue
        user_id = str(wallet.get("user_id") or "")
        auth_row = users.get(user_id) or {}
        allowances.append(
            {
                **wallet,
                "email": auth_row.get("email"),
                "last_sign_in_at": auth_row.get("last_sign_in_at"),
                "tier_id": tier_by_user.get(user_id),
            }
        )
    return JSONResponse({"allowances": allowances, "count": len(allowances)})


@admin_router.get("/allowances/{user_id}/transactions")
async def allowance_transactions(
    user_id: str,
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> JSONResponse:
    """Credit ledger for one user, newest first."""
    await _require_admin_viewer(request)
    rows = await _pgrest_service_get(
        "morpheuswire_credit_transactions",
        params={
            "select": TRANSACTION_COLUMNS,
            "user_id": f"eq.{user_id}",
            "order": "created_at.desc",
            "limit": str(limit),
            "offset": str(offset),
        },
    )
    return JSONResponse({"transactions": rows, "count": len(rows)})


@admin_router.post("/allowances/grant")
async def grant_allowance(payload: AllowanceGrantRequest, request: Request) -> JSONResponse:
    """Grant (positive credits) or reclaim (negative credits) a user's allowance.

    Movements are ledgered as kind=admin_grant / admin_adjust with the acting
    admin's email in the metadata, so every manual adjustment is auditable.
    """
    viewer = await _require_admin_viewer(request)

    credits = float(payload.credits or 0.0)
    if credits == 0.0:
        raise HTTPException(status_code=400, detail="credits_must_be_nonzero")
    if abs(credits) > 100_000:
        raise HTTPException(status_code=400, detail="credits_exceeds_manual_limit")

    user_id = (payload.user_id or "").strip()
    if not user_id:
        if not payload.email:
            raise HTTPException(status_code=400, detail="user_id_or_email_required")
        resolved = await _resolve_user_id_by_email(payload.email)
        if not resolved:
            raise HTTPException(status_code=404, detail="user_not_found")
        user_id = resolved

    metadata = {"granted_by": viewer.get("email"), "source": "admin_console"}
    try:
        if credits > 0:
            txn = await _pgrest_write(
                "POST",
                "rpc/economy_credit_credits",
                body={
                    "p_user_id": user_id,
                    "p_credits": credits,
                    "p_kind": "admin_grant",
                    "p_reference_id": None,
                    "p_reference_kind": None,
                    "p_tier_id": None,
                    "p_description": payload.description or "Admin console grant",
                    "p_metadata": metadata,
                },
            )
        else:
            txn = await _pgrest_write(
                "POST",
                "rpc/economy_debit_credits",
                body={
                    "p_user_id": user_id,
                    "p_credits": abs(credits),
                    "p_kind": "admin_debit",
                    "p_reference_id": None,
                    "p_reference_kind": None,
                    "p_tier_id": None,
                    "p_markup_rate": None,
                    "p_description": payload.description or "Admin console adjustment",
                    "p_metadata": metadata,
                },
            )
    except HTTPException as exc:
        # The debit RPC raises on insufficient balance; PostgREST surfaces it
        # as a 4xx which _pgrest_write re-raises with a generic detail.
        if 400 <= int(exc.status_code) < 500:
            raise HTTPException(status_code=409, detail="insufficient_balance") from exc
        logger.warning("admin_allowance_grant_failed user=%s status=%s", user_id, exc.status_code)
        raise HTTPException(status_code=502, detail="allowance_update_failed") from exc

    wallet_rows = await _pgrest_service_get(
        "morpheuswire_credit_wallets",
        params={"select": WALLET_COLUMNS, "user_id": f"eq.{user_id}", "limit": "1"},
    )
    wallet = wallet_rows[0] if wallet_rows else None
    logger.info(
        "admin_allowance_granted user=%s credits=%s by=%s",
        user_id,
        credits,
        viewer.get("email"),
    )
    return JSONResponse({"ok": True, "transaction": txn, "wallet": wallet})
