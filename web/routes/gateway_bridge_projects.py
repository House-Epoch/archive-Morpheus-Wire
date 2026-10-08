from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import shutil
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable

from core.windows_path import path_is_file

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, StrictInt

from core.economy import require_project_open_balance
from core.request_metrics import time_span
from core.ulid import deterministic_ulid
from pipeline.project_runtime_config import project_scopes_from_config

# Max projects hydrated concurrently by bridge_list_projects. The studio home
# lists up to 100 projects and previously fanned out an unbounded
# asyncio.gather over every one — each hydrate opens several Supabase Storage
# connections, so a 76-project list demanded 300-600 connections against the
# 100-connection HTTP pool. That exhausted the pool (httpcore.PoolTimeout) and
# starved the *concurrent* workspace-open request sharing it, surfacing as
# "Could not open workspace — fetch timed out after 75s". Capping the fan-out
# keeps pool usage bounded (a few projects' worth) so healthy hydrates land,
# slow ones degrade to row summaries, and the pool stays available for the
# open path. Overridable for tuning without a redeploy.
_LIST_HYDRATE_CONCURRENCY = max(1, int(os.getenv("MORPHEUSWIRE_LIST_HYDRATE_CONCURRENCY") or "4"))
_LIST_PIPELINE_JOB_LOOKUP_TIMEOUT_SECONDS = max(
    0.25,
    float(os.getenv("MORPHEUSWIRE_LIST_JOB_LOOKUP_TIMEOUT_SECONDS") or "2.5"),
)

# Studio asks for select and workspace back-to-back. In cloud-first mode both
# used to recursively walk the same Storage scaffold; retries multiplied the
# work until unrelated directory reads timed out. Serialize the complete
# refresh per owner/project and let followers reuse a just-completed pass.
_WORKSPACE_REFRESH_TTL_SECONDS = max(
    1.0,
    float(os.getenv("MORPHEUSWIRE_WORKSPACE_REFRESH_TTL_SECONDS") or "30"),
)
_WORKSPACE_REFRESH_STATE_MAX_SIZE = 200
_workspace_refresh_locks: dict[str, asyncio.Lock] = {}
_workspace_refreshed_at: dict[str, float] = {}
_workspace_refresh_guard = asyncio.Lock()

_USER_PROJECT_APPROVAL_COLUMNS = {
    "skeletonApprovedAt": "skeleton_approved_at",
    "preAssetsApprovedAt": "pre_assets_approved_at",
    "referencesApprovedAt": "references_approved_at",
    "scriptApprovedAt": "script_approved_at",
    "timelineApprovedAt": "timeline_approved_at",
    "videoApprovedAt": "video_approved_at",
}

# Terminal execution failures that became recoverable because the Morpheus
# wrapper changed how it invokes Story Atom or writes wrapper-owned staging.
# These are deliberately narrow: media failures may already have crossed a
# paid provider boundary and must use the normal item-aware retry/settlement
# path. Reference recovery is permitted only because the failure row carries
# exact unresolved package ids and the worker reconciles them with durable
# production state before it spawns.
_WRAPPER_CHECKPOINT_RECOVERY_LIMITS = {
    # A path repair can itself reveal a deeper descendant that also crossed
    # MAX_PATH. Keep this bounded at two automatic attempts; the per-item
    # production-state reconciliation prevents completed reference work from
    # being repeated on the second pass.
    "project_path_too_long": 2,
    "media_authorization_missing": 1,
    # A media batch may finish most units and return the exact misses. Resume
    # those units from durable production state instead of asking the user to
    # press Retry for a provider-local miss. The item ledger makes successful
    # siblings idempotent and the bounded counter prevents a bad prompt from
    # looping forever.
    "media_partial_failure": 2,
}
_WRAPPER_CHECKPOINT_RECOVERY_JOBS_BY_CAUSE = {
    "project_path_too_long": frozenset(
        {"atom_outline", "preproduction_build", "reference_build", "script_generation"}
    ),
    "media_authorization_missing": frozenset(
        {"reference_build", "frame_generation", "video_generation"}
    ),
    "media_partial_failure": frozenset(
        {"reference_build", "frame_generation", "video_generation"}
    ),
}


async def _workspace_refresh_lock(refresh_key: str) -> asyncio.Lock:
    async with _workspace_refresh_guard:
        lock = _workspace_refresh_locks.get(refresh_key)
        if lock is None:
            lock = asyncio.Lock()
            _workspace_refresh_locks[refresh_key] = lock
        return lock


def _story_atom_read(fn: Callable[..., Any], *args: Any) -> Any:
    """Run one synchronous Story Atom read model under a single graph scope.

    The workspace overlays below are composite reads of the same packaged graph,
    so they belong in a read scope for the same reason the snapshot build does.
    Callers hand this to a worker thread: on the event loop these reads stalled
    every other request on the replica for as long as they ran.
    """
    from pipeline.storyatom.v15_graph import story_atom_graph_read_scope

    with story_atom_graph_read_scope():
        return fn(*args)


def _overlay_durable_workspace_checkpoint(
    snapshot: dict[str, Any],
    project_dir: Path,
    row: dict[str, Any],
) -> None:
    """Reconcile gateway workspace status from durable approval timestamps.

    Gateway workspace reads deliberately avoid starting a sidecar, so they do
    not run the sidecar catch-up step that hydrates ``user_projects`` approvals
    into the local workspace-state file.  A cold scaffold can therefore trail
    the database by several gates.  Attaching the failed queue row alone is not
    enough: an erroneously open earlier review gate wins over Retry in Studio.

    Keep the overlay read-only and request-scoped.  Durable approvals (including
    an explicitly empty set after revocation) plus the Story Atom production
    sets derive the same checkpoint the sidecar would, without writing stale
    replica state back to Storage.
    """
    approvals = {
        key: str(row.get(column))
        for key, column in _USER_PROJECT_APPROVAL_COLUMNS.items()
        if row.get(column)
    }
    try:
        from web.workspace_progress_storyatom import derive_storyatom_status

        checkpoint = derive_storyatom_status(project_dir, approvals)
    except Exception:  # noqa: BLE001 - workspace still renders from local state
        checkpoint = None
    if checkpoint is not None:
        project = snapshot.get("project")
        if isinstance(project, dict):
            project["status"], project["progress"] = checkpoint
    workflow = snapshot.get("workflow")
    if isinstance(workflow, dict):
        snapshot["workflow"] = {**workflow, "approvals": approvals}

    # `recovery.gates` is derived from the SAME durable approvals, but the
    # snapshot computed it from the cold local scaffold before this overlay ran
    # -- `pipeline.storyatom.recovery._load_approvals` only reads the on-disk
    # workspace-state files. Patching `project.status` and `workflow.approvals`
    # while leaving the gates lane behind is what let one payload disagree with
    # itself: `Brandon` after the 2026-08-17 deploy carried three real approval
    # timestamps in `workflow` and reported all six gates pending, so Studio
    # offered the references gate on a project already past script authoring.
    recovery = snapshot.get("recovery")
    if isinstance(recovery, dict) and isinstance(recovery.get("gates"), dict):
        try:
            from pipeline.storyatom.recovery import compact_recovery, gate_status

            gates = compact_recovery({"gates": gate_status(project_dir, approvals).as_dict()})
            snapshot["recovery"] = {**recovery, "gates": gates["gates"]}
        except Exception:  # noqa: BLE001 - keep the cold-scaffold lane rather than fail the read
            logging.getLogger(__name__).warning(
                "gateway_gate_overlay_failed dir=%s", project_dir, exc_info=True
            )


async def _overlay_worker_recovery_targets(
    workers: list[dict[str, Any]],
    project_dir: Path,
) -> None:
    """Async wrapper: one worker thread, one graph read scope."""
    await asyncio.to_thread(
        _story_atom_read, _overlay_worker_recovery_targets_sync, workers, project_dir
    )


def _overlay_worker_recovery_targets_sync(
    workers: list[dict[str, Any]],
    project_dir: Path,
) -> None:
    """Backfill exact media retry ids for terminal rows predating failedItems.

    Synchronous core. Callers run it in a worker thread under an active
    ``story_atom_graph_read_scope`` so the graph it needs is the one the rest
    of the request already decoded (2026-09-04 Production Audit, L-1: this
    overlay used to open the graph again, uncached, up to twice per poll).
    """
    lanes_by_worker = {
        "reference_build": ("references",),
        "frame_generation": ("frames",),
        "video_generation": ("clips", "pages"),
    }
    candidates = [
        worker
        for worker in workers
        if isinstance(worker, dict)
        and str(worker.get("status") or "") == "error"
        and (
            not isinstance(worker.get("execution"), dict)
            or worker["execution"].get("state") == "failed"
        )
        and not worker.get("retryTargets")
        and str(worker.get("id") or "").strip() in lanes_by_worker
    ]
    if not candidates:
        return
    try:
        from pipeline.storyatom.recovery import reconcile_storyatom_production

        recovery = reconcile_storyatom_production(project_dir)
    except Exception:
        logging.getLogger(__name__).warning(
            "workspace_retry_target_reconciliation_failed",
            exc_info=True,
        )
        return
    for worker in candidates:
        lanes = lanes_by_worker.get(str(worker.get("id") or "").strip(), ())
        targets = list(
            dict.fromkeys(
                str(target).strip()
                for lane in lanes
                for target in (recovery.get(lane) or {}).get("retryTargets") or ()
                if str(target).strip()
            )
        )
        if not targets:
            continue
        worker_id = str(worker.get("id") or "").strip()
        if worker_id == "frame_generation":
            from pipeline.directing.frame_identity import sanitize_frame_lane_targets
            cleaned = sanitize_frame_lane_targets(targets, fail_closed=False)
            if not cleaned:
                continue
            targets = list(cleaned)
        worker["retryTargets"] = targets
        worker["failedItems"] = [
            {
                "id": target,
                "kind": "media",
                "status": "failed",
                # Retain the legacy value for clients that still display this
                # field, while new clients branch on the stable reason code
                # and render only the safe display copy.
                "errorType": "render failed",
                "reasonCode": "execution_failed",
                "displayMessage": "This media item did not finish.",
            }
            for target in targets
        ]
        worker["failedCount"] = max(int(worker.get("failedCount") or 0), len(targets))


def _recoverable_checkpoint_cause(worker: dict[str, Any]) -> str:
    """Return a typed recovery cause, deriving legacy partial-media rows.

    Older workers wrote ``failure_cause=unknown`` even though durable
    production state proved a partial batch and supplied exact retry targets.
    That evidence is sufficient to classify the wrapper action without
    guessing the provider's original error text.
    """
    cause = str(
        worker.get("failureCause")
        or worker.get("waitReason")
        or (
            (worker.get("execution") or {}).get("reasonCode")
            if isinstance(worker.get("execution"), dict)
            else ""
        )
    ).strip()
    job_key = str(worker.get("id") or "").strip()
    targets = [
        str(item).strip()
        for item in worker.get("retryTargets") or ()
        if str(item).strip()
    ]
    if (
        cause in {"", "unknown", "unclassified", "execution_failed"}
        and job_key in {"reference_build", "frame_generation", "video_generation"}
        and targets
        and int(worker.get("failedCount") or len(targets)) > 0
    ):
        return "media_partial_failure"
    return cause


async def _recover_wrapper_checkpoint_failure(
    project_id: str,
    workers: list[dict[str, Any]],
    *,
    project_dir: Path,
    owner_user_id: str,
    durable_project_row: dict[str, Any] | None,
    deps: "GatewayBridgeProjectDependencies",
) -> bool:
    """Requeue one pre-fix wrapper failure from its durable checkpoint.

    Studio's normal workspace route is served directly by the gateway and does
    not start a per-project sidecar. That means sidecar catch-up cannot repair
    a terminal row left by an older worker. Recognise only wrapper failures
    for which the current build has a bounded, checkpoint-safe repair and move
    the same row back to ``queued``. The status predicate makes the PATCH lose
    harmlessly to an operator retry or a concurrent workspace request.
    """
    candidates = [
        worker
        for worker in workers
        if isinstance(worker, dict)
        and str(worker.get("status") or "").strip().lower() == "error"
        and str(worker.get("id") or "").strip()
        in _WRAPPER_CHECKPOINT_RECOVERY_JOBS_BY_CAUSE.get(
            _recoverable_checkpoint_cause(worker),
            frozenset(),
        )
    ]
    if not candidates:
        return False

    for worker in candidates:
        job_key = str(worker.get("id") or "").strip()
        cause = _recoverable_checkpoint_cause(worker)
        limit = int(_WRAPPER_CHECKPOINT_RECOVERY_LIMITS[cause])
        try:
            rows = await deps.supabase_rest_select(
                "morpheuswire_pipeline_jobs",
                {
                    "project_id": f"eq.{project_id}",
                    "job_key": f"eq.{job_key}",
                    "status": "eq.error",
                    "select": (
                        "project_id,job_key,status,payload,target_phase,active_phase,"
                        "attempt_count,cancel_requested"
                    ),
                    "limit": "1",
                },
            )
        except Exception as exc:  # noqa: BLE001 - workspace read must survive DB trouble
            deps.gateway_log(
                logging.WARNING,
                "wrapper_checkpoint_recovery_lookup_failed",
                project_id=project_id,
                job_key=job_key,
                failure_cause=cause,
                error_type=type(exc).__name__,
            )
            continue
        row = rows[0] if rows and isinstance(rows[0], dict) else None
        if row is None or bool(row.get("cancel_requested")):
            continue
        payload = dict(row.get("payload") or {}) if isinstance(row.get("payload"), dict) else {}
        durable_cause = str(payload.get("failure_cause") or cause).strip()
        legacy_partial = (
            cause == "media_partial_failure"
            and durable_cause in {"", "unknown", "unclassified", "execution_failed"}
        )
        if durable_cause != cause and not legacy_partial:
            continue
        breaker = (
            payload.get("circuit_breaker")
            if isinstance(payload.get("circuit_breaker"), dict)
            else {}
        )
        failure_total = int(breaker.get("total_count") or breaker.get("same_count") or 1)
        retry_key = f"{cause}_retry_count"
        retry_count = int(payload.get(retry_key) or 0)
        if failure_total > limit or retry_count >= limit:
            continue

        if cause in {"media_authorization_missing", "media_partial_failure"}:
            repaired = await _repair_missing_media_authorization(
                project_id,
                project_dir=project_dir,
                owner_user_id=owner_user_id,
                job_key=job_key,
                worker=worker,
                durable_project_row=durable_project_row,
                require_zero_settled_job=(cause == "media_authorization_missing"),
                deps=deps,
            )
            if not repaired:
                continue

        from datetime import datetime, timezone
        from web.sidecar_worker_payloads import service_build_revision

        recovered_at = datetime.now(timezone.utc).isoformat()
        payload[retry_key] = retry_count + 1
        payload["prior_failure_cause"] = cause
        payload["resolutionAction"] = "automatic_wrapper_checkpoint_retry"
        payload["wrapper_checkpoint_recovered_at"] = recovered_at
        payload["wrapper_checkpoint_recovery_cause"] = cause
        if job_key in {"reference_build", "frame_generation", "video_generation"}:
            # A reference run may have paid successes beside the failed grid.
            # Preserve only the exact unresolved ids surfaced by the durable
            # recovery model. The worker re-reconciles this scope immediately
            # before spawn, so a concurrent completion narrows rather than
            # broadens the retry.
            retry_targets = list(
                dict.fromkeys(
                    str(item).strip()
                    for item in worker.get("retryTargets") or ()
                    if str(item).strip()
                )
            )
            if not retry_targets:
                continue
            payload["retryTargets"] = retry_targets
            payload.pop("retry_targets", None)
        for stale_key in (
            "failure_cause",
            "failure_detail",
            "stderr_excerpt",
            "failed_items_summary",
            "output_fingerprints",
            "repeated_failure_alert",
        ):
            payload.pop(stale_key, None)
        # A row left by an older deploy must be claimable by this deploy. The
        # queue RPC intentionally rejects concrete pins from a different SHA.
        payload["dispatch_revision"] = service_build_revision()
        payload["worker_origin"] = deps.resolve_worker_origin()
        payload.pop("workerOrigin", None)
        payload.pop("dispatchRevision", None)
        payload.pop("required_worker_revision", None)
        payload.pop("requiredWorkerRevision", None)

        try:
            updated = await deps.supabase_rest_write(
                "PATCH",
                "morpheuswire_pipeline_jobs",
                params={
                    "project_id": f"eq.{project_id}",
                    "job_key": f"eq.{job_key}",
                    "status": "eq.error",
                    "cancel_requested": "eq.false",
                },
                body={
                    "status": "queued",
                    "progress": 0,
                    "message": (
                        "Morpheus resumed only the unfinished media items from "
                        "the durable checkpoint."
                        if cause == "media_partial_failure"
                        else "Morpheus repaired a wrapper execution failure and "
                        "reconnected the preserved Story Atom checkpoint."
                    ),
                    "cancel_requested": False,
                    "completed_at": None,
                    "next_eligible_at": None,
                    "worker_name": None,
                    "claimed_by": None,
                    "payload": payload,
                },
            )
        except Exception as exc:  # noqa: BLE001 - leave original failure visible
            deps.gateway_log(
                logging.WARNING,
                "wrapper_checkpoint_recovery_write_failed",
                project_id=project_id,
                job_key=job_key,
                failure_cause=cause,
                error_type=type(exc).__name__,
            )
            continue
        if not updated:
            continue
        deps.gateway_log(
            logging.WARNING,
            "wrapper_checkpoint_recovery_requeued",
            project_id=project_id,
            job_key=job_key,
            failure_cause=cause,
            retry_count=retry_count + 1,
            retry_limit=limit,
        )
        return True
    return False


async def _repair_missing_media_authorization(
    project_id: str,
    *,
    project_dir: Path,
    owner_user_id: str,
    job_key: str,
    worker: dict[str, Any],
    durable_project_row: dict[str, Any] | None,
    require_zero_settled_job: bool = True,
    deps: "GatewayBridgeProjectDependencies",
) -> bool:
    """Restore Morpheus' post-paid fence from an existing durable approval."""
    gate_by_job = {
        "reference_build": ("pre_assets", "pre_assets_approved_at"),
        "frame_generation": ("script", "script_approved_at"),
        "video_generation": ("timeline", "timeline_approved_at"),
    }
    gate = gate_by_job.get(job_key)
    if gate is None or not isinstance(durable_project_row, dict):
        return False
    gate_name, approval_column = gate
    if not str(durable_project_row.get(approval_column) or "").strip():
        return False
    from web.gateway_project_service import pipeline_jobs_persistence

    persistence = pipeline_jobs_persistence(deps.get_http_client())
    if persistence is None:
        return False
    retry_targets = [
        str(item).strip()
        for item in worker.get("retryTargets") or ()
        if str(item).strip()
    ]
    if not require_zero_settled_job and not retry_targets:
        return False
    if require_zero_settled_job:
        try:
            settled = await persistence.select_rows(
                "morpheuswire_media_item_charges",
                filters={
                    "project_id": f"eq.{project_id}",
                    "pipeline_job_id": f"eq.{project_id}:{job_key}",
                    "status": "eq.settled",
                    "limit": "1",
                },
                columns="id",
            )
        except Exception as exc:  # noqa: BLE001 - fail closed
            deps.gateway_log(
                logging.WARNING,
                "media_authorization_repair_settlement_lookup_failed",
                project_id=project_id,
                job_key=job_key,
                error_type=type(exc).__name__,
            )
            return False
        if settled:
            return False
    from pipeline.media.items import paid_stage_scopes_for_job
    from pipeline.storyatom.adapter import current_authoring_revision

    revision = str(current_authoring_revision(project_dir) or "").strip()
    if not revision:
        return False
    stage_scopes = paid_stage_scopes_for_job(
        project_dir,
        job_key,
        only=retry_targets or None,
    )
    if not stage_scopes:
        return False
    from pipeline.media.billing import create_media_execution_authorization
    from pipeline.ensemble.spend import build_spend_plan

    try:
        for stage, stage_only in stage_scopes:
            plan = build_spend_plan(
                None,
                stage,
                project_dir=project_dir,
                only=stage_only,
            )
            if str(getattr(plan, "authoring_revision", "") or "").strip() != revision:
                return False
            await create_media_execution_authorization(
                project_dir=project_dir,
                stage=stage,
                actor_id=owner_user_id,
                idempotency_key=f"recovery:{gate_name}:{stage}:{revision}",
                estimated_max_usd=float(getattr(plan, "estimated_max_usd", 0.0) or 0.0),
                authoring_revision=revision,
                defer_authoring_binding=False,
                metadata={
                    "gate": gate_name,
                    "plan_hash": str(getattr(plan, "plan_hash", "") or ""),
                    "billing_mode": "per_item",
                    "recovery": "missing_authorization_handoff",
                    "retry_targets": retry_targets,
                },
                persistence=persistence,
            )
    except Exception as exc:  # noqa: BLE001 - preserve original terminal row
        deps.gateway_log(
            logging.WARNING,
            "media_authorization_handoff_repair_failed",
            project_id=project_id,
            job_key=job_key,
            error_type=type(exc).__name__,
        )
        return False
    deps.gateway_log(
        logging.WARNING,
        "media_authorization_handoff_repaired",
        project_id=project_id,
        job_key=job_key,
        stages=[stage for stage, _only in stage_scopes],
        retry_target_count=len(retry_targets),
        authoring_revision=revision,
    )
    return True


class BridgeCreateProjectRequest(BaseModel):
    name: str
    description: str = ""
    creativityLevel: str = "balanced"
    projectScope: str = "film"
    # Multi-scope selection; when present it wins over the single projectScope.
    projectScopes: list[str] = []
    beatBudget: str | int = "auto"
    frameBudget: str | StrictInt | None = None
    mediaStyle: str = "live_clear"
    seedFile: str | None = None
    # Stable for the lifetime of one create submission. Required so every
    # retry resolves to the same owner-scoped durable project identity.
    creationRequestId: str


_KNOWN_PROJECT_SCOPES = ("film", "short_story", "comic", "trailer")


def normalize_project_scopes(project_scopes: list[str], project_scope: str) -> list[str]:
    """Deduped known scopes; unknown entries coerce away and film backstops."""
    requested = [str(item or "").strip().lower() for item in (project_scopes or [])]
    if not any(requested):
        requested = [str(project_scope or "film").strip().lower()]
    scopes = [item for item in dict.fromkeys(requested) if item in _KNOWN_PROJECT_SCOPES]
    return scopes or ["film"]


async def _default_project_workers_payload(project_id: str) -> list[dict[str, Any]]:
    from web.workspace_workers import workspace_queue_workers

    return await workspace_queue_workers(project_id)


@dataclass(frozen=True)
class GatewayBridgeProjectDependencies:
    require_authenticated_user: Callable[[Request], Awaitable[dict[str, Any]]]
    resolve_authorized_project_dir: Callable[[str, str], Awaitable[Path]]
    fetch_user_projects_rows: Callable[..., Awaitable[list[dict[str, Any]]]]
    user_project_dir: Callable[[str, str], Path]
    hydrate_project_assets_for_replica: Callable[..., Awaitable[None]]
    build_project_summary_scoped: Callable[..., dict[str, Any]]
    touch_user_project_row: Callable[..., Awaitable[None]]
    current_gate_for_status: Callable[[str], str | None]
    get_projects_persistence: Callable[[Any], Any]
    http_client: Any
    auth_enabled: Callable[[], bool]
    supabase_rest_write: Callable[..., Awaitable[list[dict[str, Any]]]]
    supabase_rest_select: Callable[..., Awaitable[list[dict[str, Any]]]]
    runtime_stop_project: Callable[[str], Awaitable[None]]
    media_mirror: Any
    get_http_client: Callable[[], Any]
    supabase_url: str
    supabase_service_role_key: str
    should_force_cloud_scaffold: Callable[[], bool]
    ensure_runtime_backend: Callable[..., Awaitable[int]]
    current_correlation_id: Callable[[], str | None]
    projects_root: Path
    app_dir: Path
    template_root: Path
    create_project_script: Path
    slugify_project_id: Callable[[str], str]
    normalize_creativity: Callable[[str | None], str]
    update_onboarding_description: Callable[[Path, str], None]
    upsert_user_project_row: Callable[..., Awaitable[dict[str, Any]]]
    read_json_if_exists: Callable[[Path, Any], Any]
    get_assets_persistence: Callable[[Any], Any]
    delete_user_project_row: Callable[[str, str], Awaitable[None]]
    normalize_email: Callable[[str | None], str]
    super_admin_emails: set[str]
    gateway_log: Callable[..., None]
    # Defaulted so existing constructions (and tests) keep working; False
    # when the last asset hydrate for a project failed, meaning local
    # derivations are known-stale and must not be written back to the row.
    project_local_state_is_fresh: Callable[[str], bool] = field(
        default=lambda _project_id: True
    )
    # Production schedules the storage/SQL cascade (and cover regen) on a
    # retained task so the HTTP response can return the moment the listing
    # row is hidden. Tests set this True to keep the old in-process assert
    # surface: hide + cascade finish before bridge_delete_project returns.
    run_directory_jobs_inline: bool = False
    schedule_background: Callable[[Awaitable[Any]], Any] = field(
        default=lambda coro: _schedule_background(coro)
    )
    # Studio boot reads snapshot.workers and no longer does a second /workers
    # GET. The sidecar injects this list; the gateway must too or a failed
    # queue row is invisible and the ProgressButton stays disabled.
    project_workers_payload: Callable[[str], Awaitable[list[dict[str, Any]]]] = field(
        default=_default_project_workers_payload
    )
    resolve_worker_origin: Callable[[], str] = field(default=lambda: "railway-prod")


_BACKGROUND_JOBS: set[asyncio.Task[Any]] = set()


def _schedule_background(coro: Awaitable[Any]) -> asyncio.Task[Any]:
    """Keep a fire-and-forget job alive until it finishes or the pod dies."""
    task = asyncio.create_task(coro)
    _BACKGROUND_JOBS.add(task)
    task.add_done_callback(_BACKGROUND_JOBS.discard)
    return task


def _storage_headers(deps: GatewayBridgeProjectDependencies) -> dict[str, str]:
    return {
        "apikey": deps.supabase_service_role_key,
        "Authorization": f"Bearer {deps.supabase_service_role_key}",
        "Content-Type": "application/json",
    }


async def _list_storage_object_keys(
    client: Any,
    *,
    deps: GatewayBridgeProjectDependencies,
    bucket: str,
    root_prefix: str,
) -> list[str]:
    keys: list[str] = []
    visited: set[str] = set()

    async def visit(prefix: str) -> None:
        if prefix in visited:
            return
        visited.add(prefix)
        offset = 0
        while True:
            resp = await client.post(
                f"{deps.supabase_url}/storage/v1/object/list/{bucket}",
                headers=_storage_headers(deps),
                json={"prefix": prefix, "limit": 1000, "offset": offset},
                timeout=30.0,
            )
            if resp.status_code >= 400:
                break
            page = resp.json() or []
            if not isinstance(page, list) or not page:
                break
            for item in page:
                if not isinstance(item, dict) or not item.get("name"):
                    continue
                name = str(item["name"]).strip("/")
                if not name:
                    continue
                if item.get("id") is None:
                    await visit(f"{prefix}{name}/")
                else:
                    keys.append(f"{prefix}{name}")
            if len(page) < 1000:
                break
            offset += 1000

    await visit(root_prefix)
    return keys


# Directory summaries built from disk, keyed by owner:project. A card only
# changes when the worker moves the project, and the durable row's updated_at
# moves with it, so a summary is reused while that stamp is unchanged and the
# entry is young. Bounded so a wide directory cannot grow the map forever.
# The stamp (durable updated_at + replica file mtimes) is what invalidates a
# card; the TTL is only a backstop. It used to be 20 s, exactly the home
# screen's poll interval, so every poll rebuilt every card cold: up to three
# graph opens per card, 48 per page (2026-09-04 Production Audit, L-2).
_SUMMARY_CACHE_TTL_SECONDS = max(
    1.0, float(os.getenv("MORPHEUSWIRE_LIST_SUMMARY_CACHE_TTL_SECONDS") or "600")
)
_SUMMARY_BUILD_TIMEOUT_SECONDS = max(
    0.5, float(os.getenv("MORPHEUSWIRE_LIST_SUMMARY_BUILD_TIMEOUT_SECONDS") or "4")
)
# Summary builds are CPU-bound JSON work that holds the GIL; two at a time
# keeps the event loop responsive (the watchdog saw the loop starve at three).
_SUMMARY_BUILD_CONCURRENCY = max(
    1, int(os.getenv("MORPHEUSWIRE_LIST_SUMMARY_BUILD_CONCURRENCY") or "2")
)
_SUMMARY_LIST_BUDGET_SECONDS = max(
    0.5, float(os.getenv("MORPHEUSWIRE_LIST_SUMMARY_BUDGET_SECONDS") or "5")
)
_SUMMARY_CACHE_MAX_SIZE = 400
_summary_cache: dict[str, tuple[float, str, dict[str, Any]]] = {}


_SUMMARY_STAMP_FILES = (
    "project_manifest.json",
    "logs/ui_workspace_state.json",
    "graph/production_state.json",
    "reports/project_cover_meta.json",
)


def _summary_stamp(row: dict[str, Any], project_dir: Path) -> str:
    """What a card depends on: the durable row's stamp and the replica files that move it."""
    parts = [str(row.get("updated_at") or ""), str(project_dir)]
    for relative in _SUMMARY_STAMP_FILES:
        try:
            parts.append(str(os.stat(project_dir / relative).st_mtime_ns))
        except OSError:
            parts.append("-")
    return "|".join(parts)


def _cached_disk_summary(owner_user_id: str, row: dict[str, Any], project_dir: Path) -> dict[str, Any] | None:
    key = f"{owner_user_id}:{row.get('id') or ''}"
    entry = _summary_cache.get(key)
    if entry is None:
        return None
    expires_at, stamp, summary = entry
    if time.monotonic() >= expires_at or stamp != _summary_stamp(row, project_dir):
        _summary_cache.pop(key, None)
        return None
    return dict(summary)


def _remember_disk_summary(
    owner_user_id: str, row: dict[str, Any], project_dir: Path, summary: dict[str, Any]
) -> None:
    if len(_summary_cache) >= _SUMMARY_CACHE_MAX_SIZE:
        for key in sorted(_summary_cache, key=lambda item: _summary_cache[item][0])[: _SUMMARY_CACHE_MAX_SIZE // 4]:
            _summary_cache.pop(key, None)
    _summary_cache[f"{owner_user_id}:{row.get('id') or ''}"] = (
        time.monotonic() + _SUMMARY_CACHE_TTL_SECONDS,
        _summary_stamp(row, project_dir),
        dict(summary),
    )


async def _disk_summaries_off_loop(
    owner_user_id: str,
    rows: list[dict[str, Any]],
    *,
    deps: GatewayBridgeProjectDependencies,
) -> dict[str, dict[str, Any]]:
    """Build each project's disk summary in a thread, bounded, cached; skip what fails."""
    out: dict[str, dict[str, Any]] = {}
    pending: list[dict[str, Any]] = []
    for row in rows:
        project_id = str(row.get("id") or "")
        if not project_id:
            continue
        project_dir = deps.user_project_dir(owner_user_id, project_id)
        cached = _cached_disk_summary(owner_user_id, row, project_dir)
        if cached is not None:
            out[project_id] = cached
            continue
        if project_dir.exists() and project_dir.is_dir():
            pending.append((row, project_dir))
    if not pending:
        return out

    semaphore = asyncio.Semaphore(_SUMMARY_BUILD_CONCURRENCY)

    def _build(row: dict[str, Any], project_id: str, project_dir: Path) -> dict[str, Any]:
        # One graph read scope per card: the summary's workspace data, its
        # status derivation and the active-project check used to open the
        # same graph three times (audit L-2). Nested scopes join this one.
        def _inner() -> dict[str, Any]:
            summary = deps.build_project_summary_scoped(owner_user_id, project_id, user_project_row=row)
            if isinstance(summary, dict):
                # Whether durable Story Atom gates may correct this row is decided
                # here, in the same thread, so the listing loop never opens a
                # graph on the event loop (the second stall the watchdog named).
                summary["_storyAtomActive"] = _active_story_atom_project(project_dir)
            return summary

        return _story_atom_read(_inner)

    async def _one(row: dict[str, Any], project_dir: Path) -> None:
        project_id = str(row.get("id") or "")
        async with semaphore:
            try:
                summary = await asyncio.wait_for(
                    asyncio.to_thread(_build, row, project_id, project_dir),
                    timeout=_SUMMARY_BUILD_TIMEOUT_SECONDS,
                )
            except HTTPException:
                return
            except (TimeoutError, asyncio.TimeoutError):
                deps.gateway_log(
                    logging.WARNING,
                    "bridge_list_projects_summary_timeout",
                    project_id=project_id,
                    timeout_s=_SUMMARY_BUILD_TIMEOUT_SECONDS,
                )
                return
            except Exception as exc:  # noqa: BLE001 - the row is the fallback for any summary fault
                deps.gateway_log(
                    logging.WARNING,
                    "bridge_list_projects_summary_failed",
                    project_id=project_id,
                    error_type=type(exc).__name__,
                    error=str(exc)[:200],
                )
                return
        if isinstance(summary, dict):
            _remember_disk_summary(owner_user_id, row, project_dir, summary)
            out[project_id] = summary

    # One wall clock for the whole page. Cards not built in time render from
    # their durable rows now; their builds keep running to warm the cache for
    # the next poll instead of being cancelled and started over.
    tasks = [asyncio.ensure_future(_one(row, project_dir)) for row, project_dir in pending]
    done, still_running = await asyncio.wait(tasks, timeout=_SUMMARY_LIST_BUDGET_SECONDS)
    if still_running:
        deps.gateway_log(
            logging.INFO,
            "bridge_list_projects_summary_budget_exhausted",
            owner_user_id=owner_user_id,
            built=len(done),
            deferred=len(still_running),
            budget_s=_SUMMARY_LIST_BUDGET_SECONDS,
        )
    return dict(out)


def summary_from_row(
    row: dict[str, Any],
    *,
    deps: GatewayBridgeProjectDependencies,
) -> dict[str, Any]:
    """Synthesize a project summary when on-disk artifacts are unavailable."""
    summary = row.get("manifest_summary") or {}
    project_id = str(row.get("id") or "")
    cover_image_url = row.get("cover_image_url")
    if isinstance(cover_image_url, str) and "v=remote" in cover_image_url:
        cover_image_url = None
    manifest_summary = summary if isinstance(summary, dict) else {}
    from web.routes.project_metadata import observed_metadata_revision

    return {
        "id": project_id or row.get("id"),
        "ulid": row.get("ulid"),
        "name": row.get("name") or row.get("id"),
        "metadataRevision": observed_metadata_revision(row.get("metadata_revision")),
        "description": (
            manifest_summary.get("description")
            or manifest_summary.get("worldDescription")
            or row.get("description")
            or ""
        ),
        "status": row.get("status") or "onboarding",
        "createdAt": row.get("created_at"),
        "updatedAt": row.get("updated_at"),
        "lastOpenedAt": row.get("last_opened_at"),
        "creativityLevel": (
            "creative"
            if (row.get("concept") or {}).get("creativeFreedom") == "unbounded"
            else (row.get("concept") or {}).get("creativeFreedom") or "balanced"
        ),
        "projectScope": (row.get("concept") or {}).get("projectScope") or "film",
        # The concept column persists onboarding_config; emit the full scope
        # list (scalar fallback included) so wizard re-entry off a row-only
        # summary keeps the multi-scope selection.
        "projectScopes": project_scopes_from_config(row.get("concept") or {}),
        "beatBudget": (row.get("concept") or {}).get("beatBudget") or "auto",
        "generationMode": "assisted",
        "progress": int(row.get("progress") or 0),
        "currentGate": row.get("current_gate") or deps.current_gate_for_status(str(row.get("status") or "")),
        "coverImageUrl": cover_image_url,
        "coverSummary": manifest_summary.get("coverSummary"),
        "coverGenerationStatus": manifest_summary.get("coverGenerationStatus"),
    }


def _nullable_text(value: Any) -> str | None:
    text = str(value or "").strip()
    return text or None


def _safe_pipeline_job_message(
    row: dict[str, Any],
    execution: dict[str, Any] | None,
) -> str | None:
    """Return member-safe list-card copy without serializing queue prose."""
    if isinstance(execution, dict):
        display_message = _nullable_text(execution.get("displayMessage"))
        if display_message:
            return display_message
    status = str(row.get("status") or "").strip().lower()
    if bool(row.get("cancel_requested")) or status in {"cancel_requested", "cancelled"}:
        return "Generation is paused."
    return {
        "queued": "Waiting in the generation queue.",
        "running": "Generation is in progress.",
        "complete": "This generation pass completed.",
        "completed": "This generation pass completed.",
        "success": "This generation pass completed.",
        "succeeded": "This generation pass completed.",
        "error": "This step stopped before it finished.",
        "failed": "This step stopped before it finished.",
    }.get(status)


def _int_value(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


async def _latest_pipeline_jobs_for_projects(
    project_ids: list[str],
    *,
    deps: GatewayBridgeProjectDependencies,
    production_runs: dict[str, dict[str, Any]] | None = None,
) -> dict[str, dict[str, Any]]:
    """Return the newest durable queue row for each listed project.

    Project rows carry the creative checkpoint, not queue health. Surfacing
    this compact join lets the home directory distinguish active generation
    from a terminal worker error/cancellation or a completed job whose next
    continuation never started.
    """
    safe_ids = [
        project_id
        for project_id in dict.fromkeys(project_ids)
        if project_id and all(char.isalnum() or char in {"_", "-"} for char in project_id)
    ]
    if not safe_ids:
        return {}
    try:
        rows = await asyncio.wait_for(
            deps.supabase_rest_select(
                "morpheuswire_pipeline_jobs",
                params={
                    "project_id": "in.(" + ",".join(safe_ids) + ")",
                    "select": (
                        "project_id,job_key,status,progress,message,cancel_requested,updated_at,"
                        "expected_authoring_revision,retry_scope_revision,project_fence_version,"
                        "project_fence_expires_at,payload"
                    ),
                    "order": "updated_at.desc",
                    "limit": str(max(200, len(safe_ids) * 20)),
                },
            ),
            timeout=_LIST_PIPELINE_JOB_LOOKUP_TIMEOUT_SECONDS,
        )
    except Exception as exc:
        deps.gateway_log(
            logging.WARNING,
            "bridge_list_projects_pipeline_jobs_lookup_failed",
            project_count=len(safe_ids),
            error_type=type(exc).__name__,
            error=str(exc)[:200],
        )
        return {}

    latest: dict[str, dict[str, Any]] = {}
    by_project: dict[str, list[dict[str, Any]]] = {}
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        project_id = str(row.get("project_id") or "")
        if not project_id:
            continue
        by_project.setdefault(project_id, []).append(row)
    for project_id, items in by_project.items():
        if production_runs and project_id in production_runs:
            run_id = production_runs[project_id]['run_id']
            items = [item for item in items if isinstance(item.get('payload'), dict)
                and (item['payload'].get('ms_director') or {}).get('run_id') == run_id]
            if not items:
                continue
            # An earlier preparation failure does not outrank a later frame
            # completion in this exact plan. The legacy frontier rule below
            # applies only to projects without an active production run.
            latest[project_id] = items[0]
            continue
        newest = items[0]
        newest_status = str(newest.get("status") or "").strip().lower()
        if newest_status in {"queued", "running", "idle"}:
            latest[project_id] = newest
            continue
        latest_by_key: dict[str, dict[str, Any]] = {}
        for row in items:
            key = str(row.get("job_key") or "")
            if key and key not in latest_by_key:
                latest_by_key[key] = row
        preferred_error = next(
            (
                row
                for row in sorted(latest_by_key.values(), key=lambda item: (
                    0 if isinstance(item.get("payload"), dict) and item["payload"].get("failure_cause") == "storyatom_authoring_incomplete" else 1
                ))
                if str(row.get("status") or "").strip().lower() in {"error", "failed"}
                and not bool(row.get("cancel_requested"))
            ),
            None,
        )
        latest[project_id] = preferred_error or newest
    return latest


async def _current_directory_production_runs(project_ids, owner_user_id, *, deps):
    """One compact owner-filtered lookup; never open a graph or load media."""
    from pipeline.production.runs import production_director_enabled

    if not production_director_enabled() or not project_ids:
        return {}
    safe = [identity for identity in dict.fromkeys(project_ids)
        if identity and all(char.isalnum() or char in {'_', '-'} for char in identity)]
    if not safe:
        return {}
    try:
        rows = await asyncio.wait_for(deps.supabase_rest_select('morpheuswire_production_runs', params={
            'project_id': 'in.('+','.join(safe)+')', 'owner_user_id': 'eq.'+owner_user_id,
            'status': 'neq.closed', 'select': 'run_id,project_id,owner_user_id,status',
            'limit': str(len(safe))}), timeout=_LIST_PIPELINE_JOB_LOOKUP_TIMEOUT_SECONDS)
    except Exception as exc:  # bare-except-ok: translate failed cloud authority to explicit HTTP503
        deps.gateway_log(logging.WARNING, 'bridge_list_projects_production_runs_lookup_failed',
            error_type=type(exc).__name__, project_count=len(safe))
        raise HTTPException(status_code=503, detail='Current production plan summaries are temporarily unavailable') from exc
    return {row['project_id']: row for row in rows or [] if isinstance(row, dict)
        and row.get('project_id') in safe and row.get('owner_user_id') == owner_user_id
        and row.get('status') in {'pending_preparation', 'ready'}}


def _apply_directory_production_run(summary, run, latest_job):
    """Display current-plan stage progress, never a prior film's85% checkpoint."""
    stage, completed, total = 'prepare', 0, 0
    if run['status'] == 'ready':
        # Ready means bootstrap prerequisites exist, not that the current
        # preparation/look-review job has finished authoring the media lanes.
        stage = 'frames'
        payload = latest_job.get('payload', {}) if latest_job else {}
        binding, result = payload.get('ms_director') or {}, payload.get('ms_director_result') or {}
        if binding.get('run_id') == run['run_id'] and binding.get('operation') in {'prepare', 'frames', 'clips'}:
            stage = binding['operation']
            if (stage != 'prepare' and result.get('run_id') == run['run_id'] and result.get('stage') == stage
                    and type(result.get('completed')) is int and type(result.get('total')) is int
                    and 0 <= result['completed'] <= result['total']):
                completed, total = result['completed'], result['total']
    done = bool(total) and completed == total
    status = ('generating_assets' if stage == 'prepare' else
        'timeline_review' if stage == 'frames' and done else
        'video_review' if stage == 'clips' and done else
        'generating_frames' if stage == 'frames' else 'generating_video')
    summary.update(status=status, progress=completed*100//total if total else 0,
        currentGate='timeline' if stage == 'frames' and done else 'video' if done else None)


def _summary_checkpoint_patch(
    row: dict[str, Any],
    summary: dict[str, Any],
    *,
    allow_checkpoint_regression: bool = False,
) -> dict[str, Any]:
    """Return only checkpoint/listing fields that changed.

    Project list polling is read-path behavior. The previous implementation
    patched every visible row on every poll, and DB updated_at triggers made all
    projects look recently touched even when only the dashboard refreshed.
    """
    existing_manifest = row.get("manifest_summary") if isinstance(row.get("manifest_summary"), dict) else {}
    next_manifest = {
        **existing_manifest,
        "description": str(summary.get("description") or ""),
    }
    if summary.get("coverSummary") is not None:
        next_manifest["coverSummary"] = summary["coverSummary"]

    patch: dict[str, Any] = {}
    next_description = str(summary.get("description") or "")
    if str(row.get("description") or "") != next_description:
        patch["description"] = next_description

    next_status = str(summary.get("status") or "onboarding")
    if str(row.get("status") or "") != next_status:
        patch["status"] = next_status

    next_progress = _int_value(summary.get("progress"))
    if _int_value(row.get("progress")) != next_progress:
        patch["progress"] = next_progress

    # The gate belongs to the command/producer authority. A delayed listing
    # poll must never overwrite a later withdrawal with its local projection.

    if existing_manifest != next_manifest:
        patch["manifest_summary"] = next_manifest

    # Listing refresh is read-path cache maintenance, never an authoritative
    # workflow transition. On multi-pod deploys the worker pod runs the phases
    # while this web pod's scaffold may hold only the intake files, so a local
    # derivation can trail the checkpoint the worker reconciled onto the row
    # (e.g. deriving onboarding/2 after skeleton completion already recorded
    # skeleton_review/20). Regressions must come only from explicit transition
    # endpoints (gate approvals, seed resets), which write the row themselves.
    if (
        next_progress < _int_value(row.get("progress"))
        and not allow_checkpoint_regression
    ):
        patch.pop("status", None)
        patch.pop("progress", None)
        patch.pop("current_gate", None)

    return patch


_GATE_PROGRESS = {
    "skeleton": 20,
    "outline": 20,
    "entity": 42,
    "entity_review": 42,
    "pre_asset": 42,
    "pre_assets": 42,
    "references": 58,
    "reference": 58,
    "script": 66,
    "script_review": 66,
    "timeline": 75,
    "video": 92,
}


def _row_checkpoint_progress_ceiling(row: dict[str, Any]) -> int:
    """Highest active-project progress justified by durable approvals.

    Artifacts can advance a project to the next review gate, but they cannot
    skip that gate.  The ceiling therefore ends at the review rung following
    the highest durable approval.  A non-null current_gate narrows it further.
    """
    approval_ceilings = (
        ("video_approved_at", 100),
        ("timeline_approved_at", 92),
        ("script_approved_at", 75),
        ("references_approved_at", 66),
        ("pre_assets_approved_at", 58),
        ("skeleton_approved_at", 42),
    )
    ceiling = 20  # authored outline may reach skeleton review before approval
    for column, candidate in approval_ceilings:
        if row.get(column):
            ceiling = candidate
            break
    gate = str(row.get("current_gate") or "").strip().lower()
    if gate in _GATE_PROGRESS:
        ceiling = min(ceiling, _GATE_PROGRESS[gate])
    return ceiling


def _row_checkpoint_matches_approval_frontier(row: dict[str, Any]) -> bool:
    return _int_value(row.get("progress")) <= _row_checkpoint_progress_ceiling(row)


_APPROVAL_FRONTIER_CHECKPOINTS = {
    20: ("skeleton_review", "skeleton"),
    42: ("entity_review", "entity_review"),
    58: ("reference_review", "references"),
    66: ("script_review", "script"),
    75: ("timeline_review", "timeline"),
    92: ("video_review", "video"),
    100: ("complete", None),
}


def _clamp_summary_to_approval_frontier(
    row: dict[str, Any], summary: dict[str, Any]
) -> None:
    """Keep surviving downstream artifacts behind a revoked durable gate.

    Story Atom artifacts remain durable when request-changes revokes later
    approvals. They may satisfy a gate again after the user re-approves the
    prerequisites, but must not make the listing skip the newly active review.
    """
    ceiling = _row_checkpoint_progress_ceiling(row)
    if _int_value(summary.get("progress")) <= ceiling:
        return
    status, current_gate = _APPROVAL_FRONTIER_CHECKPOINTS[ceiling]
    summary["status"] = status
    summary["progress"] = ceiling
    summary["currentGate"] = current_gate


def _active_story_atom_project(project_dir: Path) -> bool:
    """Whether durable Story Atom gates may correct a stale listing row."""
    try:
        from pipeline.storyatom.graph_handle import open_story_atom_graph

        return bool(open_story_atom_graph(project_dir).ready)
    except Exception:  # noqa: BLE001, bare-except-ok - retained projects keep row high-water behavior
        return False



def _verified_creation_asset_receipts(value: Any, required_paths: set[str]) -> bool:
    """Check accepted required-asset receipt shape without rewriting evidence."""
    if not isinstance(value, list):
        return False
    seen: set[str] = set()
    for item in value:
        if not isinstance(item, dict):
            continue
        rel_path = item.get("logicalPath")
        if not isinstance(rel_path, str) or rel_path not in required_paths:
            continue
        if rel_path in seen:
            return False
        for field in ("assetId", "bucket", "objectPath"):
            text = item.get(field)
            if (not isinstance(text, str) or not text.strip()
                    or any(ord(char) < 32 or ord(char) == 127 for char in text)):
                return False
            try:
                text.encode("utf-8")
            except UnicodeEncodeError:
                return False
        digest = item.get("sha256")
        if (not isinstance(digest, str) or len(digest) != 64
                or any(char not in "0123456789abcdef" for char in digest)):
            return False
        byte_size = item.get("byteSize")
        if type(byte_size) is not int or not 0 <= byte_size <= 9_223_372_036_854_775_807:
            return False
        seen.add(rel_path)
    return seen == required_paths


def _mirror_create_retry(message: str) -> HTTPException:
    """502-with-retry used when create-time storage mirror is not durable."""
    return HTTPException(
        status_code=502,
        detail={
            "code": "mirror_create_failed",
            "message": message,
            "state": "failed",
            "action": "retry",
            "retryable": True,
        },
    )


async def bridge_create_project(
    payload: BridgeCreateProjectRequest,
    request: Request,
    *,
    deps: GatewayBridgeProjectDependencies,
) -> dict[str, Any]:
    """Create a project owned by the authenticated user."""
    user = await deps.require_authenticated_user(request)
    owner_user_id = str(user.get("id") or "")
    owner_email = str(user.get("email") or "")
    if not owner_user_id:
        raise HTTPException(status_code=401, detail="Authenticated project owner is required.")

    if not payload.name.strip():
        raise HTTPException(status_code=400, detail="Project name is required.")

    creation_request_id = str(payload.creationRequestId or "").strip()
    if not creation_request_id:
        raise HTTPException(status_code=400, detail="Project creation request ID is required.")
    if (
        len(creation_request_id) > 128
        or any(not (char.isalnum() or char in "-_") for char in creation_request_id)
    ):
        raise HTTPException(status_code=400, detail="Invalid project creation request ID.")
    project_ulid = deterministic_ulid(f"{owner_user_id}:{creation_request_id}")
    project_id = f"project_{project_ulid.lower()}"
    requested_scopes = normalize_project_scopes(payload.projectScopes, payload.projectScope)
    normalized_creativity = deps.normalize_creativity(payload.creativityLevel)
    requested_frame_budget: int | str | None = None
    requested_beat_budget: int | str = str(payload.beatBudget or "auto")
    if payload.frameBudget is not None:
        if payload.frameBudget in ("", "auto"):
            requested_frame_budget = "auto"
            requested_beat_budget = "auto"
        else:
            try:
                requested_frame_budget = int(payload.frameBudget)
            except (TypeError, ValueError):
                raise HTTPException(status_code=400, detail="Frame budget must be a positive integer or 'auto'.") from None
            if requested_frame_budget < 1:
                raise HTTPException(status_code=400, detail="Frame budget must be a positive integer or 'auto'.")
            requested_beat_budget = (requested_frame_budget + 5) // 6
    seed_path: Path | None = None
    seed_identity: dict[str, Any] | None = None
    if payload.seedFile:
        seed_path = Path(payload.seedFile)
        if not seed_path.is_absolute():
            seed_path = deps.app_dir / seed_path
        seed_path = seed_path.resolve()
        if not seed_path.is_file():
            raise HTTPException(status_code=400, detail="Seed input file is unavailable.")
        seed_digest = hashlib.sha256()
        seed_size = 0
        with seed_path.open("rb") as seed_stream:
            for chunk in iter(lambda: seed_stream.read(1024 * 1024), b""):
                seed_digest.update(chunk)
                seed_size += len(chunk)
        seed_identity = {
            "name": seed_path.name,
            "sha256": seed_digest.hexdigest(),
            "byteSize": seed_size,
        }
    creation_inputs = {
        "name": payload.name.strip(),
        "description": payload.description.strip(),
        "creativityLevel": normalized_creativity,
        "projectScopes": requested_scopes,
        "beatBudget": requested_beat_budget,
        "frameBudget": requested_frame_budget if requested_frame_budget is not None else (
            "auto" if requested_beat_budget in ("", "auto") else int(requested_beat_budget) * 6
        ),
        "mediaStyle": payload.mediaStyle or None,
        "seedFile": seed_identity,
    }
    creation_fingerprint = hashlib.sha256(
        json.dumps(creation_inputs, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    # v1 receipts written before exact frame-budget forwarding fingerprinted
    # the submitted values (including a null frameBudget). Let an identical
    # retry find that receipt without changing its identity during rollout.
    legacy_creation_inputs = {
        "name": payload.name.strip(),
        "description": payload.description.strip(),
        "creativityLevel": normalized_creativity,
        "projectScopes": requested_scopes,
        "beatBudget": str(payload.beatBudget or "auto"),
        "frameBudget": str(payload.frameBudget) if payload.frameBudget is not None else None,
        "mediaStyle": payload.mediaStyle or None,
        "seedFile": seed_identity,
    }
    legacy_creation_fingerprint = hashlib.sha256(
        json.dumps(legacy_creation_inputs, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    existing: dict[str, Any] | None = None
    existing_contract: dict[str, Any] = {}
    try:
        existing_rows = await deps.supabase_rest_select(
            "user_projects",
            {"select": "id,owner_user_id,name,metadata_revision,description,status,progress,ulid,created_at,updated_at,last_opened_at,concept,manifest_summary,cover_image_url,current_gate",
             "id": f"eq.{project_id}", "limit": "1"},
        )
    except Exception as exc:
        deps.gateway_log(logging.ERROR, "project_create_identity_lookup_failed",
                         project_id=project_id, error_type=type(exc).__name__)
        raise _mirror_create_retry("Project creation could not verify its durable identity; retry the create.") from None
    if existing_rows:
        existing = existing_rows[0]
        if str(existing.get("owner_user_id") or "") != owner_user_id:
            raise HTTPException(status_code=409, detail="Project creation identity is already owned by another account.")
        manifest_summary = existing.get("manifest_summary")
        stored_contract = manifest_summary.get("creationContract") if isinstance(manifest_summary, dict) else None
        if not isinstance(stored_contract, dict):
            raise HTTPException(status_code=409, detail="Project creation identity requires reconciliation before retry.")
        existing_contract = stored_contract
        stored_inputs = existing_contract.get("inputs")
        existing_fingerprint = existing_contract.get("requestFingerprint")
        if (existing.get("id") != project_id
                or existing_contract.get("version") != "morpheus.project_creation/v1"
                or existing_contract.get("requestId") != creation_request_id
                or existing_contract.get("state") not in ("creating", "failed", "ready")
                or not isinstance(stored_inputs, dict)
                or not isinstance(existing_fingerprint, str)
                or hashlib.sha256(json.dumps(stored_inputs, sort_keys=True, separators=(",", ":"),
                                             ensure_ascii=False).encode("utf-8")).hexdigest() != existing_fingerprint):
            raise HTTPException(status_code=409, detail="Project creation identity requires reconciliation before retry.")
        if existing_fingerprint not in {creation_fingerprint, legacy_creation_fingerprint}:
            raise HTTPException(status_code=409, detail="Project creation request ID was already used with different inputs.")
        # Intake identity is immutable even when the current display name was
        # subsequently renamed by the metadata command.
        creation_inputs = dict(stored_inputs)

    listing_name = (
        existing["name"] if existing is not None and isinstance(existing.get("name"), str)
        else creation_inputs["name"]
    )

    confirmed_prior_assets = existing_contract.get("confirmedAssets")
    required_paths = {"project_manifest.json", "source_files/onboarding_config.json"}
    if seed_identity:
        required_paths.add(f"source_files/{seed_identity['name']}")
    prior_ready = (existing_contract.get("version") == "morpheus.project_creation/v1"
            and existing_contract.get("requestFingerprint") in {creation_fingerprint, legacy_creation_fingerprint}
            and existing_contract.get("state") == "ready"
            and _verified_creation_asset_receipts(confirmed_prior_assets, required_paths))
    legacy_replay = (
        existing_contract.get("requestFingerprint") == legacy_creation_fingerprint
        and legacy_creation_fingerprint != creation_fingerprint
    )
    if prior_ready:
        # Replay is a read of the accepted identity. It must work with a cold
        # replica and a changed wallet balance, and return the current display
        # name without reuploading source bytes or replacing any durable row.
        assert existing is not None
        return summary_from_row(existing, deps=deps)
    if legacy_replay:
        raise HTTPException(
            status_code=409,
            detail="Historical project creation requires reconciliation before retry; use a new request ID to create with the current budget contract.",
        )
    if existing_contract.get("state") == "ready":
        raise HTTPException(status_code=409, detail="Project creation receipt requires reconciliation before retry.")

    # Doorway check, not a charge: the wallet must SHOW the minimum balance,
    # and keeps every credit of it. Nothing is debited, held, or refunded here,
    # so a failed creation below has no economy state to unwind. Insufficient
    # balance blocks with the same 402 shape the pipeline preflight uses, so
    # the studio opens the Billing modal.
    open_balance = await require_project_open_balance(owner_user_id, project_id)
    if not open_balance.get("allowed"):
        raise HTTPException(
            status_code=402,
            detail={
                "error": "insufficient_credits",
                "reason": "project_open_balance",
                "economy": open_balance,
            },
        )

    creation_contract = {
        "version": "morpheus.project_creation/v1",
        "requestId": creation_request_id,
        "requestFingerprint": creation_fingerprint,
        "inputs": creation_inputs,
        "state": "creating",
        "confirmedAssets": [],
    }
    # Record the authenticated owner and request inputs before creating any
    # local scratch. An interrupted request can then be resumed from this
    # durable, idempotent intent.
    if creation_contract.get("state") != "ready":
        await deps.upsert_user_project_row(
            owner_user_id,
            owner_email,
            project_id,
            name=listing_name,
            description=creation_inputs["description"],
            status="creating",
            progress=0,
            ulid=project_ulid,
            storage_prefix=f"{owner_user_id}/{project_id}",
            concept={
                "projectName": creation_inputs["name"],
                "projectScope": requested_scopes[0],
                "projectScopes": requested_scopes,
                "creativeFreedom": normalized_creativity,
                "beatBudget": creation_inputs["beatBudget"],
                "mediaStyle": creation_inputs["mediaStyle"],
                "description": creation_inputs["description"],
            },
            manifest_summary={"creationContract": creation_contract},
        )

    owner_root = (deps.projects_root / owner_user_id).resolve()
    owner_root.mkdir(parents=True, exist_ok=True)

    args = [
        sys.executable,
        str(deps.create_project_script),
        "--name",
        creation_inputs["name"],
        "--id",
        project_id,
        "--creative-freedom",
        normalized_creativity,
        "--scopes",
        *requested_scopes,
    ]
    if requested_frame_budget is not None:
        args.extend(["--frame-budget", str(requested_frame_budget)])
    else:
        args.extend(["--beat-budget", str(requested_beat_budget)])
    # Omitted, not defaulted: create_project derives the style from the scope
    # when none is sent, so a comic starts inked instead of on the live-action
    # default this used to hardcode.
    if payload.mediaStyle:
        args.extend(["--media-style", payload.mediaStyle])
    if seed_path is not None:
        args.extend(["--seed", str(seed_path)])

    project_dir = deps.user_project_dir(owner_user_id, project_id)
    required_rel_paths = ["project_manifest.json", "source_files/onboarding_config.json"]
    if seed_identity:
        required_rel_paths.append(f"source_files/{seed_identity['name']}")
    scaffold_complete = all(path_is_file(project_dir / rel_path) for rel_path in required_rel_paths)
    if not scaffold_complete and project_dir.exists():
        # A crashed create may leave a partial exact-target directory. It has
        # never passed the required-file boundary, so replace only that
        # owner-scoped deterministic target before resuming.
        shutil.rmtree(project_dir)

    process = None
    if not scaffold_complete:
        process = await asyncio.create_subprocess_exec(
            *args,
            cwd=str(deps.app_dir),
            env={
                **os.environ,
                "MORPHEUSWIRE_APP_ROOT": str(deps.app_dir),
                "MORPHEUSWIRE_PROJECTS_ROOT": str(owner_root),
                "MORPHEUSWIRE_TEMPLATE_ROOT": str(deps.template_root),
                "PYTHONPATH": os.pathsep.join(
                    value for value in [str(deps.app_dir), os.environ.get("PYTHONPATH", "")] if value
                ),
            },
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        _stdout, _stderr = await process.communicate()
    if process is not None and process.returncode != 0:
        # No refund branch: the balance check above moved nothing, so a failed
        # creation leaves the wallet exactly as it found it.
        # Subprocess streams can contain tracebacks, local paths, provider
        # responses, and credentials. Keep them out of both the member response
        # and structured log fields; operators can correlate the child process
        # independently from this stable failure code.
        deps.gateway_log(
            logging.ERROR,
            "bridge_project_create_failed",
            project_id=project_id,
            owner_user_id=owner_user_id,
            return_code=process.returncode,
        )
        raise HTTPException(
            status_code=500,
            detail={
                "code": "project_creation_failed",
                "message": "Project creation could not be completed.",
                "state": "failed",
                "action": "retry",
                "retryable": True,
            },
        )

    if payload.description.strip():
        deps.update_onboarding_description(project_dir, payload.description)

    summary = {**deps.build_project_summary_scoped(owner_user_id, project_id), "name": listing_name}
    await deps.upsert_user_project_row(
        owner_user_id,
        owner_email,
        project_id,
        name=summary["name"],
        description=summary["description"],
        status=summary["status"],
        progress=int(summary["progress"] or 0),
        ulid=project_ulid,
        storage_prefix=f"{owner_user_id}/{project_id}",
        concept=deps.read_json_if_exists(project_dir / "source_files" / "onboarding_config.json", {}),
        manifest_summary={"coverSummary": summary.get("coverSummary"),
                          "creationContract": creation_contract},
        cover_image_url=summary.get("coverImageUrl"),
        current_gate=summary.get("currentGate"),
    )

    cloud_create = bool(deps.should_force_cloud_scaffold())
    if not deps.media_mirror.is_available():
        if cloud_create:
            deps.gateway_log(
                logging.ERROR,
                "mirror_create_failed",
                project_id=project_id,
                reason="mirror_unavailable",
            )
            raise _mirror_create_retry(
                "Project storage is not available; the worker will not be able "
                "to claim this project. Retry the create."
            )
    else:
        try:
            mirror_result = await deps.media_mirror.upload_project_tree(
                owner_user_id, project_id, project_dir
            )
            failed_rel_paths = {
                item.split(":", 1)[0] if isinstance(item, str) else ""
                for item in (mirror_result.get("failed") or [])
            }
            required_missing = set(required_rel_paths) & failed_rel_paths
            if required_missing:
                deps.gateway_log(
                    logging.ERROR,
                    "mirror_create_required_file_missing",
                    project_id=project_id,
                    missing=sorted(required_missing),
                )
                raise _mirror_create_retry(
                    "Project scaffold did not fully sync to storage; the worker "
                    "will not be able to claim this project. Retry the create."
                )
            deps.gateway_log(
                logging.INFO,
                "mirror_create_complete",
                project_id=project_id,
                uploaded=mirror_result["uploaded"],
                failed=len(mirror_result["failed"]),
                bytes=mirror_result["bytes"],
            )
        except HTTPException:
            raise
        except Exception as exc:
            deps.gateway_log(
                logging.ERROR,
                "mirror_create_failed",
                project_id=project_id,
                error_type=type(exc).__name__,
                error=str(exc),
            )
            raise _mirror_create_retry(
                "Project scaffold did not fully sync to storage; the worker "
                "will not be able to claim this project. Retry the create."
            ) from None

    persistence = deps.get_assets_persistence(None)
    if persistence is None:
        deps.gateway_log(
            logging.ERROR,
            "mirror_create_failed",
            project_id=project_id,
            reason="assets_persistence_unavailable",
        )
        raise _mirror_create_retry(
            "Project scaffold could not be confirmed in storage; retry the create."
        )

    confirmed_assets: list[dict[str, Any]] = []
    for rel_path in required_rel_paths:
        local_path = project_dir / rel_path
        if not path_is_file(local_path):
            deps.gateway_log(
                logging.ERROR,
                "required_asset_sync_failed",
                project_id=project_id,
                rel_path=rel_path,
                reason="local_file_missing",
            )
            raise _mirror_create_retry(
                "Project scaffold could not be confirmed in storage; retry the create."
            )
        try:
            row = await persistence.ensure_asset_synced(
                project_dir, rel_path, local_path=local_path
            )
        except Exception as exc:
            deps.gateway_log(
                logging.ERROR,
                "required_asset_sync_failed",
                project_id=project_id,
                rel_path=rel_path,
                error_type=type(exc).__name__,
                error=str(exc),
            )
            raise _mirror_create_retry(
                "Project scaffold could not be confirmed in storage; retry the create."
            ) from None
        storage_path = ""
        if isinstance(row, dict):
            storage_path = str(row.get("storage_object_path") or "").strip()
        if (not row.get("id") or not storage_path or not row.get("storage_bucket")
                or row.get("project_id") != project_id or row.get("logical_path") != rel_path
                or not row.get("checksum_sha256") or row.get("byte_size") is None):
            deps.gateway_log(
                logging.ERROR,
                "required_asset_sync_failed",
                project_id=project_id,
                rel_path=rel_path,
                reason="remote_object_unconfirmed",
            )
            raise _mirror_create_retry(
                "Project scaffold could not be confirmed in storage; retry the create."
            )
        confirmed_assets.append({
            "logicalPath": rel_path,
            "assetId": row.get("id"),
            "bucket": row["storage_bucket"],
            "objectPath": storage_path,
            "sha256": row["checksum_sha256"],
            "byteSize": row.get("byte_size"),
        })
    creation_contract["state"] = "ready"
    creation_contract["confirmedAssets"] = confirmed_assets
    await deps.upsert_user_project_row(
        owner_user_id,
        owner_email,
        project_id,
        name=summary["name"],
        description=summary["description"],
        status=summary["status"],
        progress=int(summary["progress"] or 0),
        ulid=project_ulid,
        storage_prefix=f"{owner_user_id}/{project_id}",
        concept=deps.read_json_if_exists(project_dir / "source_files" / "onboarding_config.json", {}),
        manifest_summary={"coverSummary": summary.get("coverSummary"),
                          "creationContract": creation_contract},
        cover_image_url=summary.get("coverImageUrl"),
        current_gate=summary.get("currentGate"),
    )
    return summary


async def bridge_list_projects(
    request: Request,
    *,
    limit: int = 20,
    offset: int = 0,
    hydrate: bool = False,
    sort: str = "updated",
    q: str | None = None,
    project_id: str | None = None,
    deps: GatewayBridgeProjectDependencies,
) -> dict[str, Any]:
    """List only the authenticated user's projects, paginated.

    ``project_id`` narrows the page to one project by id — the lookup path
    for deep links (``/?project=``, completion-email CTAs) whose target sits
    beyond the first page. Ownership still applies: the filter runs over the
    caller's own rows, so another user's id yields an empty page, not a leak.
    """
    user = await deps.require_authenticated_user(request)
    owner_user_id = str(user.get("id") or "")
    limit = max(1, min(int(limit), 100))
    offset = max(0, int(offset))

    try:
        with time_span("project_rows"):
            all_rows = (
                await deps.fetch_user_projects_rows(owner_user_id, fresh=True)
                if project_id else await deps.fetch_user_projects_rows(owner_user_id)
            )
    except HTTPException as exc:
        deps.gateway_log(
            logging.WARNING,
            "bridge_list_projects_cloud_lookup_failed",
            owner_user_id=owner_user_id,
            status_code=exc.status_code,
            error=str(exc.detail),
        )
        raise

    # v5-era projects are archived, not openable; keep them out of the list.
    all_rows = [row for row in all_rows if str(row.get("status") or "") != "archived_v5"]
    if project_id:
        all_rows = [row for row in all_rows if str(row.get("id") or "") == project_id]

    if q and q.strip():
        needle = q.strip().lower()
        all_rows = [
            row for row in all_rows
            if needle in str(row.get("name") or "").lower()
            or needle in str(row.get("id") or "").lower()
            or needle in str(row.get("description") or "").lower()
        ]

    if sort == "last_opened":
        all_rows.sort(
            key=lambda row: (
                str(row.get("last_opened_at") or ""),
                str(row.get("updated_at") or ""),
                str(row.get("created_at") or ""),
            ),
            reverse=True,
        )
    elif sort in ("created", "newest"):
        all_rows.sort(
            key=lambda row: (
                str(row.get("created_at") or ""),
                str(row.get("updated_at") or ""),
            ),
            reverse=True,
        )
    elif sort in ("oldest", "created_asc"):
        all_rows.sort(
            key=lambda row: (
                str(row.get("created_at") or ""),
                str(row.get("updated_at") or ""),
            ),
            reverse=False,
        )
    elif sort in ("alphabetical", "alpha", "name_asc"):
        all_rows.sort(
            key=lambda row: (
                str(row.get("name") or row.get("id") or "").lower(),
                str(row.get("updated_at") or ""),
            ),
            reverse=False,
        )
    elif sort in ("alphabetical_desc", "alpha_desc", "name_desc"):
        all_rows.sort(
            key=lambda row: (
                str(row.get("name") or row.get("id") or "").lower(),
                str(row.get("updated_at") or ""),
            ),
            reverse=True,
        )
    else:
        all_rows.sort(
            key=lambda row: (
                str(row.get("updated_at") or ""),
                str(row.get("created_at") or ""),
            ),
            reverse=True,
        )

    total = len(all_rows)
    page_rows = all_rows[offset : offset + limit]
    production_runs = await _current_directory_production_runs(
        [str(row.get('id') or '') for row in page_rows], owner_user_id, deps=deps)
    latest_pipeline_jobs = await _latest_pipeline_jobs_for_projects(
        [str(row.get("id") or "") for row in page_rows],
        deps=deps, production_runs=production_runs,
    )

    hydrate_targets = [
        (str(row.get("id") or ""), deps.user_project_dir(owner_user_id, str(row.get("id") or "")))
        for row in page_rows
        if row.get("id") and row['id'] not in production_runs
    ]
    if hydrate and hydrate_targets:
        # Bounded wait -- this call was blocking on asyncio.gather() for as
        # long as the SLOWEST project's hydrate took, even though every
        # project already has a working fallback (summary_from_row, below)
        # for when its local replica isn't hydrated yet. Live-measured: a
        # list call for ~39 projects with cold/expired debounce entries
        # (see _HYDRATE_TTL_SECONDS above) produced a 65-70s hang on this
        # endpoint -- the single worst load time found in a full-site perf
        # audit. Capping the wait lets healthy hydrates still land (each
        # "costs a couple hundred ms minimum" per the debounce comment)
        # while a slow backend degrades to row-based summaries instead of
        # a multi-minute blank screen.
        # Cap concurrent hydrations so the fan-out can't monopolize the shared
        # HTTP pool (see _LIST_HYDRATE_CONCURRENCY). The overall 5s wait still
        # bounds total latency; excess projects simply fall back to row-based
        # summaries below.
        hydrate_semaphore = asyncio.Semaphore(_LIST_HYDRATE_CONCURRENCY)

        async def _bounded_hydrate(project_id: str, project_dir: Path) -> None:
            async with hydrate_semaphore:
                await deps.hydrate_project_assets_for_replica(
                    project_id,
                    owner_user_id,
                    project_dir,
                    force=False,
                )

        try:
            await asyncio.wait_for(
                asyncio.gather(
                    *(
                        _bounded_hydrate(project_id, project_dir)
                        for project_id, project_dir in hydrate_targets
                    ),
                    return_exceptions=True,
                ),
                timeout=5.0,
            )
        except TimeoutError:
            deps.gateway_log(
                logging.WARNING,
                "bridge_list_projects_hydrate_timeout",
                owner_user_id=owner_user_id,
                project_count=len(hydrate_targets),
            )

    # A disk summary opens the project's Story Atom graph (about 2 MB) and its
    # production state (about 3 MB), derives gate facts and reconciles
    # production for every card. Live 2026-09-02 that ran on the event loop
    # for sixteen projects per directory read: the loop watchdog logged
    # 12-36 s stalls in build_project_summary_scoped, /healthz took as long,
    # and Railway answered "Application failed to respond" right after sign
    # in. Summaries are now built in worker threads, a few at a time, each
    # bounded by a wall clock, and reused for a short while; a slow or
    # missing replica falls back to the durable row, which the worker keeps
    # current on its own.
    with time_span("summaries"):
        disk_summaries = await _disk_summaries_off_loop(owner_user_id,
            [row for row in page_rows if row.get('id') not in production_runs], deps=deps)
    summaries: list[dict[str, Any]] = []
    for row in page_rows:
        project_id = str(row.get("id") or "")
        if not project_id:
            continue
        project_dir = deps.user_project_dir(owner_user_id, project_id)
        summary = dict(disk_summaries.get(project_id) or summary_from_row(row, deps=deps))
        # Display metadata comes from the canonical row. Source manifests and
        # cached disk summaries retain their original launch context.
        from web.routes.project_metadata import observed_metadata_revision

        summary["name"] = row.get("name") or row.get("id")
        summary["metadataRevision"] = observed_metadata_revision(row.get("metadata_revision"))
        # Cloud-first cold pods often have a scaffold dir without
        # reports/project_cover.png, so disk summary returns null cover even
        # when user_projects.cover_image_url is durable. Prefer the row URL
        # (and never the legacy v=remote placeholder) so the dashboard keeps
        # showing covers while media hydrates.
        if not summary.get("coverImageUrl"):
            row_cover = row.get("cover_image_url")
            if isinstance(row_cover, str) and row_cover.strip() and "v=remote" not in row_cover:
                summary["coverImageUrl"] = row_cover.strip()
            elif _int_value(row.get("progress")) >= 40:
                # References have run; the worker stamps this row when the PNG
                # lands. If the stamp raced the list, still point the card at
                # the cover route so it can resolve Storage instead of the
                # empty placeholder.
                summary["coverImageUrl"] = f"/bridge/projects/{project_id}/cover"
        row_manifest = row.get("manifest_summary") if isinstance(row.get("manifest_summary"), dict) else {}
        row_cover_status = row_manifest.get("coverGenerationStatus")
        if isinstance(row_cover_status, str) and row_cover_status.strip():
            # A queued regen lives on the row before the new poster lands on
            # disk. Prefer it so the directory can poll without thinking the
            # previous generated file means the job is already done.
            summary["coverGenerationStatus"] = row_cover_status.strip()
        # The disk derivation above reads THIS pod's replica of the project. On
        # multi-pod deploys the worker runs the phases, so a replica that never
        # hydrated past an early phase keeps reporting that phase forever while
        # the row already carries the worker's checkpoint -- live-observed as a
        # dashboard stuck on "generating_assets / 30%" for ~10h against a row
        # reading entity_review / 42%. _summary_checkpoint_patch already refuses
        # to write a derived regression back to the row for exactly this reason;
        # apply the same rule to the response so the customer-facing status
        # never trails the authoritative checkpoint.
        reconcile_revoked_storyatom_checkpoint = (
            bool(summary.pop("_storyAtomActive", False))
            and not _row_checkpoint_matches_approval_frontier(row)
        )
        if reconcile_revoked_storyatom_checkpoint:
            _clamp_summary_to_approval_frontier(row, summary)
        if (
            _int_value(row.get("progress")) > _int_value(summary.get("progress"))
            and not reconcile_revoked_storyatom_checkpoint
        ):
            summary["status"] = row.get("status") or summary.get("status")
            summary["progress"] = _int_value(row.get("progress"))
            summary["currentGate"] = row.get("current_gate") or deps.current_gate_for_status(
                str(row.get("status") or "")
            )
        latest_job = latest_pipeline_jobs.get(project_id)
        if latest_job:
            try:
                from web.sidecar_pipeline_jobs import pipeline_execution_state_from_row

                execution = pipeline_execution_state_from_row(latest_job)
            except Exception:  # noqa: BLE001 - list cards retain the legacy summary
                execution = None
            summary["pipelineJob"] = {
                "key": str(latest_job.get("job_key") or ""),
                "status": str(latest_job.get("status") or ""),
                "progress": _int_value(latest_job.get("progress")),
                "message": _safe_pipeline_job_message(latest_job, execution),
                "cancelRequested": bool(latest_job.get("cancel_requested")),
                "updatedAt": latest_job.get("updated_at"),
                "execution": execution,
            }
        if project_id in production_runs:
            _apply_directory_production_run(summary, production_runs[project_id], latest_job)
        summaries.append(summary)
        if project_id in production_runs:
            # A response projection must not overwrite the older production's
            # checkpoint, approval metadata or files. Supabase run rows own it.
            continue
        if project_dir.exists() and project_dir.is_dir():
            # Never persist a checkpoint derived from a tree we know is stale.
            # A hydrate that timed out leaves the scaffold behind the worker's
            # actual progress, and writing that back turns a transient read
            # problem into a durable wrong status on the row.
            if not deps.project_local_state_is_fresh(project_id):
                deps.gateway_log(
                    logging.INFO,
                    "user_project_checkpoint_skipped_stale_local_state",
                    project_id=project_id,
                )
                continue
            checkpoint_patch = _summary_checkpoint_patch(
                row,
                summary,
                allow_checkpoint_regression=reconcile_revoked_storyatom_checkpoint,
            )
            if not checkpoint_patch:
                continue
            try:
                touch_kwargs: dict[str, Any] = {
                    "description": checkpoint_patch.get("description"),
                    "status": checkpoint_patch.get("status"),
                    "progress": checkpoint_patch.get("progress"),
                    "manifest_summary": checkpoint_patch.get("manifest_summary"),
                }
                if "current_gate" in checkpoint_patch:
                    touch_kwargs["current_gate"] = checkpoint_patch["current_gate"]
                await deps.touch_user_project_row(
                    owner_user_id,
                    project_id,
                    **touch_kwargs,
                )
            except Exception as exc:
                deps.gateway_log(
                    logging.WARNING,
                    "user_project_checkpoint_summary_patch_failed",
                    project_id=project_id,
                    error=str(exc)[:300],
                )

    next_offset = offset + limit if offset + limit < total else None
    return {
        "items": summaries,
        "total": total,
        "limit": limit,
        "offset": offset,
        "nextOffset": next_offset,
    }


async def bridge_update_project(
    project_id: str,
    request: Request,
    *,
    deps: GatewayBridgeProjectDependencies,
) -> dict[str, Any]:
    """Submit one observed-revision display command without requiring a replica."""
    from web.routes.project_metadata import rename_project

    return await rename_project(project_id, request, deps=deps)


def _as_optional_bool(value: Any) -> bool | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    return None


async def bridge_get_project_notify(
    project_id: str,
    request: Request,
    *,
    deps: GatewayBridgeProjectDependencies,
) -> dict[str, Any]:
    """Effective email-reminder state for this project (bell next to ProgressButton)."""
    from core.gate_reminders import notifications_enabled

    user = await deps.require_authenticated_user(request)
    owner_user_id = str(user.get("id") or "")
    await deps.resolve_authorized_project_dir(owner_user_id, project_id)

    project_opt: bool | None = None
    try:
        project_rows = await deps.supabase_rest_select(
            "morpheuswire_projects",
            {"select": "gate_notify_opt_in", "id": f"eq.{project_id}", "limit": "1"},
        )
        if project_rows:
            project_opt = _as_optional_bool(project_rows[0].get("gate_notify_opt_in"))
    except Exception as exc:
        deps.gateway_log(
            logging.WARNING,
            "bridge_project_notify_read_failed",
            project_id=project_id,
            error=str(exc)[:200],
        )

    account_opt: bool | None = None
    try:
        profile_rows = await deps.supabase_rest_select(
            "user_profiles",
            {
                "select": "phase_complete_email_opt_in",
                "user_id": f"eq.{owner_user_id}",
                "limit": "1",
            },
        )
        if profile_rows:
            account_opt = _as_optional_bool(profile_rows[0].get("phase_complete_email_opt_in"))
    except Exception as exc:
        deps.gateway_log(
            logging.WARNING,
            "bridge_project_notify_profile_read_failed",
            project_id=project_id,
            error=str(exc)[:200],
        )

    enabled = notifications_enabled(project_opt, account_opt)
    return {
        "enabled": enabled,
        "projectOptIn": project_opt,
        "accountOptIn": True if account_opt is None else bool(account_opt),
    }


async def bridge_set_project_notify(
    project_id: str,
    request: Request,
    *,
    deps: GatewayBridgeProjectDependencies,
) -> dict[str, Any]:
    """Arm or quiet the per-project email bell. Does not change the account default."""
    from core.gate_reminders import notifications_enabled

    user = await deps.require_authenticated_user(request)
    owner_user_id = str(user.get("id") or "")
    await deps.resolve_authorized_project_dir(owner_user_id, project_id)

    try:
        body = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="Body must be JSON")
    if not isinstance(body, dict) or "enabled" not in body:
        raise HTTPException(status_code=400, detail="enabled is required")
    if not isinstance(body.get("enabled"), bool):
        raise HTTPException(status_code=422, detail="enabled_must_be_boolean")
    enabled = bool(body["enabled"])

    try:
        await deps.supabase_rest_write(
            "PATCH",
            "morpheuswire_projects",
            params={"id": f"eq.{project_id}"},
            body={"gate_notify_opt_in": enabled},
            prefer="return=minimal",
        )
    except Exception as exc:
        deps.gateway_log(
            logging.ERROR,
            "bridge_project_notify_write_failed",
            project_id=project_id,
            owner_user_id=owner_user_id,
            error=str(exc)[:300],
        )
        raise HTTPException(status_code=502, detail="Could not save email reminders.") from exc

    deps.gateway_log(
        logging.INFO,
        "bridge_project_notify_updated",
        project_id=project_id,
        owner_user_id=owner_user_id,
        enabled=enabled,
    )
    return {
        "enabled": notifications_enabled(enabled, None),
        "projectOptIn": enabled,
    }


async def ensure_project_workspace_ready(
    project_id: str,
    project_dir: Path,
    owner_user_id: str,
    *,
    deps: GatewayBridgeProjectDependencies,
) -> None:
    """Rehydrate project artifacts from the Storage mirror if needed.

    Opening a project must not spawn a per-project sidecar. The Studio
    reads the workspace from the gateway; chat/mutate can still start a
    runtime later.
    """
    refresh_key = f"{owner_user_id}:{project_id}"
    refresh_lock = await _workspace_refresh_lock(refresh_key)
    async with refresh_lock:
        manifest_path = project_dir / "project_manifest.json"
        manifest_missing = not manifest_path.exists()
        now = time.monotonic()
        last_refresh = _workspace_refreshed_at.get(refresh_key)
        if (
            not manifest_missing
            and last_refresh is not None
            and now - last_refresh < _WORKSPACE_REFRESH_TTL_SECONDS
        ):
            return

        force_cloud_refresh = deps.should_force_cloud_scaffold()
        if manifest_missing or force_cloud_refresh:
            if deps.media_mirror.is_available():
                try:
                    project_dir.mkdir(parents=True, exist_ok=True)
                    result = await deps.media_mirror.download_project_tree(
                        owner_user_id,
                        project_id,
                        project_dir,
                        scaffold_only=True,
                        skip_if_local_newer=(force_cloud_refresh and not manifest_missing),
                    )
                    deps.gateway_log(
                        logging.INFO,
                        "mirror_rehydrate_complete",
                        project_id=project_id,
                        downloaded=result["downloaded"],
                        missing=result["missing"],
                        skipped_media=result.get("skipped_media", 0),
                        skipped_stale=result.get("skipped_stale", 0),
                        failed=len(result["failed"]),
                        bytes=result["bytes"],
                        scaffold_only=True,
                        forced=force_cloud_refresh,
                        manifest_missing=manifest_missing,
                    )
                except deps.media_mirror.MediaMirrorUnavailable as exc:
                    cid = deps.current_correlation_id()
                    deps.gateway_log(
                        logging.ERROR if manifest_missing else logging.WARNING,
                        "mirror_rehydrate_unavailable",
                        project_id=project_id,
                        error_type=type(exc).__name__,
                        error=str(exc)[:500],
                        correlation_id=cid,
                        forced=force_cloud_refresh,
                        manifest_missing=manifest_missing,
                    )
                    if manifest_missing:
                        raise HTTPException(
                            status_code=503,
                            detail="Storage rehydration unavailable.",
                            headers={"x-correlation-id": cid},
                        )
                except Exception as exc:
                    cid = deps.current_correlation_id()
                    deps.gateway_log(
                        logging.ERROR if manifest_missing else logging.WARNING,
                        "mirror_rehydrate_failed",
                        project_id=project_id,
                        error_type=type(exc).__name__,
                        error=str(exc)[:500],
                        correlation_id=cid,
                        forced=force_cloud_refresh,
                        manifest_missing=manifest_missing,
                    )
                    if manifest_missing:
                        raise HTTPException(
                            status_code=502,
                            detail="Storage rehydration failed.",
                            headers={"x-correlation-id": cid},
                        )
            if not manifest_path.exists():
                raise HTTPException(
                    status_code=409,
                    detail=(
                        "Project artifacts are not present on this replica and "
                        "no Storage mirror exists yet. Wait a few seconds for "
                        "initial files to be written, then retry."
                    ),
                )

        try:
            hydrate = deps.hydrate_project_assets_for_replica(
                project_id,
                owner_user_id,
                project_dir,
                force=manifest_missing,
            )
            if manifest_missing:
                # A cold replica has nothing safe to serve until the first
                # scaffold hydrate completes.
                await hydrate
            else:
                # Warm workspaces already have a renderable scaffold. Refresh
                # it in the retained background set so a slow Storage object
                # cannot add 6–20 seconds to every foreground workspace read.
                deps.schedule_background(hydrate)
        finally:
            # This also serves as a retry cooldown after a bounded hydrate
            # failure. Immediate followers can render the existing scaffold;
            # the next refresh retries after the TTL instead of stampeding.
            if manifest_path.exists():
                _workspace_refreshed_at[refresh_key] = time.monotonic()
                if len(_workspace_refreshed_at) > _WORKSPACE_REFRESH_STATE_MAX_SIZE:
                    oldest = sorted(
                        _workspace_refreshed_at,
                        key=lambda key: _workspace_refreshed_at[key],
                    )
                    trim = len(_workspace_refreshed_at) - _WORKSPACE_REFRESH_STATE_MAX_SIZE
                    for key in oldest[:trim]:
                        _workspace_refreshed_at.pop(key, None)
                        lock_for_key = _workspace_refresh_locks.get(key)
                        if lock_for_key is not None and not lock_for_key.locked():
                            _workspace_refresh_locks.pop(key, None)


async def bridge_select_project(
    project_id: str,
    request: Request,
    *,
    deps: GatewayBridgeProjectDependencies,
) -> dict[str, Any]:
    user = await deps.require_authenticated_user(request)
    owner_user_id = str(user.get("id") or "")
    project_dir = await deps.resolve_authorized_project_dir(owner_user_id, project_id)
    await ensure_project_workspace_ready(project_id, project_dir, owner_user_id, deps=deps)
    try:
        await deps.touch_user_project_row(owner_user_id, project_id, mark_opened=True)
    except HTTPException as exc:
        if exc.status_code < 500:
            raise
        deps.gateway_log(
            logging.WARNING,
            "touch_user_project_row_failed",
            owner_user_id=owner_user_id,
            project_id=project_id,
            error=str(exc.detail),
        )
    return {
        "projectId": project_id,
        "apiBaseUrl": f"/runtime/{project_id}",
    }


async def bridge_project_workspace(
    project_id: str,
    request: Request,
    *,
    deps: GatewayBridgeProjectDependencies,
) -> dict[str, Any]:
    """Assemble the Studio workspace without starting a sidecar."""
    user = await deps.require_authenticated_user(request)
    owner_user_id = str(user.get("id") or "")
    with time_span("authorize"):
        project_dir = await deps.resolve_authorized_project_dir(owner_user_id, project_id)
    with time_span("workspace_ready"):
        await ensure_project_workspace_ready(project_id, project_dir, owner_user_id, deps=deps)
    from pipeline.production.runs import production_director_enabled
    from web.workspace_snapshot import build_workspace_snapshot
    from web.workspace_workers import (
        overlay_project_worker_revisions,
        workspace_status_unavailable_worker,
    )

    director_enabled = production_director_enabled()
    authoring_revision = ""

    # Durable reads first (Supabase only, no graph), concurrently.
    #
    # Approval writes and workspace opens can be back-to-back. The status
    # overlay must not reuse the directory listing's short cache or it can
    # reopen the gate the operator just approved.
    async def _durable_row() -> dict[str, Any] | None:
        with time_span("project_rows"):
            rows = await deps.fetch_user_projects_rows(owner_user_id, fresh=True)
        return next(
            (
                row
                for row in rows
                if isinstance(row, dict) and str(row.get("id") or "") == project_id
            ),
            None,
        )

    async def _worker_rows() -> Any:
        with time_span("worker_rows"):
            return await deps.project_workers_payload(project_id)

    with time_span("durable_reads"):
        row_result, workers_result = await asyncio.gather(
            _durable_row(), _worker_rows(), return_exceptions=True
        )
    durable_row: dict[str, Any] | None = None
    if isinstance(row_result, BaseException):
        deps.gateway_log(
            logging.WARNING,
            "workspace_checkpoint_overlay_failed",
            project_id=project_id,
            error_type=type(row_result).__name__,
        )
    else:
        durable_row = row_result
    workers_attached = False
    if isinstance(workers_result, BaseException):
        deps.gateway_log(
            logging.WARNING,
            "workspace_workers_attach_failed",
            project_id=project_id,
            error_type=type(workers_result).__name__,
        )
        workers: list[dict[str, Any]] = [workspace_status_unavailable_worker()]
    elif not isinstance(workers_result, list):
        deps.gateway_log(
            logging.WARNING,
            "workspace_workers_attach_invalid_response",
            project_id=project_id,
        )
        workers = [workspace_status_unavailable_worker()]
    else:
        workers = workers_result
        workers_attached = True

    def _overlay_workers_read_model(worker_rows: list[dict[str, Any]]) -> None:
        # Legacy workers did not persist exact retryTargets for a plain
        # partial-media miss. Reconcile them from durable production state
        # before deciding whether this request can safely self-heal the row.
        _overlay_worker_recovery_targets_sync(worker_rows, project_dir)
        # Compare the row's expected Story Atom revision with the current
        # Store authority before selecting the workspace execution summary.
        # Without this gateway parity step, a stale job could remain a raw
        # queued transport here while the sidecar endpoint correctly exposed
        # it as replanning.
        overlay_project_worker_revisions(worker_rows, project_dir)

    def _read_model() -> Any:
        """Every Story Atom read of this request: one thread, one graph scope.

        The snapshot, the durable-checkpoint overlay, the retry-target and
        revision overlays each used to open the graph in their own scope,
        serialized: three to five decodes of a multi-MB graph per poll, every
        5 s per open tab (2026-09-04 Production Audit, L-1). Nested scopes
        join this one, so the decoded graph is shared.
        """
        nonlocal authoring_revision
        from pipeline.storyatom.v15_graph import story_atom_graph_read_scope

        with story_atom_graph_read_scope():
            snap = build_workspace_snapshot(project_id, project_dir)
            if not isinstance(snap, dict):
                return snap
            if durable_row is not None:
                try:
                    _overlay_durable_workspace_checkpoint(snap, project_dir, durable_row)
                except Exception as exc:  # noqa: BLE001 - workspace still renders from local state
                    deps.gateway_log(
                        logging.WARNING,
                        "workspace_checkpoint_overlay_failed",
                        project_id=project_id,
                        error_type=type(exc).__name__,
                    )
            if workers_attached:
                _overlay_workers_read_model(workers)
            if director_enabled:
                from pipeline.storyatom.consumption import resolve_presentation_revision

                authoring_revision, _source, _available = resolve_presentation_revision(project_dir)
            return snap

    with time_span("read_model"):
        snapshot = await asyncio.to_thread(_read_model)
    if not isinstance(snapshot, dict):
        return snapshot

    with time_span("recovery"):
        recovered = workers_attached and await _recover_wrapper_checkpoint_failure(
            project_id,
            workers,
            project_dir=project_dir,
            owner_user_id=owner_user_id,
            durable_project_row=durable_row,
            deps=deps,
        )
    if recovered:
        # Reflect the durable requeue in this same response instead of showing
        # the stale terminal row until Studio's next polling interval. Rare
        # path: one more scope for the refreshed rows.
        try:
            workers = await deps.project_workers_payload(project_id)
            if isinstance(workers, list):
                await asyncio.to_thread(_story_atom_read, _overlay_workers_read_model, workers)
            else:
                workers = [workspace_status_unavailable_worker()]
        except Exception as exc:  # noqa: BLE001 - next poll will converge
            deps.gateway_log(
                logging.WARNING,
                "workspace_workers_refresh_after_recovery_failed",
                project_id=project_id,
                error_type=type(exc).__name__,
            )
    snapshot["workers"] = workers
    try:
        from web.workspace_snapshot import derive_workspace_execution_state

        snapshot["executionState"] = derive_workspace_execution_state(
            snapshot.get("project") if isinstance(snapshot.get("project"), dict) else None,
            snapshot.get("recovery") if isinstance(snapshot.get("recovery"), dict) else None,
            snapshot.get("pipelineBlocked")
            if isinstance(snapshot.get("pipelineBlocked"), dict)
            else None,
            snapshot["workers"],
        )
    except Exception:  # noqa: BLE001 - state decoration must not hide workspace
        deps.gateway_log(
            logging.WARNING,
            "workspace_execution_state_attach_failed",
            project_id=project_id,
        )
    if director_enabled:
        # The authored read model can be cached; current accepted media cannot.
        # Read the active cloud run after that model and every worker overlay so
        # preparation's empty lane also replaces legacy frames on every GET.
        from pipeline.production.output import apply_production_projection
        from web.production_output import project_production_output

        try:
            persistence = deps.get_projects_persistence(deps.get_http_client())
            if persistence is None:
                raise RuntimeError("Production output persistence unavailable")
            with time_span("production_output"):
                projection = await project_production_output(
                    persistence, project_id=project_id, user_id=owner_user_id,
                    authoring_revision=authoring_revision,
                )
            snapshot = apply_production_projection(snapshot, projection)
        except Exception as exc:
            # Studio must still open, but leftover authored storyboard/clips
            # must not be presented as the current production take. Orchid
            # failed open here when an 18MB compiled image request exceeded
            # the JSON read limit; blank the production surface instead of
            # returning legacy media or 503ing the workspace.
            deps.gateway_log(
                logging.WARNING, "workspace_production_output_failed",
                project_id=project_id, error_type=type(exc).__name__,
            )
            snapshot = apply_production_projection(snapshot, {
                'project_id': project_id,
                'run_id': None,
                'frames': [],
                'clips': [],
                'clips_complete': False,
            })
    return snapshot


async def cancel_and_drain_project_jobs(
    project_id: str,
    *,
    timeout_seconds: float = 15.0,
    deps: GatewayBridgeProjectDependencies,
) -> dict[str, Any]:
    """Set cancel_requested on queued/running jobs and wait for running jobs to exit."""
    if not deps.auth_enabled():
        raise HTTPException(status_code=503, detail="auth_not_configured")

    try:
        queued_rows = await deps.supabase_rest_write(
            "PATCH",
            "morpheuswire_pipeline_jobs",
            params={
                "project_id": f"eq.{project_id}",
                "status": "eq.queued",
            },
            body={
                "status": "cancel_requested",
                "cancel_requested": True,
                "message": "Cancellation requested before project deletion",
            },
        )
    except Exception as exc:
        deps.gateway_log(
            logging.WARNING,
            "cancel_and_drain_patch_queued_failed",
            project_id=project_id,
            error=str(exc)[:200],
        )
        queued_rows = []

    try:
        running_rows = await deps.supabase_rest_write(
            "PATCH",
            "morpheuswire_pipeline_jobs",
            params={
                "project_id": f"eq.{project_id}",
                "status": "eq.running",
            },
            body={
                "cancel_requested": True,
                "message": "Cancellation requested before project deletion",
            },
        )
    except Exception as exc:
        deps.gateway_log(
            logging.WARNING,
            "cancel_and_drain_patch_running_failed",
            project_id=project_id,
            error=str(exc)[:200],
        )
        running_rows = []

    queued_flagged = len(queued_rows) if isinstance(queued_rows, list) else 0
    running_flagged = len(running_rows) if isinstance(running_rows, list) else 0
    flagged = queued_flagged + running_flagged
    if running_flagged == 0 or timeout_seconds <= 0:
        return {
            "flagged": flagged,
            "drained": running_flagged == 0,
            "elapsed_ms": 0,
        }

    start = time.monotonic()
    drained = False
    while time.monotonic() - start < timeout_seconds:
        try:
            running = await deps.supabase_rest_select(
                "morpheuswire_pipeline_jobs",
                params={
                    "project_id": f"eq.{project_id}",
                    "status": "eq.running",
                    "select": "job_key",
                },
            )
        except Exception as exc:
            deps.gateway_log(
                logging.DEBUG,
                "cancel_and_drain_select_transient",
                project_id=project_id,
                error_type=type(exc).__name__,
                error=str(exc)[:200],
            )
            running = None
        if running == []:
            drained = True
            break
        await asyncio.sleep(1.0)

    elapsed_ms = int((time.monotonic() - start) * 1000)
    return {
        "flagged": flagged,
        "drained": drained,
        "elapsed_ms": elapsed_ms,
    }


PROJECT_AUDIT_TABLE = "morpheuswire_project_audit_log"


def _request_audit_meta(request: Any) -> dict[str, str]:
    """Best-effort actor metadata from a FastAPI Request (tests pass stubs)."""
    headers = getattr(request, "headers", None)
    client = getattr(request, "client", None)
    return {
        "user_agent": str(headers.get("user-agent") or "")[:300] if headers else "",
        "client_ip": str(getattr(client, "host", "") or "") if client else "",
    }


async def cascade_delete_project_state(
    owner_user_id: str,
    project_id: str,
    project_dir: Path | None,
    *,
    deps: GatewayBridgeProjectDependencies,
    audit: dict[str, Any] | None = None,
    skip_audit: bool = False,
    skip_user_row: bool = False,
    cancel_timeout_seconds: float = 15.0,
) -> dict[str, Any]:
    """Wipe project state across jobs, storage, local disk, and SQL rows."""
    result: dict[str, Any] = {
        "project_id": project_id,
        "owner_user_id": owner_user_id,
        "rows_cleared": {},
        "storage_objects_cleared": {},
        "local_dir_removed": False,
        "jobs_cancelled": {},
        "backend_stopped": False,
        "user_projects_deleted": False,
    }

    # Tombstone BEFORE any destruction, and abort if it cannot be written.
    # A deletion with no durable record is how interknotted_trailer_* and
    # _v2_* vanished live 2026-07-28/29 with nothing but a rotated log line
    # to show for it. gateway_log rotates; this row does not. Blocking is
    # deliberate: an unauditable delete does not run.
    audit = audit or {}
    if not skip_audit:
        try:
            await deps.supabase_rest_write(
                "POST",
                PROJECT_AUDIT_TABLE,
                body={
                    "action": "project_deleted",
                    "project_id": project_id,
                    "project_name": str(audit.get("project_name") or ""),
                    "actor_user_id": str(audit.get("actor_user_id") or owner_user_id or ""),
                    "actor_email": str(audit.get("actor_email") or ""),
                    "source": str(audit.get("source") or "unspecified"),
                    "user_agent": str(audit.get("user_agent") or ""),
                    "client_ip": str(audit.get("client_ip") or ""),
                },
                prefer="return=minimal",
            )
        except Exception as exc:
            deps.gateway_log(
                logging.ERROR,
                "project_delete_audit_failed",
                owner_user_id=owner_user_id,
                project_id=project_id,
                error=str(exc)[:300],
            )
            raise HTTPException(
                status_code=503,
                detail="Deletion aborted: the audit record could not be written.",
            ) from exc

    result["jobs_cancelled"] = await cancel_and_drain_project_jobs(
        project_id,
        timeout_seconds=cancel_timeout_seconds,
        deps=deps,
    )

    try:
        await deps.runtime_stop_project(project_id)
        result["backend_stopped"] = True
    except Exception as exc:
        deps.gateway_log(
            logging.WARNING,
            "delete_project_backend_stop_failed",
            project_id=project_id,
            error=str(exc)[:200],
        )

    if project_dir is not None and project_dir.exists() and project_dir.is_dir():
        shutil.rmtree(project_dir, ignore_errors=True)
        result["local_dir_removed"] = True

    if deps.media_mirror.is_available():
        client = deps.get_http_client()
        storage_prefixes = [f"{project_id}/"]
        if owner_user_id:
            storage_prefixes.insert(0, f"{owner_user_id}/{project_id}/")
        for bucket in ("user-media", "project-assets"):
            for prefix in storage_prefixes:
                try:
                    keys = await _list_storage_object_keys(
                        client,
                        deps=deps,
                        bucket=bucket,
                        root_prefix=prefix,
                    )
                except Exception as exc:
                    deps.gateway_log(
                        logging.WARNING,
                        "delete_project_storage_list_failed",
                        owner_user_id=owner_user_id,
                        project_id=project_id,
                        bucket=bucket,
                        prefix=prefix,
                        error=str(exc)[:300],
                    )
                    continue

                if not keys:
                    continue

                deleted = 0
                for chunk_start in range(0, len(keys), 200):
                    chunk = keys[chunk_start : chunk_start + 200]
                    try:
                        del_resp = await client.request(
                            "DELETE",
                            f"{deps.supabase_url}/storage/v1/object/{bucket}",
                            headers=_storage_headers(deps),
                            json={"prefixes": chunk},
                            timeout=30.0,
                        )
                        if del_resp.status_code < 400:
                            deleted += len(chunk)
                    except Exception as exc:
                        deps.gateway_log(
                            logging.WARNING,
                            "delete_project_storage_chunk_failed",
                            owner_user_id=owner_user_id,
                            project_id=project_id,
                            bucket=bucket,
                            chunk_size=len(chunk),
                            error=str(exc)[:300],
                        )
                result["storage_objects_cleared"].setdefault(bucket, 0)
                result["storage_objects_cleared"][bucket] += deleted

    tables_to_clear = [
        ("morpheuswire_pipeline_events", "project_id"),
        ("morpheuswire_pipeline_jobs", "project_id"),
        ("morpheuswire_project_graph_ops", "project_id"),
        ("morpheuswire_project_graph_snapshots", "project_id"),
        ("morpheuswire_project_exports", "project_id"),
        ("morpheuswire_project_memberships", "project_id"),
        ("morpheuswire_project_share_links", "project_id"),
        ("morpheuswire_project_assets", "project_id"),
        ("morpheuswire_projects", "id"),
    ]
    for table, key_col in tables_to_clear:
        try:
            rows = await deps.supabase_rest_write(
                "DELETE",
                table,
                params={f"{key_col}": f"eq.{project_id}"},
                prefer="return=representation",
            )
            result["rows_cleared"][table] = len(rows) if isinstance(rows, list) else 0
        except HTTPException as exc:
            if exc.status_code == 404:
                result["rows_cleared"][table] = 0
            else:
                deps.gateway_log(
                    logging.WARNING,
                    "delete_project_table_failed",
                    owner_user_id=owner_user_id,
                    project_id=project_id,
                    table=table,
                    error=str(exc.detail)[:300],
                )
                result["rows_cleared"][table] = None

    if owner_user_id and not skip_user_row:
        await deps.delete_user_project_row(owner_user_id, project_id)
        result["user_projects_deleted"] = True

    deps.gateway_log(
        logging.INFO,
        "project_deleted",
        owner_user_id=owner_user_id,
        project_id=project_id,
        rows_cleared=result["rows_cleared"],
        storage_objects_cleared=result["storage_objects_cleared"],
    )
    return result


async def hide_project_listing(
    owner_user_id: str,
    project_id: str,
    *,
    deps: GatewayBridgeProjectDependencies,
    audit: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Take the card out of the directory now; the cascade can finish later.

    The listing is ``user_projects``. Once that row is gone the next page
    fetch has a hole to refill, and the operator is not sitting on a
    multi-act storage wipe. Audit still happens first — an unauditable
    hide does not run. Jobs are flagged but not drained here.
    """
    audit = audit or {}
    try:
        await deps.supabase_rest_write(
            "POST",
            PROJECT_AUDIT_TABLE,
            body={
                "action": "project_deleted",
                "project_id": project_id,
                "project_name": str(audit.get("project_name") or ""),
                "actor_user_id": str(audit.get("actor_user_id") or owner_user_id or ""),
                "actor_email": str(audit.get("actor_email") or ""),
                "source": str(audit.get("source") or "unspecified"),
                "user_agent": str(audit.get("user_agent") or ""),
                "client_ip": str(audit.get("client_ip") or ""),
            },
            prefer="return=minimal",
        )
    except Exception as exc:
        deps.gateway_log(
            logging.ERROR,
            "project_delete_audit_failed",
            owner_user_id=owner_user_id,
            project_id=project_id,
            error=str(exc)[:300],
        )
        raise HTTPException(
            status_code=503,
            detail="Deletion aborted: the audit record could not be written.",
        ) from exc

    jobs_cancelled: dict[str, Any] = {}
    try:
        jobs_cancelled = await cancel_and_drain_project_jobs(
            project_id,
            timeout_seconds=0,
            deps=deps,
        )
    except Exception as exc:
        deps.gateway_log(
            logging.WARNING,
            "project_delete_cancel_jobs_failed",
            owner_user_id=owner_user_id,
            project_id=project_id,
            error=str(exc)[:300],
        )

    hidden = False
    if owner_user_id:
        await deps.delete_user_project_row(owner_user_id, project_id)
        hidden = True

    deps.gateway_log(
        logging.INFO,
        "project_hidden_for_delete",
        owner_user_id=owner_user_id,
        project_id=project_id,
        jobs_cancelled=jobs_cancelled,
    )
    return {
        "project_id": project_id,
        "hidden": hidden,
        "user_projects_deleted": hidden,
        "jobs_cancelled": jobs_cancelled,
    }


async def _purge_hidden_project(
    owner_user_id: str,
    project_id: str,
    project_dir: Path | None,
    *,
    deps: GatewayBridgeProjectDependencies,
) -> None:
    try:
        await cascade_delete_project_state(
            owner_user_id,
            project_id,
            project_dir,
            deps=deps,
            skip_audit=True,
            skip_user_row=True,
        )
    except Exception as exc:
        deps.gateway_log(
            logging.ERROR,
            "project_delete_background_purge_failed",
            owner_user_id=owner_user_id,
            project_id=project_id,
            error=str(exc)[:300],
        )


async def bridge_delete_project(
    project_id: str,
    request: Request,
    *,
    deps: GatewayBridgeProjectDependencies,
) -> dict[str, Any]:
    user = await deps.require_authenticated_user(request)
    owner_user_id = str(user.get("id") or "")
    try:
        project_dir: Path | None = await deps.resolve_authorized_project_dir(owner_user_id, project_id)
    except HTTPException as exc:
        if exc.status_code != 404:
            raise
        # resolve_authorized_project_dir raises 404 for BOTH "no user_projects
        # row exists at all" (a ghost this caller may clean up) and "the row
        # belongs to somebody else". Treating them alike let any authenticated
        # caller run the cascade against another tenant's project: every table
        # below is filtered on project_id only, the storage prefixes include a
        # bare `{project_id}/`, and the writes go out under the service-role
        # key, so RLS never sees them. The victim kept their user_projects row
        # and so kept seeing the project -- with every artifact gone.
        #
        # Prove the project is genuinely unowned before cascading.
        if not await _project_is_unowned_by_others(owner_user_id, project_id, deps=deps):
            raise HTTPException(status_code=404, detail="Project not found.")
        project_dir = None
    project_name = ""
    try:
        rows = await deps.supabase_rest_select(
            "user_projects",
            {"select": "name", "id": f"eq.{project_id}", "limit": "1"},
        )
        if rows:
            project_name = str(rows[0].get("name") or "")
    except Exception:
        pass
    audit = {
        "actor_user_id": owner_user_id,
        "actor_email": str(user.get("email") or ""),
        "project_name": project_name,
        "source": "bridge_delete",
        **_request_audit_meta(request),
    }
    # Hide first so the directory can refill this page. Multi-act projects
    # used to sit on this request for the whole storage/SQL cascade — the
    # proxy timed out, the card came back, and the operator was stuck.
    hidden = await hide_project_listing(
        owner_user_id,
        project_id,
        deps=deps,
        audit=audit,
    )
    accepted = {
        "deleted": project_id,
        "accepted": True,
        "hidden": True,
        "user_projects_deleted": True,
    }
    if deps.run_directory_jobs_inline:
        purged = await cascade_delete_project_state(
            owner_user_id,
            project_id,
            project_dir,
            deps=deps,
            skip_audit=True,
            skip_user_row=True,
        )
        return {
            **hidden,
            **purged,
            **accepted,
        }
    deps.schedule_background(
        _purge_hidden_project(
            owner_user_id,
            project_id,
            project_dir,
            deps=deps,
        )
    )
    return {
        **accepted,
        "jobs_cancelled": hidden.get("jobs_cancelled") or {},
    }


async def _project_is_unowned_by_others(
    owner_user_id: str,
    project_id: str,
    *,
    deps: GatewayBridgeProjectDependencies,
) -> bool:
    """True only when no other account owns ``project_id``.

    Fails CLOSED: any lookup error returns False, because the cost of a wrong
    "yes" is another tenant's project being destroyed irreversibly, while the
    cost of a wrong "no" is a ghost row surviving until the super-admin sweep.
    """
    if not project_id:
        return False
    for table, owner_column in (
        ("user_projects", "owner_user_id"),
        ("morpheuswire_projects", "owner_user_id"),
    ):
        try:
            rows = await deps.supabase_rest_select(
                table,
                {
                    "select": f"id,{owner_column}",
                    "id": f"eq.{project_id}",
                    "limit": "50",
                },
            )
        except Exception as exc:
            deps.gateway_log(
                logging.WARNING,
                "delete_project_ownership_probe_failed",
                owner_user_id=owner_user_id,
                project_id=project_id,
                table=table,
                error=str(exc)[:200],
            )
            return False
        for row in rows or []:
            row_owner = str((row or {}).get(owner_column) or "").strip()
            if row_owner and row_owner != owner_user_id:
                deps.gateway_log(
                    logging.WARNING,
                    "delete_project_cross_tenant_blocked",
                    owner_user_id=owner_user_id,
                    project_id=project_id,
                    table=table,
                )
                return False
    return True


async def bridge_cleanup_orphan_projects(
    request: Request,
    *,
    deps: GatewayBridgeProjectDependencies,
) -> dict[str, Any]:
    """Super-admin-only sweep for rows whose project_id has no user_projects row."""
    user = await deps.require_authenticated_user(request)
    email = deps.normalize_email(str(user.get("email") or ""))
    if email not in deps.super_admin_emails:
        raise HTTPException(status_code=403, detail="Super-admin only.")

    live_rows = await deps.supabase_rest_select(
        "user_projects",
        {"select": "id"},
    )
    live_ids = {row["id"] for row in live_rows if row.get("id")}

    orphan_ids: set[str] = set()
    for table, key_col in [
        ("morpheuswire_projects", "id"),
        ("morpheuswire_project_assets", "project_id"),
        ("morpheuswire_project_graph_snapshots", "project_id"),
        ("morpheuswire_project_graph_ops", "project_id"),
        ("morpheuswire_pipeline_jobs", "project_id"),
        ("morpheuswire_pipeline_events", "project_id"),
        ("morpheuswire_project_exports", "project_id"),
        ("morpheuswire_project_memberships", "project_id"),
        ("morpheuswire_project_share_links", "project_id"),
    ]:
        try:
            rows = await deps.supabase_rest_select(
                table,
                {"select": key_col, "limit": "5000"},
            )
        except HTTPException:
            continue
        for row in rows:
            pid = row.get(key_col)
            if pid and pid not in live_ids:
                orphan_ids.add(pid)

    report: list[dict[str, Any]] = []
    for pid in sorted(orphan_ids):
        cleared = await cascade_delete_project_state(
            owner_user_id="",
            project_id=pid,
            project_dir=None,
            deps=deps,
            audit={
                "actor_user_id": str(user.get("id") or ""),
                "actor_email": email,
                "source": "orphan_sweep",
                **_request_audit_meta(request),
            },
        )
        report.append(cleared)
    return {"orphan_count": len(orphan_ids), "cleared": report}


def register_gateway_bridge_project_routes(
    app: FastAPI,
    deps_factory: Callable[[], GatewayBridgeProjectDependencies],
) -> None:
    @app.get("/bridge/projects")
    async def bridge_list_projects_route(
        request: Request,
        limit: int = 20,
        offset: int = 0,
        hydrate: bool = False,
        sort: str = "updated",
        q: str | None = None,
        project_id: str | None = Query(None, alias="id"),
    ) -> dict[str, Any]:
        return await bridge_list_projects(
            request,
            limit=limit,
            offset=offset,
            hydrate=hydrate,
            sort=sort,
            q=q,
            project_id=project_id,
            deps=deps_factory(),
        )

    @app.post("/bridge/projects")
    async def bridge_create_project_route(
        payload: BridgeCreateProjectRequest,
        request: Request,
    ) -> dict[str, Any]:
        return await bridge_create_project(payload, request, deps=deps_factory())

    @app.patch("/bridge/projects/{project_id}")
    async def bridge_update_project_route(project_id: str, request: Request) -> dict[str, Any]:
        return await bridge_update_project(project_id, request, deps=deps_factory())

    @app.get("/bridge/projects/{project_id}/commands/{command_id}")
    async def bridge_get_project_command_route(
        project_id: str, command_id: str, request: Request,
    ) -> dict[str, Any]:
        from web.routes.project_metadata import get_project_command

        return await get_project_command(project_id, command_id, request, deps=deps_factory())

    @app.get("/bridge/projects/{project_id}/notify")
    async def bridge_get_project_notify_route(project_id: str, request: Request) -> dict[str, Any]:
        return await bridge_get_project_notify(project_id, request, deps=deps_factory())

    @app.patch("/bridge/projects/{project_id}/notify")
    async def bridge_set_project_notify_route(project_id: str, request: Request) -> dict[str, Any]:
        return await bridge_set_project_notify(project_id, request, deps=deps_factory())

    @app.post("/bridge/projects/{project_id}/select")
    async def bridge_select_project_route(project_id: str, request: Request) -> dict[str, Any]:
        return await bridge_select_project(project_id, request, deps=deps_factory())

    @app.get("/bridge/projects/{project_id}/workspace")
    async def bridge_project_workspace_route(project_id: str, request: Request) -> dict[str, Any]:
        return await bridge_project_workspace(project_id, request, deps=deps_factory())

    @app.delete("/bridge/projects/{project_id}")
    async def bridge_delete_project_route(project_id: str, request: Request) -> JSONResponse:
        result = await bridge_delete_project(project_id, request, deps=deps_factory())
        return JSONResponse(status_code=202, content=result)

    @app.post("/bridge/projects/cleanup-orphans")
    async def bridge_cleanup_orphan_projects_route(request: Request) -> dict[str, Any]:
        return await bridge_cleanup_orphan_projects(request, deps=deps_factory())
