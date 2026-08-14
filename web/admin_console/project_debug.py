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
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import HTTPException, Query, Request
from fastapi.responses import JSONResponse

from pipeline.contracts.registry import STAGES as PIPELINE_STAGE_CONTRACTS
from web.admin_console.api import router
from web.admin_console.auth import _require_admin_viewer
from web.admin_console.postgrest import (
    _ensure_team_member,
    _pgrest_service_get,
    _pgrest_write,
)
from web.admin_console.state import logger
from web.project_debug_persistence import (
    get_project_asset_store,
    get_project_report_store,
)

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
    # Phase-1 hermetic skeleton + frame intents live under creative_output/.
    if path.startswith("creative_output/") or path in {
        "creative_output/manifest.md",
        "creative_output/frame_intent.json",
        "creative_output/outline_skeleton.md",
    }:
        return 1
    if path.startswith(("onboarding", "source", "reports/onboard", "source_files/")):
        return 0
    if path.startswith("reports/agent_outputs/"):
        role_phase = {
            "world": 1,
            "story": 1,
            "scene": 1,
            "cast": 1,
            "prop": 2,
            "spatial": 2,
            "beat": 3,
            "act": 3,
            "frame_validator": 4,
            "trailer_cut": 5,
            "page_batch": 5,
        }
        for role, phase in role_phase.items():
            if re.search(rf"_({re.escape(role)})_attempt-", path):
                return phase
    if path in {"reports/ensemble_run.json", "reports/ensemble_artifacts.json"}:
        return 0
    return None


# Location media roles for Admin Phase-4 media browser (Studio parity).
# Studio DetailPanel: "1 · 3D spatial build-up" + "2 · Final photographic grid".
_ROUGH_LOCATION_RE = re.compile(
    r"^locations/rough_location_(?P<id>.+?)_grid\.(?P<ext>png|jpg|jpeg|webp)$",
    re.IGNORECASE,
)
_LOCATION_PRIMARY_RE = re.compile(
    r"^locations/primary/(?P<id>.+?)(?:_grid)?\.(?P<ext>png|jpg|jpeg|webp)$",
    re.IGNORECASE,
)
_LOCATION_LEGACY_GRID_RE = re.compile(
    r"^locations/(?P<id>(?!rough_location_)[^/]+)_grid\.(?P<ext>png|jpg|jpeg|webp)$",
    re.IGNORECASE,
)
_LOCATION_VARIANT_RE = re.compile(
    r"^locations/variants/(?P<stem>.+)\.(?P<ext>png|jpg|jpeg|webp)$",
    re.IGNORECASE,
)
# Known shot-spectrum + cardinal cell suffixes (longest-first split).
_LOCATION_CELL_SUFFIXES: tuple[str, ...] = (
    "wide_high",
    "mid_high",
    "close_high",
    "wide_eye",
    "mid_eye",
    "close_eye",
    "wide_low",
    "mid_low",
    "close_low",
    "north",
    "east",
    "west",
    "south",
)

_MEDIA_ROLE_SORT = {
    "build_up": 0,
    "photo_grid": 1,
    "variant": 2,
    "cast": 3,
    "prop": 4,
    "other": 5,
}


def classify_debug_media_asset(logical_path: str) -> dict[str, Any]:
    """Classify a project asset for the Admin media browser.

    Returns keys used by the Phase-4 browser filters and labels:
    ``media_role``, ``display_label``, ``entity_id``, ``cell_key``.
    """
    path = str(logical_path or "").replace("\\", "/").lstrip("/")
    lower = path.lower()

    rough = _ROUGH_LOCATION_RE.match(path)
    if rough:
        loc_id = rough.group("id")
        return {
            "media_role": "build_up",
            "display_label": f"3D build-up · {loc_id}",
            "entity_id": loc_id,
            "cell_key": None,
        }

    primary = _LOCATION_PRIMARY_RE.match(path)
    if primary:
        loc_id = primary.group("id")
        return {
            "media_role": "photo_grid",
            "display_label": f"Photo grid · {loc_id}",
            "entity_id": loc_id,
            "cell_key": None,
        }

    legacy = _LOCATION_LEGACY_GRID_RE.match(path)
    if legacy:
        loc_id = legacy.group("id")
        return {
            "media_role": "photo_grid",
            "display_label": f"Photo grid · {loc_id}",
            "entity_id": loc_id,
            "cell_key": None,
        }

    variant = _LOCATION_VARIANT_RE.match(path)
    if variant:
        stem = variant.group("stem")
        loc_id = stem
        cell: str | None = None
        lower_stem = stem.lower()
        for suffix in _LOCATION_CELL_SUFFIXES:
            token = f"_{suffix}"
            if lower_stem.endswith(token):
                loc_id = stem[: -len(token)]
                cell = suffix
                break
        else:
            # Fallback: last underscore segment is the cell key.
            if "_" in stem:
                loc_id, cell = stem.rsplit("_", 1)
        return {
            "media_role": "variant",
            "display_label": f"{loc_id} · {cell}" if cell else loc_id,
            "entity_id": loc_id,
            "cell_key": cell,
        }

    if lower.startswith("cast/"):
        name = path.rsplit("/", 1)[-1]
        stem = name.rsplit(".", 1)[0] if "." in name else name
        return {
            "media_role": "cast",
            "display_label": f"Cast · {stem}",
            "entity_id": stem.replace("_ref", ""),
            "cell_key": None,
        }

    if lower.startswith("props/"):
        name = path.rsplit("/", 1)[-1]
        stem = name.rsplit(".", 1)[0] if "." in name else name
        return {
            "media_role": "prop",
            "display_label": f"Prop · {stem}",
            "entity_id": stem,
            "cell_key": None,
        }

    name = path.rsplit("/", 1)[-1] if path else "asset"
    return {
        "media_role": "other",
        "display_label": name,
        "entity_id": None,
        "cell_key": None,
    }


def _serialize_debug_asset(
    asset: dict[str, Any],
    urls: dict[str, dict[str, str]],
) -> dict[str, Any]:
    logical = str(asset.get("logical_path") or "")
    classified = classify_debug_media_asset(logical)
    signed = urls.get(logical) or {}
    return {
        **{
            k: asset.get(k)
            for k in (
                "id",
                "logical_path",
                "asset_kind",
                "file_name",
                "content_type",
                "byte_size",
                "created_at",
                "updated_at",
            )
        },
        "url": signed.get("url"),
        "thumb_url": signed.get("thumb_url"),
        **classified,
    }


def _sort_debug_assets(assets: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Build-up first, then photo grids, then variants — Studio stage order."""

    def key(row: dict[str, Any]) -> tuple[int, str, str]:
        role = str(row.get("media_role") or "other")
        return (
            _MEDIA_ROLE_SORT.get(role, 99),
            str(row.get("entity_id") or ""),
            str(row.get("logical_path") or ""),
        )

    return sorted(assets, key=key)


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
    blanks the whole Debug View (matches the reports-tab convention).

    PostgREST clips every response at its configured max_rows (1000 for this
    project) regardless of the requested limit, so requests above one page
    are satisfied by paging on offset until the target or a short page."""
    target = int(params.get("limit") or 1000)
    page_size = min(target, 1000)
    collected: list[dict[str, Any]] = []
    offset = int(params.get("offset") or 0)
    while len(collected) < target:
        page_params = {
            **params,
            "limit": str(min(page_size, target - len(collected))),
            "offset": str(offset),
        }
        try:
            rows = await _pgrest_service_get(table, params=page_params)
        except HTTPException as exc:
            logger.warning("project_debug_fetch_failed table=%s status=%s", table, exc.status_code)
            break
        if not isinstance(rows, list) or not rows:
            break
        collected.extend(rows)
        if len(rows) < page_size:
            break
        offset += len(rows)
    return collected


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
    """All content-free operations rows plus separately gated beta samples."""
    api_select = (
        "id,job_key,run_id,correlation_id,provider,api_name,method,endpoint,"
        "status_code,success,latency_ms,request_id,error_type,error_message,"
        "raw_payload_captured,metadata,phase,"
        "output_asset_path,created_at"
    )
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
                "select": api_select.replace(",phase,output_asset_path", ""),
                "order": "created_at.asc",
                "limit": str(_MAX_PROJECT_IO_ROWS),
            },
        )
    workflow_runs = await _fetch_rows(
        "morpheuswire_pipeline_runs",
        params={
            "project_id": f"eq.{project_id}",
            "select": (
                "id,project_id,job_id,status,configured_mode,effective_mode,"
                "claim_authority,graph_revision,graph_content_hash,started_at,"
                "finished_at,error_type,created_at,updated_at"
            ),
            "order": "created_at.desc",
            "limit": "50",
        },
    )
    run_ids = [str(row.get("id")) for row in workflow_runs if row.get("id")]
    run_filter = f"in.({','.join(run_ids)})" if run_ids else "eq.00000000-0000-0000-0000-000000000000"
    return {
        "api_logs": api_logs,
        "improvement_samples": await _fetch_rows(
            "morpheuswire_improvement_samples",
            params={
                "project_id": f"eq.{project_id}",
                "deleted_at": "is.null",
                "expires_at": f"gt.{datetime.now(timezone.utc).isoformat()}",
                "select": (
                    "id,consent_event_id,user_id,project_id,execution_id,stage_key,"
                    "attempt_id,provider_request_id,provider,model,api_name,"
                    "request_payload,response_payload,prompt_text,input_assets,"
                    "content_hashes,captured_at,expires_at"
                ),
                "order": "captured_at.asc",
                "limit": str(_MAX_PROJECT_IO_ROWS),
            },
        )
        if include_payloads
        else [],
        "workflow_runs": workflow_runs,
        "workflow_stages": await _fetch_rows(
            "morpheuswire_stage_runs",
            params={
                "run_id": run_filter,
                "select": (
                    "id,run_id,stage_key,phase_number,label,status,input_hash,"
                    "input_artifact_count,output_artifact_count,fence_version,"
                    "contract_hash,commit_id,started_at,finished_at,error_type,issues,metadata"
                ),
                "order": "created_at.desc",
                "limit": "400",
            },
        ),
        "workflow_commits": await _fetch_rows(
            "morpheuswire_stage_commits",
            params={
                "run_id": run_filter,
                "select": (
                    "id,run_id,stage_run_id,stage_key,fence_version,input_hash,"
                    "contract_hash,manifest_path,manifest_sha256,committed_at"
                ),
                "order": "committed_at.desc",
                "limit": "400",
            },
        ),
        "workflow_anomalies": await _fetch_rows(
            "morpheuswire_workflow_anomalies",
            params={
                "project_id": f"eq.{project_id}",
                "select": "id,run_id,stage_run_id,severity,code,title,message,evidence,detected_at,resolved_at",
                "order": "detected_at.desc",
                "limit": "200",
            },
        ),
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
                "select": (
                    "id,usage_job_id,provider,model,request_kind,"
                    "input_tokens,output_tokens,reasoning_tokens,cached_input_tokens,"
                    "total_tokens,canonical_cost_usd,canonical_cost_source,"
                    "invoice_reconciled_cost_usd,provider_reported_cost_usd,"
                    "estimated_cost_usd,metadata,created_at"
                ),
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
                    "prompt_version_hash,prompt_chars,response_chars,parse_success,"
                    "parse_success_rate,self_check_score,token_usage,metadata,"
                    "created_at,completed_at"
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


def _token_row_phase(
    row: dict[str, Any],
    job_phase: dict[str, int | None],
) -> int | None:
    """Resolve phase for a token_usage row via usage_job, then metadata.phase."""
    job_id = str(row.get("usage_job_id") or "").strip()
    if job_id and job_id in job_phase and job_phase[job_id] is not None:
        return job_phase[job_id]
    metadata = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
    return _phase_index(metadata.get("phase") if metadata else None) or _row_phase(row)


def _token_totals(row: dict[str, Any]) -> int:
    total = row.get("total_tokens")
    if total is not None:
        try:
            return max(0, int(total))
        except (TypeError, ValueError):
            pass
    # Reasoning is normally included in output and cached input in input.
    # Summing those detail buckets again inflates actual token volume.
    parts = (row.get("input_tokens"), row.get("output_tokens"))
    acc = 0
    for part in parts:
        try:
            acc += max(0, int(part or 0))
        except (TypeError, ValueError):
            continue
    return acc


def _token_cost(row: dict[str, Any]) -> tuple[float, str]:
    """Use the DB's explicit cost-truth hierarchy."""
    invoice = row.get("invoice_reconciled_cost_usd")
    if invoice is not None:
        try:
            return max(0.0, float(invoice)), "invoice_reconciled"
        except (TypeError, ValueError):
            pass
    canonical = row.get("canonical_cost_usd")
    canonical_source = str(row.get("canonical_cost_source") or "").strip()
    if canonical is not None and canonical_source:
        try:
            return max(0.0, float(canonical)), canonical_source
        except (TypeError, ValueError):
            pass
    metadata = row.get("metadata") if isinstance(row.get("metadata"), dict) else {}
    reported = metadata.get("provider_reported_cost_usd")
    if reported is not None:
        try:
            return max(0.0, float(reported)), "provider_reported"
        except (TypeError, ValueError):
            pass
    try:
        return max(0.0, float(row.get("estimated_cost_usd") or 0)), "rate_card_estimate"
    except (TypeError, ValueError):
        return 0.0, "unavailable"


def _cost_by_phase(
    usage_jobs: list[dict[str, Any]],
    token_usage: list[dict[str, Any]],
) -> tuple[dict[int, float], float, dict[int, int], int, float]:
    """Roll real token-usage cost/tokens up to phases.

    Attribution order: parent usage_job.phase → token_usage.metadata.phase.
    Rows without a phase still contribute to the project total (and to
    ``unattributed_cost_usd``) so spend never disappears from Admin Console.
    """
    job_phase: dict[str, int | None] = {
        str(job.get("id")): _phase_index(job.get("phase")) for job in usage_jobs
    }
    by_phase: dict[int, float] = {}
    tokens_by_phase: dict[int, int] = {}
    total = 0.0
    total_tokens = 0
    unattributed = 0.0
    for row in token_usage:
        cost, _cost_source = _token_cost(row)
        tokens = _token_totals(row)
        total += cost
        total_tokens += tokens
        phase = _token_row_phase(row, job_phase)
        if phase is not None:
            by_phase[phase] = by_phase.get(phase, 0.0) + cost
            tokens_by_phase[phase] = tokens_by_phase.get(phase, 0) + tokens
        else:
            unattributed += cost
    return by_phase, total, tokens_by_phase, total_tokens, unattributed


def _build_stage_summaries(
    bundle: dict[str, list[dict[str, Any]]],
    active_phase: int | None,
) -> list[dict[str, Any]]:
    cost_by_phase, _total, tokens_by_phase, _tok_total, _unattr = _cost_by_phase(
        bundle["usage_jobs"], bundle["token_usage"]
    )
    job_phase: dict[str, int | None] = {
        str(job.get("id")): _phase_index(job.get("phase")) for job in bundle["usage_jobs"]
    }

    stages: list[dict[str, Any]] = []
    for index, key, label in PHASE_DEFS:
        api_rows = [r for r in bundle["api_logs"] if _row_phase(r) == index]
        process_rows = [r for r in bundle["usage_jobs"] if _phase_index(r.get("phase")) == index]
        agent_rows = [r for r in bundle["agent_runs"] if _phase_index(r.get("phase")) == index]
        event_rows = [r for r in bundle["events"] if _row_phase(r) == index]
        token_rows = [r for r in bundle["token_usage"] if _token_row_phase(r, job_phase) == index]
        error_rows = [r for r in event_rows if str(r.get("level")) in {"error", "critical"}]
        asset_rows = [
            r for r in bundle["assets"] if _asset_stage(str(r.get("logical_path") or "")) == index
        ]
        timestamps = sorted(
            str(r.get("created_at") or "")
            for r in (*api_rows, *process_rows, *event_rows, *token_rows, *agent_rows)
            if r.get("created_at")
        )
        has_activity = bool(timestamps or asset_rows or token_rows or agent_rows)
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
            "token_call_count": len(token_rows),
            "token_count": int(tokens_by_phase.get(index, 0)),
            "error_count": len(error_rows),
            "unresolved_error_count": len(unresolved),
            "asset_count": len(asset_rows),
            "cost_usd": round(cost_by_phase.get(index, 0.0), 4),
            "first_activity": timestamps[0] if timestamps else None,
            "last_activity": timestamps[-1] if timestamps else None,
        })
    return stages


async def _project_settings(project: dict[str, Any]) -> dict[str, Any]:
    user_id = str(project.get("owner_user_id") or "").strip()
    email = str(project.get("owner_email") or "").strip().lower()
    events = (
        await _fetch_rows(
            "morpheuswire_improvement_consent_events",
            params={
                "user_id": f"eq.{user_id}",
                "select": "id,enabled,policy_version,source,occurred_at,created_at",
                "order": "occurred_at.desc,created_at.desc",
                "limit": "1",
            },
        )
        if user_id
        else []
    )
    grants = (
        await _fetch_rows(
            "access_grants",
            params={
                "email": f"eq.{email}",
                "role": "eq.beta_user",
                "revoked_at": "is.null",
                "select": "id,expires_at,revoked_at",
                "limit": "5",
            },
        )
        if email
        else []
    )
    now = datetime.now(timezone.utc)

    def _active_grant(row: dict[str, Any]) -> bool:
        expires = str(row.get("expires_at") or "").strip()
        if not expires:
            return True
        try:
            parsed = datetime.fromisoformat(expires.replace("Z", "+00:00"))
            return parsed > now
        except ValueError:
            return False

    eligible = any(_active_grant(row) for row in grants)
    latest = events[0] if events else {}
    active = bool(
        eligible
        and latest.get("enabled") is True
        and latest.get("policy_version") == "improvement-v1"
    )
    samples = await _fetch_rows(
        "morpheuswire_improvement_samples",
        params={
            "project_id": f"eq.{project.get('id')}",
            "deleted_at": "is.null",
            "expires_at": f"gt.{now.isoformat()}",
            "select": "id,expires_at",
            "limit": str(_MAX_PROJECT_IO_ROWS),
        },
    )
    latest_expiry = max(
        (str(row.get("expires_at") or "") for row in samples),
        default="",
    ) or None
    return {
        # Back-compatible names now reflect user consent, never project flags.
        "debug_retention": False,
        "raw_capture": active,
        "raw_capture_expires_at": latest_expiry,
        "improvement_capture_active": active,
        "improvement_capture_eligible": eligible,
        "improvement_capture_source": latest.get("source"),
        "improvement_capture_updated_at": latest.get("occurred_at") or latest.get("created_at"),
        "improvement_sample_count": len(samples),
        "improvement_retention_days": 7,
        "staff_can_enable": False,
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
    """{logical_path: {url, thumb_url}} via storage signed URLs.

    Full URLs are bulk-signed per bucket (one POST per bucket). Thumbnails
    use the image-transform render endpoint, signed CONCURRENTLY (bounded)
    because a frame stage routinely has hundreds of images — the previous
    sequential loop was what stalled the stage view and PDF export. If the
    first thumbnail batch fails entirely (transform add-on disabled), the
    rest are skipped and thumbs degrade to the full asset URL."""
    import asyncio

    try:
        persistence = get_project_asset_store()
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

    thumb_candidates = [
        row
        for bucket_rows in by_bucket.values()
        for row in bucket_rows
        if str(row.get("content_type") or "").startswith("image/")
        and str(row.get("logical_path") or "") in urls
    ][:thumb_limit]
    if not thumb_candidates:
        return urls

    semaphore = asyncio.Semaphore(16)

    async def sign_thumb(row: dict[str, Any]) -> tuple[str, str | None]:
        logical = str(row.get("logical_path") or "")
        async with semaphore:
            try:
                thumb = await persistence.create_signed_url(
                    str(row["storage_bucket"]),
                    str(row["storage_object_path"]),
                    width=thumb_width,
                    resize="contain",
                    quality=70,
                )
                return logical, thumb or None
            except Exception:  # noqa: BLE001
                return logical, None

    # Probe with the first batch. persistence.create_signed_url silently
    # falls back to the ORIGINAL object when the image-transform add-on is
    # disabled (each fallback costs a wasted /render/image round-trip), so a
    # "real" thumbnail is recognized by its /render/image/ URL — if the probe
    # yields none, skip the remaining candidates entirely.
    probe, rest = thumb_candidates[:16], thumb_candidates[16:]
    probe_results = await asyncio.gather(*(sign_thumb(row) for row in probe))
    for logical, thumb in probe_results:
        if thumb:
            urls[logical]["thumb_url"] = thumb
    transforms_available = any(
        thumb and "/render/image/" in thumb for _, thumb in probe_results
    )
    if rest and transforms_available:
        for logical, thumb in await asyncio.gather(*(sign_thumb(row) for row in rest)):
            if thumb:
                urls[logical]["thumb_url"] = thumb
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


_FRAME_IMAGE_RE = re.compile(
    r"frames/composed/(?P<fid>[^/]+?)(?:_gen)?\.(?:png|jpg|jpeg|webp)$", re.IGNORECASE
)
_FRAME_VIDEO_RE = re.compile(
    r"video/clips/(?P<fid>[^/]+?)\.(?:mp4|webm|mov)$", re.IGNORECASE
)


def _build_frame_rollup(
    bundle: dict[str, list[dict[str, Any]]],
    urls: dict[str, dict[str, str]],
) -> list[dict[str, Any]]:
    """One row per generated frame, built from durable sources (stored assets
    + agent runs + any surviving generation-ledger rows) so the table renders
    even for projects whose recorded IO expired under the old 7-day window."""
    frames: dict[str, dict[str, Any]] = {}

    def entry(fid: str) -> dict[str, Any]:
        return frames.setdefault(fid, {
            "frame_id": fid,
            "image_path": None,
            "image_url": None,
            "image_thumb_url": None,
            "video_path": None,
            "video_url": None,
            "agent_run_count": 0,
            "failed_agent_runs": 0,
            "generation": None,
            "created_at": None,
        })

    for asset in bundle["assets"]:
        logical = str(asset.get("logical_path") or "").replace("\\", "/")
        image_match = _FRAME_IMAGE_RE.search(logical)
        video_match = None if image_match else _FRAME_VIDEO_RE.search(logical)
        match = image_match or video_match
        if not match:
            continue
        row = entry(match.group("fid"))
        signed = urls.get(logical) or {}
        if image_match:
            row["image_path"] = logical
            row["image_url"] = signed.get("url")
            row["image_thumb_url"] = signed.get("thumb_url")
        else:
            row["video_path"] = logical
            row["video_url"] = signed.get("url")
        created = str(asset.get("created_at") or "")
        if created and (row["created_at"] is None or created > row["created_at"]):
            row["created_at"] = created

    for run in bundle["agent_runs"]:
        fid = str(run.get("frame_id") or "")
        if not fid or fid not in frames:
            continue
        row = frames[fid]
        row["agent_run_count"] += 1
        if str(run.get("status") or "") == "failed":
            row["failed_agent_runs"] += 1

    # Attach the latest generation-ledger call per frame (model/latency/
    # success + whether the full prompt survived) when IO rows still exist.
    for api_row in bundle["api_logs"]:
        if not _is_generation_row(api_row):
            continue
        _inputs, prompt_text, output_asset_path = _ledger_fields(api_row)
        if not output_asset_path:
            continue
        normalized = str(output_asset_path).replace("\\", "/")
        match = _FRAME_IMAGE_RE.search(normalized) or _FRAME_VIDEO_RE.search(normalized)
        if not match or match.group("fid") not in frames:
            continue
        metadata = api_row.get("metadata") if isinstance(api_row.get("metadata"), dict) else {}
        frames[match.group("fid")]["generation"] = {
            "api_call_id": api_row.get("id"),
            "model": metadata.get("model") or api_row.get("api_name"),
            "success": bool(api_row.get("success")),
            "latency_ms": api_row.get("latency_ms"),
            "error_type": api_row.get("error_type"),
            "prompt_recorded": bool(prompt_text),
            "created_at": api_row.get("created_at"),
        }

    return sorted(frames.values(), key=lambda row: row["frame_id"])


def _serialize_ledger_row(
    row: dict[str, Any],
    *,
    improvement_sample: dict[str, Any] | None,
    logical_paths: list[str],
    urls: dict[str, dict[str, str]],
    include_payloads: bool,
) -> dict[str, Any]:
    input_assets, prompt_text, output_asset_path = _ledger_fields(row)
    if improvement_sample is not None:
        sample_inputs = improvement_sample.get("input_assets")
        if isinstance(sample_inputs, list):
            input_assets = sample_inputs
        prompt_text = str(improvement_sample.get("prompt_text") or "") or None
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
        "raw_payload_captured": improvement_sample is not None,
        "improvement_sample_expires_at": (
            improvement_sample.get("expires_at") if improvement_sample else None
        ),
    }
    if include_payloads and improvement_sample is not None:
        serialized["request_payload"] = improvement_sample.get("request_payload")
        serialized["response_payload"] = improvement_sample.get("response_payload")
        serialized["content_hashes"] = improvement_sample.get("content_hashes") or {}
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
    _cost_map, total_cost, _tok_map, total_tokens, unattributed_cost = _cost_by_phase(
        bundle["usage_jobs"], bundle["token_usage"]
    )
    cost_sources = [_token_cost(row)[1] for row in bundle["token_usage"]]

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
        "settings": await _project_settings(project),
        "workflow": {
            "runs": bundle["workflow_runs"][:20],
            "stages": bundle["workflow_stages"][:100],
            "commits": bundle["workflow_commits"][:100],
            "anomalies": bundle["workflow_anomalies"][:50],
            "contracts": [
                {
                    "phase": contract.phase_number,
                    "key": contract.key,
                    "version": contract.version,
                    "label": contract.label,
                    "contract_hash": contract.contract_hash,
                    "transactional": contract.transactional,
                    "requires_native_3d": contract.requires_native_3d,
                    "prior_frame_conditioning": contract.prior_frame_conditioning,
                }
                for contract in PIPELINE_STAGE_CONTRACTS
            ],
        },
        "totals": {
            "cost_usd": round(total_cost, 4),
            "token_count": int(total_tokens),
            "token_calls": len(bundle["token_usage"]),
            "unattributed_cost_usd": round(unattributed_cost, 4),
            "provider_reported_cost_calls": cost_sources.count("provider_reported"),
            "estimated_cost_calls": cost_sources.count("rate_card_estimate"),
            "unpriced_cost_calls": cost_sources.count("unavailable"),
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

    # Admin staff may inspect only current, consent-backed seven-day samples.
    # Operational API rows never contain payload bodies.
    payloads_allowed = include_payloads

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
    # The frame stages also sign the composed-frame images (stage 6 needs
    # them as clip posters, stage 5 IS them) so the per-frame table always
    # has thumbnails.
    if stage in (5, 6):
        for asset in bundle["assets"]:
            logical = str(asset.get("logical_path") or "").replace("\\", "/")
            if _FRAME_IMAGE_RE.search(logical) or _FRAME_VIDEO_RE.search(logical):
                referenced_logical.add(str(asset.get("logical_path")))
    sign_targets = [
        a for a in bundle["assets"] if str(a.get("logical_path") or "") in referenced_logical
    ]
    urls = await _signed_asset_urls(sign_targets)

    improvement_by_attempt = {
        str(sample.get("attempt_id")): sample
        for sample in bundle["improvement_samples"]
        if sample.get("attempt_id")
    }
    ledger = [
        _serialize_ledger_row(
            row,
            improvement_sample=improvement_by_attempt.get(str(row.get("id"))),
            logical_paths=all_logical,
            urls=urls,
            include_payloads=payloads_allowed,
        )
        for row in ledger_rows
    ]

    job_phase_lookup: dict[str, int | None] = {
        str(job.get("id")): _phase_index(job.get("phase")) for job in bundle["usage_jobs"]
    }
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
                    "prompt_version_hash": r.get("prompt_version_hash"),
                    "parse_success": r.get("parse_success"),
                    "parse_success_rate": r.get("parse_success_rate"),
                    "self_check_score": r.get("self_check_score"),
                    "token_usage": r.get("token_usage"),
                    "metadata": r.get("metadata"),
                    "created_at": r.get("created_at"),
                }
                for r in bundle["agent_runs"]
                if _phase_index(r.get("phase")) == stage
            ),
            *(
                {
                    "kind": "token_usage",
                    "id": r.get("id"),
                    "label": r.get("model") or r.get("request_kind"),
                    "provider": r.get("provider"),
                    "model": r.get("model"),
                    "request_kind": r.get("request_kind"),
                    "input_tokens": r.get("input_tokens"),
                    "output_tokens": r.get("output_tokens"),
                    "reasoning_tokens": r.get("reasoning_tokens"),
                    "cached_input_tokens": r.get("cached_input_tokens"),
                    "total_tokens": _token_totals(r),
                    "cost_usd": _token_cost(r)[0],
                    "cost_source": _token_cost(r)[1],
                    "provider_reported_cost_usd": (
                        r.get("metadata", {}).get("provider_reported_cost_usd")
                        if isinstance(r.get("metadata"), dict)
                        else None
                    ),
                    "estimated_cost_usd": r.get("estimated_cost_usd"),
                    "metadata": r.get("metadata"),
                    "status": "recorded",
                    "created_at": r.get("created_at"),
                }
                for r in bundle["token_usage"]
                if _token_row_phase(r, job_phase_lookup) == stage
            ),
        ),
        key=lambda item: str(item.get("created_at") or ""),
    )

    io_rows = []
    for row in api_rows:
        sample = improvement_by_attempt.get(str(row.get("id")))
        serialized = {
            key: row.get(key)
            for key in (
                "id", "job_key", "run_id", "correlation_id", "provider", "api_name",
                "method", "endpoint", "status_code", "success", "latency_ms",
                "request_id", "error_type", "error_message", "raw_payload_captured",
                "created_at",
            )
        }
        serialized["raw_payload_captured"] = sample is not None
        if payloads_allowed and sample is not None:
            serialized["request_payload"] = sample.get("request_payload")
            serialized["response_payload"] = sample.get("response_payload")
            serialized["improvement_sample_expires_at"] = sample.get("expires_at")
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

    assets_payload = _sort_debug_assets(
        [_serialize_debug_asset(a, urls) for a in stage_assets]
    )
    media_summary = {
        "total": len(assets_payload),
        "build_up": sum(1 for a in assets_payload if a.get("media_role") == "build_up"),
        "photo_grid": sum(1 for a in assets_payload if a.get("media_role") == "photo_grid"),
        "variant": sum(1 for a in assets_payload if a.get("media_role") == "variant"),
        "cast": sum(1 for a in assets_payload if a.get("media_role") == "cast"),
        "prop": sum(1 for a in assets_payload if a.get("media_role") == "prop"),
        "other": sum(1 for a in assets_payload if a.get("media_role") == "other"),
    }

    frames = _build_frame_rollup(bundle, urls) if stage in (5, 6) else None

    stage_def = PHASE_DEFS[stage]
    cost_by_phase, _total_cost, tokens_by_phase, _total_tokens, _unattr = _cost_by_phase(
        bundle["usage_jobs"], bundle["token_usage"]
    )
    return JSONResponse({
        "stage": {
            "index": stage_def[0],
            "key": stage_def[1],
            "label": stage_def[2],
            "cost_usd": round(cost_by_phase.get(stage, 0.0), 4),
            "token_count": int(tokens_by_phase.get(stage, 0)),
            "token_call_count": sum(
                1 for r in bundle["token_usage"] if _token_row_phase(r, job_phase_lookup) == stage
            ),
        },
        "ledger": ledger,
        "processes": processes,
        "frames": frames,
        "io": {"rows": io_rows, "total": io_total, "limit": limit, "offset": offset},
        "assets": assets_payload,
        "media_summary": media_summary,
        "events": events,
        "graph": graph,
        "workflow": {
            "stages": [
                row for row in bundle["workflow_stages"]
                if _phase_index(row.get("phase_number") or row.get("stage_key")) == stage
            ],
            "commits": [
                row for row in bundle["workflow_commits"]
                if _phase_index(row.get("stage_key")) == stage
            ],
            "anomalies": [
                row for row in bundle["workflow_anomalies"]
                if not row.get("resolved_at")
            ],
            "contract": {
                "key": PIPELINE_STAGE_CONTRACTS[stage].key,
                "version": PIPELINE_STAGE_CONTRACTS[stage].version,
                "contract_hash": PIPELINE_STAGE_CONTRACTS[stage].contract_hash,
            },
        },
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

    for key in ("suppress_capture", "purge_improvement_samples", "raw_capture"):
        if key in body and not isinstance(body[key], bool):
            raise HTTPException(status_code=422, detail=f"{key}_must_be_boolean")
    if body.get("raw_capture") is True:
        raise HTTPException(
            status_code=403,
            detail="staff_cannot_enable_user_improvement_submission",
        )
    if "debug_retention" in body:
        raise HTTPException(status_code=410, detail="indefinite_debug_retention_retired")

    suppress = body.get("suppress_capture") is True or body.get("raw_capture") is False
    purge = body.get("purge_improvement_samples") is True
    if not suppress and not purge:
        raise HTTPException(status_code=400, detail="no_supported_privacy_action")

    now = datetime.now(timezone.utc).isoformat()
    owner_user_id = str(project.get("owner_user_id") or "").strip()
    actions: list[str] = []
    if suppress:
        if not owner_user_id:
            raise HTTPException(status_code=409, detail="project_owner_user_id_missing")
        await _pgrest_write(
            "POST",
            "rpc/morpheuswire_set_improvement_consent",
            body={
                "p_user_id": owner_user_id,
                "p_enabled": False,
                "p_policy_version": "improvement-v1",
                "p_source": "admin_suppression",
                "p_actor_user_id": viewer.get("user_id") or None,
                "p_request_id": f"admin-suppress:{uuid.uuid4()}",
                "p_ip_address": request.client.host if request.client else None,
                "p_user_agent": (request.headers.get("user-agent") or "")[:1000] or None,
            },
            prefer="return=representation",
        )
        actions.append("capture_suppressed")
    if purge:
        await _pgrest_write(
            "PATCH",
            "morpheuswire_improvement_samples",
            params={"project_id": f"eq.{canonical_id}", "deleted_at": "is.null"},
            body={"deleted_at": now},
            prefer="return=minimal",
        )
        actions.append("samples_marked_for_purge")

    logger.info(
        "project_debug_privacy_action project=%s by=%s actions=%s",
        canonical_id,
        viewer.get("email"),
        actions,
    )
    return JSONResponse(
        {
            "settings": await _project_settings(project),
            "project_id": canonical_id,
            "actions": actions,
        }
    )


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


def _shrink_for_pdf(content: bytes, *, max_width: int = 640) -> bytes | None:
    """Re-encode image bytes as a bounded JPEG for embedding.

    This Supabase project has the image-transform add-on disabled, so signed
    'thumbnails' fall back to full-resolution originals (multi-MB 4K PNGs) —
    embedding those made ~60MB reports. Local downscale keeps each embedded
    image ~50KB regardless of what the CDN returns."""
    import io

    try:
        from PIL import Image

        with Image.open(io.BytesIO(content)) as image:
            converted = image.convert("RGB")
            if converted.width > max_width:
                height = max(1, round(converted.height * max_width / converted.width))
                converted = converted.resize((max_width, height))
            out = io.BytesIO()
            converted.save(out, format="JPEG", quality=70, optimize=True)
            return out.getvalue()
    except Exception:  # noqa: BLE001
        return None


async def _prefetch_images(urls: list[tuple[str, str]], *, budget_seconds: float = 45.0) -> dict[str, bytes]:
    """Concurrently download signed images for PDF embedding, re-encoded to
    bounded JPEGs. Stops at the time budget so a slow CDN can never stall
    report generation."""
    import asyncio

    import httpx

    results: dict[str, bytes] = {}
    if not urls:
        return results
    semaphore = asyncio.Semaphore(8)

    async def fetch(client: httpx.AsyncClient, key: str, url: str) -> None:
        async with semaphore:
            try:
                response = await client.get(
                    url, headers={"Accept": "image/png,image/jpeg;q=0.9,*/*;q=0.5"}
                )
                if response.status_code == 200 and response.content:
                    shrunk = _shrink_for_pdf(response.content)
                    if shrunk:
                        results[key] = shrunk
            except Exception:  # noqa: BLE001
                pass

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            await asyncio.wait_for(
                asyncio.gather(*(fetch(client, key, url) for key, url in urls)),
                timeout=budget_seconds,
            )
    except Exception:  # noqa: BLE001 - partial results are fine
        pass
    return results


def _place_image(pdf: Any, content: bytes, *, width_mm: float = 42.0) -> bool:
    """Place image bytes at the cursor, page-breaking first if it would
    overflow the bottom margin. Best-effort."""
    import io

    try:
        if pdf.get_y() > pdf.h - pdf.b_margin - 40:
            pdf.add_page()
        pdf.image(io.BytesIO(content), w=width_mm)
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
    _cost_map, total_cost, _tok_map, total_tokens, unattributed_cost = _cost_by_phase(
        bundle["usage_jobs"], bundle["token_usage"]
    )
    for line in (
        f"Project: {name} ({project.get('id')})",
        f"Owner: {project.get('owner_email') or project.get('owner_user_id') or 'unknown'}",
        f"Status: {project.get('status')} - progress {project.get('progress')}%",
        f"Created: {project.get('created_at')}  Updated: {project.get('updated_at')}",
        f"Total recorded API cost: ${total_cost:.4f}  (unattributed ${unattributed_cost:.4f})",
        f"Total tokens: {total_tokens} across {len(bundle['token_usage'])} token rows",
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

    # Per-stage sections. Thumbnails are signed and downloaded UP FRONT and
    # concurrently — per-image round trips inside the render loop are what
    # previously pushed generation past the request timeout.
    all_logical = [str(a.get("logical_path") or "") for a in bundle["assets"]]
    frame_rollup = _build_frame_rollup(bundle, {})
    image_bytes: dict[str, bytes] = {}
    if embed_images:
        priority = {
            row["image_path"] for row in frame_rollup if row.get("image_path")
        }
        image_assets = sorted(
            (
                a for a in bundle["assets"]
                if str(a.get("content_type") or "").startswith("image/")
            ),
            key=lambda a: 0 if str(a.get("logical_path")) in priority else 1,
        )[: _MAX_REPORT_IMAGES]
        urls = await _signed_asset_urls(image_assets, thumb_width=192)
        image_bytes = await _prefetch_images([
            (logical, entry["thumb_url"]) for logical, entry in urls.items() if entry.get("thumb_url")
        ])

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

        if index == 5 and frame_rollup:
            pdf.ln(2)
            pdf.heading(f"Frames ({len(frame_rollup)})", size=11)
            for frame in frame_rollup:
                try:
                    generation = frame.get("generation") or {}
                    runs = (
                        f"{frame['agent_run_count']} agent runs"
                        + (f" ({frame['failed_agent_runs']} failed)" if frame["failed_agent_runs"] else "")
                    )
                    generation_note = (
                        f"  model={generation.get('model')} latency={generation.get('latency_ms')}ms "
                        f"{'ok' if generation.get('success') else generation.get('error_type') or ''}"
                        if generation else "  (generation IO expired/not recorded)"
                    )
                    pdf.body(
                        f"- {frame['frame_id']}  {frame.get('image_path') or '(no image)'}  {runs}{generation_note}"
                    )
                    content = image_bytes.get(str(frame.get("image_path")))
                    if content:
                        _place_image(pdf, content, width_mm=42.0)
                except Exception:  # noqa: BLE001 - one bad frame never kills the report
                    continue

        if ledger_rows:
            pdf.ln(2)
            pdf.heading("Generation ledger (inputs in request order -> prompt -> output)", size=11)
            for row in ledger_rows[:60]:
                try:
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
                        logical = _match_logical_path(output_asset_path, all_logical)
                        content = image_bytes.get(logical or "")
                        if content and index != 5:
                            _place_image(pdf, content, width_mm=42.0)
                    pdf.ln(1)
                except Exception:  # noqa: BLE001 - one bad row never kills the report
                    continue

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
    cost_by_phase, total, tokens_by_phase, total_tokens, unattributed = _cost_by_phase(
        bundle["usage_jobs"], bundle["token_usage"]
    )
    for index, _key, label in PHASE_DEFS:
        pdf.body(
            f"Stage {index} {label}: ${cost_by_phase.get(index, 0.0):.4f} "
            f"({int(tokens_by_phase.get(index, 0))} tokens)"
        )
    pdf.body(f"Unattributed: ${unattributed:.4f}")
    pdf.body(f"Total: ${total:.4f}  ({total_tokens} tokens)")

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

    persistence = get_project_report_store()
    if persistence is None:
        raise HTTPException(status_code=503, detail="persistence_not_configured")

    # Upload first, then record the row best-effort: a reports-table hiccup
    # (constraint, RLS) must never 502 a report whose PDF already exists.
    with tempfile.TemporaryDirectory() as tmp_dir:
        local_pdf = Path(tmp_dir) / f"project_debug_{timestamp}.pdf"
        local_pdf.write_bytes(pdf_bytes)
        storage = await persistence.upload_pipeline_report_pdf(
            project_id=canonical_id,
            report_path=report_path,
            local_pdf_path=local_pdf,
        )
    if not storage:
        raise HTTPException(status_code=502, detail="report_upload_failed")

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
        storage_bucket=str(storage.get("storage_bucket") or ""),
        storage_object_path=str(storage.get("storage_object_path") or ""),
        pdf_size_bytes=int(storage.get("pdf_size_bytes") or len(pdf_bytes)),
    )
    if not report_row:
        logger.warning("project_debug_report_row_insert_failed project=%s", canonical_id)
        report_row = {
            "project_id": canonical_id,
            "report_path": report_path,
            "report_kind": "project_debug_report",
            **storage,
        }

    download_url: str | None = None
    try:
        assets_persistence = get_project_asset_store()
        if assets_persistence is not None:
            download_url = await assets_persistence.create_signed_url(
                str(storage["storage_bucket"]),
                str(storage["storage_object_path"]),
                expires_in=3600,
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
