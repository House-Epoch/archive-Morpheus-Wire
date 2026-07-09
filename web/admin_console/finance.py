"""Admin Console finance endpoints — margins and CSV exports.

Implements the Finance section of the admin console redesign plan:
revenue (payment orders), API costs (project usage daily rollups), infra
costs (infra cost daily rollups), computed margins per day, and CSV export
streams for every table.

Endpoints (team-scoped, admin-gated):

- ``GET /{team_id}/admin/finance/margins?from=&to=`` — daily margin series
- ``GET /{team_id}/admin/finance/export?report=&from=&to=`` — CSV download
  (``report`` in ``costs`` | ``revenue`` | ``margins`` | ``usage``)
"""

from __future__ import annotations

import csv
import io
from datetime import date, datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response

from web.admin_console.api import router
from web.admin_console.auth import _require_admin_viewer
from web.admin_console.postgrest import (
    _ensure_team_member,
    _pgrest_service_get,
)
from web.admin_console.state import logger

_EXPORT_REPORTS = {"costs", "revenue", "margins", "usage"}


def _parse_range(
    date_from: str | None,
    date_to: str | None,
    *,
    default_days: int = 30,
) -> tuple[date, date]:
    today = datetime.now(timezone.utc).date()
    try:
        end = date.fromisoformat(date_to) if date_to else today
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="invalid_to_date") from exc
    try:
        start = date.fromisoformat(date_from) if date_from else end - timedelta(days=default_days)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="invalid_from_date") from exc
    if start > end:
        raise HTTPException(status_code=400, detail="from_after_to")
    if (end - start).days > 400:
        raise HTTPException(status_code=400, detail="range_too_wide")
    return start, end


async def _fetch_rows(table: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    try:
        rows = await _pgrest_service_get(table, params=params)
        return rows if isinstance(rows, list) else []
    except HTTPException as exc:
        logger.warning("finance_fetch_failed table=%s status=%s", table, exc.status_code)
        return []


async def _daily_api_costs(start: date, end: date) -> list[dict[str, Any]]:
    return await _fetch_rows(
        "morpheuswire_project_usage_daily",
        params={
            "day": f"gte.{start.isoformat()}",
            "and": f"(day.lte.{end.isoformat()})",
            "select": (
                "project_id,day,jobs_count,failed_jobs_count,total_tokens,"
                "input_tokens,output_tokens,total_cost_usd"
            ),
            "order": "day.asc",
            "limit": "20000",
        },
    )


async def _daily_infra_costs(start: date, end: date) -> list[dict[str, Any]]:
    return await _fetch_rows(
        "morpheuswire_infra_cost_daily",
        params={
            "day": f"gte.{start.isoformat()}",
            "and": f"(day.lte.{end.isoformat()})",
            "select": (
                "service_kind,day,session_count,total_duration_ms,"
                "compute_cost_usd,network_cost_usd,storage_cost_usd,total_cost_usd"
            ),
            "order": "day.asc",
            "limit": "20000",
        },
    )


async def _revenue_orders(start: date, end: date) -> list[dict[str, Any]]:
    """Succeeded payment orders (credit packs + subscription charges)."""
    return await _fetch_rows(
        "morpheuswire_payment_orders",
        params={
            "status": "eq.succeeded",
            "completed_at": f"gte.{start.isoformat()}T00:00:00Z",
            "and": f"(completed_at.lte.{end.isoformat()}T23:59:59Z)",
            "select": (
                "id,user_id,order_type,provider,amount_usd,currency,credits,"
                "credits_granted,status,created_at,completed_at"
            ),
            "order": "completed_at.asc",
            "limit": "20000",
        },
    )


def _day_of(value: Any) -> str:
    return str(value or "")[:10]


def _build_margin_series(
    api_rows: list[dict[str, Any]],
    infra_rows: list[dict[str, Any]],
    revenue_rows: list[dict[str, Any]],
    start: date,
    end: date,
) -> list[dict[str, Any]]:
    api_by_day: dict[str, float] = {}
    for row in api_rows:
        day = _day_of(row.get("day"))
        api_by_day[day] = api_by_day.get(day, 0.0) + float(row.get("total_cost_usd") or 0)

    infra_by_day: dict[str, float] = {}
    for row in infra_rows:
        day = _day_of(row.get("day"))
        infra_by_day[day] = infra_by_day.get(day, 0.0) + float(row.get("total_cost_usd") or 0)

    revenue_by_day: dict[str, float] = {}
    orders_by_day: dict[str, int] = {}
    for row in revenue_rows:
        day = _day_of(row.get("completed_at"))
        revenue_by_day[day] = revenue_by_day.get(day, 0.0) + float(row.get("amount_usd") or 0)
        orders_by_day[day] = orders_by_day.get(day, 0) + 1

    series: list[dict[str, Any]] = []
    cursor = start
    while cursor <= end:
        day = cursor.isoformat()
        revenue = round(revenue_by_day.get(day, 0.0), 4)
        api_cost = round(api_by_day.get(day, 0.0), 4)
        infra_cost = round(infra_by_day.get(day, 0.0), 4)
        margin = round(revenue - api_cost - infra_cost, 4)
        series.append({
            "day": day,
            "revenue_usd": revenue,
            "orders": orders_by_day.get(day, 0),
            "api_cost_usd": api_cost,
            "infra_cost_usd": infra_cost,
            "margin_usd": margin,
            "margin_pct": round((margin / revenue) * 100, 1) if revenue > 0 else None,
        })
        cursor += timedelta(days=1)
    return series


def _series_totals(series: list[dict[str, Any]]) -> dict[str, Any]:
    revenue = round(sum(row["revenue_usd"] for row in series), 4)
    api_cost = round(sum(row["api_cost_usd"] for row in series), 4)
    infra_cost = round(sum(row["infra_cost_usd"] for row in series), 4)
    margin = round(revenue - api_cost - infra_cost, 4)
    return {
        "revenue_usd": revenue,
        "orders": sum(row["orders"] for row in series),
        "api_cost_usd": api_cost,
        "infra_cost_usd": infra_cost,
        "margin_usd": margin,
        "margin_pct": round((margin / revenue) * 100, 1) if revenue > 0 else None,
    }


@router.get("/{team_id}/admin/finance/margins")
async def finance_margins(
    team_id: str,
    request: Request,
    date_from: str | None = Query(None, alias="from"),
    date_to: str | None = Query(None, alias="to"),
) -> JSONResponse:
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])
    start, end = _parse_range(date_from, date_to)

    api_rows = await _daily_api_costs(start, end)
    infra_rows = await _daily_infra_costs(start, end)
    revenue_rows = await _revenue_orders(start, end)
    series = _build_margin_series(api_rows, infra_rows, revenue_rows, start, end)

    # Per-project cost rollup over the same window (margin drill-down).
    per_project: dict[str, dict[str, Any]] = {}
    for row in api_rows:
        pid = str(row.get("project_id") or "unattributed")
        entry = per_project.setdefault(
            pid,
            {"project_id": pid, "jobs_count": 0, "total_tokens": 0, "api_cost_usd": 0.0},
        )
        entry["jobs_count"] += int(row.get("jobs_count") or 0)
        entry["total_tokens"] += int(row.get("total_tokens") or 0)
        entry["api_cost_usd"] += float(row.get("total_cost_usd") or 0)
    projects = sorted(per_project.values(), key=lambda e: e["api_cost_usd"], reverse=True)
    for entry in projects:
        entry["api_cost_usd"] = round(entry["api_cost_usd"], 4)

    return JSONResponse({
        "from": start.isoformat(),
        "to": end.isoformat(),
        "daily": series,
        "totals": _series_totals(series),
        "projects": projects[:100],
        "generated_at": datetime.now(timezone.utc).isoformat(),
    })


def _csv_response(rows: list[list[Any]], header: list[str], filename: str) -> Response:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(header)
    writer.writerows(rows)
    return Response(
        content=buffer.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/{team_id}/admin/finance/export")
async def finance_export_csv(
    team_id: str,
    request: Request,
    report: str = Query(...),
    date_from: str | None = Query(None, alias="from"),
    date_to: str | None = Query(None, alias="to"),
) -> Response:
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])
    report = report.strip().lower()
    if report not in _EXPORT_REPORTS:
        raise HTTPException(status_code=400, detail="unknown_report")
    start, end = _parse_range(date_from, date_to, default_days=90)
    stamp = f"{start.isoformat()}_{end.isoformat()}"

    if report == "costs":
        api_rows = await _daily_api_costs(start, end)
        infra_rows = await _daily_infra_costs(start, end)
        rows: list[list[Any]] = [
            [
                _day_of(r.get("day")), "api", str(r.get("project_id") or ""),
                int(r.get("jobs_count") or 0), int(r.get("total_tokens") or 0),
                "", round(float(r.get("total_cost_usd") or 0), 6),
            ]
            for r in api_rows
        ] + [
            [
                _day_of(r.get("day")), "infra", "",
                int(r.get("session_count") or 0), "",
                str(r.get("service_kind") or ""),
                round(float(r.get("total_cost_usd") or 0), 6),
            ]
            for r in infra_rows
        ]
        rows.sort(key=lambda row: (row[0], row[1]))
        return _csv_response(
            rows,
            ["day", "cost_kind", "project_id", "jobs_or_sessions", "total_tokens", "service_kind", "cost_usd"],
            f"finance-costs-{stamp}.csv",
        )

    if report == "revenue":
        revenue_rows = await _revenue_orders(start, end)
        return _csv_response(
            [
                [
                    _day_of(r.get("completed_at")), str(r.get("id") or ""),
                    str(r.get("order_type") or ""), str(r.get("provider") or ""),
                    round(float(r.get("amount_usd") or 0), 2),
                    str(r.get("currency") or "usd"),
                    float(r.get("credits") or 0),
                    float(r.get("credits_granted") or 0),
                    str(r.get("user_id") or ""),
                ]
                for r in revenue_rows
            ],
            ["day", "order_id", "order_type", "provider", "amount_usd", "currency", "credits", "credits_granted", "user_id"],
            f"finance-revenue-{stamp}.csv",
        )

    if report == "margins":
        api_rows = await _daily_api_costs(start, end)
        infra_rows = await _daily_infra_costs(start, end)
        revenue_rows = await _revenue_orders(start, end)
        series = _build_margin_series(api_rows, infra_rows, revenue_rows, start, end)
        return _csv_response(
            [
                [
                    r["day"], r["revenue_usd"], r["orders"], r["api_cost_usd"],
                    r["infra_cost_usd"], r["margin_usd"],
                    r["margin_pct"] if r["margin_pct"] is not None else "",
                ]
                for r in series
            ],
            ["day", "revenue_usd", "orders", "api_cost_usd", "infra_cost_usd", "margin_usd", "margin_pct"],
            f"finance-margins-{stamp}.csv",
        )

    # report == "usage": per-project usage over the window
    api_rows = await _daily_api_costs(start, end)
    per_project: dict[str, dict[str, Any]] = {}
    for row in api_rows:
        pid = str(row.get("project_id") or "unattributed")
        entry = per_project.setdefault(
            pid,
            {
                "project_id": pid, "jobs_count": 0, "failed_jobs_count": 0,
                "total_tokens": 0, "input_tokens": 0, "output_tokens": 0,
                "api_cost_usd": 0.0,
            },
        )
        entry["jobs_count"] += int(row.get("jobs_count") or 0)
        entry["failed_jobs_count"] += int(row.get("failed_jobs_count") or 0)
        entry["total_tokens"] += int(row.get("total_tokens") or 0)
        entry["input_tokens"] += int(row.get("input_tokens") or 0)
        entry["output_tokens"] += int(row.get("output_tokens") or 0)
        entry["api_cost_usd"] += float(row.get("total_cost_usd") or 0)
    projects = sorted(per_project.values(), key=lambda e: e["api_cost_usd"], reverse=True)
    return _csv_response(
        [
            [
                p["project_id"], p["jobs_count"], p["failed_jobs_count"],
                p["total_tokens"], p["input_tokens"], p["output_tokens"],
                round(p["api_cost_usd"], 6),
            ]
            for p in projects
        ],
        ["project_id", "jobs_count", "failed_jobs_count", "total_tokens", "input_tokens", "output_tokens", "api_cost_usd"],
        f"finance-usage-{stamp}.csv",
    )
