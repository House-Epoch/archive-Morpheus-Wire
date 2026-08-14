"""Super-admin charge-rate console.

Read and write ``morpheuswire_charge_rates`` and ``morpheuswire_overdraft_floors``.
Creating a draft bills nobody. Activation is the only write that can change a
future bill. ``effective_at`` may not be in the past (never retroactive).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException, Query, Request
from fastapi.responses import JSONResponse

from core.charge_rates import (
    CHARGE_SLOTS,
    OVERDRAFT_TIERS,
    RATE_KINDS,
    ROUNDING,
    code_defaults,
    default_overdraft_floors,
    row_from_record,
)
from web.admin_console.api import router
from web.admin_console.auth import _require_super_admin_viewer
from web.admin_console.postgrest import _pgrest_service_get, _pgrest_write
from web.admin_console.state import logger

_RATES = "morpheuswire_charge_rates"
_AUDIT = "morpheuswire_charge_rate_audit"
_FLOORS = "morpheuswire_overdraft_floors"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _parse_when(raw: str | None) -> datetime:
    if not raw:
        return _now()
    try:
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="invalid_effective_at") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def _require_reason(raw: Any) -> str:
    reason = str(raw or "").strip()
    if not reason:
        raise HTTPException(status_code=400, detail="reason_required")
    return reason


async def _load_rows(*, status: str | None = None, slot: str | None = None) -> list[dict[str, Any]]:
    params: dict[str, Any] = {
        "select": "*",
        "order": "effective_at.desc",
        "limit": "500",
    }
    if status:
        params["status"] = f"eq.{status}"
    if slot:
        params["slot"] = f"eq.{slot}"
    try:
        rows = await _pgrest_service_get(_RATES, params=params)
        return rows if isinstance(rows, list) else []
    except HTTPException as exc:
        logger.warning("charge_rates_read_failed status=%s", exc.status_code)
        return []


async def _load_floors(*, status: str = "active") -> list[dict[str, Any]]:
    try:
        rows = await _pgrest_service_get(
            _FLOORS,
            params={
                "select": "*",
                "status": f"eq.{status}",
                "order": "effective_at.desc",
                "limit": "100",
            },
        )
        return rows if isinstance(rows, list) else []
    except HTTPException as exc:
        logger.warning("overdraft_floors_read_failed status=%s", exc.status_code)
        return []


def _active_by_slot(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for row in rows:
        if str(row.get("status") or "") != "active":
            continue
        if row.get("tier_id"):
            continue
        slot = str(row.get("slot") or "")
        if slot and slot not in out:
            out[slot] = row
    return out


@router.get("/{team_id}/admin/rates")
async def list_charge_rates(
    team_id: str,
    request: Request,
    slot: str | None = Query(default=None),
) -> JSONResponse:
    del team_id
    await _require_super_admin_viewer(request)
    rows = await _load_rows(status="active" if not slot else None, slot=slot)
    live = _active_by_slot(rows)
    defaults = code_defaults()
    catalog = []
    for spec in CHARGE_SLOTS:
        record = live.get(spec["slot"])
        rate = row_from_record(record, source="table") if record else defaults[spec["slot"]]
        catalog.append(
            {
                **spec,
                "rate": {
                    "id": rate.id,
                    "slot": rate.slot,
                    "rateKind": rate.rate_kind,
                    "unit": rate.unit,
                    "usdPerCredit": rate.usd_per_credit,
                    "markup": rate.markup,
                    "creditsPerUnit": rate.credits_per_unit,
                    "minCredits": rate.min_credits,
                    "rounding": rate.rounding,
                    "belowCostAck": rate.below_cost_ack,
                    "status": rate.status,
                    "reason": rate.reason,
                    "source": rate.source,
                    "effectiveAt": (record or {}).get("effective_at"),
                    "createdByEmail": (record or {}).get("created_by_email"),
                },
            }
        )
    floor_rows = await _load_floors()
    floors: dict[str, Any] = {}
    for tier in OVERDRAFT_TIERS:
        match = next((row for row in floor_rows if str(row.get("tier_id") or "") == tier), None)
        floors[tier] = {
            "tierId": tier,
            "floorCredits": float(match["floor_credits"]) if match else default_overdraft_floors()[tier],
            "source": "table" if match else "code",
            "id": (match or {}).get("id") or "",
            "reason": (match or {}).get("reason") or "",
            "effectiveAt": (match or {}).get("effective_at"),
        }
    return JSONResponse(
        {
            "slots": catalog,
            "floors": floors,
            "rateKinds": sorted(RATE_KINDS),
            "rounding": sorted(ROUNDING),
        }
    )


@router.get("/{team_id}/admin/rates/{slot}/history")
async def charge_rate_history(team_id: str, slot: str, request: Request) -> JSONResponse:
    del team_id
    await _require_super_admin_viewer(request)
    rows = await _load_rows(slot=slot)
    return JSONResponse({"slot": slot, "rows": rows})


@router.post("/{team_id}/admin/rates")
async def create_charge_rate(team_id: str, request: Request) -> JSONResponse:
    del team_id
    viewer = await _require_super_admin_viewer(request)
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="invalid_body")
    slot = str(body.get("slot") or "").strip()
    if slot not in {spec["slot"] for spec in CHARGE_SLOTS}:
        raise HTTPException(status_code=400, detail="unknown_slot")
    kind = str(body.get("rateKind") or body.get("rate_kind") or "").strip()
    if kind not in RATE_KINDS:
        raise HTTPException(status_code=400, detail="invalid_rate_kind")
    rounding = str(body.get("rounding") or "ceil").strip()
    if rounding not in ROUNDING:
        raise HTTPException(status_code=400, detail="invalid_rounding")
    reason = _require_reason(body.get("reason"))
    status = str(body.get("status") or "draft").strip()
    if status not in {"draft", "active"}:
        raise HTTPException(status_code=400, detail="invalid_status")
    when = _parse_when(str(body.get("effectiveAt") or body.get("effective_at") or "") or None)
    if status == "active" and when < _now():
        raise HTTPException(status_code=400, detail="effective_at_must_not_be_past")
    below = bool(body.get("belowCostAck") or body.get("below_cost_ack"))
    payload = {
        "slot": slot,
        "tier_id": str(body.get("tierId") or body.get("tier_id") or "").strip() or None,
        "rate_kind": kind,
        "unit": str(body.get("unit") or "job"),
        "usd_per_credit": body.get("usdPerCredit", body.get("usd_per_credit")),
        "markup": body.get("markup"),
        "credits_per_unit": body.get("creditsPerUnit", body.get("credits_per_unit")),
        "min_credits": body.get("minCredits", body.get("min_credits", 1)),
        "rounding": rounding,
        "below_cost_ack": below,
        "status": "draft",
        "effective_at": when.isoformat(),
        "reason": reason,
        "created_by_email": viewer["email"],
    }
    created = await _pgrest_write("POST", _RATES, body=payload)
    row = created[0] if isinstance(created, list) and created else created
    if not isinstance(row, dict):
        raise HTTPException(status_code=502, detail="rate_create_failed")
    await _pgrest_write(
        "POST",
        _AUDIT,
        body={
            "rate_id": row["id"],
            "action": "create",
            "actor_email": viewer["email"],
            "actor_role": viewer["role"],
            "before_json": None,
            "after_json": row,
            "reason": reason,
        },
    )
    if status == "active":
        return await _activate_row(row["id"], viewer, reason=reason, when=when)
    return JSONResponse({"rate": row, "status": "draft"})


@router.post("/{team_id}/admin/rates/{rate_id}/activate")
async def activate_charge_rate(team_id: str, rate_id: str, request: Request) -> JSONResponse:
    del team_id
    viewer = await _require_super_admin_viewer(request)
    body = await request.json() if request.headers.get("content-type", "").startswith("application/json") else {}
    if not isinstance(body, dict):
        body = {}
    reason = _require_reason(body.get("reason") or "activate")
    when = _parse_when(str(body.get("effectiveAt") or "") or None)
    if when < _now():
        raise HTTPException(status_code=400, detail="effective_at_must_not_be_past")
    return await _activate_row(rate_id, viewer, reason=reason, when=when)


async def _activate_row(
    rate_id: str,
    viewer: dict[str, Any],
    *,
    reason: str,
    when: datetime,
) -> JSONResponse:
    existing = await _pgrest_service_get(
        _RATES,
        params={"id": f"eq.{rate_id}", "select": "*", "limit": "1"},
    )
    if not isinstance(existing, list) or not existing:
        raise HTTPException(status_code=404, detail="rate_not_found")
    draft = existing[0]
    slot = str(draft.get("slot") or "")
    tier = draft.get("tier_id")
    live_params: dict[str, Any] = {
        "slot": f"eq.{slot}",
        "status": "eq.active",
        "select": "*",
    }
    if tier:
        live_params["tier_id"] = f"eq.{tier}"
    else:
        live_params["tier_id"] = "is.null"
    live = await _pgrest_service_get(_RATES, params=live_params)
    live_rows = live if isinstance(live, list) else []
    for prior in live_rows:
        if str(prior.get("id") or "") == rate_id:
            continue
        updated = await _pgrest_write(
            "PATCH",
            _RATES,
            params={"id": f"eq.{prior['id']}"},
            body={"status": "superseded"},
        )
        after = updated[0] if isinstance(updated, list) and updated else {"status": "superseded"}
        await _pgrest_write(
            "POST",
            _AUDIT,
            body={
                "rate_id": prior["id"],
                "action": "supersede",
                "actor_email": viewer["email"],
                "actor_role": viewer["role"],
                "before_json": prior,
                "after_json": after,
                "reason": reason,
            },
        )
    activated = await _pgrest_write(
        "PATCH",
        _RATES,
        params={"id": f"eq.{rate_id}"},
        body={"status": "active", "effective_at": when.isoformat()},
    )
    row = activated[0] if isinstance(activated, list) and activated else draft
    await _pgrest_write(
        "POST",
        _AUDIT,
        body={
            "rate_id": rate_id,
            "action": "activate",
            "actor_email": viewer["email"],
            "actor_role": viewer["role"],
            "before_json": draft,
            "after_json": row,
            "reason": reason,
        },
    )
    return JSONResponse({"rate": row, "status": "active"})


@router.post("/{team_id}/admin/rates/floors")
async def set_overdraft_floor(team_id: str, request: Request) -> JSONResponse:
    del team_id
    viewer = await _require_super_admin_viewer(request)
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="invalid_body")
    tier = str(body.get("tierId") or body.get("tier_id") or "").strip()
    if tier not in OVERDRAFT_TIERS:
        raise HTTPException(status_code=400, detail="unknown_tier")
    try:
        floor = float(body.get("floorCredits") if "floorCredits" in body else body.get("floor_credits"))
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=400, detail="invalid_floor") from exc
    if floor < 0:
        raise HTTPException(status_code=400, detail="floor_must_be_non_negative")
    if tier == "trial" and floor != 0:
        raise HTTPException(status_code=400, detail="trial_floor_must_be_zero")
    reason = _require_reason(body.get("reason"))
    when = _parse_when(str(body.get("effectiveAt") or "") or None)
    if when < _now():
        raise HTTPException(status_code=400, detail="effective_at_must_not_be_past")
    live = await _pgrest_service_get(
        _FLOORS,
        params={"tier_id": f"eq.{tier}", "status": "eq.active", "select": "*"},
    )
    for prior in live if isinstance(live, list) else []:
        await _pgrest_write(
            "PATCH",
            _FLOORS,
            params={"id": f"eq.{prior['id']}"},
            body={"status": "superseded"},
        )
    created = await _pgrest_write(
        "POST",
        _FLOORS,
        body={
            "tier_id": tier,
            "floor_credits": floor,
            "status": "active",
            "effective_at": when.isoformat(),
            "reason": reason,
            "created_by_email": viewer["email"],
        },
    )
    row = created[0] if isinstance(created, list) and created else created
    return JSONResponse({"floor": row})


@router.post("/{team_id}/admin/rates/preview")
async def preview_charge_rate(team_id: str, request: Request) -> JSONResponse:
    """Show what the house formula vs a draft would bill for sample USD amounts."""
    del team_id
    await _require_super_admin_viewer(request)
    from core.charge_rates import ChargeRate, credits_for_usd

    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="invalid_body")
    samples = body.get("samplesUsd") or body.get("samples_usd") or [0.034, 0.30, 0.40]
    house = code_defaults()["_default"]
    draft = ChargeRate(
        slot=str(body.get("slot") or "_default"),
        rate_kind=str(body.get("rateKind") or "derived_markup"),
        unit=str(body.get("unit") or "job"),
        usd_per_credit=body.get("usdPerCredit"),
        markup=body.get("markup"),
        credits_per_unit=body.get("creditsPerUnit"),
        min_credits=float(body.get("minCredits") or 1),
        rounding=str(body.get("rounding") or "ceil"),
        below_cost_ack=bool(body.get("belowCostAck")),
        source="preview",
    )
    rows = []
    for raw in samples:
        try:
            usd = float(raw)
        except (TypeError, ValueError):
            continue
        current = credits_for_usd(house, usd)
        proposed = credits_for_usd(draft, usd, house=house)
        rows.append({"usd": usd, "currentCredits": current, "proposedCredits": proposed})
    return JSONResponse({"samples": rows})
