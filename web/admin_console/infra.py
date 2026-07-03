"""Admin Console infrastructure cost routes."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

from fastapi import HTTPException, Query, Request
from fastapi.responses import JSONResponse

from web.admin_console.api import router
from web.admin_console.auth import _require_admin_viewer
from web.admin_console.postgrest import _ensure_team_member, _pgrest_get, _pgrest_rpc


@router.get("/{team_id}/infra-costs")
async def team_infra_costs(
    team_id: str,
    request: Request,
    days: int = Query(30, ge=1, le=365),
) -> JSONResponse:
    """Daily infra cost breakdown for the last N days."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    cutoff = (date.today() - timedelta(days=days)).isoformat()
    try:
        rows = await _pgrest_get(
            "morpheuswire_infra_cost_daily",
            token=viewer["token"],
            params={
                "team_id": f"eq.{team_id}",
                "day": f"gte.{cutoff}",
                "select": "service_kind,day,session_count,total_duration_ms,compute_cost_usd,network_cost_usd,storage_cost_usd,total_cost_usd",
                "order": "day.desc",
            },
        )
    except HTTPException:
        rows = []

    return JSONResponse({"days": days, "daily": rows})


@router.get("/{team_id}/infra-costs/mtd")
async def team_infra_costs_mtd(
    team_id: str,
    request: Request,
) -> JSONResponse:
    """Month-to-date infra cost summary for a team."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    try:
        mtd_rows = await _pgrest_rpc(
            "morpheuswire_team_infra_cost_mtd",
            token=viewer["token"],
            payload={"target_team_id": team_id},
        )
        mtd = mtd_rows[0] if isinstance(mtd_rows, list) and mtd_rows else (mtd_rows or {})
    except HTTPException:
        mtd = {}

    return JSONResponse({
        "month_start": mtd.get("month_start"),
        "session_count": int(mtd.get("session_count") or 0),
        "total_duration_ms": int(mtd.get("total_duration_ms") or 0),
        "compute_cost_usd": float(mtd.get("compute_cost_usd") or 0),
        "network_cost_usd": float(mtd.get("network_cost_usd") or 0),
        "storage_cost_usd": float(mtd.get("storage_cost_usd") or 0),
        "total_cost_usd": float(mtd.get("total_cost_usd") or 0),
    })


@router.get("/{team_id}/infra-costs/sessions")
async def team_infra_sessions(
    team_id: str,
    request: Request,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    service_kind: str | None = Query(None),
) -> JSONResponse:
    """Recent infra cost sessions."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    params: dict[str, Any] = {
        "team_id": f"eq.{team_id}",
        "select": "id,project_id,service_kind,instance_id,region,started_at,ended_at,duration_ms,vcpu_count,memory_gb,compute_cost_usd,network_cost_usd,storage_cost_usd,total_cost_usd,metadata,created_at",
        "order": "started_at.desc",
        "limit": str(limit),
        "offset": str(offset),
    }
    if service_kind:
        params["service_kind"] = f"eq.{service_kind}"
    try:
        rows = await _pgrest_get("morpheuswire_infra_costs", token=viewer["token"], params=params)
    except HTTPException:
        rows = []

    return JSONResponse({"sessions": rows, "limit": limit, "offset": offset})


@router.get("/{team_id}/infra-pricing")
async def team_infra_pricing(
    team_id: str,
    request: Request,
) -> JSONResponse:
    """Current infra pricing rate card."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    try:
        rows = await _pgrest_get(
            "morpheuswire_infra_pricing",
            token=viewer["token"],
            params={
                "select": "provider,resource_kind,rate_usd,region,notes,effective_at",
                "order": "effective_at.desc",
            },
        )
    except HTTPException:
        rows = []

    return JSONResponse({"pricing": rows})

