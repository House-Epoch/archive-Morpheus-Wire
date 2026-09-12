"""Admin Console read API — dashboards, usage, quotas, alerts.

Mounted into `web_gateway.py` as an APIRouter. Every endpoint authenticates
via the same `bearer_token_from_request` helper that the gateway already
uses for /api/projects/* so sessions are consistent.

Route overview:

- GET  /api/team/teams                          — list teams the viewer belongs to
- GET  /api/team/{team_id}/overview             — MTD usage + quota snapshot
- GET  /api/team/{team_id}/jobs                 — paginated recent usage jobs
- GET  /api/team/{team_id}/tokens               — per-model token / cost breakdown
- GET  /api/team/{team_id}/trends               — daily rollup for last N days
- GET  /api/team/{team_id}/quota                — resolved effective quota + features
- GET  /api/team/{team_id}/alerts               — open alerts
- POST /api/team/{team_id}/alerts/{id}/ack      — acknowledge an alert (admin)
- GET  /api/team/{team_id}/pricing              — current model pricing (for UI labels)
- GET  /api/team/{team_id}/export.csv           — CSV export (tier-gated)

All reads go through Supabase PostgREST using the authenticated user's JWT,
so Row-Level Security on the morpheuswire_* tables enforces scoping. The
gateway never trusts path params directly — RLS is the authoritative gate.
"""

from __future__ import annotations

import asyncio
import csv
import io
import mimetypes
import os
import sys
import time
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import Any
from urllib.parse import quote

import httpx
from pathlib import Path
from fastapi import HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response

from core.project_paths import default_projects_root
from web.admin_console_mechanics import build_mechanical_breakdown, resolve_local_project_dir

from web.admin_console.api import admin_router, router
from web.admin_console.auth import (
    _assert_member_grant_write_allowed,
    _fetch_viewer,
    _require_admin_viewer,
    _require_trial_invite_viewer,
    _viewer_is_super_admin,
)
from web.admin_console.content import (
    _hash_trial_invite_token,
    _new_trial_invite_token,
    _plain_text,
    _trial_invite_url,
)
from web.admin_console.diagnostics import (
    build_diagnostic_context,
    diagnostic_link_url,
    error_signature,
    hash_diagnostic_token,
    new_diagnostic_token,
)
from web.admin_console.postgrest import (
    _auth_headers,
    _ensure_team_member,
    _pgrest_get,
    _pgrest_rpc,
    _pgrest_service_get,
    _pgrest_write,
    _service_headers,
    _service_role_config,
    _supabase_config,
)
from web.admin_console.state import (
    APP_DIR,
    _SNAPSHOT_TTL_SECONDS,
    _VALID_GRANT_ROLES,
    _VALID_PERMISSIONS,
    _snapshot_cache,
    logger,
)
from web.admin_console.structural_health import summarize_structural_health


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------

@router.get("/teams")
async def list_teams(request: Request) -> JSONResponse:
    viewer = await _fetch_viewer(request)
    params: dict[str, Any] = {
        "select": "id,slug,name,tier,owner_user_id,billing_email,created_at,updated_at",
        "order": "created_at.asc",
    }
    # Admin Console is an internal Morpheus Wire ops tool. Staff roles need
    # the operating-org id even when they are not the owner row.
    from web.gateway_app import normalize_email, SUPER_ADMIN_EMAILS, fetch_access_grants, ROLE_PRIORITY
    email = normalize_email(str(viewer["user"].get("email") or ""))
    is_admin = email in SUPER_ADMIN_EMAILS
    if not is_admin:
        grants = await fetch_access_grants(email)
        role = grants[0].get("role", "locked") if grants else "locked"
        is_admin = ROLE_PRIORITY.get(role, 0) >= ROLE_PRIORITY.get("promoter", 6)
    if not is_admin:
        params["owner_user_id"] = f"eq.{viewer['user_id']}"
    rows = await _pgrest_service_get("morpheuswire_teams", params=params)
    if viewer.get("role") == "promoter":
        rows = [{**row, "billing_email": None} for row in rows]
    return JSONResponse({"teams": rows})


@router.post("/teams")
async def create_team(request: Request) -> JSONResponse:
    """Create a team for the current viewer.

    Uses the service-role client (not the viewer's JWT) because:
      - inserts on morpheuswire_teams are gated to service_role by the RLS
        policies added in 20260421220000_admin_console_usage.sql;
      - we need to atomically insert the ownership membership row so the
        creator immediately passes `is_morpheuswire_team_member` on the next
        request.
    """
    viewer = await _require_admin_viewer(request)
    try:
        body = await request.json()
    except Exception:  # noqa: bare-except-ok
        body = {}
    name = str((body or {}).get("name") or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="team_name_required")
    slug_raw = str((body or {}).get("slug") or name).strip().lower()
    import re as _re
    slug = _re.sub(r"[^a-z0-9]+", "-", slug_raw).strip("-") or f"team-{viewer['user_id'][:8]}"
    tier = str((body or {}).get("tier") or "trial").strip().lower()
    if tier not in {"trial", "payg", "starter", "creator", "pro", "team", "enterprise"}:
        tier = "trial"
    billing_email = str((body or {}).get("billing_email") or "").strip() or None

    from persistence import get_teams_persistence
    from persistence.teams import TeamSlugTakenError
    persistence = get_teams_persistence()
    if persistence is None:
        raise HTTPException(status_code=503, detail="persistence_unavailable")
    try:
        team = await persistence.create_team(
            owner_user_id=viewer["user_id"],
            name=name,
            slug=slug,
            tier=tier,
            billing_email=billing_email,
        )
    except TeamSlugTakenError as exc:
        # Never a takeover: the slug belongs to another team (audit D-6).
        raise HTTPException(status_code=409, detail=f"team_slug_taken: {exc}")
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=f"team_create_failed: {exc}")
    if not team or not team.get("id"):
        raise HTTPException(status_code=500, detail="team_create_returned_no_rows")

    return JSONResponse({"team": team}, status_code=201)


@router.post("/{team_id}/projects/{project_id}/attach")
async def attach_project_to_team(team_id: str, project_id: str, request: Request) -> JSONResponse:
    """Link an existing project to this team. Admin-only via RLS."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    from persistence import get_teams_persistence
    persistence = get_teams_persistence()
    if persistence is None:
        raise HTTPException(status_code=503, detail="persistence_unavailable")

    try:
        project = await persistence.attach_project_to_team(team_id=team_id, project_id=project_id)
    except RuntimeError as exc:
        raise HTTPException(status_code=400, detail=f"attach_failed: {exc}")
    if not project:
        raise HTTPException(status_code=404, detail="project_not_found")
    return JSONResponse({"project": project})


@router.get("/{team_id}/overview")
async def team_overview(team_id: str, request: Request) -> JSONResponse:
    viewer = await _require_admin_viewer(request)
    team = await _ensure_team_member(team_id, viewer["token"])

    mtd_rows = await _pgrest_rpc(
        "morpheuswire_team_usage_mtd",
        token=viewer["token"],
        payload={"target_team_id": team_id},
    )
    mtd = mtd_rows[0] if isinstance(mtd_rows, list) and mtd_rows else (mtd_rows or {})

    quota_rows = await _pgrest_rpc(
        "resolve_morpheuswire_team_quota",
        token=viewer["token"],
        payload={"target_team_id": team_id},
    )
    quota = quota_rows[0] if isinstance(quota_rows, list) and quota_rows else (quota_rows or {})

    open_alerts = await _pgrest_get(
        "morpheuswire_usage_alerts",
        token=viewer["token"],
        params={
            "team_id": f"eq.{team_id}",
            "acknowledged_at": "is.null",
            "select": "id,alert_kind,severity,percent_used,message,created_at",
            "order": "created_at.desc",
            "limit": "20",
        },
    )

    def _pct(used: float | int | None, limit: float | int | None) -> float | None:
        if not limit or limit == 0:
            return None
        try:
            return round((float(used or 0) / float(limit)) * 100.0, 2)
        except (TypeError, ValueError):
            return None

    jobs_used = int(mtd.get("jobs_count") or 0)
    tokens_used = int(mtd.get("total_tokens") or 0)
    cost_used = float(mtd.get("total_cost_usd") or 0)
    jobs_limit = quota.get("jobs_limit_monthly")
    tokens_limit = quota.get("tokens_limit_monthly")
    cost_limit = quota.get("cost_limit_monthly_usd")

    return JSONResponse({
        "team": team,
        "tier": quota.get("tier") or team.get("tier") or "trial",
        "month_to_date": {
            "month_start": mtd.get("month_start"),
            "jobs_count": jobs_used,
            "failed_count": int(mtd.get("failed_count") or 0),
            "total_tokens": tokens_used,
            "total_cost_usd": cost_used,
            "projects_active": int(mtd.get("projects_active") or 0),
        },
        "quota": {
            "jobs_limit_monthly": jobs_limit,
            "tokens_limit_monthly": tokens_limit,
            "cost_limit_monthly_usd": cost_limit,
            "alert_threshold_percent": quota.get("alert_threshold_percent"),
            "feature_flags": quota.get("feature_flags") or {},
        },
        "utilization_percent": {
            "jobs": _pct(jobs_used, jobs_limit),
            "tokens": _pct(tokens_used, tokens_limit),
            "cost": _pct(cost_used, cost_limit),
        },
        "open_alerts": open_alerts,
    })


@router.get("/{team_id}/jobs")
async def team_jobs(
    team_id: str,
    request: Request,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    status: str | None = Query(None),
    project_id: str | None = Query(None),
    job_type: str | None = Query(None),
) -> JSONResponse:
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    params: dict[str, Any] = {
        "team_id": f"eq.{team_id}",
        "select": "id,project_id,pipeline_job_id,job_type,phase,frame_id,asset_id,handler,status,started_at,completed_at,duration_ms,estimated_cost_usd,metadata,created_at,run_id",
        "order": "created_at.desc",
        "limit": str(limit),
        "offset": str(offset),
    }
    if status:
        params["status"] = f"eq.{status}"
    if project_id:
        params["project_id"] = f"eq.{project_id}"
    if job_type:
        params["job_type"] = f"eq.{job_type}"
    rows = await _pgrest_get("morpheuswire_usage_jobs", token=viewer["token"], params=params)

    # Overlay real per-call cost + charge class so the admin jobs table can
    # show billable vs platform-loss (error-recovery redo) spend.
    job_cost = await _job_cost_overlay(rows)
    enriched: list[dict[str, Any]] = []
    billable_total = 0.0
    platform_loss_total = 0.0
    for row in rows:
        item = dict(row)
        jid = str(item.get("id") or "")
        cost = float(job_cost.get(jid, 0.0) or 0.0)
        item["estimated_cost_usd"] = round(cost, 6)
        cost_class = _usage_job_cost_class(item)
        item["cost_class"] = cost_class
        if cost_class == "billable":
            billable_total += cost
        elif cost_class == "platform_loss":
            platform_loss_total += cost
        enriched.append(item)

    return JSONResponse({
        "jobs": enriched,
        "limit": limit,
        "offset": offset,
        "totals": {
            "billable_usd": round(billable_total, 6),
            "platform_loss_usd": round(platform_loss_total, 6),
            "api_cost_usd": round(billable_total + platform_loss_total, 6),
        },
    })


@router.get("/{team_id}/tokens")
async def team_tokens(
    team_id: str,
    request: Request,
    days: int = Query(30, ge=1, le=365),
) -> JSONResponse:
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    since_dt = datetime.now(timezone.utc) - timedelta(days=days)
    params = {
        "team_id": f"eq.{team_id}",
        "created_at": f"gte.{since_dt.isoformat()}",
        # `metadata` joined into the select so we can split per-model
        # spend by resolution tier (1K vs 2K vs 4K) — the resolution
        # is stamped into metadata at write time by handlers/base.py
        # _track_replicate_cost.
        "select": "provider,model,request_kind,input_tokens,output_tokens,reasoning_tokens,cached_input_tokens,canonical_cost_usd,canonical_cost_source,estimated_cost_usd,metadata",
        "order": "created_at.desc",
        "limit": "5000",
    }
    rows = await _pgrest_get("morpheuswire_token_usage", token=viewer["token"], params=params)

    breakdown: dict[tuple[str, str], dict[str, Any]] = {}
    for row in rows:
        key = (str(row.get("provider") or "unknown"), str(row.get("model") or "unknown"))
        entry = breakdown.setdefault(
            key,
            {
                "provider": key[0],
                "model": key[1],
                "request_count": 0,
                "input_tokens": 0,
                "output_tokens": 0,
                "reasoning_tokens": 0,
                "cached_tokens": 0,
                "estimated_cost_usd": 0.0,
                # Resolution-tier mix lives here so the Studio can
                # render a "1K · 2K · 4K" breakdown per model card.
                "by_resolution": {},
            },
        )
        entry["request_count"] += 1
        entry["input_tokens"] += int(row.get("input_tokens") or 0)
        entry["output_tokens"] += int(row.get("output_tokens") or 0)
        entry["reasoning_tokens"] += int(row.get("reasoning_tokens") or 0)
        entry["cached_tokens"] += int(row.get("cached_input_tokens") or 0)
        canonical = row.get("canonical_cost_usd")
        cost = float(canonical if canonical is not None else row.get("estimated_cost_usd") or 0)
        entry["estimated_cost_usd"] += cost

        meta = row.get("metadata") or {}
        if isinstance(meta, dict):
            resolution = str(meta.get("resolution") or "").upper().strip()
            if resolution:
                slot = entry["by_resolution"].setdefault(
                    resolution,
                    {"requests": 0, "cost_usd": 0.0},
                )
                slot["requests"] += 1
                slot["cost_usd"] += cost

    items = sorted(
        breakdown.values(),
        key=lambda entry: entry["estimated_cost_usd"],
        reverse=True,
    )
    for item in items:
        item["estimated_cost_usd"] = round(item["estimated_cost_usd"], 4)
        for slot in (item.get("by_resolution") or {}).values():
            slot["cost_usd"] = round(slot["cost_usd"], 4)
    return JSONResponse({"days": days, "breakdown": items})


@router.get("/{team_id}/trends")
async def team_trends(
    team_id: str,
    request: Request,
    days: int = Query(30, ge=1, le=365),
) -> JSONResponse:
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    since = (datetime.now(timezone.utc) - timedelta(days=days)).date().isoformat()
    rows = await _pgrest_get(
        "morpheuswire_project_usage_daily",
        token=viewer["token"],
        params={
            "team_id": f"eq.{team_id}",
            "day": f"gte.{since}",
            "select": "project_id,day,jobs_count,failed_jobs_count,total_tokens,input_tokens,output_tokens,reasoning_tokens,cached_tokens,total_cost_usd",
            "order": "day.asc",
        },
    )

    daily: dict[str, dict[str, Any]] = {}
    projects: dict[str, dict[str, Any]] = {}
    for row in rows:
        day_key = str(row.get("day") or "")
        entry = daily.setdefault(
            day_key,
            {
                "day": day_key,
                "jobs_count": 0,
                "failed_jobs_count": 0,
                "total_tokens": 0,
                "input_tokens": 0,
                "output_tokens": 0,
                "reasoning_tokens": 0,
                "cached_tokens": 0,
                "total_cost_usd": 0.0,
            },
        )
        entry["jobs_count"] += int(row.get("jobs_count") or 0)
        entry["failed_jobs_count"] += int(row.get("failed_jobs_count") or 0)
        entry["total_tokens"] += int(row.get("total_tokens") or 0)
        entry["input_tokens"] += int(row.get("input_tokens") or 0)
        entry["output_tokens"] += int(row.get("output_tokens") or 0)
        entry["reasoning_tokens"] += int(row.get("reasoning_tokens") or 0)
        entry["cached_tokens"] += int(row.get("cached_tokens") or 0)
        entry["total_cost_usd"] += float(row.get("total_cost_usd") or 0)

        pid = str(row.get("project_id") or "")
        p_entry = projects.setdefault(
            pid,
            {
                "project_id": pid,
                "jobs_count": 0,
                "total_tokens": 0,
                "total_cost_usd": 0.0,
            },
        )
        p_entry["jobs_count"] += int(row.get("jobs_count") or 0)
        p_entry["total_tokens"] += int(row.get("total_tokens") or 0)
        p_entry["total_cost_usd"] += float(row.get("total_cost_usd") or 0)

    daily_series = sorted(daily.values(), key=lambda e: e["day"])
    for entry in daily_series:
        entry["total_cost_usd"] = round(entry["total_cost_usd"], 4)
    project_list = sorted(
        projects.values(),
        key=lambda entry: entry["total_cost_usd"],
        reverse=True,
    )
    for entry in project_list:
        entry["total_cost_usd"] = round(entry["total_cost_usd"], 4)

    return JSONResponse({"days": days, "daily": daily_series, "projects": project_list})


@router.get("/{team_id}/quota")
async def team_quota(team_id: str, request: Request) -> JSONResponse:
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])
    rows = await _pgrest_rpc(
        "resolve_morpheuswire_team_quota",
        token=viewer["token"],
        payload={"target_team_id": team_id},
    )
    quota = rows[0] if isinstance(rows, list) and rows else (rows or {})
    return JSONResponse({"quota": quota})


@router.get("/{team_id}/alerts")
async def team_alerts(
    team_id: str,
    request: Request,
    include_acknowledged: bool = Query(False),
    limit: int = Query(100, ge=1, le=500),
) -> JSONResponse:
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])
    params: dict[str, Any] = {
        "team_id": f"eq.{team_id}",
        "select": "id,project_id,alert_kind,severity,percent_used,message,details,acknowledged_at,acknowledged_by,created_at",
        "order": "created_at.desc",
        "limit": str(limit),
    }
    if not include_acknowledged:
        params["acknowledged_at"] = "is.null"
    rows = await _pgrest_get("morpheuswire_usage_alerts", token=viewer["token"], params=params)
    return JSONResponse({"alerts": rows})


@router.post("/{team_id}/alerts/{alert_id}/ack")
async def ack_alert(team_id: str, alert_id: str, request: Request) -> JSONResponse:
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])
    url_base, _ = _supabase_config()
    headers = {
        **_auth_headers(viewer["token"]),
        "Content-Type": "application/json",
        "Prefer": "return=representation",
    }
    payload = {
        "acknowledged_at": datetime.now(timezone.utc).isoformat(),
        "acknowledged_by": viewer["user_id"] or None,
    }
    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.patch(
            f"{url_base}/rest/v1/morpheuswire_usage_alerts",
            params={"id": f"eq.{alert_id}", "team_id": f"eq.{team_id}"},
            headers=headers,
            json=payload,
        )
    if response.status_code >= 400:
        raise HTTPException(status_code=response.status_code, detail="alert_ack_failed")
    rows = response.json()
    if not rows:
        raise HTTPException(status_code=404, detail="alert_not_found")
    return JSONResponse({"alert": rows[0]})


@router.get("/{team_id}/pricing")
async def team_pricing(team_id: str, request: Request) -> JSONResponse:
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])
    rows = await _pgrest_get(
        "morpheuswire_model_pricing",
        token=viewer["token"],
        params={
            "select": "provider,model,input_per_1m_usd,output_per_1m_usd,reasoning_per_1m_usd,cached_input_per_1m_usd,per_call_usd,unit,notes,effective_at",
            "order": "provider.asc,model.asc,effective_at.desc",
        },
    )
    # Dedup to current effective row per (provider, model).
    latest: dict[tuple[str, str], dict[str, Any]] = {}
    for row in rows:
        key = (str(row.get("provider") or ""), str(row.get("model") or ""))
        if key not in latest:
            latest[key] = row
    return JSONResponse({"pricing": list(latest.values())})


@router.get("/{team_id}/export.csv")
async def team_export_csv(
    team_id: str,
    request: Request,
    days: int = Query(30, ge=1, le=365),
) -> Response:
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    # Tier gate: only Team + Enterprise can export.
    quota_rows = await _pgrest_rpc(
        "resolve_morpheuswire_team_quota",
        token=viewer["token"],
        payload={"target_team_id": team_id},
    )
    quota = quota_rows[0] if isinstance(quota_rows, list) and quota_rows else (quota_rows or {})
    feature_flags = quota.get("feature_flags") or {}
    if not feature_flags.get("can_export_csv"):
        raise HTTPException(status_code=403, detail="export_not_in_tier")

    since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    jobs = await _pgrest_get(
        "morpheuswire_usage_jobs",
        token=viewer["token"],
        params={
            "team_id": f"eq.{team_id}",
            "created_at": f"gte.{since}",
            "select": "id,project_id,job_type,phase,handler,status,started_at,completed_at,duration_ms,estimated_cost_usd,frame_id,asset_id,run_id",
            "order": "created_at.desc",
            "limit": "50000",
        },
    )

    # usage_jobs.estimated_cost_usd is always 0; overlay real per-job cost from
    # token_usage children so the exported cost column reflects actual spend.
    csv_job_cost = _cost_by_job(
        await _token_cost_rows_for_jobs([str(r.get("id")) for r in jobs if r.get("id")])
    )

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow([
        "id", "project_id", "job_type", "phase", "handler", "status", "cost_class",
        "started_at", "completed_at", "duration_ms", "estimated_cost_usd",
        "frame_id", "asset_id", "run_id",
    ])
    for row in jobs:
        cost = round(csv_job_cost.get(str(row.get("id")), 0.0), 6)
        writer.writerow([
            row.get("id", ""),
            row.get("project_id", ""),
            row.get("job_type", ""),
            row.get("phase", ""),
            row.get("handler", ""),
            row.get("status", ""),
            _usage_job_cost_class(row),
            row.get("started_at", ""),
            row.get("completed_at", ""),
            row.get("duration_ms", ""),
            cost,
            row.get("frame_id", ""),
            row.get("asset_id", ""),
            row.get("run_id", ""),
        ])
    body = buffer.getvalue()
    filename = f"team-{team_id}-usage-{date.today().isoformat()}.csv"
    return Response(
        content=body,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ---------------------------------------------------------------------------
# Pipeline Reports
# ---------------------------------------------------------------------------

@router.get("/{team_id}/reports")
async def team_pipeline_reports(
    team_id: str,
    request: Request,
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
) -> JSONResponse:
    """List generated pipeline audit reports for projects belonging to this team."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    # Fetch reports scoped to this team's projects via RLS. The pipeline
    # reports table is optional (not every deployment has it migrated)
    # so a missing-table or RLS denial degrades to an empty list rather
    # than 4xx-ing the whole Reports tab.
    try:
        reports = await _pgrest_get(
            "morpheuswire_pipeline_reports",
            token=viewer["token"],
            params={
                "select": (
                    "id,project_id,job_key,phase_completed,report_path,report_kind,"
                    "findings_summary,storage_bucket,storage_object_path,pdf_size_bytes,uploaded_at,created_at"
                ),
                "order": "created_at.desc",
                "limit": str(limit),
                "offset": str(offset),
            },
        )
    except Exception as exc:
        logger.warning("team_pipeline_reports_list_failed: %s", exc)
        reports = []

    # Enrich with project titles from morpheuswire_projects (also RLS-gated).
    # The schema uses `name` as the human-readable title (no `title`
    # column). Querying for `title` returns PostgREST 42703 → 400 to the
    # client. Wrap the lookup in try/except so a schema drift on the
    # title column never breaks the whole reports tab — operator still
    # sees the report rows with project_id as the fallback display name.
    project_ids = list({r["project_id"] for r in reports if r.get("project_id")})
    project_map: dict[str, str] = {}
    if project_ids:
        try:
            id_filter = "in.(" + ",".join(project_ids) + ")"
            projects = await _pgrest_get(
                "morpheuswire_projects",
                token=viewer["token"],
                params={
                    "id": id_filter,
                    "select": "id,name",
                },
            )
            project_map = {p["id"]: (p.get("name") or p["id"]) for p in projects}
        except Exception as exc:
            logger.warning("team_pipeline_reports_title_lookup_failed: %s", exc)
            project_map = {pid: pid for pid in project_ids}

    enriched = []
    projects_root = Path(os.getenv("MORPHEUSWIRE_PROJECTS_ROOT") or default_projects_root()).resolve()
    project_context_cache: dict[str, dict[str, Any]] = {}
    for r in reports:
        storage_available = bool(r.get("storage_bucket") and r.get("storage_object_path"))
        artifact_content_type = _report_artifact_content_type(
            str(r.get("report_path") or ""),
            report_kind=str(r.get("report_kind") or ""),
        )
        is_pdf = artifact_content_type == "application/pdf"
        local_artifact_available = False
        local_pdf_available = False
        if not storage_available:
            project_id = str(r.get("project_id") or "")
            if project_id not in project_context_cache:
                project_context_cache[project_id] = await _pipeline_report_project_context(project_id)
            local_artifact, _ = _resolve_pipeline_report_local_artifact(
                project_context_cache[project_id],
                str(r.get("report_path") or ""),
                projects_root=projects_root,
            )
            local_artifact_available = bool(local_artifact and local_artifact.exists() and local_artifact.is_file())
            local_pdf_available = bool(is_pdf and local_artifact_available)
        enriched.append({
            "id": r.get("id"),
            "project_id": r.get("project_id"),
            "project_title": project_map.get(r.get("project_id", ""), r.get("project_id", "")),
            "job_key": r.get("job_key"),
            "phase_completed": r.get("phase_completed"),
            "report_path": r.get("report_path"),
            "report_kind": r.get("report_kind"),
            "findings_summary": r.get("findings_summary") or {},
            "storage_bucket": r.get("storage_bucket"),
            "storage_object_path": r.get("storage_object_path"),
            "pdf_size_bytes": r.get("pdf_size_bytes"),
            "uploaded_at": r.get("uploaded_at"),
            "artifact_content_type": artifact_content_type,
            "artifact_available": storage_available or local_artifact_available,
            "local_artifact_available": local_artifact_available,
            "local_pdf_available": local_pdf_available,
            "pdf_available": is_pdf and (storage_available or local_pdf_available),
            "created_at": r.get("created_at"),
        })

    return JSONResponse({"reports": enriched, "limit": limit, "offset": offset})


@router.get("/{team_id}/operations/snapshot")
async def team_operations_snapshot(
    team_id: str,
    request: Request,
    since: str | None = Query(None, description="ISO timestamp — only return rows updated/created after this time"),
    limit_jobs: int = Query(50, ge=1, le=200),
    limit_events: int = Query(100, ge=1, le=500),
) -> JSONResponse:
    """Batched operations snapshot for the Admin Console.

    Returns all projects, recent jobs, recent events, and summary stats in a
    single round-trip. Cached for 3 s in-process to keep polling lightweight.
    """
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    cache_key = f"{team_id}:{since or 'all'}:{limit_jobs}:{limit_events}"
    now = time.monotonic()
    cached_at, payload = _snapshot_cache.get(cache_key, (0, None))
    if now - cached_at < _SNAPSHOT_TTL_SECONDS and payload is not None:
        return JSONResponse({"snapshot": payload, "cached": True})

    # 1. Canonical platform registry. The Pipeline registry and Studio both use
    # user_projects; reading the legacy morpheuswire_projects mirror here made
    # Overview disagree with Pipeline (140 vs 154 live on 2026-08-31). This is
    # an admin-only endpoint, so use the same service-scoped source as the
    # all-projects operator view.
    projects = await _pgrest_service_get(
        "user_projects",
        params={
            "select": "id,name,status,created_at,updated_at",
            "order": "updated_at.desc",
            "limit": "2000",
        },
    )
    project_ids = [p["id"] for p in projects if p.get("id")]

    # 2. Recent jobs for those projects (delta-aware)
    recent_jobs: list[dict[str, Any]] = []
    if project_ids:
        id_filter = "in.(" + ",".join(project_ids) + ")"
        job_params: dict[str, str] = {
            "project_id": id_filter,
            "select": "id,project_id,job_key,status,target_phase,active_phase,progress,message,worker_name,created_at,started_at,completed_at,updated_at",
            "order": "updated_at.desc",
            "limit": str(limit_jobs),
        }
        if since:
            job_params["updated_at"] = f"gt.{since}"
        try:
            recent_jobs = await _pgrest_get(
                "morpheuswire_pipeline_jobs",
                token=viewer["token"],
                params=job_params,
            )
        except HTTPException:
            recent_jobs = []

    # 3. Recent events for those projects (delta-aware)
    recent_events: list[dict[str, Any]] = []
    if project_ids:
        event_params: dict[str, str] = {
            "project_id": id_filter,
            "select": (
                "id,project_id,job_key,event,level,phase,message,error_type,details,"
                "created_at,resolved_at,resolved_by,resolution_note,repeat_count,last_seen_at"
            ),
            "order": "created_at.desc",
            "limit": str(limit_events),
        }
        if since:
            event_params["created_at"] = f"gt.{since}"
        try:
            recent_events = await _pgrest_get(
                "morpheuswire_pipeline_events",
                token=viewer["token"],
                params=event_params,
            )
        except HTTPException:
            recent_events = []

    # 4. Summary stats must not be derived from the display-limited recent list.
    # A limit of 25 made active jobs disappear whenever newer terminal rows
    # displaced them. Fetch the small status-only frontier independently.
    summary_jobs: list[dict[str, Any]] = []
    if project_ids:
        try:
            summary_jobs = await _pgrest_service_get(
                "morpheuswire_pipeline_jobs",
                params={
                    "status": "in.(running,queued,error)",
                    "select": "id,project_id,status",
                    "limit": "5000",
                },
            )
        except HTTPException:
            summary_jobs = []
    active_jobs = sum(1 for j in summary_jobs if j.get("status") == "running")
    queued_jobs = sum(1 for j in summary_jobs if j.get("status") == "queued")
    error_jobs = sum(1 for j in summary_jobs if j.get("status") == "error")
    total_projects = len(projects)

    # 5. Job stats per project (lightweight aggregation)
    job_stats: dict[str, dict[str, int]] = {}
    for pid in project_ids:
        pid_jobs = [j for j in summary_jobs if j.get("project_id") == pid]
        job_stats[pid] = {
            "total": len(pid_jobs),
            "running": sum(1 for j in pid_jobs if j.get("status") == "running"),
            "queued": sum(1 for j in pid_jobs if j.get("status") == "queued"),
            "complete": sum(1 for j in pid_jobs if j.get("status") == "complete"),
            "error": sum(1 for j in pid_jobs if j.get("status") == "error"),
        }

    # 6. Last error timestamp per project
    last_error_at: dict[str, str | None] = {}
    for pid in project_ids:
        pid_errors = [e for e in recent_events if e.get("project_id") == pid and e.get("level") == "error"]
        last_error_at[pid] = pid_errors[0]["created_at"] if pid_errors else None

    snapshot = {
        "projects": [
            {
                "id": p["id"],
                "name": p.get("name") or p["id"],
                "status": p.get("status", "draft"),
                "created_at": p.get("created_at"),
                "updated_at": p.get("updated_at"),
                "job_stats": job_stats.get(p["id"], {"total": 0, "running": 0, "queued": 0, "complete": 0, "error": 0}),
                "last_error_at": last_error_at.get(p["id"]),
            }
            for p in projects
        ],
        "recent_jobs": [
            {
                "id": j["id"],
                "project_id": j.get("project_id"),
                "job_key": j.get("job_key"),
                "status": j.get("status"),
                "target_phase": j.get("target_phase"),
                "active_phase": j.get("active_phase"),
                "progress": j.get("progress", 0),
                "message": j.get("message", ""),
                "worker_name": j.get("worker_name"),
                "created_at": j.get("created_at"),
                "started_at": j.get("started_at"),
                "completed_at": j.get("completed_at"),
                "updated_at": j.get("updated_at"),
            }
            for j in recent_jobs
        ],
        "recent_events": [
            {
                "id": e["id"],
                "project_id": e.get("project_id"),
                "job_key": e.get("job_key"),
                "event": e.get("event"),
                "level": e.get("level"),
                "phase": e.get("phase"),
                "message": e.get("message"),
                "error_type": e.get("error_type"),
                "details": e.get("details") or {},
                "created_at": e.get("created_at"),
                "resolved_at": e.get("resolved_at"),
                "resolved_by": e.get("resolved_by"),
                "resolution_note": e.get("resolution_note"),
                "repeat_count": int(e.get("repeat_count") or 1),
                "last_seen_at": e.get("last_seen_at") or e.get("created_at"),
            }
            for e in recent_events
        ],
        "summary": {
            "active_jobs": active_jobs,
            "queued_jobs": queued_jobs,
            "error_jobs": error_jobs,
            "total_projects": total_projects,
        },
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }

    _snapshot_cache[cache_key] = (now, snapshot)
    return JSONResponse({"snapshot": snapshot, "cached": False})


def _report_artifact_content_type(report_path: str, *, report_kind: str | None = None) -> str:
    normalized_kind = str(report_kind or "").strip().lower()
    suffix = Path(str(report_path or "")).suffix.lower()
    if suffix == ".json" or normalized_kind == "phase_boundary_validation":
        return "application/json"
    if suffix == ".pdf":
        return "application/pdf"
    guessed_type, _ = mimetypes.guess_type(str(report_path or ""))
    return guessed_type or "application/octet-stream"


async def _download_pipeline_report_storage_artifact(
    *,
    bucket: str,
    object_path: str,
    filename: str,
    content_type: str,
) -> Response | None:
    bucket = str(bucket or "").strip()
    object_path = str(object_path or "").strip().lstrip("/")
    if not bucket or not object_path:
        return None
    base_url, _ = _service_role_config()
    encoded = quote(object_path, safe="/")
    async with httpx.AsyncClient(timeout=30.0) as client:
        response = await client.get(
            f"{base_url}/storage/v1/object/authenticated/{bucket}/{encoded}",
            headers=_service_headers(),
        )
    if response.status_code == 404:
        return None
    if response.status_code >= 400:
        logger.warning(
            "pipeline_report_storage_download_failed status=%s bucket=%s object_path=%s body=%s",
            response.status_code,
            bucket,
            object_path,
            response.text[:300],
        )
        raise HTTPException(status_code=502, detail="storage_download_failed")
    safe_filename = Path(filename or object_path).name or "pipeline-report"
    return Response(
        content=response.content,
        media_type=content_type,
        headers={
            "Content-Disposition": f'attachment; filename="{safe_filename}"',
            "Content-Length": str(len(response.content)),
        },
    )


async def _download_pipeline_report_storage_pdf(
    *,
    bucket: str,
    object_path: str,
    filename: str,
) -> Response | None:
    return await _download_pipeline_report_storage_artifact(
        bucket=bucket,
        object_path=object_path,
        filename=filename,
        content_type="application/pdf",
    )


async def _pipeline_report_project_context(project_id: str) -> dict[str, Any]:
    """Return enough project metadata to resolve local owner-scoped paths."""
    context: dict[str, Any] = {"id": project_id, "project_id": project_id}
    if not project_id:
        return context
    for table, select in (
        ("user_projects", "id,owner_user_id,owner_email,storage_prefix"),
        ("morpheuswire_projects", "id,owner_user_id,storage_prefix"),
    ):
        try:
            rows = await _pgrest_service_get(
                table,
                params={
                    "id": f"eq.{project_id}",
                    "select": select,
                    "limit": "1",
                },
            )
        except HTTPException:
            continue
        if rows:
            context.update(rows[0])
            break
    return context


def _resolve_pipeline_report_local_artifact(
    project_context: dict[str, Any],
    rel_path: str,
    *,
    projects_root: Path,
) -> tuple[Path | None, str | None]:
    project_dir = resolve_local_project_dir(project_context, projects_root=projects_root)
    if project_dir is None:
        return None, "project_dir_not_found"

    safe_rel_path = str(rel_path or "").replace("\\", "/").lstrip("/")
    pdf_path = (project_dir / safe_rel_path).resolve()
    project_dir_resolved = project_dir.resolve()
    if pdf_path != project_dir_resolved and project_dir_resolved not in pdf_path.parents:
        return None, "invalid_report_path"
    return pdf_path, None


def _resolve_pipeline_report_local_pdf(
    project_context: dict[str, Any],
    rel_path: str,
    *,
    projects_root: Path,
) -> tuple[Path | None, str | None]:
    return _resolve_pipeline_report_local_artifact(
        project_context,
        rel_path,
        projects_root=projects_root,
    )


@router.get("/{team_id}/reports/{report_id}/download")
async def download_pipeline_report(
    team_id: str,
    report_id: str,
    request: Request,
) -> Response:
    """Download a pipeline audit report artifact."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    rows = await _pgrest_get(
        "morpheuswire_pipeline_reports",
        token=viewer["token"],
        params={
            "id": f"eq.{report_id}",
            "select": "project_id,report_path,report_kind,storage_bucket,storage_object_path,pdf_size_bytes",
            "limit": "1",
        },
    )
    if not rows:
        raise HTTPException(status_code=404, detail="report_not_found")

    report = rows[0]
    project_id = report.get("project_id", "")
    rel_path = report.get("report_path", "")
    content_type = _report_artifact_content_type(
        str(rel_path or ""),
        report_kind=str(report.get("report_kind") or ""),
    )
    if content_type == "application/pdf":
        storage_response = await _download_pipeline_report_storage_pdf(
            bucket=str(report.get("storage_bucket") or ""),
            object_path=str(report.get("storage_object_path") or ""),
            filename=Path(str(rel_path or "")).name,
        )
    else:
        storage_response = await _download_pipeline_report_storage_artifact(
            bucket=str(report.get("storage_bucket") or ""),
            object_path=str(report.get("storage_object_path") or ""),
            filename=Path(str(rel_path or "")).name,
            content_type=content_type,
        )
    if storage_response is not None:
        return storage_response

    projects_root = Path(os.getenv("MORPHEUSWIRE_PROJECTS_ROOT") or default_projects_root()).resolve()
    project_context = await _pipeline_report_project_context(str(project_id or ""))
    artifact_path, local_error = _resolve_pipeline_report_local_artifact(
        project_context,
        str(rel_path or ""),
        projects_root=projects_root,
    )
    if local_error == "project_dir_not_found":
        raise HTTPException(status_code=404, detail="project_dir_not_found")
    if local_error == "invalid_report_path":
        raise HTTPException(status_code=400, detail="invalid_report_path")

    if artifact_path is None or not artifact_path.exists():
        detail = "pdf_not_found" if content_type == "application/pdf" else "artifact_not_found"
        raise HTTPException(status_code=404, detail=detail)

    filename = artifact_path.name
    return FileResponse(
        path=str(artifact_path),
        media_type=content_type,
        filename=filename,
    )


# ---------------------------------------------------------------------------
# Requests — contact_requests + beta_signups review queue
# ---------------------------------------------------------------------------

@router.get("/{team_id}/requests")
async def list_requests(
    team_id: str,
    request: Request,
    status_filter: str | None = Query(None, alias="status"),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> JSONResponse:
    """Return combined contact_requests and beta_signups for admin review."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    contact_params: dict[str, Any] = {
        "select": "id,requester_email,name,company,message,viewer_role,status,created_at",
        "order": "created_at.desc",
        "limit": str(limit),
        "offset": str(offset),
    }
    if status_filter:
        contact_params["status"] = f"eq.{status_filter}"

    beta_params: dict[str, Any] = {
        "select": "id,requester_email,name,company,interest,source_role,status,created_at",
        "order": "created_at.desc",
        "limit": str(limit),
        "offset": str(offset),
    }
    if status_filter:
        beta_params["status"] = f"eq.{status_filter}"

    contacts = await _pgrest_service_get("contact_requests", params=contact_params)
    betas = await _pgrest_service_get("beta_signups", params=beta_params)

    # Alpha-tester feedback (Help menu → Leave a note) lives in the
    # alpha_feedback table and lacks a 'status' column — it uses
    # resolved_at IS NULL as the open-vs-resolved signal. Map it onto
    # the same request shape so the Admin Console Requests hub renders
    # all three queues in a single unified list with request_type chips.
    feedback_params: dict[str, Any] = {
        "select": "id,user_email,user_id,project_id,surface,severity,note,resolved_at,resolved_by,resolved_note,metadata,created_at",
        "order": "created_at.desc",
        "limit": str(limit),
    }
    if status_filter == "open" or status_filter is None:
        feedback_params["resolved_at"] = "is.null"
    elif status_filter in {"resolved", "reviewed"}:
        feedback_params["resolved_at"] = "not.is.null"
    feedback = await _pgrest_service_get("alpha_feedback", params=feedback_params)

    enriched_contacts = [
        {**c, "request_type": "contact"} for c in (contacts if isinstance(contacts, list) else [])
    ]
    enriched_betas = [
        {**b, "request_type": "beta", "message": b.get("interest", "")} for b in (betas if isinstance(betas, list) else [])
    ]
    enriched_feedback = [
        {
            "id": f.get("id"),
            "request_type": "feedback",
            "requester_email": f.get("user_email"),
            "name": None,
            "company": None,
            "message": f.get("note"),
            "viewer_role": None,
            "status": "resolved" if f.get("resolved_at") else "open",
            "created_at": f.get("created_at"),
            # Feedback-specific extras the UI surfaces inline so internal
            # staff can route a bug-vs-suggestion-vs-blocker without
            # opening each row.
            "severity": f.get("severity"),
            "surface": f.get("surface"),
            "project_id": f.get("project_id"),
            "resolved_at": f.get("resolved_at"),
            "resolved_by": f.get("resolved_by"),
            "resolved_note": f.get("resolved_note"),
            "metadata": f.get("metadata"),
        }
        for f in (feedback if isinstance(feedback, list) else [])
    ]

    combined = sorted(
        enriched_contacts + enriched_betas + enriched_feedback,
        key=lambda r: r.get("created_at", ""),
        reverse=True,
    )[:limit]

    return JSONResponse({"requests": combined, "limit": limit, "offset": offset})


@router.post("/{team_id}/requests/{request_id}/resolve")
async def resolve_request(
    team_id: str,
    request_id: str,
    request: Request,
) -> JSONResponse:
    """Mark a contact_request or beta_signup as resolved/reviewed."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    try:
        body = await request.json()
    except Exception:  # noqa: bare-except-ok
        body = {}

    new_status = str((body or {}).get("status") or "reviewed").strip().lower()
    request_type = str((body or {}).get("request_type") or "contact").strip().lower()
    resolved_note = (body or {}).get("resolved_note")

    if request_type == "feedback":
        # alpha_feedback uses resolved_at + resolved_by instead of a
        # status column. 'resolved'/'reviewed' set resolved_at=now;
        # 'open' clears it (lets staff re-open a row if they triaged
        # too eagerly). resolved_by is stamped from the viewer.
        if new_status in {"resolved", "reviewed"}:
            patch: dict[str, Any] = {
                "resolved_at": datetime.now(timezone.utc).isoformat(),
                "resolved_by": viewer["user_id"],
            }
            if resolved_note:
                patch["resolved_note"] = str(resolved_note).strip() or None
        else:
            patch = {
                "resolved_at": None,
                "resolved_by": None,
                "resolved_note": None,
            }
        rows = await _pgrest_write(
            "PATCH",
            "alpha_feedback",
            body=patch,
            params={"id": f"eq.{request_id}"},
        )
        if not rows:
            raise HTTPException(status_code=404, detail="feedback_not_found")
        result = rows[0] if isinstance(rows, list) else rows
        return JSONResponse({"request": result})

    table = "beta_signups" if request_type == "beta" else "contact_requests"
    rows = await _pgrest_write(
        "PATCH",
        table,
        body={"status": new_status},
        params={"id": f"eq.{request_id}"},
    )
    if not rows:
        raise HTTPException(status_code=404, detail="request_not_found")
    result = rows[0] if isinstance(rows, list) else rows
    return JSONResponse({"request": result})


# ---------------------------------------------------------------------------
# System Health, Traffic Metrics, and Error Reporting
# Admin-gated observability endpoints for permitted members (admin+).
# ---------------------------------------------------------------------------


async def _build_structural_health_snapshot(team_id: str, *, days: int = 7) -> dict[str, Any]:
    since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    project_ids = await _team_project_ids(team_id)
    if not project_ids:
        return summarize_structural_health([], [], [], window_days=days)

    id_filter = "in.(" + ",".join(project_ids) + ")"
    reports: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    jobs: list[dict[str, Any]] = []

    try:
        reports = await _pgrest_service_get(
            "morpheuswire_pipeline_reports",
            params={
                "project_id": id_filter,
                "created_at": f"gte.{since}",
                "select": (
                    "id,project_id,job_key,phase_completed,report_path,report_kind,"
                    "findings_summary,created_at"
                ),
                "order": "created_at.desc",
                "limit": "2000",
            },
        )
    except HTTPException:
        reports = []

    try:
        events = await _pgrest_service_get(
            "morpheuswire_pipeline_events",
            params={
                "project_id": id_filter,
                "created_at": f"gte.{since}",
                "select": "id,project_id,event,level,phase,details,created_at",
                "order": "created_at.desc",
                "limit": "5000",
            },
        )
    except HTTPException:
        events = []

    try:
        jobs = await _pgrest_service_get(
            "morpheuswire_pipeline_jobs",
            params={
                "project_id": id_filter,
                "created_at": f"gte.{since}",
                "select": "id,project_id,status,created_at,started_at,completed_at",
                "order": "created_at.desc",
                "limit": "2000",
            },
        )
    except HTTPException:
        jobs = []

    return summarize_structural_health(reports, events, jobs, window_days=days)


@router.get("/{team_id}/system-health")
async def team_system_health(team_id: str, request: Request) -> JSONResponse:
    """Aggregated system health: gateway, workers, Supabase, runtimes.

    Admin-only — surfaces circuit breaker states, error rates, latency
    percentiles, and service configuration that non-admin members should
    not see.
    """
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    # 1. Gateway health (in-process)
    from web.gateway_app import _health_base_payload, _probe_supabase_readiness
    gateway_health = _health_base_payload()
    supabase_status = await _probe_supabase_readiness()
    gateway_health["supabaseStatus"] = supabase_status

    # 2. Worker health signals from Supabase
    worker_signals: list[dict[str, Any]] = []
    _base_signal_columns = (
        "worker_name,service_name,breaker_state,error_rate_60s,avg_latency_ms,"
        "p99_latency_ms,concurrency_level,sensitivity_text,updated_at"
    )
    _ops_signal_columns = (
        ",slots_active,slots_free,slots_backoff,queue_depth,avg_wait_seconds,eta_seconds"
    )
    try:
        worker_signals = await _pgrest_service_get(
            "worker_health_signals",
            params={
                "select": _base_signal_columns + _ops_signal_columns,
                "order": "updated_at.desc",
            },
        )
    except HTTPException:
        # Backends without the ops-fields migration reject the extended
        # column list — retry with the base set rather than showing nothing.
        try:
            worker_signals = await _pgrest_service_get(
                "worker_health_signals",
                params={
                    "select": _base_signal_columns,
                    "order": "updated_at.desc",
                },
            )
        except HTTPException:
            pass

    # 3. Aggregate health score per service
    service_health: dict[str, dict[str, Any]] = {}
    now_ts = datetime.now(timezone.utc)
    stale_threshold = 120  # seconds
    for sig in worker_signals:
        svc = str(sig.get("service_name") or "unknown")
        if svc not in service_health:
            service_health[svc] = {
                "service_name": svc,
                "worker_count": 0,
                "healthy_count": 0,
                "degraded_count": 0,
                "open_count": 0,
                "stale_count": 0,
                "avg_error_rate": 0.0,
                "max_p99_latency_ms": 0.0,
                "workers": [],
            }
        entry = service_health[svc]
        entry["worker_count"] += 1

        breaker_state = str(sig.get("breaker_state") or "closed")
        updated_at_str = str(sig.get("updated_at") or "")
        is_stale = False
        try:
            updated_at = datetime.fromisoformat(updated_at_str.replace("Z", "+00:00"))
            is_stale = (now_ts - updated_at).total_seconds() > stale_threshold
        except (ValueError, TypeError):
            is_stale = True

        if is_stale:
            entry["stale_count"] += 1
        elif breaker_state == "open":
            entry["open_count"] += 1
        elif float(sig.get("error_rate_60s") or 0) > 0.1:
            entry["degraded_count"] += 1
        else:
            entry["healthy_count"] += 1

        entry["avg_error_rate"] += float(sig.get("error_rate_60s") or 0)
        entry["max_p99_latency_ms"] = max(
            entry["max_p99_latency_ms"],
            float(sig.get("p99_latency_ms") or 0),
        )
        entry["workers"].append({
            "worker_name": sig.get("worker_name"),
            "breaker_state": breaker_state,
            "error_rate_60s": float(sig.get("error_rate_60s") or 0),
            "avg_latency_ms": float(sig.get("avg_latency_ms") or 0),
            "p99_latency_ms": float(sig.get("p99_latency_ms") or 0),
            "concurrency_level": int(sig.get("concurrency_level") or 4),
            "sensitivity_text": sig.get("sensitivity_text"),
            "updated_at": sig.get("updated_at"),
            "is_stale": is_stale,
            # Queue telemetry the worker heartbeat publishes (null on rows
            # written before the ops-fields migration).
            "slots_active": sig.get("slots_active"),
            "slots_free": sig.get("slots_free"),
            "slots_backoff": sig.get("slots_backoff"),
            "queue_depth": sig.get("queue_depth"),
            "avg_wait_seconds": sig.get("avg_wait_seconds"),
            "eta_seconds": sig.get("eta_seconds"),
        })

    for entry in service_health.values():
        wc = entry["worker_count"]
        if wc > 0:
            entry["avg_error_rate"] = round(entry["avg_error_rate"] / wc, 4)
        entry["max_p99_latency_ms"] = round(entry["max_p99_latency_ms"], 2)

    # 4. Structural health from cross-bracing inspection certificates.
    structural_health = await _build_structural_health_snapshot(team_id)

    # 5. Overall system status
    all_ok = supabase_status == "ok"
    any_breaker_open = any(
        s["open_count"] > 0 for s in service_health.values()
    )
    high_error_rate = any(
        s["avg_error_rate"] > 0.2 for s in service_health.values()
    )
    if not all_ok or any_breaker_open:
        overall_status = "degraded"
    elif high_error_rate:
        overall_status = "warning"
    else:
        overall_status = "healthy"
    structural_status = str(structural_health.get("status") or "")
    if structural_status == "degraded":
        overall_status = "degraded"
    elif structural_status == "warning" and overall_status == "healthy":
        overall_status = "warning"

    return JSONResponse({
        "overall_status": overall_status,
        "gateway": gateway_health,
        "supabase_status": supabase_status,
        "services": list(service_health.values()),
        "structural_health": structural_health,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    })


@router.get("/{team_id}/traffic")
async def team_traffic_metrics(team_id: str, request: Request) -> JSONResponse:
    """Gateway request metrics: throughput, error rates, latency percentiles.

    Admin-only — surfaces per-category traffic breakdown with sliding
    window statistics (1m, 5m, 15m).
    """
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    try:
        from core.gateway_metrics import get_metrics_collector
        collector = get_metrics_collector()
        metrics = collector.snapshot()
    except ImportError:
        metrics = {"error": "core.gateway_metrics module not available"}

    return JSONResponse({
        "traffic": metrics,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    })


@router.get("/{team_id}/error-report")
async def team_error_report(
    team_id: str,
    request: Request,
    hours: int = Query(24, ge=1, le=168, description="Lookback window in hours"),
    limit: int = Query(100, ge=1, le=500),
    unresolved_only: bool = Query(False, description="Restrict recent_errors to events with resolved_at IS NULL"),
) -> JSONResponse:
    """Error aggregation report: trends, top errors, error rate.

    Admin-only — surfaces error frequency by type, hourly trends,
    top recurring errors, and overall error rate.
    """
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    since = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()

    # Fetch all events in the window for this team's projects.
    # First, get team projects via service role.
    projects = await _pgrest_service_get(
        "morpheuswire_projects",
        params={
            "team_id": f"eq.{team_id}",
            "select": "id",
        },
    )
    project_ids = [p["id"] for p in projects if p.get("id")]

    all_events: list[dict[str, Any]] = []
    error_events: list[dict[str, Any]] = []

    if project_ids:
        id_filter = "in.(" + ",".join(project_ids) + ")"
        # Fetch all events (for total count / error rate)
        try:
            all_events = await _pgrest_service_get(
                "morpheuswire_pipeline_events",
                params={
                    "project_id": id_filter,
                    "created_at": f"gte.{since}",
                    "select": "id,level,created_at",
                    "order": "created_at.desc",
                    "limit": "5000",
                },
            )
        except HTTPException:
            all_events = []

        # Fetch error/critical events with full details
        error_params: dict[str, str] = {
            "project_id": id_filter,
            "created_at": f"gte.{since}",
            "level": "in.(error,critical)",
            "select": (
                "id,project_id,event,level,phase,message,error_type,details,created_at,"
                "resolved_at,resolved_by,resolution_note,repeat_count,last_seen_at"
            ),
            "order": "created_at.desc",
            "limit": str(limit),
        }
        if unresolved_only:
            error_params["resolved_at"] = "is.null"
        try:
            error_events = await _pgrest_service_get(
                "morpheuswire_pipeline_events",
                params=error_params,
            )
        except HTTPException:
            error_events = []

    # Compute error rate
    total_events = len(all_events)
    total_errors = sum(
        1 for e in all_events
        if e.get("level") in ("error", "critical")
    )
    error_rate = round(total_errors / max(total_events, 1), 4)

    # Error frequency by type
    type_counts: dict[str, int] = {}
    for evt in error_events:
        error_type = str(evt.get("error_type") or evt.get("event") or "unknown")
        type_counts[error_type] = type_counts.get(error_type, 0) + 1

    top_errors = sorted(
        [{"error_type": k, "count": v} for k, v in type_counts.items()],
        key=lambda x: x["count"],
        reverse=True,
    )[:20]

    # Error frequency by event name
    event_counts: dict[str, int] = {}
    for evt in error_events:
        event_name = str(evt.get("event") or "unknown")
        event_counts[event_name] = event_counts.get(event_name, 0) + 1

    top_events = sorted(
        [{"event": k, "count": v} for k, v in event_counts.items()],
        key=lambda x: x["count"],
        reverse=True,
    )[:20]

    # Hourly trend (error count per hour)
    hourly_buckets: dict[str, dict[str, int]] = {}
    for evt in all_events:
        ts = str(evt.get("created_at") or "")
        if len(ts) >= 13:
            hour_key = ts[:13] + ":00"
        else:
            continue
        if hour_key not in hourly_buckets:
            hourly_buckets[hour_key] = {"total": 0, "errors": 0}
        hourly_buckets[hour_key]["total"] += 1
        if evt.get("level") in ("error", "critical"):
            hourly_buckets[hour_key]["errors"] += 1

    hourly_trend = sorted(
        [{"hour": k, "total_events": v["total"], "error_count": v["errors"]}
         for k, v in hourly_buckets.items()],
        key=lambda x: x["hour"],
    )

    # Error frequency by project
    project_error_counts: dict[str, int] = {}
    for evt in error_events:
        pid = str(evt.get("project_id") or "unknown")
        project_error_counts[pid] = project_error_counts.get(pid, 0) + 1

    errors_by_project = sorted(
        [{"project_id": k, "error_count": v} for k, v in project_error_counts.items()],
        key=lambda x: x["error_count"],
        reverse=True,
    )[:20]

    # Recent errors (detail rows). resolved_* lets the UI render the
    # "marked resolved" pill and gate the resolve/reopen actions; repeat_count
    # + last_seen_at surface dedup-aggregated noise as a single row.
    recent_errors = [
        {
            "id": e.get("id"),
            "project_id": e.get("project_id"),
            "event": e.get("event"),
            "level": e.get("level"),
            "phase": e.get("phase"),
            "message": e.get("message"),
            "error_type": e.get("error_type"),
            "details": e.get("details") or {},
            "created_at": e.get("created_at"),
            "resolved_at": e.get("resolved_at"),
            "resolved_by": e.get("resolved_by"),
            "resolution_note": e.get("resolution_note"),
            "repeat_count": int(e.get("repeat_count") or 1),
            "last_seen_at": e.get("last_seen_at") or e.get("created_at"),
        }
        for e in error_events[:50]
    ]
    open_errors = sum(1 for e in error_events if not e.get("resolved_at"))

    return JSONResponse({
        "window_hours": hours,
        "total_events": total_events,
        "total_errors": total_errors,
        "open_errors": open_errors,
        "error_rate": error_rate,
        "top_error_types": top_errors,
        "top_error_events": top_events,
        "errors_by_project": errors_by_project,
        "hourly_trend": hourly_trend,
        "recent_errors": recent_errors,
        "unresolved_only": unresolved_only,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    })


async def _ensure_event_in_team(event_id: str, team_id: str) -> dict[str, Any]:
    """Look up a pipeline event row and confirm it belongs to a project in this team.

    Staff must not be able to resolve or reopen errors that aren't part of a
    team they're admin on. The error-report endpoint already filters reads by
    team-owned project_ids; this is the equivalent guard for writes.
    """
    rows = await _pgrest_service_get(
        "morpheuswire_pipeline_events",
        params={
            "id": f"eq.{event_id}",
            "select": "id,project_id,resolved_at,resolved_by,resolution_note",
            "limit": "1",
        },
    )
    if not rows:
        raise HTTPException(status_code=404, detail="event_not_found")
    event = rows[0]
    project_id = event.get("project_id")
    if not project_id:
        raise HTTPException(status_code=404, detail="event_project_missing")
    project_rows = await _pgrest_service_get(
        "morpheuswire_projects",
        params={
            "id": f"eq.{project_id}",
            "team_id": f"eq.{team_id}",
            "select": "id",
            "limit": "1",
        },
    )
    if not project_rows:
        raise HTTPException(status_code=403, detail="event_outside_team_scope")
    return event


@router.patch("/{team_id}/error-report/{event_id}/resolve")
async def resolve_pipeline_event(
    team_id: str,
    event_id: str,
    request: Request,
) -> JSONResponse:
    """Mark a pipeline_event row as resolved.

    Body: { "note": "<optional staff note>" }. The viewer's email is recorded
    as resolved_by and resolved_at is set to now. Idempotent — re-resolving
    just refreshes resolved_at and the note.
    """
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])
    await _ensure_event_in_team(event_id, team_id)

    body: dict[str, Any] = {}
    try:
        body = await request.json()
    except Exception:  # noqa: bare-except-ok
        body = {}
    note = _plain_text(body.get("note"), max_length=2000)

    patch_payload = {
        "resolved_at": datetime.now(timezone.utc).isoformat(),
        "resolved_by": viewer.get("email") or "staff",
        "resolution_note": note or None,
    }
    rows = await _pgrest_write(
        "PATCH",
        "morpheuswire_pipeline_events",
        body=patch_payload,
        params={"id": f"eq.{event_id}"},
    )
    return JSONResponse({"ok": True, "event": rows[0] if rows else None})


@router.patch("/{team_id}/error-report/{event_id}/reopen")
async def reopen_pipeline_event(
    team_id: str,
    event_id: str,
    request: Request,
) -> JSONResponse:
    """Reopen a previously resolved pipeline event.

    Clears resolved_at, resolved_by, and resolution_note so the row falls
    back into "open errors" filters. Use this when the same root cause
    recurs and the original resolution turned out to be incorrect.
    """
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])
    await _ensure_event_in_team(event_id, team_id)

    rows = await _pgrest_write(
        "PATCH",
        "morpheuswire_pipeline_events",
        body={"resolved_at": None, "resolved_by": None, "resolution_note": None},
        params={"id": f"eq.{event_id}"},
    )
    return JSONResponse({"ok": True, "event": rows[0] if rows else None})


@router.patch("/{team_id}/error-report/{event_id}/note")
async def annotate_pipeline_event(
    team_id: str,
    event_id: str,
    request: Request,
) -> JSONResponse:
    """Update a staff note on a pipeline event without changing resolved state.

    Lets staff log "still investigating", "see ticket #123", or attach a
    workaround to an unresolved error so the next admin reading the row
    sees the institutional context.
    """
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])
    await _ensure_event_in_team(event_id, team_id)

    body: dict[str, Any] = {}
    try:
        body = await request.json()
    except Exception:  # noqa: bare-except-ok
        body = {}
    note = _plain_text(body.get("note"), max_length=2000)
    if not note:
        raise HTTPException(status_code=400, detail="note_required")

    rows = await _pgrest_write(
        "PATCH",
        "morpheuswire_pipeline_events",
        body={"resolution_note": note},
        params={"id": f"eq.{event_id}"},
    )
    return JSONResponse({"ok": True, "event": rows[0] if rows else None})


@router.post("/{team_id}/error-report/{event_id}/diagnostic-link")
async def generate_diagnostic_link(
    team_id: str,
    event_id: str,
    request: Request,
) -> JSONResponse:
    """Mint a shareable, signed diagnostic-report link for an error.

    Aggregates every recent (30d) pipeline event in this team sharing the
    source error's signature into a durable snapshot, persists it keyed by a
    hashed token, and returns the visible token + URL exactly once. The link
    is fetchable without login at /diagnostics/errors/{token}.

    Body (optional): { "expires_days": <1..30> }.
    """
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])
    await _ensure_event_in_team(event_id, team_id)

    body: dict[str, Any] = {}
    try:
        body = await request.json()
    except Exception:  # noqa: bare-except-ok
        body = {}
    try:
        expires_days = int(body.get("expires_days") or 7)
    except (TypeError, ValueError):
        expires_days = 7
    expires_days = max(1, min(30, expires_days))

    source_rows = await _pgrest_service_get(
        "morpheuswire_pipeline_events",
        params={
            "id": f"eq.{event_id}",
            "select": "id,project_id,event,level,phase,message,error_type",
            "limit": "1",
        },
    )
    if not source_rows:
        raise HTTPException(status_code=404, detail="event_not_found")
    source = source_rows[0]
    signature = error_signature(source.get("error_type"), source.get("event"), source.get("phase"))

    # Gather this team's projects, then the recent error events across them so we
    # can collapse every occurrence sharing the signature into one report.
    projects = await _pgrest_service_get(
        "morpheuswire_projects",
        params={"team_id": f"eq.{team_id}", "select": "id"},
    )
    project_ids = [p["id"] for p in projects if p.get("id")]

    matching: list[dict[str, Any]] = []
    if project_ids:
        since = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
        try:
            candidates = await _pgrest_service_get(
                "morpheuswire_pipeline_events",
                params={
                    "project_id": "in.(" + ",".join(project_ids) + ")",
                    "created_at": f"gte.{since}",
                    "level": "in.(error,critical)",
                    "select": (
                        "id,project_id,event,level,phase,message,error_type,details,"
                        "created_at,resolved_at,resolved_by,resolution_note,repeat_count,last_seen_at"
                    ),
                    "order": "created_at.desc",
                    "limit": "2000",
                },
            )
        except HTTPException:
            candidates = []
        matching = [
            evt
            for evt in candidates
            if error_signature(evt.get("error_type"), evt.get("event"), evt.get("phase")) == signature
        ]
    if not matching:
        matching = [source]

    context = build_diagnostic_context(matching)
    metrics = context.get("metrics", {})

    token = new_diagnostic_token()
    expires_at = (datetime.now(timezone.utc) + timedelta(days=expires_days)).isoformat()
    insert_payload = {
        "team_id": team_id,
        "error_signature": signature,
        "source_event_id": event_id,
        "token_hash": hash_diagnostic_token(token),
        "status": "open",
        "title": context.get("title"),
        "failure_cause": context.get("failure_cause"),
        "occurrence_count": metrics.get("total_occurrences", 0),
        "first_seen": metrics.get("first_seen"),
        "last_seen": metrics.get("last_seen"),
        "project_ids": context.get("affected_projects", []),
        "affected_phases": [p["phase"] for p in context.get("affected_phases", []) if isinstance(p, dict)],
        "context": context,
        "created_by": viewer.get("email") or "staff",
        "expires_at": expires_at,
    }
    rows = await _pgrest_write(
        "POST",
        "morpheuswire_error_diagnostic_reports",
        body=insert_payload,
    )
    report = rows[0] if rows else {}

    return JSONResponse(
        {
            "ok": True,
            "report_id": report.get("id"),
            "token": token,
            "link_url": diagnostic_link_url(request, token),
            "expires_at": expires_at,
            "occurrence_count": metrics.get("total_occurrences", 0),
        }
    )


@router.patch("/{team_id}/error-report/diagnostic-link/{report_id}/revoke")
async def revoke_diagnostic_link(
    team_id: str,
    report_id: str,
    request: Request,
) -> JSONResponse:
    """Revoke a diagnostic link so the public endpoint stops serving it.

    Team-scoped: only revokes a report row owned by this team. After revoke the
    public fetch returns 410 Gone.
    """
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    rows = await _pgrest_write(
        "PATCH",
        "morpheuswire_error_diagnostic_reports",
        body={"status": "revoked"},
        params={"id": f"eq.{report_id}", "team_id": f"eq.{team_id}"},
    )
    if not rows:
        raise HTTPException(status_code=404, detail="diagnostic_report_not_found")
    return JSONResponse({"ok": True, "report_id": report_id, "status": "revoked"})


# ---------------------------------------------------------------------------
# Expense Reports — monthly itemized PDF generation + listing.
# ---------------------------------------------------------------------------

@router.get("/{team_id}/expense-reports")
async def list_expense_reports(
    team_id: str,
    request: Request,
    limit: int = Query(24, ge=1, le=240),
) -> JSONResponse:
    """List monthly expense report rows for a team or platform-wide.

    `team_id == 'platform'` returns rows where team_id IS NULL (the
    super_admin platform-wide rollups). Anything else filters by the
    given team UUID.
    """
    viewer = await _require_admin_viewer(request)
    if team_id != "platform":
        await _ensure_team_member(team_id, viewer["token"])

    params: dict[str, Any] = {
        "select": (
            "id,team_id,period_start,period_end,period_label,"
            "total_usd,ai_cost_usd,infra_cost_usd,line_items,"
            "pdf_storage_path,pdf_size_bytes,generated_at,generated_by,metadata"
        ),
        "order": "period_start.desc",
        "limit": str(limit),
    }
    if team_id == "platform":
        params["team_id"] = "is.null"
    else:
        params["team_id"] = f"eq.{team_id}"

    try:
        rows = await _pgrest_service_get("morpheuswire_expense_reports", params=params)
    except HTTPException:
        rows = []

    return JSONResponse({"reports": rows, "limit": limit})


@router.get("/{team_id}/expense-reports/{report_id}/download")
async def download_expense_report(
    team_id: str,
    report_id: str,
    request: Request,
    expires_in: int = Query(300, ge=30, le=3600),
) -> JSONResponse:
    """Return a short-TTL signed URL for the PDF in the expense-reports bucket.

    The bucket is private; clients must download via the signed URL we
    generate here using the service role.
    """
    viewer = await _require_admin_viewer(request)
    if team_id != "platform":
        await _ensure_team_member(team_id, viewer["token"])

    rows = await _pgrest_service_get(
        "morpheuswire_expense_reports",
        params={
            "select": "id,team_id,pdf_storage_path",
            "id": f"eq.{report_id}",
            "limit": "1",
        },
    )
    if not rows:
        raise HTTPException(status_code=404, detail="report_not_found")
    row = rows[0]
    storage_path = (row.get("pdf_storage_path") or "").strip()
    if not storage_path:
        raise HTTPException(status_code=404, detail="report_pdf_not_yet_uploaded")

    # Cross-check team scope: a team viewer must not pull a different
    # team's report by guessing the id.
    if team_id != "platform" and row.get("team_id") != team_id:
        raise HTTPException(status_code=403, detail="cross_team_access_denied")

    base_url, _ = _service_role_config()
    sign_url = f"{base_url}/storage/v1/object/sign/expense-reports/{storage_path}"
    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.post(
            sign_url,
            headers={**_service_headers(), "Content-Type": "application/json"},
            json={"expiresIn": expires_in},
        )
    if response.status_code >= 400:
        logger.warning(
            "expense_report_sign_failed status=%s body=%s",
            response.status_code, response.text[:300],
        )
        raise HTTPException(status_code=502, detail="storage_sign_failed")

    payload = response.json() or {}
    signed_path = str(payload.get("signedURL") or payload.get("signedUrl") or "")
    if not signed_path:
        raise HTTPException(status_code=502, detail="storage_sign_no_url")
    if signed_path.startswith("/"):
        download_url = f"{base_url}/storage/v1{signed_path}"
    elif signed_path.startswith("http"):
        download_url = signed_path
    else:
        download_url = f"{base_url}/storage/v1/{signed_path}"
    return JSONResponse({"download_url": download_url, "expires_in": expires_in})


@router.post("/{team_id}/expense-reports/generate")
async def trigger_expense_report_generation(
    team_id: str,
    request: Request,
    period: str = Query(None, description="YYYY-MM. Default = previous calendar month."),
) -> JSONResponse:
    """Manually trigger generation of a monthly expense report.

    Wraps `scripts/generate_monthly_expense_report.py` as a subprocess so
    the FastAPI worker doesn't block on PDF rendering. Re-running for the
    same period replaces the existing PDF + row (idempotent). Restricted
    to super_admin via _require_admin_viewer.

    Use `team_id=platform` for a platform-wide rollup.
    """
    viewer = await _require_admin_viewer(request)
    if team_id != "platform":
        await _ensure_team_member(team_id, viewer["token"])

    script = APP_DIR / "scripts" / "generate_monthly_expense_report.py"
    if not script.exists():
        raise HTTPException(status_code=500, detail="generator_script_missing")

    args = [sys.executable, str(script)]
    if period:
        args.extend(["--period", period])
    if team_id != "platform":
        args.extend(["--team-id", team_id])

    env = {
        **os.environ,
        # Ensure the generator can reach Supabase even when web_gateway
        # is started without a project-scoped env. The admin_console_api
        # is already authenticated via the same env vars.
    }

    proc = await asyncio.create_subprocess_exec(
        *args,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        env=env,
    )
    stdout, stderr = await proc.communicate()
    stdout_text = stdout.decode("utf-8", errors="replace")
    stderr_text = stderr.decode("utf-8", errors="replace")

    if proc.returncode != 0:
        logger.warning(
            "expense_report_generate_failed rc=%s stderr=%s",
            proc.returncode, stderr_text[:600],
        )
        raise HTTPException(
            status_code=500,
            detail=f"generator_failed (rc={proc.returncode}): {stderr_text[:300]}",
        )

    return JSONResponse({
        "status": "ok",
        "stdout": stdout_text[-1500:],
        "team_id": team_id,
        "period": period,
    })


# ---------------------------------------------------------------------------
# Observability Hub — log explorer, health score, anomalies, diagnostics,
# audit log, cost recommendations, client error ingest.
# ---------------------------------------------------------------------------


async def _team_project_ids(team_id: str, *, limit: int = 5000) -> list[str]:
    rows: list[dict[str, Any]] = []
    try:
        rows = await _pgrest_service_get(
            "user_projects",
            params={
                "team_id": f"eq.{team_id}",
                "select": "id",
                "limit": str(limit),
            },
        )
    except HTTPException:
        rows = []
    if not rows:
        try:
            rows = await _pgrest_service_get(
                "morpheuswire_projects",
                params={
                    "team_id": f"eq.{team_id}",
                    "select": "id",
                    "limit": str(limit),
                },
            )
        except HTTPException:
            rows = []
    return [str(row.get("id") or "") for row in rows if row.get("id")]


def _in_filter(values: list[str]) -> str:
    return "in.(" + ",".join(values) + ")"


@router.get("/{team_id}/observability/log-explorer")
async def log_explorer(
    team_id: str,
    request: Request,
    hours: int = Query(24, ge=1, le=168),
    level: str = Query(None, description="Filter by level: info, warning, error, critical"),
    event: str = Query(None, description="Filter by event name (exact match)"),
    project_id: str = Query(None, description="Filter by project ID"),
    search: str = Query(None, description="Full-text search in message + error_type"),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> JSONResponse:
    """Structured log explorer with full-text search and multi-axis filters.

    Admin-only — surfaces the full morpheuswire_pipeline_events table with
    pagination, level/event/project filtering, and free-text search across
    message and error_type fields.
    """
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    since = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()

    projects = await _pgrest_service_get(
        "morpheuswire_pipeline_events",
        params={
            "select": "id",
            "created_at": f"gte.{since}",
            "limit": "0",
        },
    )

    params: dict[str, str] = {
        "created_at": f"gte.{since}",
        "select": (
            "id,project_id,job_key,event,level,phase,message,"
            "error_type,details,created_at,resolved_at,resolved_by,"
            "resolution_note,repeat_count,last_seen_at,dedup_key"
        ),
        "order": "created_at.desc",
        "limit": str(limit),
        "offset": str(offset),
    }
    if level:
        if "," in level:
            params["level"] = f"in.({level})"
        else:
            params["level"] = f"eq.{level}"
    if event:
        params["event"] = f"eq.{event}"
    if project_id:
        params["project_id"] = f"eq.{project_id}"
    if search:
        safe_search = search.replace("%", "").replace("*", "")[:200]
        params["or"] = (
            f"(message.ilike.*{safe_search}*,"
            f"error_type.ilike.*{safe_search}*,"
            f"event.ilike.*{safe_search}*)"
        )

    try:
        rows = await _pgrest_service_get(
            "morpheuswire_pipeline_events",
            params=params,
        )
    except HTTPException:
        rows = []

    count_params: dict[str, str] = {
        "created_at": f"gte.{since}",
        "select": "id",
        "limit": "0",
    }
    count_params.update({k: v for k, v in params.items() if k not in ("select", "order", "limit", "offset")})

    # Facets: distinct event names and levels for filter dropdowns.
    facet_params: dict[str, str] = {
        "created_at": f"gte.{since}",
        "select": "event,level",
        "order": "event.asc",
        "limit": "2000",
    }
    try:
        facet_rows = await _pgrest_service_get(
            "morpheuswire_pipeline_events",
            params=facet_params,
        )
    except HTTPException:
        facet_rows = []

    event_names = sorted({str(r.get("event") or "") for r in facet_rows if r.get("event")})
    level_names = sorted({str(r.get("level") or "") for r in facet_rows if r.get("level")})

    return JSONResponse({
        "logs": rows,
        "limit": limit,
        "offset": offset,
        "window_hours": hours,
        "facets": {
            "events": event_names[:100],
            "levels": level_names,
        },
        "generated_at": datetime.now(timezone.utc).isoformat(),
    })


@router.get("/{team_id}/observability/agent-runs")
async def observability_agent_runs(
    team_id: str,
    request: Request,
    hours: int = Query(24, ge=1, le=168),
    project_id: str | None = Query(None),
    agent_name: str | None = Query(None),
    status: str | None = Query(None),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> JSONResponse:
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    since = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
    params: dict[str, str] = {
        "select": (
            "id,project_id,team_id,user_id,job_key,run_id,correlation_id,"
            "agent_name,agent_role,provider,model,prompt_version_hash,"
            "prompt_chars,response_chars,beat_id,frame_id,phase,"
            "creative_freedom_tier,parse_success,parse_success_rate,"
            "self_check_score,status,error_type,error_message,latency_ms,"
            "token_usage,metadata,created_at,completed_at"
        ),
        "created_at": f"gte.{since}",
        "order": "created_at.desc",
        "limit": str(limit),
        "offset": str(offset),
    }
    if project_id:
        params["project_id"] = f"eq.{project_id}"
    else:
        project_ids = await _team_project_ids(team_id)
        if project_ids:
            params["project_id"] = _in_filter(project_ids)
        else:
            params["team_id"] = f"eq.{team_id}"
    if agent_name:
        params["agent_name"] = f"ilike.*{agent_name.replace('%', '').replace('*', '')[:100]}*"
    if status:
        params["status"] = f"eq.{status}"

    try:
        rows = await _pgrest_service_get("morpheuswire_agent_runs", params=params)
    except HTTPException:
        rows = []

    summary: dict[str, Any] = {
        "total": len(rows),
        "failed": sum(1 for row in rows if row.get("status") == "failed"),
        "parse_success": sum(1 for row in rows if row.get("parse_success") is True),
        "agents": sorted({str(row.get("agent_name") or "") for row in rows if row.get("agent_name")})[:100],
    }
    return JSONResponse({
        "agent_runs": rows,
        "summary": summary,
        "limit": limit,
        "offset": offset,
        "window_hours": hours,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    })


@router.get("/{team_id}/observability/api-call-logs")
async def observability_api_call_logs(
    team_id: str,
    request: Request,
    hours: int = Query(24, ge=1, le=168),
    project_id: str | None = Query(None),
    provider: str | None = Query(None),
    success: bool | None = Query(None),
    include_payloads: bool = Query(False),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> JSONResponse:
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])
    if include_payloads and not _viewer_is_super_admin(viewer):
        raise HTTPException(status_code=403, detail="super_admin_required_for_raw_payloads")

    since = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()
    payload_columns = ",request_payload_sanitized,response_payload_sanitized" if include_payloads else ""
    params: dict[str, str] = {
        "select": (
            "id,project_id,team_id,user_id,job_key,run_id,correlation_id,"
            "provider,api_name,method,endpoint,status_code,success,latency_ms,"
            "request_id,error_type,error_message,raw_payload_captured,metadata,"
            f"expires_at,created_at{payload_columns}"
        ),
        "created_at": f"gte.{since}",
        "order": "created_at.desc",
        "limit": str(limit),
        "offset": str(offset),
    }
    if project_id:
        params["project_id"] = f"eq.{project_id}"
    else:
        project_ids = await _team_project_ids(team_id)
        if project_ids:
            params["project_id"] = _in_filter(project_ids)
        else:
            params["team_id"] = f"eq.{team_id}"
    if provider:
        params["provider"] = f"eq.{provider}"
    if success is not None:
        params["success"] = f"eq.{str(bool(success)).lower()}"

    try:
        rows = await _pgrest_service_get("morpheuswire_api_call_logs", params=params)
    except HTTPException:
        rows = []

    providers: dict[str, int] = {}
    for row in rows:
        key = str(row.get("provider") or "unknown")
        providers[key] = providers.get(key, 0) + 1
    summary = {
        "total": len(rows),
        "failed": sum(1 for row in rows if row.get("success") is False),
        "raw_payloads": sum(1 for row in rows if row.get("raw_payload_captured")),
        "providers": providers,
    }
    return JSONResponse({
        "api_call_logs": rows,
        "summary": summary,
        "limit": limit,
        "offset": offset,
        "window_hours": hours,
        "payloads_included": include_payloads,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    })


@router.get("/{team_id}/observability/beta-projects")
async def observability_beta_projects(
    team_id: str,
    request: Request,
    limit: int = Query(200, ge=1, le=500),
) -> JSONResponse:
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    select = (
        "id,name,owner_user_id,owner_email,status,updated_at,"
        "beta_observability_enabled,beta_observability_granted_at,"
        "beta_observability_expires_at,beta_observability_granted_by"
    )
    try:
        rows = await _pgrest_service_get(
            "user_projects",
            params={
                "team_id": f"eq.{team_id}",
                "select": select,
                "order": "updated_at.desc",
                "limit": str(limit),
            },
        )
    except HTTPException:
        rows = []
    if not rows:
        try:
            rows = await _pgrest_service_get(
                "morpheuswire_projects",
                params={
                    "team_id": f"eq.{team_id}",
                    "select": (
                        "id,name,owner_user_id,status,updated_at,"
                        "beta_observability_enabled,beta_observability_granted_at,"
                        "beta_observability_expires_at,beta_observability_granted_by"
                    ),
                    "order": "updated_at.desc",
                    "limit": str(limit),
                },
            )
        except HTTPException:
            rows = []

    now_iso = datetime.now(timezone.utc).isoformat()
    for row in rows:
        expires_at = str(row.get("beta_observability_expires_at") or "")
        row["beta_observability_active"] = bool(
            row.get("beta_observability_enabled")
            and (not expires_at or expires_at > now_iso)
        )
    return JSONResponse({
        "projects": rows,
        "enabled_count": sum(1 for row in rows if row.get("beta_observability_active")),
        "generated_at": now_iso,
    })


@router.post("/{team_id}/observability/beta-projects/{project_id}/grant")
async def grant_project_observability(
    team_id: str,
    project_id: str,
    request: Request,
) -> JSONResponse:
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])
    if not _viewer_is_super_admin(viewer):
        raise HTTPException(status_code=403, detail="super_admin_required")
    try:
        body = await request.json()
    except Exception:
        body = {}
    days = max(1, min(int((body or {}).get("days") or 30), 90))
    now = datetime.now(timezone.utc)
    patch = {
        "beta_observability_enabled": True,
        "beta_observability_granted_at": now.isoformat(),
        "beta_observability_expires_at": (now + timedelta(days=days)).isoformat(),
        "beta_observability_granted_by": viewer["user_id"],
    }
    wrote = False
    for table in ("user_projects", "morpheuswire_projects"):
        try:
            result = await _pgrest_write(
                "PATCH",
                table,
                params={"id": f"eq.{project_id}"},
                body=patch,
                prefer="return=representation",
            )
            wrote = wrote or bool(result)
        except HTTPException:
            continue
    if not wrote:
        raise HTTPException(status_code=404, detail="project_not_found")
    return JSONResponse({"status": "granted", "project_id": project_id, **patch})


@router.delete("/{team_id}/observability/beta-projects/{project_id}/grant")
async def revoke_project_observability(
    team_id: str,
    project_id: str,
    request: Request,
) -> JSONResponse:
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])
    if not _viewer_is_super_admin(viewer):
        raise HTTPException(status_code=403, detail="super_admin_required")
    patch = {
        "beta_observability_enabled": False,
        "beta_observability_expires_at": datetime.now(timezone.utc).isoformat(),
    }
    wrote = False
    for table in ("user_projects", "morpheuswire_projects"):
        try:
            result = await _pgrest_write(
                "PATCH",
                table,
                params={"id": f"eq.{project_id}"},
                body=patch,
                prefer="return=representation",
            )
            wrote = wrote or bool(result)
        except HTTPException:
            continue
    if not wrote:
        raise HTTPException(status_code=404, detail="project_not_found")
    return JSONResponse({"status": "revoked", "project_id": project_id})


def _local_breaker_states() -> dict[str, str]:
    """States of this (gateway) process's own circuit breakers."""
    try:
        from core.circuit_breaker import snapshot_breaker_states
        return snapshot_breaker_states()
    except Exception:  # noqa: bare-except-ok
        return {}


def _apply_worker_health_rows(
    signals: Any,
    rows: list[dict[str, Any]],
    local_breaker_states: dict[str, str] | None = None,
) -> None:
    """Split worker_health_signals rows across two independent signals.

    The health score used to fill both the worker-fleet signal (weight
    0.20) and the circuit-breaker signal (weight 0.10) from every row,
    double-counting one input as 30% of the composite. Now the
    service_name='worker' heartbeat rows feed the fleet signal only, and
    the per-downstream rows (replicate, xai, ...) plus this process's own
    breakers feed the circuit-breaker signal only.
    """
    worker_rows = [r for r in rows if str(r.get("service_name") or "") == "worker"]
    service_rows = [r for r in rows if str(r.get("service_name") or "") != "worker"]
    if not worker_rows and service_rows:
        # Workers older than the heartbeat row publish only per-service
        # rows. Collapse those to one synthetic entry per worker_name so
        # the fleet signal still sees the fleet (worst state wins).
        by_worker: dict[str, list[dict[str, Any]]] = {}
        for row in service_rows:
            by_worker.setdefault(str(row.get("worker_name") or "unknown"), []).append(row)
        worker_rows = [
            {
                "breaker_state": (
                    "open"
                    if any(str(r.get("breaker_state") or "") == "open" for r in group)
                    else "closed"
                ),
                "error_rate_60s": max(float(r.get("error_rate_60s") or 0) for r in group),
            }
            for group in by_worker.values()
        ]
    signals.worker_count = len(worker_rows)
    for sig in worker_rows:
        state = str(sig.get("breaker_state") or "closed")
        err = float(sig.get("error_rate_60s") or 0)
        if state == "open":
            signals.worker_open += 1
        elif err > 0.1:
            signals.worker_degraded += 1
        else:
            signals.worker_healthy += 1
    for sig in service_rows:
        signals.breaker_states.append(str(sig.get("breaker_state") or "closed"))
    for state in (local_breaker_states or {}).values():
        signals.breaker_states.append(str(state))


@router.get("/{team_id}/observability/health-score")
async def health_score_endpoint(
    team_id: str,
    request: Request,
) -> JSONResponse:
    """Composite health score (0-100) with weighted signal breakdown.

    Admin-only — aggregates gateway latency, error rate, Supabase status,
    worker health, alerts, and circuit breaker states into a single number.
    """
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    from observability.health_score import HealthSignals, compute_health_score

    # Gather signals from existing subsystems.
    signals = HealthSignals()

    # 1. Gateway metrics
    try:
        from core.gateway_metrics import get_metrics_collector
        collector = get_metrics_collector()
        snapshot = collector.snapshot()
        windows = snapshot.get("windows", {})
        w5m = windows.get("5m", {})
        signals.gateway_p95_ms = float(w5m.get("latency_p95_ms", 0))
        signals.error_rate_5m = float(w5m.get("error_rate", 0))
    except (ImportError, Exception):  # noqa: bare-except-ok
        pass

    # 2. Supabase reachability
    try:
        from web.gateway_app import _probe_supabase_readiness
        sb_status = await _probe_supabase_readiness()
        signals.supabase_ok = sb_status == "ok"
    except (ImportError, Exception):  # noqa: bare-except-ok
        pass

    # 3. Worker health from Supabase. Heartbeat rows (service_name='worker')
    #    feed the fleet signal; per-downstream rows plus this process's own
    #    breakers feed the circuit-breaker signal — see
    #    _apply_worker_health_rows for why they must not share rows.
    try:
        worker_signals = await _pgrest_service_get(
            "worker_health_signals",
            params={
                "select": "worker_name,service_name,breaker_state,error_rate_60s",
                "order": "updated_at.desc",
                "limit": "50",
            },
        )
        _apply_worker_health_rows(signals, worker_signals, _local_breaker_states())
    except (HTTPException, Exception):  # noqa: bare-except-ok
        pass

    # 4. Active alerts
    try:
        alerts = await _pgrest_service_get(
            "morpheuswire_usage_alerts",
            params={
                "team_id": f"eq.{team_id}",
                "acknowledged_at": "is.null",
                "select": "severity",
            },
        )
        for a in alerts:
            sev = str(a.get("severity") or "info")
            if sev == "critical":
                signals.critical_alerts += 1
            elif sev == "warning":
                signals.warning_alerts += 1
    except (HTTPException, Exception):  # noqa: bare-except-ok
        pass

    result = compute_health_score(signals)
    return JSONResponse({
        "health": result.to_dict(),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    })


@router.get("/{team_id}/observability/anomalies")
async def anomaly_detection_endpoint(
    team_id: str,
    request: Request,
) -> JSONResponse:
    """Run anomaly detection across error rates, latency, cost, and traffic.

    Admin-only — performs z-score analysis against recent metrics to detect
    spikes, surges, and cost velocity anomalies.
    """
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    from observability.anomaly_detector import run_anomaly_scan

    # Gather current metrics
    error_rate_5m = 0.0
    latency_p95 = 0.0
    current_rpm = 0.0
    historical_error_rates: list[float] = []
    historical_p95s: list[float] = []
    historical_rpms: list[float] = []

    try:
        from core.gateway_metrics import get_metrics_collector
        collector = get_metrics_collector()
        snapshot = collector.snapshot()
        windows = snapshot.get("windows", {})
        w5m = windows.get("5m", {})
        w1m = windows.get("1m", {})
        w15m = windows.get("15m", {})
        error_rate_5m = float(w5m.get("error_rate", 0))
        latency_p95 = float(w5m.get("latency_p95_ms", 0))
        current_rpm = float(w1m.get("requests_per_minute", 0))
        # Use multi-window data as historical baseline
        for w in [w1m, w5m, w15m]:
            er = float(w.get("error_rate", 0))
            lp = float(w.get("latency_p95_ms", 0))
            rpm = float(w.get("requests_per_minute", 0))
            if er > 0:
                historical_error_rates.append(er)
            if lp > 0:
                historical_p95s.append(lp)
            if rpm > 0:
                historical_rpms.append(rpm)
    except (ImportError, Exception):  # noqa: bare-except-ok
        pass

    # Cost data from trends
    current_daily_cost = 0.0
    historical_daily_costs: list[float] = []
    try:
        projects = await _pgrest_service_get(
            "morpheuswire_projects",
            params={"team_id": f"eq.{team_id}", "select": "id"},
        )
        project_ids = [p["id"] for p in projects if p.get("id")]
        if project_ids:
            since_7d = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
            usage_rows = await _pgrest_service_get(
                "morpheuswire_usage_jobs",
                params={
                    "team_id": f"eq.{team_id}",
                    "created_at": f"gte.{since_7d}",
                    "select": "id,created_at",
                    "limit": "5000",
                },
            )
            # usage_jobs.estimated_cost_usd is always 0; derive daily spend from
            # token_usage children (joined on usage_job_id) of these jobs.
            daily_costs: dict[str, float] = dict(
                _cost_by_day(await _token_cost_rows_for_jobs([str(r.get("id")) for r in usage_rows]))
            )
            if daily_costs:
                sorted_days = sorted(daily_costs.keys())
                historical_daily_costs = [daily_costs[d] for d in sorted_days[:-1]] if len(sorted_days) > 1 else []
                current_daily_cost = daily_costs.get(sorted_days[-1], 0) if sorted_days else 0
    except (HTTPException, Exception):  # noqa: bare-except-ok
        pass

    # Error type counts for burst detection
    error_type_counts: dict[str, int] = {}
    try:
        since_1h = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
        error_rows = await _pgrest_service_get(
            "morpheuswire_pipeline_events",
            params={
                "created_at": f"gte.{since_1h}",
                "level": "in.(error,critical)",
                "select": "error_type",
                "limit": "2000",
            },
        )
        for row in error_rows:
            et = str(row.get("error_type") or "unknown")
            error_type_counts[et] = error_type_counts.get(et, 0) + 1
    except (HTTPException, Exception):  # noqa: bare-except-ok
        pass

    anomalies = run_anomaly_scan(
        error_rate_5m=error_rate_5m,
        historical_error_rates=historical_error_rates,
        latency_p95_ms=latency_p95,
        historical_p95s=historical_p95s,
        current_daily_cost=current_daily_cost,
        historical_daily_costs=historical_daily_costs,
        current_rpm=current_rpm,
        historical_rpms=historical_rpms,
        error_type_counts=error_type_counts,
    )

    return JSONResponse({
        "anomalies": [a.to_dict() for a in anomalies],
        "scanned_at": datetime.now(timezone.utc).isoformat(),
    })


@router.get("/{team_id}/observability/audit-log")
async def audit_log_endpoint(
    team_id: str,
    request: Request,
    hours: int = Query(168, ge=1, le=720),
    actor: str = Query(None, description="Filter by actor email"),
    action: str = Query(None, description="Filter by action type"),
    resource_type: str = Query(None, description="Filter by resource type"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> JSONResponse:
    """Admin audit trail — every staff action recorded in the console.

    Super-admin only — shows who did what, when, with before/after diffs.
    """
    from web.gateway_app import ROLE_PRIORITY
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    if not _viewer_is_super_admin(viewer):
        raise HTTPException(status_code=403, detail="super_admin_required")

    since = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()

    params: dict[str, str] = {
        "created_at": f"gte.{since}",
        "select": (
            "id,actor_email,actor_role,action,resource_type,resource_id,"
            "team_id,before_state,after_state,metadata,created_at"
        ),
        "order": "created_at.desc",
        "limit": str(limit),
        "offset": str(offset),
    }
    if team_id != "platform":
        params["team_id"] = f"eq.{team_id}"
    if actor:
        params["actor_email"] = f"eq.{actor}"
    if action:
        params["action"] = f"eq.{action}"
    if resource_type:
        params["resource_type"] = f"eq.{resource_type}"

    from observability.audit_log import AUDIT_LOG_TABLE
    try:
        rows = await _pgrest_service_get(AUDIT_LOG_TABLE, params=params)
    except HTTPException:
        rows = []

    return JSONResponse({
        "audit_entries": rows,
        "limit": limit,
        "offset": offset,
        "window_hours": hours,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    })


@router.get("/{team_id}/observability/cost-recommendations")
async def cost_recommendations_endpoint(
    team_id: str,
    request: Request,
) -> JSONResponse:
    """AI-driven cost optimization recommendations.

    Admin-only — analyses recent usage patterns to suggest cost savings:
    - Models with high failure rates (wasted spend)
    - Underutilised compute sessions
    - Resolution tier optimisation (4K→2K for storyboards)
    - Batch scheduling suggestions for off-peak savings
    """
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    recommendations: list[dict[str, Any]] = []

    # Analyse token breakdown for waste patterns
    try:
        since_30d = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
        usage_rows = await _pgrest_service_get(
            "morpheuswire_usage_jobs",
            params={
                "team_id": f"eq.{team_id}",
                "created_at": f"gte.{since_30d}",
                "select": "id,job_type,status,estimated_cost_usd,handler,metadata",
                "order": "created_at.desc",
                "limit": "5000",
            },
        )

        # usage_jobs.estimated_cost_usd is always 0; overlay real per-job cost
        # from token_usage children so the waste analysis sees actual spend.
        _job_cost = await _job_cost_overlay(usage_rows)

        def _cost_of(r: dict[str, Any]) -> float:
            return _job_cost.get(str(r.get("id")), 0.0)

        total_cost = sum(_cost_of(r) for r in usage_rows)
        # Platform loss = failed + interrupted + canceled (error-recovery redos)
        # — not charged to users; this is the ops loss line.
        loss_cost = sum(
            _cost_of(r)
            for r in usage_rows
            if _usage_job_cost_class(r) == "platform_loss"
        )
        if total_cost > 0 and loss_cost / total_cost > 0.05:
            recommendations.append({
                "id": "high_failure_waste",
                "category": "waste_reduction",
                "severity": "warning" if loss_cost / total_cost > 0.15 else "info",
                "title": "High platform loss from error-recovery redos",
                "description": (
                    f"${loss_cost:.2f} of ${total_cost:.2f} (30d) is platform loss "
                    f"on failed/interrupted attempts ({loss_cost / total_cost:.1%}) "
                    f"— not charged to users. Investigate recurring recovery patterns."
                ),
                "estimated_savings_usd": round(loss_cost * 0.7, 2),
                "action": "Review Usage hub platform-loss jobs and error report",
            })

        # Handler-level analysis
        handler_costs: dict[str, dict[str, float]] = {}
        for r in usage_rows:
            handler = str(r.get("handler") or r.get("job_type") or "unknown")
            cost = _cost_of(r)
            is_loss = _usage_job_cost_class(r) == "platform_loss"
            if handler not in handler_costs:
                handler_costs[handler] = {"total": 0, "failed": 0, "count": 0}
            handler_costs[handler]["total"] += cost
            handler_costs[handler]["count"] += 1
            if is_loss:
                handler_costs[handler]["failed"] += cost

        for handler, stats in handler_costs.items():
            if stats["count"] >= 10 and stats["total"] > 0:
                fail_rate = stats["failed"] / stats["total"]
                if fail_rate > 0.2:
                    recommendations.append({
                        "id": f"handler_failure_{handler}",
                        "category": "handler_optimization",
                        "severity": "warning",
                        "title": f"Handler '{handler}' has high platform-loss cost",
                        "description": (
                            f"{fail_rate:.0%} of spend on '{handler}' "
                            f"(${stats['total']:.2f}) is platform loss from redos."
                        ),
                        "estimated_savings_usd": round(stats["failed"] * 0.6, 2),
                        "action": f"Review failure patterns for handler '{handler}'",
                    })

    except (HTTPException, Exception) as exc:  # noqa: bare-except-ok
        logger.debug("cost_recommendations_usage_analysis_error: %s", exc)

    # Infra cost analysis
    try:
        infra_rows = await _pgrest_service_get(
            "morpheuswire_infra_costs",
            params={
                "select": "service_kind,duration_ms,compute_cost_usd,ended_at,started_at",
                "order": "created_at.desc",
                "limit": "500",
            },
        )
        short_sessions = [
            r for r in infra_rows
            if (r.get("duration_ms") or 0) < 60000 and (r.get("duration_ms") or 0) > 0
        ]
        if len(short_sessions) > len(infra_rows) * 0.3 and len(infra_rows) > 10:
            short_cost = sum(float(r.get("compute_cost_usd") or 0) for r in short_sessions)
            recommendations.append({
                "id": "short_session_overhead",
                "category": "compute_optimization",
                "severity": "info",
                "title": "Many short compute sessions detected",
                "description": (
                    f"{len(short_sessions)} of {len(infra_rows)} recent sessions "
                    f"ran for <1 minute (${short_cost:.2f} total). Consider batching "
                    f"pipeline jobs to reduce cold-start overhead."
                ),
                "estimated_savings_usd": round(short_cost * 0.4, 2),
                "action": "Enable job batching in pipeline worker configuration",
            })
    except (HTTPException, Exception):  # noqa: bare-except-ok
        pass

    recommendations.sort(
        key=lambda r: {"critical": 0, "warning": 1, "info": 2}.get(r.get("severity", "info"), 3),
    )

    return JSONResponse({
        "recommendations": recommendations,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    })


@router.get("/{team_id}/observability/diagnostics")
async def diagnostics_endpoint(
    team_id: str,
    request: Request,
) -> JSONResponse:
    """One-click full system diagnostic.

    Admin-only — aggregates health score, anomalies, recent errors, traffic,
    worker status, and cost velocity into a single diagnostic report.
    """
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    diagnostic: dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "team_id": team_id,
    }

    # Health score
    try:
        from observability.health_score import HealthSignals, compute_health_score
        from core.gateway_metrics import get_metrics_collector

        signals = HealthSignals()
        collector = get_metrics_collector()
        snapshot = collector.snapshot()
        w5m = snapshot.get("windows", {}).get("5m", {})
        signals.gateway_p95_ms = float(w5m.get("latency_p95_ms", 0))
        signals.error_rate_5m = float(w5m.get("error_rate", 0))

        from web.gateway_app import _probe_supabase_readiness
        sb_status = await _probe_supabase_readiness()
        signals.supabase_ok = sb_status == "ok"

        result = compute_health_score(signals)
        diagnostic["health_score"] = result.to_dict()
    except Exception as exc:  # noqa: bare-except-ok
        diagnostic["health_score"] = {"error": str(exc)[:200]}

    # Recent errors (last 1h)
    try:
        since_1h = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat()
        errors = await _pgrest_service_get(
            "morpheuswire_pipeline_events",
            params={
                "created_at": f"gte.{since_1h}",
                "level": "in.(error,critical)",
                "select": "id,event,level,error_type,message,created_at",
                "order": "created_at.desc",
                "limit": "20",
            },
        )
        diagnostic["recent_errors"] = errors
        diagnostic["error_count_1h"] = len(errors)
    except Exception:  # noqa: bare-except-ok
        diagnostic["recent_errors"] = []
        diagnostic["error_count_1h"] = 0

    # Traffic snapshot
    try:
        from core.gateway_metrics import get_metrics_collector
        collector = get_metrics_collector()
        diagnostic["traffic"] = collector.snapshot()
    except Exception:  # noqa: bare-except-ok
        diagnostic["traffic"] = {}

    # Worker status
    try:
        workers = await _pgrest_service_get(
            "worker_health_signals",
            params={
                "select": "worker_name,breaker_state,error_rate_60s,concurrency_level,updated_at",
                "order": "updated_at.desc",
                "limit": "20",
            },
        )
        diagnostic["workers"] = workers
    except Exception:  # noqa: bare-except-ok
        diagnostic["workers"] = []

    # Active alerts
    try:
        alerts = await _pgrest_service_get(
            "morpheuswire_usage_alerts",
            params={
                "team_id": f"eq.{team_id}",
                "acknowledged_at": "is.null",
                "select": "id,alert_kind,severity,message,created_at",
                "order": "created_at.desc",
                "limit": "20",
            },
        )
        diagnostic["active_alerts"] = alerts
    except Exception:  # noqa: bare-except-ok
        diagnostic["active_alerts"] = []

    return JSONResponse(diagnostic)


@router.get("/{team_id}/observability/client-errors")
async def list_client_errors(
    team_id: str,
    request: Request,
    hours: int = Query(24, ge=1, le=168),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> JSONResponse:
    """List captured frontend client errors.

    Admin-only — surfaces errors reported by the studio ErrorBoundary
    so staff can diagnose frontend issues without requiring member
    reproduction steps.
    """
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    since = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat()

    try:
        rows = await _pgrest_service_get(
            "morpheuswire_client_errors",
            params={
                "created_at": f"gte.{since}",
                "select": (
                    "id,error_message,error_stack,component_stack,"
                    "url,user_agent,user_id,session_id,metadata,created_at"
                ),
                "order": "created_at.desc",
                "limit": str(limit),
                "offset": str(offset),
            },
        )
    except HTTPException:
        rows = []

    # Top error messages for quick triage
    msg_counts: dict[str, int] = {}
    for r in rows:
        msg = str(r.get("error_message") or "unknown")[:100]
        msg_counts[msg] = msg_counts.get(msg, 0) + 1

    top_messages = sorted(
        [{"message": k, "count": v} for k, v in msg_counts.items()],
        key=lambda x: x["count"],
        reverse=True,
    )[:10]

    return JSONResponse({
        "errors": rows,
        "top_messages": top_messages,
        "limit": limit,
        "offset": offset,
        "window_hours": hours,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    })


# ---------------------------------------------------------------------------
# Admin Console v2 — Centralized Operations Log, Agent API, Costs Overview,
# Staff / Members split, Worker Fleet, and Deployments.
# ---------------------------------------------------------------------------


@router.get("/{team_id}/operations/log")
async def operations_log(
    team_id: str,
    request: Request,
    project_id: str | None = Query(None),
    level: str | None = Query(None, description="info, warning, error, critical or comma-separated"),
    log_type: str | None = Query(None, alias="type", description="job, event, worker, system, deployment, user"),
    worker: str | None = Query(None),
    search: str | None = Query(None),
    since: str | None = Query(None, description="ISO timestamp"),
    until: str | None = Query(None, description="ISO timestamp"),
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> JSONResponse:
    """Unified operations log — single query across jobs, events, workers, deployments.

    The canonical operational data stream for the Admin Console Operations Log tab
    and for the Agent API. Returns a single time-ordered table of log entries
    from all operational subsystems.
    """
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    # Resolve team projects for scope
    team_projects = await _pgrest_service_get(
        "morpheuswire_projects",
        params={"team_id": f"eq.{team_id}", "select": "id"},
    )
    team_project_ids = {p["id"] for p in team_projects if p.get("id")}

    # Time bounds
    now = datetime.now(timezone.utc)
    since_dt = since or (now - timedelta(hours=24)).isoformat()
    until_dt = until or now.isoformat()

    entries: list[dict[str, Any]] = []

    # --- 1. Pipeline jobs as log entries ---
    if log_type is None or log_type in ("job", "all"):
        job_params: dict[str, str] = {
            "select": "id,project_id,job_key,status,target_phase,active_phase,progress,message,worker_name,created_at,started_at,completed_at,updated_at",
            "order": "updated_at.desc",
            "limit": str(min(limit * 2, 500)),
        }
        if team_project_ids:
            job_params["project_id"] = "in.(" + ",".join(team_project_ids) + ")"
        if project_id:
            job_params["project_id"] = f"eq.{project_id}"
        if since_dt:
            job_params["updated_at"] = f"gte.{since_dt}"
        if worker:
            job_params["worker_name"] = f"ilike.*{worker}*"
        if search:
            safe = search.replace("%", "").replace("*", "")[:200]
            job_params["or"] = f"(job_key.ilike.*{safe}*,message.ilike.*{safe}*)"

        try:
            job_rows = await _pgrest_service_get("morpheuswire_pipeline_jobs", params=job_params)
        except HTTPException:
            job_rows = []

        for row in job_rows:
            entries.append({
                "id": f"job:{row.get('id')}",
                "timestamp": row.get("updated_at") or row.get("created_at"),
                "project_id": row.get("project_id"),
                "type": "job",
                "level": _job_status_to_level(str(row.get("status") or "unknown")),
                "worker": row.get("worker_name"),
                "message": f"{row.get('job_key')} — {row.get('status')} (phase {row.get('active_phase') or row.get('target_phase') or '?'}, {row.get('progress') or 0}%)",
                "details": {
                    "job_key": row.get("job_key"),
                    "status": row.get("status"),
                    "progress": row.get("progress"),
                    "phase": row.get("active_phase") or row.get("target_phase"),
                    "started_at": row.get("started_at"),
                    "completed_at": row.get("completed_at"),
                },
            })

    # --- 2. Pipeline events as log entries ---
    if log_type is None or log_type in ("event", "all"):
        evt_params: dict[str, str] = {
            "select": "id,project_id,job_key,event,level,phase,message,error_type,details,created_at,resolved_at,resolved_by,resolution_note,repeat_count,last_seen_at",
            "order": "created_at.desc",
            "limit": str(min(limit * 2, 500)),
        }
        if team_project_ids:
            evt_params["project_id"] = "in.(" + ",".join(team_project_ids) + ")"
        if project_id:
            evt_params["project_id"] = f"eq.{project_id}"
        if since_dt:
            evt_params["created_at"] = f"gte.{since_dt}"
        if until_dt:
            evt_params["and"] = f"(created_at.lte.{until_dt})"
        if level:
            if "," in level:
                evt_params["level"] = f"in.({level})"
            else:
                evt_params["level"] = f"eq.{level}"
        if search:
            safe = search.replace("%", "").replace("*", "")[:200]
            evt_params["or"] = f"(message.ilike.*{safe}*,error_type.ilike.*{safe}*,event.ilike.*{safe}*)"

        try:
            evt_rows = await _pgrest_service_get("morpheuswire_pipeline_events", params=evt_params)
        except HTTPException:
            evt_rows = []

        for row in evt_rows:
            entries.append({
                "id": f"evt:{row.get('id')}",
                "timestamp": row.get("created_at"),
                "project_id": row.get("project_id"),
                "type": "event",
                "level": row.get("level", "info"),
                "worker": row.get("job_key"),
                "message": row.get("message") or row.get("event") or "—",
                "details": {
                    "event": row.get("event"),
                    "error_type": row.get("error_type"),
                    "phase": row.get("phase"),
                    "resolved_at": row.get("resolved_at"),
                    "resolved_by": row.get("resolved_by"),
                    "resolution_note": row.get("resolution_note"),
                    "repeat_count": int(row.get("repeat_count") or 1),
                    "last_seen_at": row.get("last_seen_at"),
                },
            })

    # --- 3. Worker health signals as log entries ---
    if log_type is None or log_type in ("worker", "system", "all"):
        try:
            wkr_rows = await _pgrest_service_get(
                "worker_health_signals",
                params={
                    "select": "worker_name,service_name,breaker_state,error_rate_60s,avg_latency_ms,p99_latency_ms,concurrency_level,updated_at",
                    "order": "updated_at.desc",
                    "limit": str(min(limit, 200)),
                },
            )
        except HTTPException:
            wkr_rows = []

        for row in wkr_rows:
            breaker = str(row.get("breaker_state") or "closed")
            level_w = "error" if breaker == "open" else ("warning" if float(row.get("error_rate_60s") or 0) > 0.1 else "info")
            entries.append({
                "id": f"wkr:{row.get('worker_name')}:{row.get('updated_at')}",
                "timestamp": row.get("updated_at"),
                "project_id": None,
                "type": "worker",
                "level": level_w,
                "worker": row.get("worker_name"),
                "message": f"Worker {row.get('worker_name')} — breaker:{breaker}, error_rate:{float(row.get('error_rate_60s') or 0):.2%}, p99:{float(row.get('p99_latency_ms') or 0):.0f}ms",
                "details": {
                    "service_name": row.get("service_name"),
                    "breaker_state": breaker,
                    "error_rate_60s": float(row.get("error_rate_60s") or 0),
                    "avg_latency_ms": float(row.get("avg_latency_ms") or 0),
                    "p99_latency_ms": float(row.get("p99_latency_ms") or 0),
                    "concurrency_level": int(row.get("concurrency_level") or 4),
                },
            })

    # --- 4. Gateway metrics snapshots as system log entries ---
    if log_type is None or log_type in ("system", "all"):
        try:
            from core.gateway_metrics import get_metrics_collector
            collector = get_metrics_collector()
            metrics = collector.snapshot()
            windows = metrics.get("windows", {})
            w5m = windows.get("5m", {})
            entries.append({
                "id": f"sys:gateway:{now.isoformat()}",
                "timestamp": now.isoformat(),
                "project_id": None,
                "type": "system",
                "level": "warning" if float(w5m.get("error_rate", 0)) > 0.05 else "info",
                "worker": "gateway",
                "message": f"Gateway — {w5m.get('requests_per_minute', 0):.0f} rpm, error_rate {float(w5m.get('error_rate', 0)):.2%}, p95 {float(w5m.get('latency_p95_ms', 0)):.0f}ms",
                "details": {"windows": windows, "by_category_5m": metrics.get("by_category_5m", {})},
            })
        except Exception:
            pass

    # --- Sort, filter, paginate ---
    entries.sort(key=lambda e: e.get("timestamp") or "", reverse=True)

    # Apply level filter post-hoc for non-event types
    if level:
        allowed_levels = {l.strip() for l in level.split(",")}
        entries = [e for e in entries if e.get("level") in allowed_levels]

    total = len(entries)
    page = entries[offset:offset + limit]

    return JSONResponse({
        "entries": page,
        "total": total,
        "limit": limit,
        "offset": offset,
        "filters": {
            "project_id": project_id,
            "level": level,
            "type": log_type,
            "worker": worker,
            "search": search,
            "since": since_dt,
            "until": until_dt,
        },
        "generated_at": now.isoformat(),
    })


def _job_status_to_level(status: str) -> str:
    return {"error": "error", "failed": "error", "running": "info", "complete": "info", "queued": "info"}.get(status, "info")


@router.post("/{team_id}/agent/query")
async def agent_query(
    team_id: str,
    request: Request,
) -> JSONResponse:
    """Agent API — centralized cross-table search for AI agents and operators.

    Body schema:
      {
        "query": "free-text search string",
        "tables": ["jobs", "events", "workers", "projects", "members", "costs"],
        "filters": {
          "project_id": "...",
          "level": "error",
          "since": "2026-05-01T00:00:00Z",
          "until": "2026-05-09T23:59:59Z"
        },
        "limit": 50,
        "group_by": "project" | "hour" | null
      }

    Returns a unified result set with table attribution so agents can reason
    across the entire platform state in a single call.
    """
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    try:
        body = await request.json()
    except Exception:
        body = {}

    query_text = str((body or {}).get("query") or "").strip()
    tables = (body or {}).get("tables") or ["jobs", "events", "workers", "projects"]
    if isinstance(tables, str):
        tables = [t.strip() for t in tables.split(",")]
    filters = (body or {}).get("filters") or {}
    limit = min(int((body or {}).get("limit") or 50), 200)
    group_by = (body or {}).get("group_by")

    since_filter = filters.get("since")
    until_filter = filters.get("until")
    project_filter = filters.get("project_id")
    level_filter = filters.get("level")

    # Resolve team projects
    team_projects = await _pgrest_service_get(
        "morpheuswire_projects",
        params={"team_id": f"eq.{team_id}", "select": "id,name"},
    )
    team_project_ids = {p["id"] for p in team_projects if p.get("id")}
    project_name_map = {p["id"]: p.get("name") or p["id"] for p in team_projects}

    results: list[dict[str, Any]] = []

    # --- jobs ---
    if "jobs" in tables:
        job_params: dict[str, str] = {
            "select": "id,project_id,job_key,status,target_phase,active_phase,progress,message,worker_name,created_at,started_at,completed_at,updated_at",
            "order": "updated_at.desc",
            "limit": str(limit),
        }
        if team_project_ids:
            job_params["project_id"] = "in.(" + ",".join(team_project_ids) + ")"
        if project_filter:
            job_params["project_id"] = f"eq.{project_filter}"
        if since_filter:
            job_params["updated_at"] = f"gte.{since_filter}"
        if query_text:
            safe = query_text.replace("%", "").replace("*", "")[:200]
            job_params["or"] = f"(job_key.ilike.*{safe}*,message.ilike.*{safe}*)"

        try:
            rows = await _pgrest_service_get("morpheuswire_pipeline_jobs", params=job_params)
        except HTTPException:
            rows = []

        for row in rows:
            results.append({
                "table": "jobs",
                "id": row.get("id"),
                "project_id": row.get("project_id"),
                "project_name": project_name_map.get(row.get("project_id")),
                "timestamp": row.get("updated_at") or row.get("created_at"),
                "title": row.get("job_key"),
                "status": row.get("status"),
                "summary": row.get("message") or f"phase {row.get('active_phase') or row.get('target_phase')} — {row.get('progress', 0)}%",
                "data": row,
            })

    # --- events ---
    if "events" in tables:
        evt_params: dict[str, str] = {
            "select": "id,project_id,job_key,event,level,phase,message,error_type,details,created_at,resolved_at,resolved_by,resolution_note,repeat_count,last_seen_at",
            "order": "created_at.desc",
            "limit": str(limit),
        }
        if team_project_ids:
            evt_params["project_id"] = "in.(" + ",".join(team_project_ids) + ")"
        if project_filter:
            evt_params["project_id"] = f"eq.{project_filter}"
        if since_filter:
            evt_params["created_at"] = f"gte.{since_filter}"
        if until_filter:
            evt_params["and"] = f"(created_at.lte.{until_filter})"
        if level_filter:
            evt_params["level"] = f"eq.{level_filter}"
        if query_text:
            safe = query_text.replace("%", "").replace("*", "")[:200]
            evt_params["or"] = f"(message.ilike.*{safe}*,error_type.ilike.*{safe}*,event.ilike.*{safe}*)"

        try:
            rows = await _pgrest_service_get("morpheuswire_pipeline_events", params=evt_params)
        except HTTPException:
            rows = []

        for row in rows:
            results.append({
                "table": "events",
                "id": row.get("id"),
                "project_id": row.get("project_id"),
                "project_name": project_name_map.get(row.get("project_id")),
                "timestamp": row.get("created_at"),
                "title": row.get("event"),
                "level": row.get("level"),
                "status": "resolved" if row.get("resolved_at") else "open",
                "summary": row.get("message") or row.get("error_type") or "—",
                "data": row,
            })

    # --- workers ---
    if "workers" in tables:
        try:
            rows = await _pgrest_service_get(
                "worker_health_signals",
                params={
                    "select": "worker_name,service_name,breaker_state,error_rate_60s,avg_latency_ms,p99_latency_ms,concurrency_level,updated_at",
                    "order": "updated_at.desc",
                    "limit": str(limit),
                },
            )
        except HTTPException:
            rows = []

        for row in rows:
            breaker = str(row.get("breaker_state") or "closed")
            results.append({
                "table": "workers",
                "id": row.get("worker_name"),
                "project_id": None,
                "project_name": None,
                "timestamp": row.get("updated_at"),
                "title": row.get("worker_name"),
                "status": breaker,
                "level": "error" if breaker == "open" else ("warning" if float(row.get("error_rate_60s") or 0) > 0.1 else "info"),
                "summary": f"service={row.get('service_name')} error_rate={float(row.get('error_rate_60s') or 0):.2%} p99={float(row.get('p99_latency_ms') or 0):.0f}ms",
                "data": row,
            })

    # --- projects ---
    if "projects" in tables:
        prj_params: dict[str, str] = {
            "select": "id,name,status,created_at,updated_at,team_id",
            "order": "updated_at.desc",
            "limit": str(limit),
        }
        if team_project_ids:
            prj_params["id"] = "in.(" + ",".join(team_project_ids) + ")"
        if project_filter:
            prj_params["id"] = f"eq.{project_filter}"
        if query_text:
            safe = query_text.replace("%", "").replace("*", "")[:200]
            prj_params["or"] = f"(name.ilike.*{safe}*,id.ilike.*{safe}*)"

        try:
            rows = await _pgrest_service_get("morpheuswire_projects", params=prj_params)
        except HTTPException:
            rows = []

        # The project table is an artifact mirror. Operational queries must
        # project current execution from the same durable jobs as workers.
        from core.runtime_consistency import project_runtime_projection
        from core.logging import configure_logging, log_event
        import logging
        runtime_jobs: dict[str, list[dict[str, Any]]] = {}
        project_ids = [str(row["id"]) for row in rows if row.get("id")]
        for offset_index in range(0, len(project_ids), 20):
            job_rows = await _pgrest_service_get("morpheuswire_pipeline_jobs", params={
                "project_id": "in.(" + ",".join(project_ids[offset_index:offset_index + 20]) + ")",
                "select": "project_id,job_key,status,message,payload",
            })
            for job in job_rows:
                runtime_jobs.setdefault(str(job.get("project_id")), []).append(job)
        projected_rows = []
        for row in rows:
            projected, anomalies = project_runtime_projection(row, runtime_jobs.get(str(row.get("id")), []))
            projected_rows.append(projected)
            for anomaly in anomalies:
                log_event(configure_logging("web-gateway"), logging.WARNING,
                          "project_runtime_inconsistency", project_id=row.get("id"),
                          anomaly_type=anomaly, error_type=anomaly)
        rows = projected_rows

        for row in rows:
            results.append({
                "table": "projects",
                "id": row.get("id"),
                "project_id": row.get("id"),
                "project_name": row.get("name") or row.get("id"),
                "timestamp": row.get("updated_at") or row.get("created_at"),
                "title": row.get("name"),
                "status": row.get("status"),
                "summary": f"status={row.get('status')} team={row.get('team_id')}",
                "data": row,
            })

    # --- members (access_grants) ---
    if "members" in tables:
        mem_params: dict[str, str] = {
            "select": "id,email,role,permissions,expires_at,granted_by_email,revoked_at,created_at,updated_at",
            "order": "created_at.desc",
            "limit": str(limit),
        }
        if query_text:
            safe = query_text.replace("%", "").replace("*", "")[:200]
            mem_params["or"] = f"(email.ilike.*{safe}*,role.ilike.*{safe}*)"
        try:
            rows = await _pgrest_service_get("access_grants", params=mem_params)
        except HTTPException:
            rows = []

        # Expiry comparison stamp. `now` was never bound in this scope, so any
        # access_grant carrying an `expires_at` (every trial grant does) raised
        # NameError and took the whole agent-query response down with it.
        #
        # Compare parsed instants, not raw strings: a lexical compare is only
        # correct while every stored value uses one identical UTC spelling.
        # "2026-07-26T14:00:00+02:00" sorts above "2026-07-26T12:30:00+00:00"
        # yet is the earlier instant, so a grant that expired half an hour ago
        # would render as active.
        grant_now = datetime.now(timezone.utc)

        def _grant_expired(raw: Any) -> bool:
            """Whether an access_grant's ``expires_at`` is in the past.

            Empty or unparseable stamps read as non-expiring: a formatting
            quirk must not silently revoke someone's access. Naive stamps are
            assumed UTC, matching how the column is written.
            """
            text = str(raw or "").strip()
            if not text:
                return False
            if text.endswith(("Z", "z")):
                text = f"{text[:-1]}+00:00"
            try:
                parsed = datetime.fromisoformat(text)
            except ValueError:
                # Unparseable stamp: treat as non-expiring rather than
                # silently revoking a grant on a formatting quirk.
                return False
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=timezone.utc)
            return parsed < grant_now

        for row in rows:
            results.append({
                "table": "members",
                "id": row.get("id"),
                "project_id": None,
                "project_name": None,
                "timestamp": row.get("updated_at") or row.get("created_at"),
                "title": row.get("email"),
                "status": "revoked" if row.get("revoked_at") else ("expired" if _grant_expired(row.get("expires_at")) else "active"),
                "summary": f"role={row.get('role')} granted_by={row.get('granted_by_email')}",
                "data": row,
            })

    # --- costs ---
    if "costs" in tables:
        cost_params: dict[str, str] = {
            "select": "id,project_id,job_type,phase,handler,status,estimated_cost_usd,created_at",
            "order": "created_at.desc",
            "limit": str(limit),
        }
        if team_project_ids:
            cost_params["project_id"] = "in.(" + ",".join(team_project_ids) + ")"
        if project_filter:
            cost_params["project_id"] = f"eq.{project_filter}"
        if since_filter:
            cost_params["created_at"] = f"gte.{since_filter}"
        if query_text:
            safe = query_text.replace("%", "").replace("*", "")[:200]
            cost_params["or"] = f"(job_type.ilike.*{safe}*,handler.ilike.*{safe}*)"

        try:
            rows = await _pgrest_service_get("morpheuswire_usage_jobs", params=cost_params)
        except HTTPException:
            rows = []

        # usage_jobs.estimated_cost_usd is always 0; overlay real per-job cost
        # summed from token_usage children (joined on usage_job_id).
        job_cost = await _job_cost_overlay(rows)
        for row in rows:
            cost = job_cost.get(str(row.get("id")), 0.0)
            results.append({
                "table": "costs",
                "id": row.get("id"),
                "project_id": row.get("project_id"),
                "project_name": project_name_map.get(row.get("project_id")),
                "timestamp": row.get("created_at"),
                "title": row.get("job_type"),
                "status": row.get("status"),
                "summary": f"${cost:.4f} — {row.get('handler') or 'unknown'}",
                "estimated_cost_usd": round(cost, 6),
                "data": row,
            })

    # Sort and optionally group
    results.sort(key=lambda r: r.get("timestamp") or "", reverse=True)

    grouped = None
    if group_by == "project":
        grouped = {}
        for r in results:
            pid = r.get("project_id") or "_platform"
            grouped.setdefault(pid, []).append(r)
    elif group_by == "hour":
        grouped = {}
        for r in results:
            ts = str(r.get("timestamp") or "")[:13]
            grouped.setdefault(ts or "unknown", []).append(r)

    return JSONResponse({
        "results": results[:limit] if grouped is None else None,
        "grouped": grouped,
        "count": len(results),
        "query": query_text,
        "tables": tables,
        "filters": filters,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    })


async def _token_cost_rows_for_jobs(
    job_ids: list[str], *, chunk: int = 200
) -> list[dict[str, Any]]:
    """Fetch token_usage cost rows for the given usage_job_ids (chunked by URL).

    ``morpheuswire_usage_jobs.estimated_cost_usd`` is never populated — real cost
    is recorded per API call in ``morpheuswire_token_usage`` and linked back via
    ``usage_job_id``. The caller passes job ids it has ALREADY team/RLS-scoped, so
    the child token rows inherit that scoping (no extra team filter needed here).
    Returns rows with canonical and fallback estimate cost.
    """
    ids = [str(j) for j in job_ids if j]
    rows: list[dict[str, Any]] = []
    for i in range(0, len(ids), chunk):
        batch = ids[i : i + chunk]
        try:
            rows.extend(
                await _pgrest_service_get(
                    "morpheuswire_token_usage",
                    params={
                        "select": "usage_job_id,canonical_cost_usd,estimated_cost_usd,created_at",
                        "usage_job_id": "in.(" + ",".join(batch) + ")",
                        "limit": "100000",
                    },
                )
            )
        except HTTPException:
            continue
    return rows


def _cost_by_job(token_rows: list[dict[str, Any]]) -> dict[str, float]:
    """Sum token_usage cost grouped by usage_job_id."""
    out: dict[str, float] = defaultdict(float)
    for row in token_rows:
        jid = row.get("usage_job_id")
        if jid:
            value = row.get("canonical_cost_usd")
            out[str(jid)] += float(
                value if value is not None else row.get("estimated_cost_usd") or 0
            )
    return out


def _usage_job_cost_class(job_row: dict[str, Any]) -> str:
    """Billable vs platform-loss classification for a usage_job row."""
    try:
        from persistence.usage import usage_job_cost_class
    except Exception:  # pragma: no cover
        usage_job_cost_class = None  # type: ignore[assignment]
    meta = job_row.get("metadata") if isinstance(job_row.get("metadata"), dict) else {}
    explicit = str(meta.get("cost_class") or "").strip().lower()
    if explicit in {"billable", "platform_loss", "in_flight"}:
        return explicit
    if usage_job_cost_class is not None:
        return usage_job_cost_class(job_row.get("status"))
    status = str(job_row.get("status") or "").strip().lower()
    if status == "succeeded":
        return "billable"
    if status in {"failed", "error", "interrupted", "canceled"}:
        return "platform_loss"
    if status in {"running", "queued"}:
        return "in_flight"
    return "unknown"


def _split_api_cost_by_class(
    token_rows: list[dict[str, Any]],
    usage_job_rows: list[dict[str, Any]],
) -> dict[str, float]:
    """Split token_usage spend into billable vs platform_loss via parent job status."""
    class_by_job: dict[str, str] = {}
    for job in usage_job_rows:
        jid = str(job.get("id") or "")
        if jid:
            class_by_job[jid] = _usage_job_cost_class(job)

    billable = 0.0
    platform_loss = 0.0
    unattributed = 0.0
    for row in token_rows:
        value = row.get("canonical_cost_usd")
        cost = float(value if value is not None else row.get("estimated_cost_usd") or 0)
        jid = str(row.get("usage_job_id") or "")
        cost_class = class_by_job.get(jid) if jid else None
        if cost_class == "billable":
            billable += cost
        elif cost_class == "platform_loss":
            platform_loss += cost
        elif cost_class == "in_flight":
            # In-flight spend is not yet settled; treat as potential billable
            # for operator visibility (hold still open).
            billable += cost
        else:
            # No parent job or unknown status — still real spend; surface as
            # unattributed so totals reconcile, not silently dropped.
            unattributed += cost
    return {
        "billable_usd": round(billable, 6),
        "platform_loss_usd": round(platform_loss, 6),
        "unattributed_usd": round(unattributed, 6),
        "total_usd": round(billable + platform_loss + unattributed, 6),
    }


def _cost_by_day(token_rows: list[dict[str, Any]]) -> dict[str, float]:
    """Sum token_usage cost grouped by YYYY-MM-DD (created_at)."""
    out: dict[str, float] = defaultdict(float)
    for row in token_rows:
        day = str(row.get("created_at") or "")[:10]
        if day:
            value = row.get("canonical_cost_usd")
            out[day] += float(value if value is not None else row.get("estimated_cost_usd") or 0)
    return out


async def _job_cost_overlay(job_rows: list[dict[str, Any]]) -> dict[str, float]:
    """{usage_job_id: real_cost} for a list of usage_job rows (by their ids)."""
    return _cost_by_job(
        await _token_cost_rows_for_jobs([str(r.get("id")) for r in job_rows if r.get("id")])
    )


def _cost_period_bounds(period: str | None) -> tuple[str, datetime, datetime]:
    if period:
        try:
            year_s, month_s = period.split("-", 1)
            year = int(year_s)
            month = int(month_s)
            if month < 1 or month > 12:
                raise ValueError
            month_start = datetime(year, month, 1, tzinfo=timezone.utc)
        except ValueError:
            raise HTTPException(status_code=400, detail="invalid_period_format")
    else:
        today = date.today()
        month_start = datetime(today.year, today.month, 1, tzinfo=timezone.utc)
    if month_start.month == 12:
        month_end = datetime(month_start.year + 1, 1, 1, tzinfo=timezone.utc)
    else:
        month_end = datetime(month_start.year, month_start.month + 1, 1, tzinfo=timezone.utc)
    return period or month_start.strftime("%Y-%m"), month_start, month_end


async def _cost_reporting_rows(
    team_id: str,
    *,
    month_start: datetime,
    month_end: datetime,
) -> dict[str, list[dict[str, Any]]]:
    project_params = {
        "team_id": f"eq.{team_id}",
        "select": "id,name,description,owner_user_id,owner_email,status,progress,current_gate,team_id,created_at,updated_at",
        "order": "updated_at.desc",
        "limit": "5000",
    }
    try:
        project_rows = await _pgrest_service_get("user_projects", params=project_params)
    except HTTPException:
        project_rows = []

    if not project_rows:
        try:
            project_rows = await _pgrest_service_get(
                "morpheuswire_projects",
                params={
                    "team_id": f"eq.{team_id}",
                    "select": "id,name,owner_user_id,status,team_id,created_at,updated_at",
                    "order": "updated_at.desc",
                    "limit": "5000",
                },
            )
        except HTTPException:
            project_rows = []

    token_params = {
        "team_id": f"eq.{team_id}",
        "created_at": f"gte.{month_start.isoformat()}",
        "and": f"(created_at.lt.{month_end.isoformat()})",
        "select": (
            "id,usage_job_id,project_id,team_id,provider,model,request_kind,input_tokens,output_tokens,"
            "reasoning_tokens,cached_input_tokens,canonical_cost_usd,"
            "canonical_cost_source,estimated_cost_usd,metadata,created_at"
        ),
        "order": "created_at.desc",
        "limit": "50000",
    }
    try:
        token_rows = await _pgrest_service_get("morpheuswire_token_usage", params=token_params)
    except HTTPException:
        token_rows = []
    # Downstream mechanical/API contracts still name this field
    # estimated_cost_usd. Populate it with the canonical truth so every
    # existing rollup moves to invoice/provider truth without a UI break.
    for token_row in token_rows:
        canonical = token_row.get("canonical_cost_usd")
        if canonical is not None:
            token_row["estimated_cost_usd"] = canonical

    job_params = {
        "team_id": f"eq.{team_id}",
        "created_at": f"gte.{month_start.isoformat()}",
        "and": f"(created_at.lt.{month_end.isoformat()})",
        "select": "id,project_id,job_type,handler,status,estimated_cost_usd,metadata,created_at",
        "order": "created_at.desc",
        "limit": "50000",
    }
    try:
        job_rows = await _pgrest_service_get("morpheuswire_usage_jobs", params=job_params)
    except HTTPException:
        job_rows = []

    infra_daily_params = {
        "team_id": f"eq.{team_id}",
        "day": f"gte.{month_start.date().isoformat()}",
        "and": f"(day.lt.{month_end.date().isoformat()})",
        "select": "service_kind,day,compute_cost_usd,network_cost_usd,storage_cost_usd,total_cost_usd",
        "order": "day.desc",
    }
    try:
        infra_daily_rows = await _pgrest_service_get("morpheuswire_infra_cost_daily", params=infra_daily_params)
    except HTTPException:
        infra_daily_rows = []

    infra_session_params = {
        "team_id": f"eq.{team_id}",
        "started_at": f"gte.{month_start.isoformat()}",
        "and": f"(started_at.lt.{month_end.isoformat()})",
        "select": "id,project_id,service_kind,total_cost_usd,started_at",
        "order": "started_at.desc",
        "limit": "50000",
    }
    try:
        infra_rows = await _pgrest_service_get("morpheuswire_infra_costs", params=infra_session_params)
    except HTTPException:
        infra_rows = []

    event_params = {
        "team_id": f"eq.{team_id}",
        "created_at": f"gte.{month_start.isoformat()}",
        "and": f"(created_at.lt.{month_end.isoformat()})",
        "select": "id,project_id,level,event,message,details,created_at",
        "order": "created_at.desc",
        "limit": "50000",
    }
    try:
        event_rows = await _pgrest_service_get("morpheuswire_pipeline_events", params=event_params)
    except HTTPException:
        event_rows = []

    return {
        "projects": project_rows,
        "tokens": token_rows,
        "usage_jobs": job_rows,
        "infra_daily": infra_daily_rows,
        "infra_sessions": infra_rows,
        "pipeline_events": event_rows,
    }


@router.get("/{team_id}/costs/overview")
async def costs_overview(
    team_id: str,
    request: Request,
    period: str | None = Query(None, description="YYYY-MM. Default = current month."),
) -> JSONResponse:
    """Cost overview: per-model costs plus mechanical per-project reporting."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    period_label, month_start, month_end = _cost_period_bounds(period)
    rows = await _cost_reporting_rows(team_id, month_start=month_start, month_end=month_end)
    token_rows = rows["tokens"]
    job_rows = rows["usage_jobs"]
    infra_rows = rows["infra_daily"]
    infra_session_rows = rows["infra_sessions"]
    mechanical = build_mechanical_breakdown(
        project_rows=rows["projects"],
        token_rows=token_rows,
        usage_job_rows=job_rows,
        pipeline_event_rows=rows["pipeline_events"],
        infra_rows=infra_session_rows,
        projects_root=default_projects_root(),
    )

    # Aggregate per-model
    model_breakdown: dict[str, dict[str, Any]] = {}
    source_totals: dict[str, dict[str, Any]] = {}
    total_external = 0.0

    for row in token_rows:
        provider = str(row.get("provider") or "unknown")
        model = str(row.get("model") or "unknown")
        canonical = row.get("canonical_cost_usd")
        cost = float(canonical if canonical is not None else row.get("estimated_cost_usd") or 0)
        key = f"{provider}:{model}"

        if key not in model_breakdown:
            model_breakdown[key] = {
                "provider": provider,
                "model": model,
                "source": _provider_to_source(provider),
                "calls": 0,
                "input_tokens": 0,
                "output_tokens": 0,
                "reasoning_tokens": 0,
                "cached_tokens": 0,
                "avg_cost": 0.0,
                "total": 0.0,
            }
        entry = model_breakdown[key]
        entry["calls"] += 1
        entry["input_tokens"] += int(row.get("input_tokens") or 0)
        entry["output_tokens"] += int(row.get("output_tokens") or 0)
        entry["reasoning_tokens"] += int(row.get("reasoning_tokens") or 0)
        entry["cached_tokens"] += int(row.get("cached_input_tokens") or 0)
        entry["total"] += cost
        total_external += cost

    for entry in model_breakdown.values():
        entry["avg_cost"] = round(entry["total"] / max(entry["calls"], 1), 4)
        entry["total"] = round(entry["total"], 4)
        src = entry["source"]
        if src not in source_totals:
            source_totals[src] = {"source": src, "calls": 0, "cost": 0.0}
        source_totals[src]["calls"] += entry["calls"]
        source_totals[src]["cost"] += entry["total"]

    # Infra rollup
    infra_total = 0.0
    infra_by_service: dict[str, float] = {}
    for row in infra_rows:
        svc = str(row.get("service_kind") or "unknown")
        cost = float(row.get("total_cost_usd") or 0)
        infra_total += cost
        infra_by_service[svc] = infra_by_service.get(svc, 0.0) + cost
    if not infra_rows:
        for row in infra_session_rows:
            svc = str(row.get("service_kind") or "unknown")
            cost = float(row.get("total_cost_usd") or 0)
            infra_total += cost
            infra_by_service[svc] = infra_by_service.get(svc, 0.0) + cost

    # Source totals include infra
    if infra_total > 0:
        source_totals["Infra"] = {
            "source": "Infra",
            "calls": len(infra_rows) or len(infra_session_rows),
            "cost": round(infra_total, 4),
        }

    project_costs = []
    for entry in mechanical["projects"]:
        project_costs.append({
            "project_id": entry["project_id"],
            "project_name": entry.get("project_name"),
            "jobs": int((entry.get("observability") or {}).get("usage_jobs") or 0),
            "replicate": float((entry.get("cost") or {}).get("replicate") or 0),
            "xai": float((entry.get("cost") or {}).get("xai") or 0),
            "elevenlabs": float((entry.get("cost") or {}).get("elevenlabs") or 0),
            "infra": float((entry.get("cost") or {}).get("infra") or 0),
            "total": float((entry.get("cost") or {}).get("total") or 0),
            "input_tokens": int((entry.get("usage") or {}).get("input_tokens") or 0),
            "media_generation_calls": int((entry.get("usage") or {}).get("media_generation_calls") or 0),
            "image_generations": int((entry.get("usage") or {}).get("image_generations") or 0),
            "video_generations": int((entry.get("usage") or {}).get("video_generations") or 0),
            "onboarding_bytes": int((entry.get("mechanics") or {}).get("onboarding_bytes") or 0),
            "source_text_bytes": int((entry.get("mechanics") or {}).get("source_text_bytes") or 0),
            "warning_events": int((entry.get("observability") or {}).get("warning_events") or 0),
            "error_events": int((entry.get("observability") or {}).get("error_events") or 0),
        })

    # Grand total
    grand_total = round(total_external + infra_total, 4)
    project_attributed_infra = round(float((mechanical.get("totals") or {}).get("infra_cost") or 0), 4)
    unattributed_infra = round(max(0.0, infra_total - project_attributed_infra), 4)

    # User-billable vs platform-loss (error-recovery redos / failed attempts).
    api_charge_split = _split_api_cost_by_class(token_rows, job_rows)

    return JSONResponse({
        "period": period_label,
        "month_start": month_start.isoformat(),
        "month_end": month_end.isoformat(),
        "source_breakdown": sorted(source_totals.values(), key=lambda x: x["cost"], reverse=True),
        "model_breakdown": sorted(model_breakdown.values(), key=lambda x: x["total"], reverse=True),
        "project_costs": sorted(project_costs, key=lambda x: x["total"], reverse=True),
        "mechanical_totals": mechanical["totals"],
        "mechanical_breakdown": mechanical["projects"],
        "infra_by_service": {k: round(v, 4) for k, v in sorted(infra_by_service.items(), key=lambda x: x[1], reverse=True)},
        "totals": {
            "external_api": round(total_external, 4),
            "billable_api": api_charge_split["billable_usd"],
            "platform_loss_api": api_charge_split["platform_loss_usd"],
            "unattributed_api": api_charge_split["unattributed_usd"],
            "infra": round(infra_total, 4),
            "project_attributed_infra": project_attributed_infra,
            "unattributed_infra": unattributed_infra,
            "grand_total": grand_total,
        },
        "charge_split": {
            "billable_usd": api_charge_split["billable_usd"],
            "platform_loss_usd": api_charge_split["platform_loss_usd"],
            "unattributed_usd": api_charge_split["unattributed_usd"],
            "note": (
                "Billable API spend is charged to users on successful job settlement. "
                "Platform loss is error-recovery redos, interrupted deploys, and failed "
                "attempts — tracked for ops, not charged to the user."
            ),
        },
        "cost_reconciliation": {
            "project_attributed_infra": project_attributed_infra,
            "unattributed_infra": unattributed_infra,
            "note": (
                "Infrastructure totals use service-level Railway rollups. Project rows only include sessions "
                "with a project_id, so unattributed infrastructure is shown separately instead of being hidden."
            ),
        },
        "generated_at": datetime.now(timezone.utc).isoformat(),
    })


@router.get("/{team_id}/projects/mechanical")
async def team_projects_mechanical(
    team_id: str,
    request: Request,
    period: str | None = Query(None, description="YYYY-MM. Default = current month."),
) -> JSONResponse:
    """Mechanical per-project reporting for the Projects tab."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])
    period_label, month_start, month_end = _cost_period_bounds(period)
    rows = await _cost_reporting_rows(team_id, month_start=month_start, month_end=month_end)
    mechanical = build_mechanical_breakdown(
        project_rows=rows["projects"],
        token_rows=rows["tokens"],
        usage_job_rows=rows["usage_jobs"],
        pipeline_event_rows=rows["pipeline_events"],
        infra_rows=rows["infra_sessions"],
        projects_root=default_projects_root(),
    )
    return JSONResponse({
        "period": period_label,
        "month_start": month_start.isoformat(),
        "month_end": month_end.isoformat(),
        "totals": mechanical["totals"],
        "projects": mechanical["projects"],
        "generated_at": datetime.now(timezone.utc).isoformat(),
    })


def _provider_to_source(provider: str) -> str:
    p = provider.lower()
    if "replicate" in p:
        return "Replicate API"
    if "xai" in p or "grok" in p:
        return "xAI API"
    if "eleven" in p:
        return "ElevenLabs API"
    if "openai" in p:
        return "OpenAI API"
    if "google" in p or "gemini" in p:
        return "Google API"
    return provider


@router.get("/{team_id}/staff")
async def list_staff(
    team_id: str,
    request: Request,
    limit: int = Query(200, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> JSONResponse:
    """List internal staff: super_admin, admin, promoter roles only."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    params: dict[str, Any] = {
        "role": "in.(super_admin,admin,promoter)",
        "select": "id,email,role,permissions,expires_at,granted_by_email,note,revoked_at,created_at,updated_at",
        "order": "created_at.desc",
        "limit": str(limit),
        "offset": str(offset),
    }
    rows = await _pgrest_service_get("access_grants", params=params)

    # Permission audit log for staff changes
    audit_params: dict[str, str] = {
        "select": "id,actor_email,actor_role,action,resource_type,resource_id,team_id,before_state,after_state,metadata,created_at",
        "order": "created_at.desc",
        "limit": "50",
    }
    if team_id != "platform":
        audit_params["team_id"] = f"eq.{team_id}"
    try:
        from observability.audit_log import AUDIT_LOG_TABLE
        audit_rows = await _pgrest_service_get(AUDIT_LOG_TABLE, params=audit_params)
    except Exception:
        audit_rows = []

    return JSONResponse({
        "staff": rows,
        "audit_log": audit_rows,
        "limit": limit,
        "offset": offset,
    })


@router.get("/{team_id}/members/external")
async def list_external_members(
    team_id: str,
    request: Request,
    limit: int = Query(200, ge=1, le=500),
    offset: int = Query(0, ge=0),
    role_filter: str | None = Query(None, alias="role"),
) -> JSONResponse:
    """List external members: basic, beta_user, premium, member, trial. Excludes staff."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    params: dict[str, Any] = {
        "role": "in.(basic,beta_user,premium,member,trial)",
        "select": "id,email,role,permissions,expires_at,granted_by_email,note,revoked_at,created_at,updated_at",
        "order": "created_at.desc",
        "limit": str(limit),
        "offset": str(offset),
    }
    if role_filter and role_filter in _VALID_GRANT_ROLES:
        params["role"] = f"eq.{role_filter}"

    rows = await _pgrest_service_get("access_grants", params=params)

    # Beta signup requests (pending approval)
    beta_params: dict[str, str] = {
        "select": "id,requester_email,name,company,interest,source_role,status,created_at",
        "order": "created_at.desc",
        "limit": "50",
    }
    try:
        beta_rows = await _pgrest_service_get("beta_signups", params=beta_params)
    except HTTPException:
        beta_rows = []

    return JSONResponse({
        "members": rows,
        "access_requests": beta_rows,
        "limit": limit,
        "offset": offset,
    })


@router.get("/{team_id}/worker-fleet")
async def worker_fleet(team_id: str, request: Request) -> JSONResponse:
    """Current worker fleet snapshot with heartbeat status."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    try:
        rows = await _pgrest_service_get(
            "worker_health_signals",
            params={
                "select": (
                    "worker_name,service_name,host_id,version,breaker_state,error_rate_60s,"
                    "avg_latency_ms,p99_latency_ms,concurrency_level,sensitivity_text,"
                    "slots_active,slots_free,slots_backoff,queue_depth,avg_wait_seconds,eta_seconds,updated_at"
                ),
                "order": "updated_at.desc",
                "limit": "100",
            },
        )
    except HTTPException:
        rows = []

    now = datetime.now(timezone.utc)
    stale_threshold = 120  # seconds

    workers = []
    for row in rows:
        updated_at_str = str(row.get("updated_at") or "")
        is_stale = True
        try:
            updated_at = datetime.fromisoformat(updated_at_str.replace("Z", "+00:00"))
            is_stale = (now - updated_at).total_seconds() > stale_threshold
        except (ValueError, TypeError):
            pass

        breaker = str(row.get("breaker_state") or "closed")
        status = "stale" if is_stale else ("error" if breaker == "open" else ("warning" if float(row.get("error_rate_60s") or 0) > 0.1 else "healthy"))

        workers.append({
            "worker_name": row.get("worker_name"),
            "service_name": row.get("service_name"),
            "host_id": row.get("host_id"),
            "version": row.get("version"),
            "status": status,
            "breaker_state": breaker,
            "error_rate_60s": float(row.get("error_rate_60s") or 0),
            "avg_latency_ms": float(row.get("avg_latency_ms") or 0),
            "p99_latency_ms": float(row.get("p99_latency_ms") or 0),
            "concurrency_level": int(row.get("concurrency_level") or 4),
            "slots_active": int(row.get("slots_active") or 0),
            "slots_free": int(row.get("slots_free") or 0),
            "slots_backoff": int(row.get("slots_backoff") or 0),
            "queue_depth": int(row.get("queue_depth") or 0),
            "avg_wait_seconds": float(row.get("avg_wait_seconds") or 0),
            "eta_seconds": float(row.get("eta_seconds") or 0),
            "sensitivity_text": row.get("sensitivity_text"),
            "updated_at": updated_at_str,
            "is_stale": is_stale,
        })

    # Queue summary
    try:
        job_rows = await _pgrest_service_get(
            "morpheuswire_pipeline_jobs",
            params={
                "select": "status,project_id,job_key,active_phase,progress,worker_name,updated_at",
                "order": "updated_at.desc",
                "limit": "200",
            },
        )
    except HTTPException:
        job_rows = []

    running = [j for j in job_rows if j.get("status") == "running"]
    queued = [j for j in job_rows if j.get("status") == "queued"]
    stuck = [j for j in running if j.get("updated_at") and _is_stale(j["updated_at"], now, 600)]

    return JSONResponse({
        "workers": workers,
        "queue": {
            "running": len(running),
            "queued": len(queued),
            "stuck": len(stuck),
            "running_jobs": [
                {
                    "project_id": j.get("project_id"),
                    "job_key": j.get("job_key"),
                    "phase": j.get("active_phase"),
                    "progress": j.get("progress"),
                    "worker": j.get("worker_name"),
                    "updated_at": j.get("updated_at"),
                }
                for j in running[:20]
            ],
        },
        "generated_at": now.isoformat(),
    })


def _is_stale(ts_str: str, now: datetime, threshold_seconds: int) -> bool:
    try:
        ts = datetime.fromisoformat(str(ts_str).replace("Z", "+00:00"))
        return (now - ts).total_seconds() > threshold_seconds
    except (ValueError, TypeError):
        return True


@router.get("/{team_id}/deployments")
async def list_deployments(
    team_id: str,
    request: Request,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> JSONResponse:
    """Deployment events: Railway deploys, service restarts, migrations.

    Reads from a morpheuswire_deployments table if present; falls back to
    inference from worker_health_signals version changes.
    """
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])

    # Try dedicated deployments table
    try:
        rows = await _pgrest_service_get(
            "morpheuswire_deployments",
            params={
                "select": "id,service_name,version,commit_sha,deployed_by,status,metadata,created_at",
                "order": "created_at.desc",
                "limit": str(limit),
                "offset": str(offset),
            },
        )
        deployments = rows
    except HTTPException:
        deployments = []

    # Fallback: infer from worker signal version diversity
    if not deployments:
        try:
            wkr_rows = await _pgrest_service_get(
                "worker_health_signals",
                params={
                    "select": "service_name,version,updated_at",
                    "order": "updated_at.desc",
                    "limit": "100",
                },
            )
        except HTTPException:
            wkr_rows = []

        seen: set[tuple[str, str]] = set()
        for row in wkr_rows:
            key = (str(row.get("service_name") or "unknown"), str(row.get("version") or "unknown"))
            if key not in seen and row.get("version"):
                seen.add(key)
                deployments.append({
                    "id": f"inferred:{key[0]}:{key[1]}",
                    "service_name": key[0],
                    "version": key[1],
                    "commit_sha": None,
                    "deployed_by": None,
                    "status": "active",
                    "metadata": {"inferred_from": "worker_health_signals"},
                    "created_at": row.get("updated_at"),
                })

    return JSONResponse({
        "deployments": deployments,
        "limit": limit,
        "offset": offset,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    })


# ---------------------------------------------------------------------------
# Financials — admin-only business model + tunable projections (+ xlsx export).
# ---------------------------------------------------------------------------

_FINANCIALS_BASELINE_CACHE: dict[str, Any] = {"value": None, "ts": 0.0}
_FINANCIALS_BASELINE_TTL = 600.0


def _financials_baseline() -> dict[str, Any] | None:
    """Anonymized observed baseline, cached (the live sum is multi-request)."""
    now = time.time()
    if _FINANCIALS_BASELINE_CACHE["value"] is not None and now - _FINANCIALS_BASELINE_CACHE["ts"] < _FINANCIALS_BASELINE_TTL:
        return _FINANCIALS_BASELINE_CACHE["value"]
    try:
        scripts_dir = str(Path(__file__).resolve().parents[1] / "scripts")
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        import build_financial_model as _bfm  # type: ignore
        value = _bfm.fetch_baseline()
    except Exception as exc:  # noqa: BLE001 - never block the dashboard on baseline
        logger.warning("financials_baseline_failed error=%s", exc)
        value = None
    _FINANCIALS_BASELINE_CACHE["value"] = value
    _FINANCIALS_BASELINE_CACHE["ts"] = now
    return value


@router.get("/{team_id}/financials")
async def get_financials(team_id: str, request: Request) -> JSONResponse:
    """Business model constants, per-tier margins, projection defaults, and the
    anonymized observed baseline. Admin + super_admin only."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])
    from core import financials as _fin

    return JSONResponse(content={
        "summary": _fin.model_summary(),
        "baseline": _financials_baseline(),
        "generated_at": datetime.now(timezone.utc).isoformat(),
    })


@router.get("/{team_id}/financials/export.xlsx")
async def export_financials(team_id: str, request: Request) -> Response:
    """Stream the full tunable financial workbook (.xlsx). Admin + super_admin only."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])
    import tempfile as _tempfile
    scripts_dir = str(Path(__file__).resolve().parents[1] / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    import build_financial_model as _bfm  # type: ignore

    with _tempfile.TemporaryDirectory() as tmp:
        xlsx_path, _png = _bfm.build(tmp, with_png=False)
        with open(xlsx_path, "rb") as fh:
            data = fh.read()
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": 'attachment; filename="morpheus_wire_financials.xlsx"'},
    )


# Imported at module end to register package-owned routes after the legacy
# Admin Console route definitions above.
from web.admin_console import allowances as _allowances  # noqa: E402,F401
from web.admin_console import finance as _finance  # noqa: E402,F401
from web.admin_console import rates as _rates  # noqa: E402,F401
from web.admin_console import infra as _infra  # noqa: E402,F401
from web.admin_console import ledger as _ledger  # noqa: E402,F401
from web.admin_console import members as _members  # noqa: E402,F401
from web.admin_console import news_posts as _news_posts  # noqa: E402,F401
from web.admin_console import ops as _ops  # noqa: E402,F401
from web.admin_console import project_debug as _project_debug  # noqa: E402,F401
from web.admin_console import projects as _projects  # noqa: E402,F401
from web.admin_console import trials as _trials  # noqa: E402,F401
