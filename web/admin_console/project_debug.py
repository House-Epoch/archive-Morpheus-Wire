"""Admin Console per-project Debug View + exportable debug report.

Implements the Projects Debug View data layer from the admin console
redesign plan: a stage-grouped serializer over the recorded pipeline IO
(``morpheuswire_api_call_logs`` generation ledger, usage jobs, agent runs,
pipeline events, project assets, graph snapshots), per-project debug
settings (IO retention + raw capture), and the on-demand PDF report that
renders the same JSON the Debug View consumes.

Endpoints (all admin-gated, team-scoped):

- ``GET  /{team_id}/admin/projects/{project_id}/debug`` — stage summary
- ``GET  /{team_id}/admin/projects/{project_id}/debug/stage/{stage}`` — detail
- ``PATCH /{team_id}/admin/projects/{project_id}/debug-settings`` — toggles
- ``POST /{team_id}/admin/projects/{project_id}/debug/media-urls`` — signed URLs
- ``POST /{team_id}/admin/projects/{project_id}/report`` — generate PDF
"""

from __future__ import annotations

import re
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import HTTPException, Query, Request
from fastapi.responses import JSONResponse

from web.admin_console.api import router
from web.admin_console.auth import _require_admin_viewer, _viewer_is_super_admin
from web.admin_console.postgrest import (
    _ensure_team_member,
    _pgrest_service_get,
    _pgrest_write,
)
from web.admin_console.state import logger

# The 8 canonical pipeline phases (observability/pipeline_intake.py).
PHASE_DEFS: list[tuple[int, str, str]] = [
    (0, "phase_0_onboard", "Onboard"),
    (1, "phase_1_outline", "Outline"),
    (2, "phase_2_writer", "Writer"),
    (3, "phase_3_graph", "Graph"),
    (4, "phase_4_references", "References"),
    (5, "phase_5_frames", "Frames"),
    (6, "phase_6_video", "Video"),
    (7, "phase_7_export", "Export"),
]

_GENERATION_API_NAMES = {"predictions.create", "images.generations", "images.edits"}

_MAX_PROJECT_IO_ROWS = 5000
_MAX_REPORT_IMAGES = 24


def _phase_index(value: Any) -> int | None:
    """Normalize any phase spelling (``phase_5_frames``, ``5``, 5) to 0-7."""
    text = str(value if value is not None else "").strip().lower()
    if not text:
        return None
    match = re.search(r"(\d+)", text)
    if not match:
        return None
    index = int(match.group(1))
    return index if 0 <= index <= 7 else None


def _asset_stage(logical_path: str) -> int | None:
    """Map a project-asset logical path to its producing stage."""
    path = str(logical_path or "").replace("\\", "/").lstrip("/").lower()
    if path.startswith(("cast/", "locations/", "props/")):
        return 4
    if path.startswith("frames/"):
        return 5
    if path.startswith("video/export"):
        return 7
    if path.startswith("video/"):
        return 6
    if path.startswith("graph/"):
        return 3
    if path.startswith(("onboarding", "source", "reports/onboard")):
        return 0
    return None


def _row_phase(row: dict[str, Any]) -> int | None:
    """Phase of an api_call_logs / usage_jobs / events row, however recorded."""
    index = _phase_index(row.get("phase"))
    if index is not None:
        return index
    metadata = row.get("metadata")
    if isinstance(metadata, dict):
        return _phase_index(metadata.get("phase"))
    return None


async def _fetch_rows(table: str, params: dict[str, Any]) -> list[dict[str, Any]]:
    """Service-role read that degrades to [] so one missing table never
    blanks the whole Debug View (matches the reports-tab convention)."""
    try:
        rows = await _pgrest_service_get(table, params=params)
        return rows if isinstance(rows, list) else []
    except HTTPException as exc:
        logger.warning("project_debug_fetch_failed table=%s status=%s", table, exc.status_code)
        return []


async def _load_project(project_id: str) -> dict[str, Any]:
    select = (
        "id,ulid,name,description,owner_user_id,owner_email,status,progress,"
        "current_gate,cover_image_url,storage_prefix,created_at,updated_at,"
        "beta_observability_enabled,beta_observability_expires_at,debug_retention"
    )
    for column in ("id", "ulid"):
        try:
            rows = await _pgrest_service_get(
                "user_projects",
                params={column: f"eq.{project_id}", "select": select, "limit": "1"},
            )
        except HTTPException:
            # debug_retention may not be migrated yet — retry without it.
            try:
                rows = await _pgrest_service_get(
                    "user_projects",
                    params={
                        column: f"eq.{project_id}",
                        "select": select.replace(",debug_retention", ""),
                        "limit": "1",
                    },
                )
            except HTTPException:
                rows = []
        if rows:
            return rows[0]
    raise HTTPException(status_code=404, detail="project_not_found")


def _is_generation_row(row: dict[str, Any]) -> bool:
    if row.get("input_assets") or row.get("prompt_text") or row.get("output_asset_path"):
        return True
    if str(row.get("api_name") or "") in _GENERATION_API_NAMES:
        return True
    metadata = row.get("metadata")
    if isinstance(metadata, dict) and (metadata.get("input_assets") or metadata.get("prompt_text")):
        return True
    return False


def _ledger_fields(row: dict[str, Any]) -> tuple[list[dict[str, Any]], str | None, str | None]:
    """(input_assets, prompt_text, output_asset_path) from columns or metadata."""
    metadata = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
    input_assets = row.get("input_assets") or metadata.get("input_assets") or []
    prompt_text = row.get("prompt_text") or metadata.get("prompt_text")
    output_asset_path = row.get("output_asset_path") or metadata.get("output_asset_path")
    if not isinstance(input_assets, list):
        input_assets = []
    return input_assets, prompt_text, output_asset_path


async def _fetch_project_bundle(
    project_id: str,
    *,
    include_payloads: bool = False,
) -> dict[str, list[dict[str, Any]]]:
    """All debug source rows for a project, one fetch per table. Sanitized
    payload bodies (4KB-capped jsonb each) are only pulled when the caller
    will actually surface them (stage detail for super admins)."""
    api_select = (
        "id,job_key,run_id,correlation_id,provider,api_name,method,endpoint,"
        "status_code,success,latency_ms,request_id,error_type,error_message,"
        "raw_payload_captured,metadata,phase,input_assets,prompt_text,"
        "output_asset_path,created_at"
    )
    if include_payloads:
        api_select += ",request_payload_sanitized,response_payload_sanitized"
    api_logs = await _fetch_rows(
        "morpheuswire_api_call_logs",
        params={
            "project_id": f"eq.{project_id}",
            "select": api_select,
            "order": "created_at.asc",
            "limit": str(_MAX_PROJECT_IO_ROWS),
        },
    )
    if not api_logs:
        # Ledger columns may not be migrated yet — degrade to the base select.
        api_logs = await _fetch_rows(
            "morpheuswire_api_call_logs",
            params={
                "project_id": f"eq.{project_id}",
                "select": api_select.replace(
                    ",phase,input_assets,prompt_text,output_asset_path", ""
                ),
                "order": "created_at.asc",
                "limit": str(_MAX_PROJECT_IO_ROWS),
            },
        )
    return {
        "api_logs": api_logs,
        "jobs": await _fetch_rows(
            "morpheuswire_pipeline_jobs",
            params={
                "project_id": f"eq.{project_id}",
                "select": (
                    "id,job_key,status,target_phase,active_phase,progress,message,"
                    "worker_name,created_at,started_at,completed_at,updated_at"
                ),
                "order": "created_at.desc",
                "limit": "200",
            },
        ),
        "usage_jobs": await _fetch_rows(
            "morpheuswire_usage_jobs",
            params={
                "project_id": f"eq.{project_id}",
                "select": (
                    "id,pipeline_job_id,run_id,job_type,phase,frame_id,asset_id,"
                    "handler,status,started_at,completed_at,duration_ms,"
                    "estimated_cost_usd,created_at"
                ),
                "order": "created_at.asc",
                "limit": "2000",
            },
        ),
        "token_usage": await _fetch_rows(
            "morpheuswire_token_usage",
            params={
                "project_id": f"eq.{project_id}",
                "select": "id,usage_job_id,provider,model,request_kind,total_tokens,estimated_cost_usd,created_at",
                "order": "created_at.asc",
                "limit": "5000",
            },
        ),
        "events": await _fetch_rows(
            "morpheuswire_pipeline_events",
            params={
                "project_id": f"eq.{project_id}",
                "select": (
                    "id,job_key,phase,stage,event,level,kind,item_id,message,"
                    "error_type,details,resolved_at,resolved_by,resolution_note,"
                    "repeat_count,last_seen_at,created_at"
                ),
                "order": "created_at.desc",
                "limit": "1000",
            },
        ),
        "assets": await _fetch_rows(
            "morpheuswire_project_assets",
            params={
                "project_id": f"eq.{project_id}",
                "select": (
                    "id,logical_path,storage_bucket,storage_object_path,asset_kind,"
                    "file_name,content_type,byte_size,created_at,updated_at"
                ),
                "order": "logical_path.asc",
                "limit": "3000",
            },
        ),
        "agent_runs": await _fetch_rows(
            "morpheuswire_agent_runs",
            params={
                "project_id": f"eq.{project_id}",
                "select": (
                    "id,job_key,run_id,agent_name,agent_role,provider,model,phase,"
                    "beat_id,frame_id,status,error_type,error_message,latency_ms,"
                    "prompt_chars,response_chars,parse_success,created_at,completed_at"
                ),
                "order": "created_at.asc",
                "limit": "2000",
            },
        ),
        "graph_snapshots": await _fetch_rows(
            "morpheuswire_project_graph_snapshots",
            params={
                "project_id": f"eq.{project_id}",
                "select": "id,snapshot_kind,graph_checksum,metadata,created_at,updated_at",
                "order": "updated_at.desc",
                "limit": "5",
            },
        ),
    }


def _cost_by_phase(
    usage_jobs: list[dict[str, Any]],
    token_usage: list[dict[str, Any]],
) -> tuple[dict[int, float], float]:
    """Roll real token-usage cost up to phases via each row's parent usage job
    (usage_jobs.estimated_cost_usd itself is always 0)."""
    job_phase: dict[str, int | None] = {
        str(job.get("id")): _phase_index(job.get("phase")) for job in usage_jobs
    }
    by_phase: dict[int, float] = {}
    total = 0.0
    for row in token_usage:
        cost = float(row.get("estimated_cost_usd") or 0)
        if not cost:
            continue
        total += cost
        phase = job_phase.get(str(row.get("usage_job_id") or ""))
        if phase is not None:
            by_phase[phase] = by_phase.get(phase, 0.0) + cost
    return by_phase, total


def _build_stage_summaries(
    bundle: dict[str, list[dict[str, Any]]],
    active_phase: int | None,
) -> list[dict[str, Any]]:
    cost_by_phase, _total = _cost_by_phase(bundle["usage_jobs"], bundle["token_usage"])

    stages: list[dict[str, Any]] = []
    for index, key, label in PHASE_DEFS:
        api_rows = [r for r in bundle["api_logs"] if _row_phase(r) == index]
        process_rows = [r for r in bundle["usage_jobs"] if _phase_index(r.get("phase")) == index]
        agent_rows = [r for r in bundle["agent_runs"] if _phase_index(r.get("phase")) == index]
        event_rows = [r for r in bundle["events"] if _row_phase(r) == index]
        error_rows = [r for r in event_rows if str(r.get("level")) in {"error", "critical"}]
        asset_rows = [
            r for r in bundle["assets"] if _asset_stage(str(r.get("logical_path") or "")) == index
        ]
        timestamps = sorted(
            str(r.get("created_at") or "")
            for r in (*api_rows, *process_rows, *event_rows)
            if r.get("created_at")
        )
        has_activity = bool(timestamps or asset_rows)
        unresolved = [r for r in error_rows if not r.get("resolved_at")]
        if unresolved:
            status = "errored"
        elif active_phase is not None and index == active_phase:
            status = "active"
        elif has_activity and (active_phase is None or index < active_phase or active_phase == 7):
            status = "complete"
        elif has_activity:
            status = "complete"
        else:
            status = "pending"
        stages.append({
            "index": index,
            "key": key,
            "label": label,
            "status": status,
            "api_call_count": len(api_rows),
            "generation_count": sum(1 for r in api_rows if _is_generation_row(r)),
            "failed_api_calls": sum(1 for r in api_rows if not r.get("success")),
            "process_count": len(process_rows),
            "agent_run_count": len(agent_rows),
            "error_count": len(error_rows),
            "unresolved_error_count": len(unresolved),
            "asset_count": len(asset_rows),
            "cost_usd": round(cost_by_phase.get(index, 0.0), 4),
            "first_activity": timestamps[0] if timestamps else None,
            "last_activity": timestamps[-1] if timestamps else None,
        })
    return stages


def _project_settings(project: dict[str, Any]) -> dict[str, Any]:
    return {
        "debug_retention": bool(project.get("debug_retention", True)),
        "raw_capture": bool(project.get("beta_observability_enabled")),
        "raw_capture_expires_at": project.get("beta_observability_expires_at"),
    }


def _active_phase(jobs: list[dict[str, Any]]) -> int | None:
    for job in jobs:
        if str(job.get("status")) in {"running", "queued", "claimed"}:
            index = _phase_index(job.get("active_phase"))
            if index is None:
                index = _phase_index(job.get("target_phase"))
            if index is not None:
                return index
    return None


async def _signed_asset_urls(
    assets: list[dict[str, Any]],
    *,
    thumb_width: int = 256,
    thumb_limit: int = 400,
) -> dict[str, dict[str, str]]:
    """{logical_path: {url, thumb_url}} via storage signed URLs. Thumbs use
    the image-transform render endpoint and degrade to the full asset."""
    try:
        from persistence import get_assets_persistence

        persistence = get_assets_persistence(None)
    except Exception:  # noqa: BLE001
        persistence = None
    if persistence is None or not assets:
        return {}

    by_bucket: dict[str, list[dict[str, Any]]] = {}
    for asset in assets:
        bucket = str(asset.get("storage_bucket") or "")
        object_path = str(asset.get("storage_object_path") or "")
        if bucket and object_path:
            by_bucket.setdefault(bucket, []).append(asset)

    urls: dict[str, dict[str, str]] = {}
    for bucket, rows in by_bucket.items():
        try:
            signed = await persistence.create_signed_urls(
                bucket, [str(r["storage_object_path"]) for r in rows]
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("project_debug_bulk_sign_failed bucket=%s error=%s", bucket, str(exc)[:200])
            signed = {}
        for row in rows:
            logical = str(row.get("logical_path") or "")
            url = signed.get(str(row.get("storage_object_path")))
            if logical and url:
                urls[logical] = {"url": url, "thumb_url": url}

    # Image-transform thumbnails (best-effort, capped).
    thumb_candidates = [
        row
        for bucket_rows in by_bucket.values()
        for row in bucket_rows
        if str(row.get("content_type") or "").startswith("image/")
    ][:thumb_limit]
    for row in thumb_candidates:
        logical = str(row.get("logical_path") or "")
        if logical not in urls:
            continue
        try:
            thumb = await persistence.create_signed_url(
                str(row["storage_bucket"]),
                str(row["storage_object_path"]),
                width=thumb_width,
                resize="contain",
                quality=70,
            )
            if thumb:
                urls[logical]["thumb_url"] = thumb
        except Exception:  # noqa: BLE001
            continue
    return urls


def _match_logical_path(source: str, logical_paths: list[str]) -> str | None:
    """Suffix-match a pipeline-local source path to an asset logical path."""
    normalized = str(source or "").replace("\\", "/").lstrip("/").lower()
    if not normalized:
        return None
    for logical in logical_paths:
        candidate = logical.replace("\\", "/").lstrip("/").lower()
        if normalized.endswith(candidate) or candidate.endswith(normalized):
            return logical
    # Fall back to filename match (ref packs copy sources under new names).
    name = normalized.rsplit("/", 1)[-1].split(".", 1)[0]
    if len(name) >= 6:
        for logical in logical_paths:
            if name in logical.replace("\\", "/").lower():
                return logical
    return None


def _serialize_ledger_row(
    row: dict[str, Any],
    *,
    logical_paths: list[str],
    urls: dict[str, dict[str, str]],
    include_payloads: bool,
) -> dict[str, Any]:
    input_assets, prompt_text, output_asset_path = _ledger_fields(row)
    inputs: list[dict[str, Any]] = []
    for position, item in enumerate(input_assets, start=1):
        if not isinstance(item, dict):
            continue
        source = str(item.get("source") or "")
        logical = _match_logical_path(source, logical_paths)
        entry = {
            "position": item.get("position") or position,
            "label": item.get("label") or Path(source).stem or "ref",
            "kind": item.get("kind") or "",
            "dropped": bool(item.get("dropped")),
            "source": source,
            "logical_path": logical,
            "thumb_url": (urls.get(logical) or {}).get("thumb_url") if logical else None,
            "url": (urls.get(logical) or {}).get("url") if logical else None,
        }
        inputs.append(entry)
    output_logical = None
    if output_asset_path:
        output_logical = _match_logical_path(output_asset_path, logical_paths) or output_asset_path
    metadata = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
    serialized = {
        "id": row.get("id"),
        "created_at": row.get("created_at"),
        "provider": row.get("provider"),
        "api_name": row.get("api_name"),
        "model": metadata.get("model"),
        "handler": metadata.get("handler"),
        "generation_stage": metadata.get("generation_stage"),
        "job_key": row.get("job_key"),
        "correlation_id": row.get("correlation_id"),
        "status_code": row.get("status_code"),
        "success": bool(row.get("success")),
        "latency_ms": row.get("latency_ms"),
        "error_type": row.get("error_type"),
        "error_message": row.get("error_message"),
        "prompt_text": prompt_text,
        "inputs": inputs,
        "output_asset_path": output_asset_path,
        "output_logical_path": output_logical,
        "output_thumb_url": (urls.get(output_logical) or {}).get("thumb_url") if output_logical else None,
        "output_url": (urls.get(output_logical) or {}).get("url") if output_logical else None,
        "raw_payload_captured": bool(row.get("raw_payload_captured")),
    }
    if include_payloads:
        serialized["request_payload"] = row.get("request_payload_sanitized")
        serialized["response_payload"] = row.get("response_payload_sanitized")
    return serialized


@router.get("/{team_id}/admin/projects/{project_id}/debug")
async def project_debug_overview(team_id: str, project_id: str, request: Request) -> JSONResponse:
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])
    project = await _load_project(project_id)
    canonical_id = str(project.get("id") or project_id)

    bundle = await _fetch_project_bundle(canonical_id)
    active_phase = _active_phase(bundle["jobs"])
    stages = _build_stage_summaries(bundle, active_phase)
    _, total_cost = _cost_by_phase(bundle["usage_jobs"], bundle["token_usage"])

    unresolved_errors = [
        r
        for r in bundle["events"]
        if str(r.get("level")) in {"error", "critical"} and not r.get("resolved_at")
    ]
    return JSONResponse({
        "project": project,
        "stages": stages,
        "active_phase": active_phase,
        "jobs": bundle["jobs"][:50],
        "recent_errors": unresolved_errors[:25],
        "settings": _project_settings(project),
        "totals": {
            "cost_usd": round(total_cost, 4),
            "api_calls": len(bundle["api_logs"]),
            "failed_api_calls": sum(1 for r in bundle["api_logs"] if not r.get("success")),
            "generations": sum(1 for r in bundle["api_logs"] if _is_generation_row(r)),
            "events": len(bundle["events"]),
            "unresolved_errors": len(unresolved_errors),
            "assets": len(bundle["assets"]),
            "io_rows_truncated": len(bundle["api_logs"]) >= _MAX_PROJECT_IO_ROWS,
        },
        "generated_at": datetime.now(timezone.utc).isoformat(),
    })


@router.get("/{team_id}/admin/projects/{project_id}/debug/stage/{stage}")
async def project_debug_stage(
    team_id: str,
    project_id: str,
    stage: int,
    request: Request,
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    include_payloads: bool = Query(True),
) -> JSONResponse:
    if not 0 <= stage <= 7:
        raise HTTPException(status_code=400, detail="stage_out_of_range")
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])
    project = await _load_project(project_id)
    canonical_id = str(project.get("id") or project_id)

    # Payload bodies are super-admin only, mirroring the observability
    # api-call-logs endpoint's gate.
    payloads_allowed = include_payloads and _viewer_is_super_admin(viewer)

    bundle = await _fetch_project_bundle(canonical_id, include_payloads=payloads_allowed)

    stage_assets = [
        r for r in bundle["assets"] if _asset_stage(str(r.get("logical_path") or "")) == stage
    ]
    # Sign stage assets plus everything the ledger references (inputs from
    # other stages, e.g. cast refs used by frame generation).
    api_rows = [r for r in bundle["api_logs"] if _row_phase(r) == stage]
    ledger_rows = [r for r in api_rows if _is_generation_row(r)]

    referenced_logical: set[str] = {str(r.get("logical_path")) for r in stage_assets}
    all_logical = [str(a.get("logical_path") or "") for a in bundle["assets"]]
    for row in ledger_rows:
        input_assets, _prompt, output_asset_path = _ledger_fields(row)
        for item in input_assets:
            if isinstance(item, dict):
                match = _match_logical_path(str(item.get("source") or ""), all_logical)
                if match:
                    referenced_logical.add(match)
        if output_asset_path:
            match = _match_logical_path(output_asset_path, all_logical)
            if match:
                referenced_logical.add(match)
    sign_targets = [
        a for a in bundle["assets"] if str(a.get("logical_path") or "") in referenced_logical
    ]
    urls = await _signed_asset_urls(sign_targets)

    ledger = [
        _serialize_ledger_row(
            row,
            logical_paths=all_logical,
            urls=urls,
            include_payloads=payloads_allowed,
        )
        for row in ledger_rows
    ]

    processes = sorted(
        (
            *(
                {
                    "kind": "usage_job",
                    "id": r.get("id"),
                    "label": r.get("job_type"),
                    "handler": r.get("handler"),
                    "frame_id": r.get("frame_id"),
                    "asset_id": r.get("asset_id"),
                    "status": r.get("status"),
                    "duration_ms": r.get("duration_ms"),
                    "created_at": r.get("created_at"),
                }
                for r in bundle["usage_jobs"]
                if _phase_index(r.get("phase")) == stage
            ),
            *(
                {
                    "kind": "agent_run",
                    "id": r.get("id"),
                    "label": r.get("agent_name"),
                    "handler": r.get("agent_role"),
                    "provider": r.get("provider"),
                    "model": r.get("model"),
                    "frame_id": r.get("frame_id"),
                    "beat_id": r.get("beat_id"),
                    "status": r.get("status"),
                    "error_type": r.get("error_type"),
                    "error_message": r.get("error_message"),
                    "latency_ms": r.get("latency_ms"),
                    "prompt_chars": r.get("prompt_chars"),
                    "response_chars": r.get("response_chars"),
                    "parse_success": r.get("parse_success"),
                    "created_at": r.get("created_at"),
                }
                for r in bundle["agent_runs"]
                if _phase_index(r.get("phase")) == stage
            ),
        ),
        key=lambda item: str(item.get("created_at") or ""),
    )

    io_rows = []
    for row in api_rows:
        serialized = {
            key: row.get(key)
            for key in (
                "id", "job_key", "run_id", "correlation_id", "provider", "api_name",
                "method", "endpoint", "status_code", "success", "latency_ms",
                "request_id", "error_type", "error_message", "raw_payload_captured",
                "created_at",
            )
        }
        if payloads_allowed:
            serialized["request_payload"] = row.get("request_payload_sanitized")
            serialized["response_payload"] = row.get("response_payload_sanitized")
        io_rows.append(serialized)
    io_total = len(io_rows)
    io_rows = io_rows[offset : offset + limit]

    events = [r for r in bundle["events"] if _row_phase(r) == stage]

    graph: dict[str, Any] | None = None
    if stage == 3:
        snapshots = bundle["graph_snapshots"]
        graph_ops = await _fetch_rows(
            "morpheuswire_project_graph_ops",
            params={
                "project_id": f"eq.{canonical_id}",
                "select": "id,operation,node_type,node_id,actor,created_at",
                "order": "created_at.desc",
                "limit": "50",
            },
        )
        graph = {
            "snapshots": snapshots,
            "recent_ops": graph_ops,
        }

    assets_payload = [
        {
            **{k: a.get(k) for k in ("id", "logical_path", "asset_kind", "file_name", "content_type", "byte_size", "created_at", "updated_at")},
            "url": (urls.get(str(a.get("logical_path"))) or {}).get("url"),
            "thumb_url": (urls.get(str(a.get("logical_path"))) or {}).get("thumb_url"),
        }
        for a in stage_assets
    ]

    stage_def = PHASE_DEFS[stage]
    return JSONResponse({
        "stage": {"index": stage_def[0], "key": stage_def[1], "label": stage_def[2]},
        "ledger": ledger,
        "processes": processes,
        "io": {"rows": io_rows, "total": io_total, "limit": limit, "offset": offset},
        "assets": assets_payload,
        "events": events,
        "graph": graph,
        "payloads_included": payloads_allowed,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    })


@router.patch("/{team_id}/admin/projects/{project_id}/debug-settings")
async def patch_project_debug_settings(
    team_id: str, project_id: str, request: Request
) -> JSONResponse:
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])
    project = await _load_project(project_id)
    canonical_id = str(project.get("id") or project_id)

    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = {}
    if not isinstance(body, dict):
        body = {}

    patch: dict[str, Any] = {}
    if "debug_retention" in body:
        patch["debug_retention"] = bool(body["debug_retention"])
    if "raw_capture" in body:
        enabled = bool(body["raw_capture"])
        patch["beta_observability_enabled"] = enabled
        if enabled:
            patch["beta_observability_granted_at"] = datetime.now(timezone.utc).isoformat()
            patch["beta_observability_granted_by"] = viewer.get("user_id") or None
            patch["beta_observability_expires_at"] = None
    if not patch:
        raise HTTPException(status_code=400, detail="no_settings_provided")

    rows = await _pgrest_write(
        "PATCH",
        "user_projects",
        params={"id": f"eq.{canonical_id}"},
        body=patch,
    )
    updated = rows[0] if isinstance(rows, list) and rows else {**project, **patch}
    logger.info(
        "project_debug_settings_updated project=%s by=%s patch=%s",
        canonical_id,
        viewer.get("email"),
        sorted(patch.keys()),
    )
    return JSONResponse({"settings": _project_settings(updated), "project_id": canonical_id})


@router.post("/{team_id}/admin/projects/{project_id}/debug/media-urls")
async def project_debug_media_urls(
    team_id: str, project_id: str, request: Request
) -> JSONResponse:
    """Batch signed URLs for arbitrary logical paths (media browser lazy load)."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])
    project = await _load_project(project_id)
    canonical_id = str(project.get("id") or project_id)

    try:
        body = await request.json()
    except Exception:  # noqa: BLE001
        body = {}
    paths = [str(p).strip().lstrip("/") for p in (body.get("paths") or []) if str(p).strip()]
    if not paths:
        raise HTTPException(status_code=400, detail="paths_required")
    if len(paths) > 500:
        raise HTTPException(status_code=400, detail="too_many_paths")

    assets = await _fetch_rows(
        "morpheuswire_project_assets",
        params={
            "project_id": f"eq.{canonical_id}",
            "logical_path": f"in.({','.join(paths)})" if len(paths) <= 100 else "not.is.null",
            "select": "id,logical_path,storage_bucket,storage_object_path,content_type",
            "limit": "3000",
        },
    )
    wanted = set(paths)
    assets = [a for a in assets if str(a.get("logical_path") or "") in wanted]
    urls = await _signed_asset_urls(assets)
    return JSONResponse({"urls": urls, "generated_at": datetime.now(timezone.utc).isoformat()})


# ---------------------------------------------------------------------------
# Full project report (PDF) — renders the same stage-grouped data.
# ---------------------------------------------------------------------------


def _report_timestamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")


async def _embed_image(pdf: Any, url: str, *, width_mm: float = 42.0) -> bool:
    """Fetch a signed thumbnail and place it at the cursor. Best-effort."""
    try:
        import httpx

        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(url)
        if response.status_code != 200 or not response.content:
            return False
        import io

        pdf.image(io.BytesIO(response.content), w=width_mm)
        return True
    except Exception:  # noqa: BLE001
        return False


async def _render_project_report_pdf(
    project: dict[str, Any],
    bundle: dict[str, list[dict[str, Any]]],
    stages: list[dict[str, Any]],
    *,
    embed_images: bool = True,
) -> bytes:
    from core.pdf_report import StandardReportPDF, safe_pdf_text

    name = str(project.get("name") or project.get("id") or "project")
    pdf = StandardReportPDF(title=f"Morpheus Wire — Project Debug Report — {name}")
    pdf.add_page()

    # Cover / project meta
    pdf.heading("Project", size=14)
    _, total_cost = _cost_by_phase(bundle["usage_jobs"], bundle["token_usage"])
    for line in (
        f"Project: {name} ({project.get('id')})",
        f"Owner: {project.get('owner_email') or project.get('owner_user_id') or 'unknown'}",
        f"Status: {project.get('status')} - progress {project.get('progress')}%",
        f"Created: {project.get('created_at')}  Updated: {project.get('updated_at')}",
        f"Total recorded API cost: ${total_cost:.4f}",
        f"Recorded IO rows: {len(bundle['api_logs'])}  Events: {len(bundle['events'])}  Assets: {len(bundle['assets'])}",
    ):
        pdf.body(line)

    # Pipeline summary table
    pdf.ln(2)
    pdf.heading("Pipeline summary")
    for stage in stages:
        pdf.body(
            f"[{stage['index']}] {stage['label']:<11} status={stage['status']:<9} "
            f"processes={stage['process_count'] + stage['agent_run_count']:<4} "
            f"api_calls={stage['api_call_count']:<5} generations={stage['generation_count']:<4} "
            f"errors={stage['error_count']:<3} cost=${stage['cost_usd']:.4f}"
        )

    # Per-stage sections
    all_logical = [str(a.get("logical_path") or "") for a in bundle["assets"]]
    images_embedded = 0
    urls: dict[str, dict[str, str]] = {}
    if embed_images:
        image_assets = [
            a for a in bundle["assets"]
            if str(a.get("content_type") or "").startswith("image/")
        ]
        urls = await _signed_asset_urls(image_assets[: _MAX_REPORT_IMAGES * 4], thumb_width=192)

    for stage in stages:
        index = stage["index"]
        api_rows = [r for r in bundle["api_logs"] if _row_phase(r) == index]
        ledger_rows = [r for r in api_rows if _is_generation_row(r)]
        event_rows = [r for r in bundle["events"] if _row_phase(r) == index]
        if not (api_rows or event_rows or stage["asset_count"]):
            continue

        pdf.add_page()
        pdf.heading(f"Stage {index} - {stage['label']}", size=13)
        pdf.body(
            f"Status: {stage['status']}  API calls: {stage['api_call_count']}  "
            f"Generations: {stage['generation_count']}  Errors: {stage['error_count']}  "
            f"Cost: ${stage['cost_usd']:.4f}"
        )

        if ledger_rows:
            pdf.ln(2)
            pdf.heading("Generation ledger (inputs in request order -> prompt -> output)", size=11)
            for row in ledger_rows[:60]:
                input_assets, prompt_text, output_asset_path = _ledger_fields(row)
                metadata = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
                order = ", ".join(
                    f"{item.get('position', '?')}:{item.get('label', '?')}({item.get('kind', '')})"
                    + (" DROPPED" if item.get("dropped") else "")
                    for item in input_assets
                    if isinstance(item, dict)
                ) or "(no input images)"
                status = "ok" if row.get("success") else f"FAILED {row.get('error_type') or row.get('status_code')}"
                pdf.body(
                    f"- {row.get('created_at')}  {metadata.get('model') or row.get('api_name')}  "
                    f"latency={row.get('latency_ms')}ms  {status}"
                )
                pdf.body(f"  inputs: {order}")
                if prompt_text:
                    pdf.body(f"  prompt: {safe_pdf_text(prompt_text, limit=1200)}")
                if output_asset_path:
                    pdf.body(f"  output: {output_asset_path}")
                if embed_images and images_embedded < _MAX_REPORT_IMAGES and output_asset_path:
                    logical = _match_logical_path(output_asset_path, all_logical)
                    thumb = (urls.get(logical) or {}).get("thumb_url") if logical else None
                    if thumb and await _embed_image(pdf, thumb):
                        images_embedded += 1
                pdf.ln(1)

        # Process table (agent runs + usage jobs)
        process_rows = [r for r in bundle["usage_jobs"] if _phase_index(r.get("phase")) == index]
        agent_rows = [r for r in bundle["agent_runs"] if _phase_index(r.get("phase")) == index]
        if process_rows or agent_rows:
            pdf.ln(2)
            pdf.heading("Processes", size=11)
            for r in process_rows[:80]:
                pdf.body(
                    f"- job {r.get('job_type')} handler={r.get('handler') or '-'} "
                    f"frame={r.get('frame_id') or '-'} status={r.get('status')} "
                    f"duration={r.get('duration_ms') or 0}ms"
                )
            for r in agent_rows[:80]:
                pdf.body(
                    f"- agent {r.get('agent_name')} model={r.get('model') or '-'} "
                    f"status={r.get('status')} latency={r.get('latency_ms') or 0}ms "
                    f"parse_ok={r.get('parse_success')}"
                )

        if index == 3 and bundle["graph_snapshots"]:
            snapshot = bundle["graph_snapshots"][0]
            pdf.ln(2)
            pdf.heading("Graph data", size=11)
            pdf.body(
                f"Snapshot {snapshot.get('snapshot_kind')} checksum={snapshot.get('graph_checksum')} "
                f"updated={snapshot.get('updated_at')}"
            )
            metadata = snapshot.get("metadata")
            if isinstance(metadata, dict) and metadata:
                pdf.body(f"Metadata: {safe_pdf_text(metadata, limit=800)}")

        if event_rows:
            pdf.ln(2)
            pdf.heading("Errors & events", size=11)
            for r in event_rows[:60]:
                resolution = "resolved" if r.get("resolved_at") else "open"
                pdf.body(
                    f"- [{r.get('level')}] {r.get('event')} {r.get('error_type') or ''} "
                    f"x{r.get('repeat_count') or 1} ({resolution}) {safe_pdf_text(r.get('message'), limit=240)}"
                )

    # Financial summary
    pdf.add_page()
    pdf.heading("Financial summary", size=13)
    cost_by_phase, total = _cost_by_phase(bundle["usage_jobs"], bundle["token_usage"])
    for index, _key, label in PHASE_DEFS:
        pdf.body(f"Stage {index} {label}: ${cost_by_phase.get(index, 0.0):.4f}")
    pdf.body(f"Total: ${total:.4f}")

    return bytes(pdf.output())


@router.post("/{team_id}/admin/projects/{project_id}/report")
async def generate_project_report(
    team_id: str,
    project_id: str,
    request: Request,
    embed_images: bool = Query(True),
) -> JSONResponse:
    """Generate the full stage-organized project debug report PDF, store it in
    the reports bucket (pipeline-reports convention), return a signed URL."""
    viewer = await _require_admin_viewer(request)
    await _ensure_team_member(team_id, viewer["token"])
    project = await _load_project(project_id)
    canonical_id = str(project.get("id") or project_id)

    started = time.monotonic()
    bundle = await _fetch_project_bundle(canonical_id)
    stages = _build_stage_summaries(bundle, _active_phase(bundle["jobs"]))

    try:
        pdf_bytes = await _render_project_report_pdf(
            project, bundle, stages, embed_images=embed_images
        )
    except Exception as exc:  # noqa: BLE001
        logger.exception("project_debug_report_render_failed project=%s", canonical_id)
        raise HTTPException(status_code=500, detail="report_render_failed") from exc

    timestamp = _report_timestamp()
    report_path = f"reports/project_debug_{timestamp}.pdf"

    from persistence import get_pipeline_reports_persistence

    persistence = get_pipeline_reports_persistence()
    if persistence is None:
        raise HTTPException(status_code=503, detail="persistence_not_configured")

    with tempfile.TemporaryDirectory() as tmp_dir:
        local_pdf = Path(tmp_dir) / f"project_debug_{timestamp}.pdf"
        local_pdf.write_bytes(pdf_bytes)
        report_row = await persistence.insert_pipeline_report(
            project_id=canonical_id,
            job_key=f"admin_debug_{timestamp}",
            phase_completed=_active_phase(bundle["jobs"]),
            report_path=report_path,
            report_kind="project_debug_report",
            findings_summary={
                "stages": [
                    {
                        "index": s["index"],
                        "status": s["status"],
                        "errors": s["error_count"],
                        "cost_usd": s["cost_usd"],
                    }
                    for s in stages
                ],
                "generated_by": viewer.get("email"),
            },
            local_pdf_path=local_pdf,
        )

    if not report_row:
        raise HTTPException(status_code=502, detail="report_store_failed")

    download_url: str | None = None
    bucket = report_row.get("storage_bucket")
    object_path = report_row.get("storage_object_path")
    if bucket and object_path:
        try:
            from persistence import get_assets_persistence

            assets_persistence = get_assets_persistence(None)
            if assets_persistence is not None:
                download_url = await assets_persistence.create_signed_url(
                    str(bucket), str(object_path), expires_in=3600
                )
        except Exception as exc:  # noqa: BLE001
            logger.warning("project_debug_report_sign_failed error=%s", str(exc)[:200])

    logger.info(
        "project_debug_report_generated project=%s bytes=%d elapsed=%.1fs by=%s",
        canonical_id,
        len(pdf_bytes),
        time.monotonic() - started,
        viewer.get("email"),
    )
    return JSONResponse(
        {
            "report": report_row,
            "download_url": download_url,
            "expires_in": 3600 if download_url else None,
            "pdf_size_bytes": len(pdf_bytes),
        },
        status_code=201,
    )
