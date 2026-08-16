"""Queue-backed pipeline job helpers for the sidecar app."""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from web import sidecar_pipeline_jobs


def queue_job_stop_phase_and_approvals(job: dict[str, Any]) -> tuple[int, tuple[str, ...]] | None:
    target_phase = int(job.get("target_phase") or 0)
    return sidecar_pipeline_jobs.stop_phase_and_approvals_for_target_phase(
        target_phase,
        str(job.get("job_key") or ""),
    )


def queue_job_is_unclaimed(job: dict[str, Any]) -> bool:
    """Return whether a row is still parked in the queue with no owning worker.

    The claim RPC flips `status` to `running` and stamps `claimed_by` /
    `worker_name` in the same statement, so `status='queued'` alone is proof
    that no subprocess is live for the row. `worker_name` / `claimed_by` are
    NOT cleared on every path back to `queued` (a requeue can leave the prior
    claimant stamped), so gating on them would send those rows down the
    `cancel_requested` path with no worker to drain them — the exact wedge
    this helper exists to avoid.
    """
    return str(job.get("status") or "").strip().lower() == "queued"


def queue_job_is_user_paused(job: dict[str, Any] | None) -> bool:
    """Whether a row is parked because a user pressed Stop.

    A cancel lands in one of two shapes, and both mean "the user does not want
    this running":

    1. ``status='cancel_requested'`` — in flight. The owning worker has not yet
       observed the flag and written its terminal row.
    2. ``status='error'`` + ``cancel_requested=True`` — finalized, by the
       worker's drain, its pre-spawn check, or the unclaimed-cancel path in
       :func:`cancel_queue_job`.

    Only shape 2 was ever recognised anywhere, by :func:`failed_queue_job`'s
    ``status == 'error'`` test — and that was an accident of the shape, not an
    intent to honour the pause. Shape 1 was invisible to every scheduler guard:
    ``active_queue_jobs`` filters ``status in (queued, running)`` and
    ``failed_queue_job`` demands exactly ``error``. So in the seconds between
    the Stop and the worker's next 2s poll, catch-up saw a project with no
    active job, no failed job, and an unmet phase gate — and re-queued the very
    phase being cancelled, stamping ``cancel_requested=False`` over the request
    before the worker could read it.

    ``mark_pipeline_invalidation`` made that certain rather than merely likely:
    stopping phase 5 or 6 rewinds the phase and retracts its approval, which is
    exactly the state that makes ``_next_pipeline_target`` name it again. Stop
    re-armed the thing it stopped, and the Studio's own post-Stop workspace
    refresh was usually the poll that did it.

    The workspace already renders both shapes as "Paused by user" with a Resume
    CTA (``web/workspace_phase_status.py``). This is the scheduler-side half of
    that contract.
    """
    if not isinstance(job, dict):
        return False
    status = str(job.get("status") or "").strip().lower()
    if status == "cancel_requested":
        return True
    if status != "error":
        return False
    payload = job.get("payload") if isinstance(job.get("payload"), dict) else {}
    return bool(
        job.get("cancel_requested")
        or payload.get("cancelRequested")
        or payload.get("cancel_requested")
    )


def job_has_user_stop(job: dict[str, Any] | None) -> bool:
    """True when a user Stop is in flight or finalized, on any status.

    Broader than :func:`queue_job_is_user_paused`: a still-``running`` or
    ``queued`` row with ``cancel_requested=True`` is also a stop. Worker
    recovery writers (stuck watchdog, SIGTERM requeue, shutdown drain)
    must hold that row instead of flipping it back to ``queued``.
    """
    if queue_job_is_user_paused(job):
        return True
    if not isinstance(job, dict):
        return False
    payload = job.get("payload") if isinstance(job.get("payload"), dict) else {}
    return bool(
        job.get("cancel_requested")
        or payload.get("cancelRequested")
        or payload.get("cancel_requested")
    )


async def paused_queue_job(
    project_id: str,
    job_key: str,
    *,
    persistence: Any,
    log_exception: Callable[..., None],
) -> dict[str, Any] | None:
    """The row for ``job_key`` when a user Stop has parked it, else ``None``.

    Fails closed to ``None`` on a lookup error, matching
    :func:`failed_queue_job`: a Supabase blip must not permanently freeze
    automatic catch-up for a project.
    """
    if persistence is None:
        return None
    get_pipeline_job = getattr(persistence, "get_pipeline_job", None)
    if get_pipeline_job is None:
        return None
    try:
        row = await get_pipeline_job(project_id, job_key)
    except Exception as exc:
        log_exception(
            "SupabasePersistence",
            "paused_queue_job_lookup_failed",
            exc,
            level=logging.WARNING,
            project_id=project_id,
            job_key=job_key,
        )
        return None
    return row if queue_job_is_user_paused(row) else None


async def any_paused_queue_job(
    project_id: str,
    *,
    persistence: Any,
    log_exception: Callable[..., None],
) -> dict[str, Any] | None:
    """Any user-paused row on the project, else ``None``.

    Catch-up used to look up only the *next* job key. Stopping video while
    the ladder named a different operation (or the same operation under a
    new key) let a worker get spawned and force-resume the project.
    Fails open to ``None`` on a lookup error, matching
    :func:`paused_queue_job`.
    """
    if persistence is None:
        return None
    list_pipeline_jobs = getattr(persistence, "list_pipeline_jobs", None)
    if list_pipeline_jobs is None:
        return None
    try:
        rows = await list_pipeline_jobs(project_id, include_terminal=True)
    except Exception as exc:
        log_exception(
            "SupabasePersistence",
            "paused_queue_job_lookup_failed",
            exc,
            level=logging.WARNING,
            project_id=project_id,
        )
        return None
    for row in rows or []:
        if queue_job_is_user_paused(row):
            return row
    return None


async def active_queue_jobs(
    project_id: str,
    *,
    persistence: Any,
    queue_job_matches_current_worker_origin: Callable[[dict[str, Any]], bool],
    log_exception: Callable[..., None],
) -> list[dict[str, Any]] | None:
    if persistence is None:
        return None
    try:
        rows = await persistence.list_pipeline_jobs(project_id, include_terminal=False)
        return [row for row in rows if queue_job_matches_current_worker_origin(row)]
    except Exception as exc:
        log_exception(
            "SupabasePersistence",
            "active_queue_job_lookup_failed",
            exc,
            level=logging.WARNING,
            project_id=project_id,
        )
        return None


async def failed_queue_job(
    project_id: str,
    job_key: str,
    *,
    persistence: Any,
    log_exception: Callable[..., None],
) -> dict[str, Any] | None:
    if persistence is None:
        return None
    get_pipeline_job = getattr(persistence, "get_pipeline_job", None)
    if get_pipeline_job is None:
        return None
    try:
        row = await get_pipeline_job(project_id, job_key)
    except Exception as exc:
        log_exception(
            "SupabasePersistence",
            "failed_queue_job_lookup_failed",
            exc,
            level=logging.WARNING,
            project_id=project_id,
            job_key=job_key,
        )
        return None
    if str((row or {}).get("status") or "").strip().lower() != "error":
        return None
    return row


async def completed_queue_job_covers_dirty_state(
    project_id: str,
    job_key: str,
    *,
    target_phase: int,
    invalidations: dict[str, Any],
    persistence: Any,
    log_exception: Callable[..., None],
) -> dict[str, Any] | None:
    if persistence is None:
        return None
    get_pipeline_job = getattr(persistence, "get_pipeline_job", None)
    if get_pipeline_job is None:
        return None
    try:
        row = await get_pipeline_job(project_id, job_key)
    except Exception as exc:
        log_exception(
            "SupabasePersistence",
            "completed_queue_job_lookup_failed",
            exc,
            level=logging.WARNING,
            project_id=project_id,
            job_key=job_key,
        )
        return None
    if not sidecar_pipeline_jobs.queue_completion_covers_dirty_state(
        row,
        target_phase=target_phase,
        invalidations=invalidations,
    ):
        return None
    return row


async def clear_queue_invalidations_covered_by_completion(
    project_id: str,
    row: dict[str, Any],
    *,
    target_phase: int,
    project_dir: Path,
    assets_persistence: Any,
    clear_pipeline_invalidations: Callable[..., Any],
    log_exception: Callable[..., None],
) -> None:
    completed_at = sidecar_pipeline_jobs.parse_utc_datetime(
        row.get("updated_at")
        or row.get("completed_at")
        or row.get("created_at")
    )
    if completed_at is None:
        return

    clear_pipeline_invalidations(
        project_dir,
        *range(1, int(target_phase) + 1),
        not_after=completed_at,
    )
    ensure_asset_synced = (
        getattr(assets_persistence, "ensure_asset_synced", None)
        if assets_persistence is not None
        else None
    )
    if ensure_asset_synced is None:
        return
    try:
        await ensure_asset_synced(project_dir, "logs/ui_workspace_state.json")
    except Exception as exc:
        log_exception(
            "SupabasePersistence",
            "workspace_state_sync_after_invalidation_clear_failed",
            exc,
            level=logging.WARNING,
            project_id=project_id,
        )


async def cancel_queue_job(
    job: dict[str, Any],
    *,
    project_id: str,
    project_dir: Path,
    persistence: Any,
    requester: dict[str, str],
    mark_pipeline_invalidation: Callable[..., Any],
    log: Callable[..., None],
    reason: str = "Stopped by user",
    invalidate: bool = True,
) -> None:
    if persistence is None:
        raise RuntimeError("Supabase persistence is required to cancel queued jobs.")

    stop_state = queue_job_stop_phase_and_approvals(job) if invalidate else None
    if stop_state is not None:
        start_phase, clear_approvals = stop_state
        mark_pipeline_invalidation(
            project_dir,
            start_phase,
            "stopped_by_user",
            source=str(job.get("job_key") or "ui_stop"),
            subject_type="workflow",
            subject_id=str(job.get("job_key") or ""),
            clear_approvals=clear_approvals,
        )

    # `cancel_requested` is a request addressed to a worker, not a terminal
    # state. A claimed/running row is fine there: the worker polls the flag,
    # kills its subprocess and finalizes to status='error' +
    # cancel_requested=True. An *unclaimed* queued row has no such reader —
    # the claim RPC filters `cancel_requested = false`, so no worker ever
    # picks it up, `repair_stale_running_jobs` only looks at `running`, and
    # /retry and /cancel both 409 on the limbo status. The row wedges forever
    # and, because the primary key is (project_id, job_key), it also blocks
    # that job key from being re-enqueued for the project. Write the terminal
    # shape directly instead — the same one the worker's pre-spawn cancel path
    # uses, which the workspace renders as "Paused by user" with a retry CTA.
    unclaimed = queue_job_is_unclaimed(job)
    payload = dict(job.get("payload") or {})
    if unclaimed:
        payload.update(
            {
                "cancelRequested": True,
                "cancelled_at": datetime.now(timezone.utc).isoformat(),
                "cancelled_by": requester.get("email") or None,
                "cancel_finalized_reason": "unclaimed_queued_cancel",
            }
        )

    await persistence.update_pipeline_job(
        project_id=project_id,
        job_key=str(job.get("job_key") or ""),
        status="error" if unclaimed else "cancel_requested",
        progress=int(job.get("progress") or 0),
        message=reason,
        active_phase=int(job.get("active_phase") or 0) or None,
        target_phase=int(job.get("target_phase") or 0) or None,
        cancel_requested=True,
        payload=payload,
        result=dict(job.get("result") or {}),
        worker_name=str(job.get("worker_name") or job.get("claimed_by") or ""),
        owner_user_id=requester.get("id") or None,
        owner_email=requester.get("email") or None,
    )
    log(
        "Queue",
        (
            "Cancelled unclaimed queued pipeline job"
            if unclaimed
            else "Cancellation requested for pipeline job"
        ),
        project_id=project_id,
        job_key=str(job.get("job_key") or ""),
        reason=reason,
        cancelled_by_email=requester.get("email") or None,
    )
