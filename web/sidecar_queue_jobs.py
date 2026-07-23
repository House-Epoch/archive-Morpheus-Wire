"""Queue-backed pipeline job helpers for the sidecar app."""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Callable

from web import sidecar_pipeline_jobs


def queue_job_stop_phase_and_approvals(job: dict[str, Any]) -> tuple[int, tuple[str, ...]] | None:
    target_phase = int(job.get("target_phase") or 0)
    return sidecar_pipeline_jobs.stop_phase_and_approvals_for_target_phase(
        target_phase,
        str(job.get("job_key") or ""),
    )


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

    await persistence.update_pipeline_job(
        project_id=project_id,
        job_key=str(job.get("job_key") or ""),
        status="cancel_requested",
        progress=int(job.get("progress") or 0),
        message=reason,
        active_phase=int(job.get("active_phase") or 0) or None,
        target_phase=int(job.get("target_phase") or 0) or None,
        cancel_requested=True,
        payload=dict(job.get("payload") or {}),
        result=dict(job.get("result") or {}),
        worker_name=str(job.get("worker_name") or job.get("claimed_by") or ""),
        owner_user_id=requester.get("id") or None,
        owner_email=requester.get("email") or None,
    )
    log(
        "Queue",
        "Cancellation requested for pipeline job",
        project_id=project_id,
        job_key=str(job.get("job_key") or ""),
        reason=reason,
        cancelled_by_email=requester.get("email") or None,
    )
