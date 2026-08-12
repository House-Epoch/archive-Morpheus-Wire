"""Admin Console ledger — site-wide cost, usage, invoice and transaction history.

The credit ledger existed in the database from the beginning
(``morpheuswire_credit_transactions``, indexed by user, kind and reference) and
was never once exposed to staff. Cost reporting could show what providers
charged us; nothing showed what we charged users, so the two halves of the
economy could not be read against each other.

These endpoints close that, and they carry one idea through every response:
**say what a number is made of.** Each cost row is labelled by its basis —

``provider_reported``
    the provider told us the exact charge. Authoritative.
``rate_card_estimate``
    the provider said nothing and we priced it from the rate card.
``unpriced``
    real work whose price we do not know.

Unpriced is reported as its own count rather than folded into a total as zero.
A run that made 36 xAI calls costing $0.53 and billed nothing looked exactly
like a run that did no paid work, and that is precisely what these totals must
never do again.

Endpoints (team-scoped, admin-gated):

- ``GET /{team_id}/admin/ledger/transactions`` — credit transaction history
- ``GET /{team_id}/admin/ledger/usage`` — per-call provider usage ledger
- ``GET /{team_id}/admin/ledger/invoice`` — period rollup by provider/model
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from typing import Any

from fastapi import HTTPException, Query, Request
from fastapi.responses import JSONResponse

from web.admin_console.api import router
from web.admin_console.auth import _require_admin_viewer
from web.admin_console.postgrest import _ensure_team_member, _pgrest_service_get
from web.admin_console.state import logger

CREDIT_TRANSACTIONS_TABLE = "morpheuswire_credit_transactions"
TOKEN_USAGE_TABLE = "morpheuswire_token_usage"

TRANSACTION_KINDS = frozenset(
    {
        "subscription_grant",
        "pack_purchase",
        "job_hold",
        "job_settle",
        "hold_release",
        "admin_grant",
        "admin_debit",
        "refund",
        "expiry",
        "trial_grant",
    }
)

#: Kinds that move money toward the house (spend) rather than into the wallet.
SPEND_KINDS = frozenset({"job_settle", "admin_debit", "expiry"})


def _range(date_from: str | None, date_to: str | None, *, default_days: int = 30) -> tuple[date, date]:
    try:
        end = date.fromisoformat(date_to) if date_to else datetime.now(timezone.utc).date()
        start = date.fromisoformat(date_from) if date_from else end - timedelta(days=default_days)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="invalid_date") from exc
    if start > end:
        raise HTTPException(status_code=400, detail="from_after_to")
    if (end - start).days > 400:
        raise HTTPException(status_code=400, detail="range_too_wide")
    return start, end


def _bounds(start: date, end: date) -> tuple[str, str]:
    lo = datetime.combine(start, time.min, tzinfo=timezone.utc).isoformat()
    hi = datetime.combine(end, time.max, tzinfo=timezone.utc).isoformat()
    return lo, hi


async def _fetch(table: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    try:
        rows = await _pgrest_service_get(table, params=params)
        return rows if isinstance(rows, list) else []
    except HTTPException as exc:
        logger.warning("ledger_fetch_failed table=%s status=%s", table, exc.status_code)
        return []


def _cost_and_basis(row: dict[str, Any]) -> tuple[float, str]:
    """The authoritative cost for one usage row, and where it came from."""
    canonical = row.get("canonical_cost_usd")
    if canonical is not None:
        try:
            return float(canonical), "provider_reported"
        except (TypeError, ValueError):
            pass
    estimated = row.get("estimated_cost_usd")
    if estimated is not None:
        try:
            return float(estimated), "rate_card_estimate"
        except (TypeError, ValueError):
            pass
    return 0.0, "unpriced"


@router.get("/{team_id}/admin/ledger/transactions")
async def ledger_transactions(
    team_id: str,
    request: Request,
    date_from: str | None = Query(None, alias="from"),
    date_to: str | None = Query(None, alias="to"),
    kind: str | None = Query(None, description="One credit transaction kind."),
    user_id: str | None = Query(None),
    limit: int = Query(200, ge=1, le=1000),
    offset: int = Query(0, ge=0),
) -> JSONResponse:
    """Credit transaction history across the estate, newest first."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    if kind and kind not in TRANSACTION_KINDS:
        raise HTTPException(status_code=400, detail="unknown_transaction_kind")

    start, end = _range(date_from, date_to)
    lo, hi = _bounds(start, end)

    params: dict[str, Any] = {
        "select": (
            "id,user_id,kind,credits,balance_after,reference_id,reference_kind,"
            "tier_id,api_markup_rate,description,metadata,created_at"
        ),
        "and": f"(created_at.gte.{lo},created_at.lte.{hi})",
        "order": "created_at.desc",
        "limit": str(limit),
        "offset": str(offset),
    }
    if kind:
        params["kind"] = f"eq.{kind}"
    if user_id:
        params["user_id"] = f"eq.{user_id}"

    rows = await _fetch(CREDIT_TRANSACTIONS_TABLE, params)

    granted = spent = 0.0
    by_kind: dict[str, dict[str, Any]] = defaultdict(lambda: {"count": 0, "credits": 0.0})
    for row in rows:
        try:
            credits = float(row.get("credits") or 0.0)
        except (TypeError, ValueError):
            credits = 0.0
        row_kind = str(row.get("kind") or "unknown")
        entry = by_kind[row_kind]
        entry["count"] += 1
        entry["credits"] = round(entry["credits"] + credits, 4)
        if row_kind in SPEND_KINDS:
            spent += abs(credits)
        else:
            granted += credits

    return JSONResponse(
        {
            "range": {"from": start.isoformat(), "to": end.isoformat()},
            "count": len(rows),
            "totals": {
                "creditsIn": round(granted, 4),
                "creditsSpent": round(spent, 4),
                "net": round(granted - spent, 4),
            },
            "byKind": [{"kind": key, **value} for key, value in sorted(by_kind.items())],
            "transactions": rows,
            # A full page means there is very likely more behind it.
            "hasMore": len(rows) >= limit,
        }
    )


@router.get("/{team_id}/admin/ledger/usage")
async def ledger_usage(
    team_id: str,
    request: Request,
    date_from: str | None = Query(None, alias="from"),
    date_to: str | None = Query(None, alias="to"),
    project_id: str | None = Query(None),
    limit: int = Query(500, ge=1, le=5000),
    offset: int = Query(0, ge=0),
) -> JSONResponse:
    """Per-call provider usage, each row labelled with the basis of its cost."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    start, end = _range(date_from, date_to)
    lo, hi = _bounds(start, end)

    params: dict[str, Any] = {
        "select": (
            "id,project_id,team_id,user_id,provider,model,request_kind,"
            "input_tokens,output_tokens,reasoning_tokens,cached_input_tokens,"
            "canonical_cost_usd,canonical_cost_source,estimated_cost_usd,created_at"
        ),
        "and": f"(created_at.gte.{lo},created_at.lte.{hi})",
        "order": "created_at.desc",
        "limit": str(limit),
        "offset": str(offset),
    }
    if project_id:
        params["project_id"] = f"eq.{project_id}"

    rows = await _fetch(TOKEN_USAGE_TABLE, params)

    ledger: list[dict[str, Any]] = []
    totals = {"usd": 0.0, "tokens": 0}
    basis_counts: dict[str, int] = defaultdict(int)

    for row in rows:
        cost, basis = _cost_and_basis(row)
        tokens = sum(
            int(row.get(key) or 0)
            for key in ("input_tokens", "output_tokens")
        )
        basis_counts[basis] += 1
        totals["usd"] += cost
        totals["tokens"] += tokens
        ledger.append(
            {
                "id": row.get("id"),
                "createdAt": row.get("created_at"),
                "projectId": row.get("project_id"),
                "userId": row.get("user_id"),
                "provider": row.get("provider"),
                "model": row.get("model"),
                "kind": row.get("request_kind"),
                "tokens": tokens,
                "costUsd": round(cost, 8),
                "basis": basis,
            }
        )

    return JSONResponse(
        {
            "range": {"from": start.isoformat(), "to": end.isoformat()},
            "count": len(ledger),
            "totals": {
                "costUsd": round(totals["usd"], 6),
                "tokens": totals["tokens"],
            },
            # Reported separately on purpose: an unpriced call is real work of
            # unknown cost, not free work.
            "basis": {key: basis_counts.get(key, 0) for key in
                      ("provider_reported", "rate_card_estimate", "unpriced")},
            "rows": ledger,
            "hasMore": len(ledger) >= limit,
        }
    )


@router.get("/{team_id}/admin/ledger/invoice")
async def ledger_invoice(
    team_id: str,
    request: Request,
    date_from: str | None = Query(None, alias="from"),
    date_to: str | None = Query(None, alias="to"),
) -> JSONResponse:
    """Period invoice: what each provider and model actually cost.

    Reconciliation-shaped rather than estimate-shaped — the reconciled portion
    is stated as its own figure so nobody has to infer how much of a total is
    real.
    """
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    start, end = _range(date_from, date_to)
    lo, hi = _bounds(start, end)

    rows = await _fetch(
        TOKEN_USAGE_TABLE,
        {
            "select": (
                "provider,model,request_kind,input_tokens,output_tokens,"
                "canonical_cost_usd,estimated_cost_usd,created_at"
            ),
            "and": f"(created_at.gte.{lo},created_at.lte.{hi})",
            "order": "created_at.desc",
            "limit": "100000",
        },
    )

    lines: dict[str, dict[str, Any]] = {}
    reconciled_usd = estimated_usd = 0.0
    unpriced_calls = 0

    for row in rows:
        cost, basis = _cost_and_basis(row)
        provider = str(row.get("provider") or "unknown")
        model = str(row.get("model") or "unknown")
        key = f"{provider}:{model}"
        line = lines.setdefault(
            key,
            {
                "provider": provider,
                "model": model,
                "calls": 0,
                "tokens": 0,
                "costUsd": 0.0,
                "reconciledUsd": 0.0,
                "estimatedUsd": 0.0,
                "unpricedCalls": 0,
            },
        )
        line["calls"] += 1
        line["tokens"] += sum(int(row.get(k) or 0) for k in ("input_tokens", "output_tokens"))
        line["costUsd"] += cost
        if basis == "provider_reported":
            line["reconciledUsd"] += cost
            reconciled_usd += cost
        elif basis == "rate_card_estimate":
            line["estimatedUsd"] += cost
            estimated_usd += cost
        else:
            line["unpricedCalls"] += 1
            unpriced_calls += 1

    for line in lines.values():
        for money in ("costUsd", "reconciledUsd", "estimatedUsd"):
            line[money] = round(line[money], 6)

    total_usd = reconciled_usd + estimated_usd
    ordered = sorted(lines.values(), key=lambda item: item["costUsd"], reverse=True)

    return JSONResponse(
        {
            "range": {"from": start.isoformat(), "to": end.isoformat()},
            "totals": {
                "costUsd": round(total_usd, 6),
                "reconciledUsd": round(reconciled_usd, 6),
                "estimatedUsd": round(estimated_usd, 6),
                # 1.0 means every dollar on this invoice is a dollar a provider
                # confirmed. Anything less is the share still resting on our
                # own rate card.
                "reconciledShare": round(reconciled_usd / total_usd, 4) if total_usd > 0 else 0.0,
                "unpricedCalls": unpriced_calls,
                "calls": len(rows),
            },
            "lines": ordered,
        }
    )
