from __future__ import annotations

import asyncio
import logging
import os
import re
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException

from persistence.worker_origin import (
    DEPLOY_WORKER_ORIGIN_ALIASES,
    PROD_WORKER_ORIGIN,
    PROD_WORKER_ORIGIN_ALIASES,
    queue_job_matches_worker_origin,
    queue_job_worker_origin,
    resolve_worker_origin,
)
from web.sidecar_pipeline_jobs import (
    is_style_maintenance_operation,
    target_phase_is_user_stoppable,
)

# Re-exported for existing imports / monkeypatches.
__all_origin_exports__ = (
    "DEPLOY_WORKER_ORIGIN_ALIASES",
    "PROD_WORKER_ORIGIN",
    "PROD_WORKER_ORIGIN_ALIASES",
    "queue_job_matches_worker_origin",
    "queue_job_worker_origin",
    "resolve_worker_origin",
)

WORKER_HEALTH_TABLE = "worker_health_signals"

# Global queue snapshot cache.
#
# The running/queued reads below are UNSCOPED full-table scans (no project_id
# filter) used only to compute queue positions, and worker capacity is a
# process-wide number whose source rows are themselves considered fresh for 90s
# (MORPHEUSWIRE_WORKER_HEALTH_STALE_SECONDS). Every websocket client and every
# /workers or /workspace poll re-issued all three, so N clients multiplied
# identical global reads N-fold. Measured live on railway-dev 2026-07-24:
# 8-14 pipeline_jobs reads/sec for two projects, which exhausted the Supabase
# connection pool and took the whole web pod down.
#
# One short TTL plus single-flight coalescing makes this O(1) per TTL window
# per process regardless of client count. Queue position is advisory display
# data, so a few seconds of staleness is not user-visible.
_QUEUE_SNAPSHOT_TTL_SECONDS = 3.0
_queue_snapshot_lock: asyncio.Lock | None = None
_queue_snapshot_value: tuple[list[dict[str, Any]], list[dict[str, Any]], int] | None = None
_queue_snapshot_expires_at: float = 0.0


def _get_queue_snapshot_lock() -> asyncio.Lock:
    # Created lazily so the lock binds to the running loop, not import time.
    global _queue_snapshot_lock
    if _queue_snapshot_lock is None:
        _queue_snapshot_lock = asyncio.Lock()
    return _queue_snapshot_lock


def reset_queue_snapshot_cache() -> None:
    """Drop the cached global queue snapshot (tests and explicit invalidation)."""
    global _queue_snapshot_value, _queue_snapshot_expires_at
    _queue_snapshot_value = None
    _queue_snapshot_expires_at = 0.0


@dataclass(frozen=True)
class ProjectWorkerPayloadDependencies:
    local_project_workers_payload: Callable[[], list[dict[str, Any]]]
    queue_execution_enabled: Callable[[], bool]
    get_pipeline_jobs_persistence: Callable[[], Any]
    queue_job_matches_current_worker_origin: Callable[[dict[str, Any]], bool]
    current_worker_queue_capacity: Callable[[Any], Awaitable[int]]
    supabase_job_to_worker_payload: Callable[..., dict[str, Any]]
    log_exception: Callable[..., None]
    pipeline_jobs_table: str


def service_build_revision() -> str:
    """The revision web stamps onto dispatch_revision.

    Delegates to the worker's own resolver so both sides of the queue can never
    disagree. This used to be a separate implementation that took the first
    non-empty env var, truncated to 12 and stamped it verbatim -- no SHA
    validation, no lowercasing -- while the worker validated against
    ^[0-9a-fA-F]{7,40}$ and fell back to "dev".

    Two ways that diverged, both of which strand jobs:

    * A non-SHA value (a Railway deployment ID is the obvious one) got stamped
      by web as a CONCRETE revision while the worker reported "dev". Every
      branch of claim_morpheuswire_pipeline_job requires
      `normalized_worker_revision <> 'dev'` before it will match a concrete
      row revision -- strict_queued, stale_queued_revision AND stale_running --
      so the row becomes permanently unclaimable and no rescue branch can ever
      fire. The Python-side check would have accepted it; the block is purely
      in SQL, so the symptom is silence, not a release event.
    * An uppercase-hex SHA stamped uppercase by web and lowercased by the
      worker missed on equality, costing the 10-minute stale_queued_revision
      rescue on every job.

    One resolver removes the whole class.
    """
    from persistence.pipeline_jobs import service_build_revision as _resolve

    return _resolve()


def positive_int_env(*names: str, default: int) -> int:
    for name in names:
        raw = str(os.getenv(name) or "").strip()
        if not raw:
            continue
        try:
            value = int(raw)
        except ValueError:
            continue
        if value > 0:
            return value
    return default


def configured_worker_queue_capacity() -> int:
    return positive_int_env(
        "MORPHEUSWIRE_QUEUE_VISIBLE_WORKER_SLOTS",
        "MORPHEUSWIRE_WORKER_MAX_CONCURRENT_JOBS",
        "MORPHEUSWIRE_QUEUE_VISIBLE_WORKER_SLOTS",
        "MORPHEUSWIRE_WORKER_MAX_CONCURRENT_JOBS",
        default=4,
    )


async def current_worker_queue_capacity(
    persistence: Any,
    *,
    log_exception: Callable[..., None],
) -> int:
    configured = configured_worker_queue_capacity()
    stale_seconds = positive_int_env(
        "MORPHEUSWIRE_WORKER_HEALTH_STALE_SECONDS",
        "MORPHEUSWIRE_WORKER_HEALTH_STALE_SECONDS",
        default=90,
    )
    threshold = (datetime.now(timezone.utc) - timedelta(seconds=stale_seconds)).isoformat()
    try:
        rows = await persistence.select_rows(
            WORKER_HEALTH_TABLE,
            columns="worker_name,concurrency_level,updated_at",
            filters={
                "service_name": "eq.worker",
                "updated_at": f"gte.{threshold}",
                "limit": "100",
            },
        )
    except Exception as exc:  # noqa: BLE001
        log_exception(
            "SupabasePersistence",
            "worker_capacity_lookup_failed",
            exc,
            level=logging.WARNING,
        )
        return configured
    capacity = 0
    for row in rows:
        try:
            capacity += max(1, int(row.get("concurrency_level") or 0))
        except (TypeError, ValueError):
            continue
    return capacity if capacity > 0 else configured


def compute_queue_positions(
    running_rows: list[dict[str, Any]],
    queued_rows: list[dict[str, Any]],
    *,
    worker_capacity: int,
) -> dict[str, int]:
    running_count = len(running_rows)
    available_slots = max(int(worker_capacity or 1) - running_count, 0)
    queue_positions: dict[str, int] = {}
    for idx, queued_row in enumerate(queued_rows):
        row_id = str(queued_row.get("id") or "")
        if not row_id:
            continue
        queue_positions[row_id] = 0 if idx < available_slots else idx - available_slots + 1
    return queue_positions


def _parse_queue_row_timestamp(value: Any) -> datetime | None:
    if isinstance(value, datetime):
        parsed = value
    elif isinstance(value, str) and value.strip():
        try:
            parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    else:
        return None

    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _queue_row_status_time(row: dict[str, Any]) -> datetime | None:
    timestamps = [
        parsed
        for key in (
            "completed_at",
            "completedAt",
            "updated_at",
            "updatedAt",
            "created_at",
            "createdAt",
        )
        if (parsed := _parse_queue_row_timestamp(row.get(key))) is not None
    ]
    return max(timestamps) if timestamps else None


def _queue_row_target_phase(row: dict[str, Any]) -> int:
    try:
        return int(row.get("target_phase") or row.get("targetPhase") or 0)
    except (TypeError, ValueError):
        return 0


def _queue_row_operation(row: dict[str, Any]) -> str:
    payload = row.get("payload") if isinstance(row.get("payload"), dict) else {}
    return str(
        row.get("job_key")
        or row.get("jobKey")
        or row.get("operation")
        or payload.get("job_key")
        or payload.get("jobKey")
        or payload.get("operation")
        or ""
    ).strip()


def filter_superseded_pipeline_error_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drop older failures covered by a later same-or-higher phase completion."""
    completions: list[tuple[int, datetime]] = []
    for row in rows:
        if str(row.get("status") or "").strip().lower() != "complete":
            continue
        # A style change shares the phase-6 worker/runtime for hydration and
        # media access, but it does not prove that any earlier frame or video
        # generation failure was repaired. Treating it as a phase completion
        # hid the real failed job from Studio.
        if is_style_maintenance_operation(_queue_row_operation(row)):
            continue
        completed_at = _queue_row_status_time(row)
        if completed_at is None:
            continue
        completions.append((_queue_row_target_phase(row), completed_at))

    if not completions:
        return rows

    filtered_rows: list[dict[str, Any]] = []
    for row in rows:
        if str(row.get("status") or "").strip().lower() != "error":
            filtered_rows.append(row)
            continue

        error_phase = _queue_row_target_phase(row)
        failed_at = _queue_row_status_time(row)
        if error_phase <= 0 or failed_at is None:
            filtered_rows.append(row)
            continue

        superseded = any(
            complete_phase >= error_phase and completed_at > failed_at
            for complete_phase, completed_at in completions
        )
        if not superseded:
            filtered_rows.append(row)

    return filtered_rows


def local_project_workers_payload(
    ui_pipeline_jobs: dict[str, dict[str, Any]],
    current_project_id: str,
) -> list[dict[str, Any]]:
    workers: list[dict[str, Any]] = []
    for job in ui_pipeline_jobs.values():
        if str(job.get("projectId") or current_project_id) != current_project_id:
            continue
        attempt_started_at = str(
            job.get("phaseStartedAt") or job.get("startedAt") or ""
        ).strip() or None
        status_as_of = str(
            job.get("updatedAt")
            or job.get("finishedAt")
            or attempt_started_at
            or ""
        ).strip() or None
        workers.append(
            {
                "id": job["id"],
                "name": job["name"],
                "status": job["status"],
                "progress": job["progress"],
                "message": job["message"],
                "targetPhase": int(job.get("targetPhase") or 0),
                "activePhase": int(job.get("activePhase") or 0) or None,
                "cancellable": bool(
                    # A local job's id is its operation, and the predicate reads
                    # it — script_generation is stoppable at any phase, so
                    # omitting it reported those jobs uncancellable below 4.
                    target_phase_is_user_stoppable(
                        int(job.get("targetPhase") or 0),
                        str(job.get("id") or ""),
                    )
                    # Mirrors the queue payload: a job still waiting to start is
                    # stoppable too, and `running_cancellable_jobs` honours it.
                    and str(job.get("status") or "") in {"running", "queued"}
                ),
                "subStage": None,
                "currentActivity": None,
                "lastCompleted": None,
                "completedCount": 0,
                "failedCount": 0,
                "artifactProgress": None,
                # Local job ids are reused on retry. The attempt start is the
                # stable generation marker that lets the Studio distinguish a
                # freshly failed retry from the failure it just acknowledged.
                "phaseStartedAt": attempt_started_at,
                "statusAsOf": status_as_of,
            }
        )
    return workers


def _has_operator_wait_state(execution: dict[str, Any] | None) -> bool:
    """True only for an explicit typed wait/replan state.

    Persisted messages are diagnostics, not an API. Copy edits must not change
    whether Studio says queue, preflight, revision refresh, or project fence.
    """
    return bool(
        isinstance(execution, dict)
        and execution.get("state") in {"blocked", "replanning", "awaiting_user_gate"}
        and execution.get("reasonCode")
    )


def supabase_job_to_worker_payload(
    row: dict[str, Any],
    *,
    queue_position: int | None = None,
    default_job_name: Callable[[str, int], str],
    pipeline_job_status_from_row: Callable[[dict[str, Any] | None], dict[str, Any] | None],
    job_sub_progress: Callable[..., dict[str, Any] | None],
) -> dict[str, Any]:
    status = str(row.get("status") or "queued").strip().lower()

    if status == "running":
        worker_status = "running"
    elif status == "complete":
        worker_status = "complete"
    elif status == "cancel_requested":
        worker_status = "paused"
    elif status == "error" and bool(row.get("cancel_requested")):
        worker_status = "paused"
    elif status == "error":
        worker_status = "error"
    elif status == "queued":
        worker_status = "queued"
    else:
        worker_status = "idle"

    target_phase = int(row.get("target_phase") or 0)
    original_message = str(row.get("message") or "").strip()
    payload = row.get("payload") if isinstance(row.get("payload"), dict) else {}
    worker_name = str(row.get("worker_name") or payload.get("workerName") or "").strip() or None
    worker_origin = str(payload.get("workerOrigin") or payload.get("worker_origin") or "").strip() or None
    sub_stage = payload.get("subStage") if isinstance(payload, dict) else None
    current_activity = payload.get("currentActivity") if isinstance(payload, dict) else None
    last_completed = payload.get("lastCompleted") if isinstance(payload, dict) else None
    artifact_progress = payload.get("artifactProgress") if isinstance(payload, dict) else None
    pipeline_job_status = pipeline_job_status_from_row(row)
    execution = (
        pipeline_job_status.get("execution")
        if isinstance(pipeline_job_status, dict)
        and isinstance(pipeline_job_status.get("execution"), dict)
        else None
    )

    if worker_status == "queued":
        progress_value = 0
        sub_stage = None
        current_activity = None
        last_completed = None
        # Prefer operator wait reasons written by the worker (stale revision
        # pin, sidecar preflight, next_eligible backoff) over generic
        # "slot available" copy — that string was the main live-incident
        # UX lie when claims thrash or preflight stalls.
        if _has_operator_wait_state(execution):
            message = str(execution.get("displayMessage") or "Waiting to continue.")
        elif queue_position is not None and queue_position <= 0:
            message = "Starting shortly — a worker slot is available"
        elif queue_position is None or queue_position == 1:
            message = "Waiting in queue — next up when a worker slot frees up"
        else:
            ahead = queue_position - 1
            message = (
                f"Waiting in queue — {ahead} job"
                f"{'s' if ahead != 1 else ''} ahead"
            )
    elif execution and execution.get("state") in {
        "awaiting_user_gate",
        "replanning",
        "blocked",
        "failed",
        "paused",
    }:
        progress_value = int(row.get("progress") or 0)
        message = str(execution.get("displayMessage") or "Waiting to continue.")
    elif status == "cancel_requested":
        progress_value = int(row.get("progress") or 0)
        message = "Stopping generation..."
    else:
        progress_value = int(row.get("progress") or 0)
        message = original_message

    try:
        if status in {"running", "idle"}:
            sub_progress = job_sub_progress(
                target_phase,
                pipeline_job_status=pipeline_job_status,
            )
        elif status == "error":
            sub_progress = job_sub_progress(
                target_phase,
                pipeline_job_status=pipeline_job_status,
            )
        else:
            sub_progress = None
    except Exception:
        sub_progress = None
    if (
        status == "error"
        and isinstance(sub_progress, dict)
        and isinstance(execution, dict)
        and execution.get("displayMessage")
    ):
        # Durable exception prose remains available to operator diagnostics;
        # the member-facing worker DTO carries the typed safe copy.
        sub_progress = {
            **sub_progress,
            "lastFailureMessage": str(execution["displayMessage"]),
        }

    phase_started_at_raw = payload.get("phaseStartedAt") if isinstance(payload, dict) else None
    eta_seconds: int | None = None
    if (
        sub_progress
        and isinstance(phase_started_at_raw, str)
        and status == "running"
        and int(sub_progress.get("done") or 0) > 0
        and int(sub_progress.get("expected") or 0) > int(sub_progress.get("done") or 0)
    ):
        try:
            started = datetime.fromisoformat(phase_started_at_raw.replace("Z", "+00:00"))
            elapsed_s = (datetime.now(timezone.utc) - started).total_seconds()
            if elapsed_s >= 1.0:
                done = int(sub_progress["done"])
                expected = int(sub_progress["expected"])
                rate_per_s = done / elapsed_s
                if rate_per_s > 0:
                    remaining = expected - done
                    eta_seconds = int(round(remaining / rate_per_s))
                    if eta_seconds > 3 * 3600:
                        eta_seconds = None
        except Exception:
            eta_seconds = None

    # The worker persists a redacted, capped stderr tail on exactly one
    # condition: `_classify_failure_cause` returned `unknown`, meaning no known
    # marker matched and a human has to read the text. Until now nothing served
    # it, so the artifact written for humans was reachable only by querying
    # `morpheuswire_pipeline_jobs` with the service role. The live Sinatra film
    # spent a long diagnosis on "This step stopped before it finished." while
    # the row already held `missing complete clips: <10 ids>`.
    #
    # Safe to surface because it is not raw output: `_failure_excerpt` runs it
    # through `_redact_secrets` and truncates it before it is ever stored. The
    # typed `displayMessage` stays the member-facing copy; this is the operator
    # detail behind it, and it is absent unless the job actually failed unknown.
    failure_cause = ""
    failure_excerpt = ""
    if worker_status == "error" and isinstance(payload, dict):
        failure_cause = str(payload.get("failure_cause") or "").strip()
        failure_excerpt = str(payload.get("stderr_excerpt") or "").strip()

    revisions = execution.get("revisions") if isinstance(execution, dict) else {}
    retry_targets = payload.get("retryTargets") or payload.get("retry_targets")
    target_media_style = str(
        payload.get("target_media_style")
        or payload.get("targetMediaStyle")
        or ""
    ).strip()
    if not re.fullmatch(r"[a-z0-9][a-z0-9_.-]{0,63}", target_media_style):
        target_media_style = ""
    return {
        "id": str(row.get("job_key") or row.get("id") or ""),
        "name": default_job_name(str(row.get("job_key") or "job"), target_phase),
        "status": worker_status,
        "progress": progress_value,
        "message": message,
        "targetPhase": target_phase,
        "activePhase": int(row.get("active_phase") or 0) or None,
        # Same predicate the cancel route uses. Inlining the phase rule here is
        # how the button came to be offered for a phase the route then skipped.
        #
        # `queued` counts. Both cancel routes have always accepted a queued row
        # -- /workers/{id}/cancel gates on `status in {queued, running}` and the
        # project-wide route walks every active job -- but this flag said
        # `running` only, so the button was hidden for a job still waiting on a
        # worker. Queue waits are routinely the longest part of a generation
        # run, and cancelling there is the cheapest moment to do it: the
        # unclaimed path in cancel_queue_job parks the row terminally without
        # any worker ever spending on it.
        "cancellable": bool(
            status in {"running", "queued"}
            and target_phase_is_user_stoppable(
                target_phase, str(row.get("job_key") or "")
            )
            and not bool(row.get("cancel_requested"))
        ),
        "subStage": sub_stage if isinstance(sub_stage, dict) else None,
        "currentActivity": current_activity if isinstance(current_activity, dict) else None,
        "lastCompleted": last_completed if isinstance(last_completed, dict) else None,
        "completedCount": int(payload.get("completedCount") or 0) if isinstance(payload, dict) else 0,
        "failedCount": int(payload.get("failedCount") or 0) if isinstance(payload, dict) else 0,
        "artifactProgress": artifact_progress if isinstance(artifact_progress, dict) else None,
        "phaseStartedAt": phase_started_at_raw,
        "subProgress": sub_progress,
        "etaSeconds": eta_seconds,
        "statusAsOf": str(
            row.get("updated_at")
            or row.get("updatedAt")
            or row.get("created_at")
            or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        ),
        "queuePosition": queue_position,
        "workerName": worker_name,
        "workerOrigin": worker_origin,
        "waitReason": execution.get("reasonCode") if execution else None,
        "failureCause": failure_cause or None,
        "failureOwner": execution.get("failureOwner") if execution else None,
        "failureExcerpt": failure_excerpt or None,
        "execution": execution,
        "expectedAuthoringRevision": (
            revisions.get("expected") if isinstance(revisions, dict) else None
        ),
        "retryTargetsRevision": (
            revisions.get("retryScope") if isinstance(revisions, dict) else None
        ),
        "currentAuthoringRevision": (
            revisions.get("current") if isinstance(revisions, dict) else None
        ),
        "revisionState": execution.get("revisionState") if execution else None,
        "replanRequired": bool(execution.get("replanRequired")) if execution else False,
        "resolutionAction": execution.get("resolutionAction") if execution else None,
        "blockedByJobKey": (
            (execution.get("fence") or {}).get("blockedByJobKey")
            if execution and isinstance(execution.get("fence"), dict)
            else None
        ),
        "projectFenceExpiresAt": (
            (execution.get("fence") or {}).get("expiresAt")
            if execution and isinstance(execution.get("fence"), dict)
            else None
        ),
        # Intent only. Never project the mutation journal/id or project-fence
        # token; Studio needs the target to reattach pending UX after refresh.
        "targetMediaStyle": target_media_style or None,
        "retryTargets": (
            [str(item) for item in retry_targets if str(item).strip()]
            if isinstance(retry_targets, list)
            else None
        ),
    }


async def _global_queue_snapshot(
    persistence: Any,
    deps: ProjectWorkerPayloadDependencies,
    *,
    project_id: str,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], int]:
    """Origin-filtered running/queued rows + worker capacity, cached process-wide.

    These three reads are project-independent, so they are fetched at most once
    per `_QUEUE_SNAPSHOT_TTL_SECONDS` no matter how many websocket clients or
    poll loops ask. The lock also gives single-flight behaviour: concurrent
    callers arriving on a cold cache await one fetch instead of stampeding.
    """
    global _queue_snapshot_value, _queue_snapshot_expires_at

    now = time.monotonic()
    cached = _queue_snapshot_value
    if cached is not None and now < _queue_snapshot_expires_at:
        return cached

    async with _get_queue_snapshot_lock():
        # Re-check: a concurrent caller may have refreshed while we waited.
        now = time.monotonic()
        cached = _queue_snapshot_value
        if cached is not None and now < _queue_snapshot_expires_at:
            return cached

        try:
            running_rows = await persistence.select_rows(
                deps.pipeline_jobs_table,
                filters={
                    "status": "eq.running",
                    "select": "id,created_at,payload",
                    "order": "created_at.asc",
                    "limit": "200",
                },
            )
            queued_rows = await persistence.select_rows(
                deps.pipeline_jobs_table,
                filters={
                    "status": "eq.queued",
                    "select": "id,created_at,payload",
                    "order": "created_at.asc",
                    "limit": "500",
                },
            )
        except Exception as exc:  # noqa: BLE001
            deps.log_exception(
                "SupabasePersistence",
                "queue_position_lookup_failed",
                exc,
                level=logging.WARNING,
                project_id=project_id,
            )
            # Do NOT cache a failure: queue position degrades to unknown for
            # this call, and the next caller retries. Caching [] here would
            # pin every client to "no queue" for the whole TTL.
            return [], [], await deps.current_worker_queue_capacity(persistence)

        running_rows = [
            row for row in running_rows if deps.queue_job_matches_current_worker_origin(row)
        ]
        queued_rows = [
            row for row in queued_rows if deps.queue_job_matches_current_worker_origin(row)
        ]
        worker_capacity = await deps.current_worker_queue_capacity(persistence)

        _queue_snapshot_value = (running_rows, queued_rows, worker_capacity)
        _queue_snapshot_expires_at = time.monotonic() + _QUEUE_SNAPSHOT_TTL_SECONDS
        return _queue_snapshot_value


async def project_workers_payload_async(
    project_id: str,
    *,
    deps: ProjectWorkerPayloadDependencies,
) -> list[dict[str, Any]]:
    # Local worker state is read from the project's job files on disk; keep
    # that off the gateway loop like every other per-tick disk read.
    local_workers = await asyncio.to_thread(deps.local_project_workers_payload)
    queue_execution_enabled = deps.queue_execution_enabled()
    if not queue_execution_enabled and local_workers:
        return local_workers

    persistence = deps.get_pipeline_jobs_persistence()
    if persistence is None:
        if not queue_execution_enabled:
            return local_workers
        raise HTTPException(
            status_code=503,
            detail="Pipeline queue is not configured; worker status is unavailable.",
        )

    try:
        rows = await persistence.list_pipeline_jobs(project_id, include_terminal=True)
    except Exception as exc:
        deps.log_exception(
            "SupabasePersistence",
            "worker_list_failed",
            exc,
            level=logging.WARNING,
            project_id=project_id,
        )
        if not queue_execution_enabled:
            return local_workers
        raise HTTPException(
            status_code=503,
            detail="Pipeline queue status is temporarily unavailable.",
        ) from exc
    # Origin isolates who may claim active work; it must not hide terminal
    # truth from another runtime. A local sidecar opening a project whose last
    # attempt failed on Railway still needs that error row, otherwise its WS
    # worker snapshot becomes empty and overwrites the gateway's correct failed
    # state with a synthetic "still generating" status fallback.
    rows = [
        row
        for row in rows
        if str(row.get("status") or "").strip().lower()
        in {"complete", "completed", "success", "succeeded", "error", "failed", "cancel_requested", "cancelled"}
        or deps.queue_job_matches_current_worker_origin(row)
    ]
    rows = filter_superseded_pipeline_error_rows(rows)

    if not queue_execution_enabled:
        # Explicit local-subprocess mode keeps live jobs in process memory.
        # A sidecar restart necessarily clears that dictionary, but the
        # terminal rows opportunistically mirrored to Supabase are still the
        # durable truth. Returning those rows prevents the frontend from
        # synthesizing a fake running worker from user_projects.status after a
        # real failure. Never project queued/running rows in this fallback:
        # without a matching in-memory local job we cannot prove that a local
        # subprocess is still attached.
        terminal_rows = [
            row
            for row in rows
            if str(row.get("status") or "").strip().lower()
            in {"complete", "error", "cancel_requested"}
        ]
        return [
            deps.supabase_job_to_worker_payload(row, queue_position=None)
            for row in terminal_rows
        ]

    running_rows, queued_rows, worker_capacity = await _global_queue_snapshot(
        persistence, deps, project_id=project_id
    )
    queue_positions = compute_queue_positions(
        running_rows,
        queued_rows,
        worker_capacity=worker_capacity,
    )

    workers = [
        deps.supabase_job_to_worker_payload(
            row,
            queue_position=queue_positions.get(str(row.get("id") or "")),
        )
        for row in rows
    ]
    if not local_workers:
        return workers

    seen_ids = {str(worker.get("id") or "") for worker in workers}
    for worker in local_workers:
        worker_id = str(worker.get("id") or "")
        if worker_id and worker_id not in seen_ids:
            workers.append(worker)
    return workers
