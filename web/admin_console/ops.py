"""Admin Console operations overview routes."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse

from core.feature_flags import feature_snapshot, is_feature_enabled
from web.admin_console.api import admin_router, router
from web.admin_console.auth import _require_admin_viewer
from web.admin_console.diagnostics import error_signature
from web.admin_console.postgrest import _ensure_team_member, _pgrest_service_get

OPS_PANEL_FLAG = "admin_ops_panel"
_WORKER_STALE_SECONDS = 120
_JOB_STALE_SECONDS = 600


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _parse_datetime(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _float_value(value: Any) -> float:
    try:
        return float(value or 0)
    except (TypeError, ValueError):
        return 0.0


def _int_value(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _safe_metadata(row: dict[str, Any]) -> dict[str, Any]:
    metadata = row.get("metadata") or {}
    return metadata if isinstance(metadata, dict) else {}


def _safe_details(row: dict[str, Any]) -> dict[str, Any]:
    details = row.get("details") or {}
    return details if isinstance(details, dict) else {}


def _agent_identity(row: dict[str, Any]) -> str | None:
    metadata = _safe_metadata(row)
    for key in ("agent_identity", "agent", "agent_name", "handler"):
        value = str(metadata.get(key) or "").strip()
        if value:
            return value
    request_id = str(row.get("request_id") or metadata.get("run_id") or "").strip()
    if request_id.lower().startswith(("agent", "rep-", "ops-")):
        return request_id.split(":", 1)[0]
    return None


def _worker_status(row: dict[str, Any], *, now: datetime) -> tuple[str, bool]:
    updated_at = _parse_datetime(row.get("updated_at"))
    is_stale = updated_at is None or (now - updated_at).total_seconds() > _WORKER_STALE_SECONDS
    breaker = str(row.get("breaker_state") or "closed").lower()
    error_rate = _float_value(row.get("error_rate_60s"))
    if is_stale:
        return "stale", True
    if breaker == "open":
        return "critical", False
    if error_rate > 0.1:
        return "warning", False
    return "healthy", False


def summarize_workers(rows: list[dict[str, Any]], *, now: datetime | None = None) -> dict[str, Any]:
    now = now or _utcnow()
    workers: list[dict[str, Any]] = []
    counts = {"healthy": 0, "warning": 0, "critical": 0, "stale": 0}
    max_p99 = 0.0
    total_error_rate = 0.0

    for row in rows:
        status, is_stale = _worker_status(row, now=now)
        counts[status] += 1
        error_rate = _float_value(row.get("error_rate_60s"))
        p99 = _float_value(row.get("p99_latency_ms"))
        max_p99 = max(max_p99, p99)
        total_error_rate += error_rate
        workers.append({
            "worker_name": row.get("worker_name"),
            "service_name": row.get("service_name"),
            "host_id": row.get("host_id"),
            "version": row.get("version"),
            "status": status,
            "breaker_state": str(row.get("breaker_state") or "closed"),
            "error_rate_60s": round(error_rate, 4),
            "p99_latency_ms": round(p99, 2),
            "concurrency_level": _int_value(row.get("concurrency_level")) or 4,
            "slots_active": _int_value(row.get("slots_active")),
            "slots_free": _int_value(row.get("slots_free")),
            "slots_backoff": _int_value(row.get("slots_backoff")),
            "queue_depth": _int_value(row.get("queue_depth")),
            "avg_wait_seconds": round(_float_value(row.get("avg_wait_seconds")), 2),
            "eta_seconds": round(_float_value(row.get("eta_seconds")), 2),
            "updated_at": row.get("updated_at"),
            "is_stale": is_stale,
        })

    worker_count = len(rows)
    active_workers = [worker for worker in workers if not worker.get("is_stale")]
    active_count = len(active_workers)
    if counts["critical"]:
        overall_status = "degraded"
    elif counts["warning"]:
        overall_status = "warning"
    elif counts["stale"] and not active_count:
        overall_status = "stale"
    else:
        overall_status = "healthy"

    return {
        "status": overall_status,
        "counts": counts,
        "worker_count": worker_count,
        "active_worker_count": active_count,
        "avg_error_rate_60s": round(total_error_rate / worker_count, 4) if worker_count else 0.0,
        "max_p99_latency_ms": round(max_p99, 2),
        "slots_active": sum(int(worker.get("slots_active") or 0) for worker in active_workers),
        "slots_free": sum(int(worker.get("slots_free") or 0) for worker in active_workers),
        "queue_depth": max((int(worker.get("queue_depth") or 0) for worker in active_workers), default=0),
        "eta_seconds": max((float(worker.get("eta_seconds") or 0) for worker in active_workers), default=0.0),
        "workers": workers,
    }


def summarize_queue(rows: list[dict[str, Any]], *, now: datetime | None = None) -> dict[str, Any]:
    now = now or _utcnow()
    counts: dict[str, int] = {}
    stale_running = 0
    running_jobs: list[dict[str, Any]] = []
    for row in rows:
        status = str(row.get("status") or "unknown").lower()
        counts[status] = counts.get(status, 0) + 1
        updated_at = _parse_datetime(row.get("updated_at"))
        if status == "running":
            if updated_at is None or (now - updated_at).total_seconds() > _JOB_STALE_SECONDS:
                stale_running += 1
            if len(running_jobs) < 20:
                running_jobs.append({
                    "project_id": row.get("project_id"),
                    "job_key": row.get("job_key"),
                    "phase": row.get("active_phase"),
                    "progress": row.get("progress"),
                    "worker": row.get("worker_name"),
                    "updated_at": row.get("updated_at"),
                })

    return {
        "status": "degraded" if stale_running else "healthy",
        "counts": counts,
        "running": counts.get("running", 0),
        "queued": counts.get("queued", 0),
        "stale_running": stale_running,
        "running_jobs": running_jobs,
    }


def summarize_error_tickets(rows: list[dict[str, Any]]) -> dict[str, Any]:
    grouped: dict[str, dict[str, Any]] = {}
    for row in rows:
        signature = error_signature(
            row.get("error_type"),
            row.get("event"),
            row.get("phase"),
        )
        ticket = grouped.setdefault(signature, {
            "signature": signature,
            "event": row.get("event"),
            "phase": row.get("phase"),
            "error_type": row.get("error_type"),
            "occurrences": 0,
            "projects": set(),
            "last_seen_at": None,
            "sample_message": row.get("message"),
        })
        ticket["occurrences"] += max(1, _int_value(row.get("repeat_count")) or 1)
        if row.get("project_id"):
            ticket["projects"].add(row.get("project_id"))
        last_seen = row.get("last_seen_at") or row.get("created_at")
        if last_seen and (ticket["last_seen_at"] is None or str(last_seen) > str(ticket["last_seen_at"])):
            ticket["last_seen_at"] = last_seen

    tickets: list[dict[str, Any]] = []
    for ticket in grouped.values():
        projects = ticket.pop("projects")
        ticket["affected_project_count"] = len(projects)
        tickets.append(ticket)
    tickets.sort(key=lambda item: (item["occurrences"], str(item.get("last_seen_at") or "")), reverse=True)

    return {
        "status": "warning" if tickets else "healthy",
        "open_ticket_count": len(tickets),
        "total_occurrences": sum(int(ticket["occurrences"]) for ticket in tickets),
        "top_tickets": tickets[:10],
    }


def summarize_agent_budget(rows: list[dict[str, Any]], *, monthly_cap_usd: float | None = None) -> dict[str, Any]:
    agents: dict[str, dict[str, Any]] = {}
    unattributed_cost = 0.0
    for row in rows:
        cost = _float_value(row.get("estimated_cost_usd"))
        identity = _agent_identity(row)
        if not identity:
            unattributed_cost += cost
            continue
        entry = agents.setdefault(identity, {
            "agent_identity": identity,
            "estimated_cost_usd": 0.0,
            "calls": 0,
            "models": {},
        })
        entry["estimated_cost_usd"] += cost
        entry["calls"] += 1
        model = f"{row.get('provider') or 'unknown'}/{row.get('model') or 'unknown'}"
        entry["models"][model] = entry["models"].get(model, 0) + 1

    breakdown = []
    for entry in agents.values():
        breakdown.append({
            "agent_identity": entry["agent_identity"],
            "estimated_cost_usd": round(entry["estimated_cost_usd"], 4),
            "calls": entry["calls"],
            "models": dict(sorted(entry["models"].items())),
        })
    breakdown.sort(key=lambda item: item["estimated_cost_usd"], reverse=True)

    spend = round(sum(item["estimated_cost_usd"] for item in breakdown), 4)
    cap = float(monthly_cap_usd or 0)
    percent_used = round((spend / cap) * 100, 2) if cap > 0 else None
    if cap > 0 and spend >= cap:
        status = "degraded"
    elif cap > 0 and spend >= cap * 0.8:
        status = "warning"
    else:
        status = "healthy"

    return {
        "status": status,
        "monthly_cap_usd": round(cap, 2) if cap > 0 else None,
        "estimated_spend_usd": spend,
        "percent_used": percent_used,
        "unattributed_cost_usd": round(unattributed_cost, 4),
        "agent_count": len(breakdown),
        "agents": breakdown,
    }


def _coverage_status(total: int, covered: int) -> str:
    if total <= 0:
        return "unknown"
    ratio = covered / total
    if ratio < 0.5:
        return "degraded"
    if ratio < 0.95:
        return "warning"
    return "healthy"


def _worst_status(*statuses: str) -> str:
    rank = {"degraded": 3, "warning": 2, "healthy": 1, "unknown": 0}
    return max(statuses, key=lambda status: rank.get(status, 0), default="unknown")


def summarize_trace_coverage(
    event_rows: list[dict[str, Any]],
    token_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    event_total = len(event_rows)
    token_total = len(token_rows)
    event_with_correlation = 0
    event_with_otel_trace = 0
    event_with_run = 0
    event_with_trace_context = 0
    for row in event_rows:
        details = _safe_details(row)
        has_correlation = bool(details.get("correlation_id"))
        has_otel_trace = bool(details.get("trace_id") or details.get("traceparent"))
        has_run = bool(row.get("run_id") or details.get("run_id"))
        if has_correlation:
            event_with_correlation += 1
        if has_otel_trace:
            event_with_otel_trace += 1
        if has_run:
            event_with_run += 1
        if has_correlation or has_otel_trace or has_run:
            event_with_trace_context += 1

    token_with_correlation = 0
    token_with_otel_trace = 0
    token_with_run = 0
    token_with_request = 0
    token_with_usage_job = 0
    token_with_attribution = 0
    token_with_trace_context = 0
    for row in token_rows:
        metadata = _safe_metadata(row)
        has_correlation = bool(metadata.get("correlation_id"))
        has_otel_trace = bool(metadata.get("trace_id") or metadata.get("traceparent"))
        has_run = bool(metadata.get("run_id"))
        has_request = bool(row.get("request_id"))
        has_usage_job = bool(row.get("usage_job_id"))
        has_attribution = bool(row.get("project_id") or row.get("team_id") or row.get("user_id"))
        if has_correlation:
            token_with_correlation += 1
        if has_otel_trace:
            token_with_otel_trace += 1
        if has_run:
            token_with_run += 1
        if has_request:
            token_with_request += 1
        if has_usage_job:
            token_with_usage_job += 1
        if has_attribution:
            token_with_attribution += 1
        if has_correlation or has_otel_trace or has_run or has_request or has_usage_job:
            token_with_trace_context += 1

    event_status = _coverage_status(event_total, event_with_trace_context)
    token_status = _coverage_status(token_total, token_with_trace_context)
    return {
        "status": _worst_status(event_status, token_status),
        "events": {
            "sampled_rows": event_total,
            "with_correlation_id": event_with_correlation,
            "with_otel_trace": event_with_otel_trace,
            "with_run_id": event_with_run,
            "with_trace_context": event_with_trace_context,
            "status": event_status,
        },
        "token_usage": {
            "sampled_rows": token_total,
            "with_correlation_id": token_with_correlation,
            "with_otel_trace": token_with_otel_trace,
            "with_run_id": token_with_run,
            "with_request_id": token_with_request,
            "with_usage_job_id": token_with_usage_job,
            "with_attribution": token_with_attribution,
            "with_trace_context": token_with_trace_context,
            "status": token_status,
        },
    }


def service_health_cards(
    *,
    gateway: dict[str, Any],
    supabase_status: str,
    workers: dict[str, Any],
    queue: dict[str, Any],
    error_tickets: dict[str, Any],
    agent_budget: dict[str, Any],
    trace_coverage: dict[str, Any],
    mapcog: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    gateway_status = "degraded" if gateway.get("error") else ("healthy" if gateway else "unknown")
    mapcog = mapcog or {}
    mapcog_status = str(mapcog.get("status") or "unconfigured")
    mapcog_card_status = (
        "healthy"
        if mapcog.get("ok")
        else (
            "unknown"
            if mapcog_status in {"unconfigured", "unknown", ""}
            else "degraded"
        )
    )
    return [
        {
            "id": "gateway",
            "label": "Gateway",
            "status": gateway_status,
            "summary": gateway,
        },
        {
            "id": "supabase",
            "label": "Supabase",
            "status": "healthy" if supabase_status == "ok" else "degraded",
            "summary": {"status": supabase_status},
        },
        {
            "id": "worker_fleet",
            "label": "Worker Fleet",
            "status": workers["status"],
            "summary": workers["counts"],
        },
        {
            "id": "pipeline_queue",
            "label": "Pipeline Queue",
            "status": queue["status"],
            "summary": {
                "running": queue["running"],
                "queued": queue["queued"],
                "stale_running": queue["stale_running"],
            },
        },
        {
            "id": "global_error_tickets",
            "label": "Global Error Tickets",
            "status": error_tickets["status"],
            "summary": {
                "open_ticket_count": error_tickets["open_ticket_count"],
                "total_occurrences": error_tickets["total_occurrences"],
            },
        },
        {
            "id": "ai_agent_shared_budget",
            "label": "AI Agent Shared Budget",
            "status": agent_budget["status"],
            "summary": {
                "estimated_spend_usd": agent_budget["estimated_spend_usd"],
                "monthly_cap_usd": agent_budget["monthly_cap_usd"],
                "percent_used": agent_budget["percent_used"],
                "agent_count": agent_budget["agent_count"],
            },
        },
        {
            "id": "trace_coverage",
            "label": "Trace Coverage",
            "status": trace_coverage["status"],
            "summary": {
                "event_rows": trace_coverage["events"]["sampled_rows"],
                "event_rows_with_trace_context": trace_coverage["events"].get(
                    "with_trace_context",
                    trace_coverage["events"]["with_correlation_id"],
                ),
                "token_rows": trace_coverage["token_usage"]["sampled_rows"],
                "token_rows_with_trace_context": trace_coverage["token_usage"].get(
                    "with_trace_context",
                    max(
                        trace_coverage["token_usage"]["with_correlation_id"],
                        trace_coverage["token_usage"]["with_run_id"],
                    ),
                ),
            },
        },
        {
            "id": "mapcog_spatial",
            "label": "MapCog Spatial",
            "status": mapcog_card_status,
            "summary": {
                "ok": bool(mapcog.get("ok")),
                "status": mapcog_status,
                "base_url": mapcog.get("baseUrl") or mapcog.get("base_url") or "",
                "latency_ms": mapcog.get("latencyMs") or mapcog.get("latency_ms") or 0,
                "soft_fail": mapcog.get("softFail") or mapcog.get("soft_fail") or {},
                "error": mapcog.get("error") or "",
            },
        },
    ]


async def _gateway_health_snapshot() -> tuple[dict[str, Any], str]:
    try:
        from web.gateway_app import _health_base_payload, _probe_supabase_readiness

        gateway = _health_base_payload()
        supabase_status = await _probe_supabase_readiness()
        return gateway, supabase_status
    except Exception as exc:  # pragma: no cover - defensive production fallback
        return {"error": str(exc)[:200]}, "unknown"


async def _safe_service_get(
    path: str,
    *,
    params: dict[str, Any],
    errors: list[dict[str, str]],
) -> list[dict[str, Any]]:
    try:
        rows = await _pgrest_service_get(path, params=params)
    except HTTPException as exc:
        errors.append({"source": path, "error": str(exc.detail)})
        return []
    except Exception as exc:  # pragma: no cover - defensive network fallback
        errors.append({"source": path, "error": str(exc)[:200]})
        return []
    return rows if isinstance(rows, list) else []


async def build_ops_overview(team_id: str, viewer: dict[str, Any]) -> dict[str, Any]:
    await _ensure_team_member(team_id, viewer["token"])
    now = _utcnow()
    errors: list[dict[str, str]] = []
    gateway, supabase_status = await _gateway_health_snapshot()

    worker_rows = await _safe_service_get(
        "worker_health_signals",
        params={
            "select": (
                "worker_name,service_name,host_id,version,breaker_state,error_rate_60s,"
                "avg_latency_ms,p99_latency_ms,concurrency_level,slots_active,slots_free,"
                "slots_backoff,queue_depth,avg_wait_seconds,eta_seconds,updated_at"
            ),
            "order": "updated_at.desc",
            "limit": "100",
        },
        errors=errors,
    )
    job_rows = await _safe_service_get(
        "morpheuswire_pipeline_jobs",
        params={
            "select": "status,project_id,job_key,active_phase,progress,worker_name,updated_at",
            "order": "updated_at.desc",
            "limit": "200",
        },
        errors=errors,
    )
    event_rows = await _safe_service_get(
        "morpheuswire_pipeline_events",
        params={
            "level": "in.(error,critical)",
            "created_at": f"gte.{(now - timedelta(hours=24)).isoformat()}",
            "select": (
                "id,project_id,event,level,phase,run_id,message,error_type,"
                "details,repeat_count,last_seen_at,created_at"
            ),
            "order": "created_at.desc",
            "limit": "1000",
        },
        errors=errors,
    )

    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    token_rows = await _safe_service_get(
        "morpheuswire_token_usage",
        params={
            "created_at": f"gte.{month_start.isoformat()}",
            "select": (
                "id,project_id,team_id,user_id,usage_job_id,provider,model,request_kind,"
                "estimated_cost_usd,request_id,metadata,created_at"
            ),
            "order": "created_at.desc",
            "limit": "5000",
        },
        errors=errors,
    )

    workers = summarize_workers(worker_rows, now=now)
    queue = summarize_queue(job_rows, now=now)
    error_tickets = summarize_error_tickets(event_rows)
    cap_raw = os.getenv("MORPHEUSWIRE_AI_AGENT_SHARED_BUDGET_MONTHLY_USD")
    agent_budget = summarize_agent_budget(
        token_rows,
        monthly_cap_usd=_float_value(cap_raw) if cap_raw else None,
    )
    trace_coverage = summarize_trace_coverage(event_rows, token_rows)

    # G-M8: MapCog health (soft-fail; never raises)
    mapcog_health: dict[str, Any] = {"ok": False, "status": "unconfigured"}
    try:
        from pipeline.spatial.mapcog_client import probe_health

        mapcog_health = probe_health().to_dict()
    except Exception as exc:  # noqa: BLE001
        mapcog_health = {"ok": False, "status": "error", "error": str(exc)[:200]}

    # G-M8: spatial-ish jobs (step_type / job_key heuristics)
    spatial_jobs = []
    for row in job_rows or []:
        if not isinstance(row, dict):
            continue
        key = str(row.get("job_key") or row.get("active_phase") or "").lower()
        meta = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
        step = str(meta.get("step_type") or meta.get("stepType") or "").lower()
        if (
            step.startswith("spatial.")
            or "spatial" in key
            or "mapcog" in key
            or "gate_a" in key
            or "gate_b" in key
            or "act_frame" in key
        ):
            spatial_jobs.append(row)

    return {
        "enabled": True,
        "scope": {"team_id": team_id, "mode": "global_admin_ops"},
        "generated_at": now.isoformat(),
        "feature_flags": feature_snapshot({
            OPS_PANEL_FLAG: True,
            "redis_control_plane": False,
            "admin_ops_routes": True,
        }),
        "service_health_cards": service_health_cards(
            gateway=gateway,
            supabase_status=supabase_status,
            workers=workers,
            queue=queue,
            error_tickets=error_tickets,
            agent_budget=agent_budget,
            trace_coverage=trace_coverage,
            mapcog=mapcog_health,
        ),
        "workers": workers,
        "queue": queue,
        "spatial_jobs": {
            "count": len(spatial_jobs),
            "items": spatial_jobs[:50],
            "filter": "step_type spatial.* | job_key mapcog|gate_a|gate_b|act_frame",
        },
        "mapcog_health": mapcog_health,
        "global_error_tickets": error_tickets,
        "ai_agent_shared_budget": agent_budget,
        "trace_coverage": trace_coverage,
        "data_sources": {
            "workers": "worker_health_signals",
            "queue": "morpheuswire_pipeline_jobs",
            "errors": "morpheuswire_pipeline_events",
            "ai_agent_budget": "morpheuswire_token_usage",
            "trace_coverage": (
                "morpheuswire_pipeline_events.details/run_id + "
                "morpheuswire_token_usage.metadata/request_id/usage_job_id"
            ),
        },
        "errors": errors,
    }


async def _ops_overview_response(team_id: str, request: Request) -> JSONResponse:
    if not is_feature_enabled(OPS_PANEL_FLAG, default=True):
        raise HTTPException(status_code=404, detail="admin_ops_panel_disabled")
    viewer = await _require_admin_viewer(request)
    return JSONResponse(await build_ops_overview(team_id, viewer))


@router.get("/{team_id}/ops/overview")
async def team_ops_overview(team_id: str, request: Request) -> JSONResponse:
    """Compatibility route for the Admin Console operations overview."""
    return await _ops_overview_response(team_id, request)


@admin_router.get("/{team_id}/ops/overview")
async def admin_ops_overview(team_id: str, request: Request) -> JSONResponse:
    """Canonical Admin Console operations overview route."""
    return await _ops_overview_response(team_id, request)
