"""Queue-backed pipeline job helpers for the sidecar app."""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Sequence

from web import sidecar_pipeline_jobs


def stage_allows_deferred_authoring_spend(
    project_dir: Path,
    stage: str,
    *,
    only: Sequence[str] | None = None,
) -> bool:
    """Whether a paid stage has no authoritative package family yet.

    The canonical spend classifier consults strict package authority and its
    production census. ``storyatom.packages`` therefore means the family
    exists even when it is fully settled and has no payable rows. Those reruns
    stay exact-revision bound; only the graph floor for a genuinely absent
    family may defer binding until authoring produces its output revision.
    """
    from pipeline.ensemble.spend import classify_stage_spend

    verdict = classify_stage_spend(
        None,
        stage,
        project_dir=project_dir,
        only=only,
    )
    # Unreadable/unpriceable authority is not evidence that a family is absent.
    verdict.raise_if_unpriceable(stage)
    if str(stage or "").strip() == "clips":
        # Incomplete clip packages often exist before waves 9-11 finish. Binding
        # the clips voucher to that revision then fail-closes when the authoring
        # child publishes a new fingerprint (live 2026-09-02 dialogue_stress).
        # Keep the first-run defer until every current clip is provider-ready.
        from pipeline.storyatom.adapter import stage_video_complete

        try:
            return not stage_video_complete(project_dir)
        except Exception:
            return True
    return str(verdict.source or "").strip() != "storyatom.packages"


def job_allows_deferred_authoring_spend(
    project_dir: Path,
    job_name: str,
    *,
    only: Sequence[str] | None = None,
) -> bool:
    """True only when every paid lane in this job is package-family absent."""
    from pipeline.media.items import paid_stage_scopes_for_job

    stage_scopes = paid_stage_scopes_for_job(project_dir, job_name, only=only)
    if not stage_scopes:
        return False
    try:
        return all(
            stage_allows_deferred_authoring_spend(
                project_dir,
                stage,
                only=stage_only,
            )
            for stage, stage_only in stage_scopes
        )
    except Exception:
        # Unreadable/stale package authority is not "family absent". Bind
        # the inherited worker revision instead of blocking spawn.
        return False


def is_authoring_only_deferred_claim(
    job_name: str,
    *,
    deferred_authoring_spend_binding: bool,
) -> bool:
    """Return true for a first claim that must stop before paid media.

    The worker persists the newly authored package revision and requeues a
    media-only claim. That second claim takes the exact wallet hold.
    """
    return bool(
        deferred_authoring_spend_binding
        and str(job_name or "").strip()
        in {"frame_generation", "video_generation"}
    )


async def release_unattached_spawn_hold(
    hold_id: str | None,
    *,
    project_id: str,
    job_name: str,
    expected_authoring_revision: str | None = None,
    release_hold: Callable[..., Any] | None = None,
) -> bool:
    """Release a new hold which lost enqueue's post-preflight race.

    The hold has not been stored on a queue payload yet. Returning an existing
    concurrently-created row without this compensation would leave the hold
    permanently unreachable by worker settlement.
    """
    normalized_hold_id = str(hold_id or "").strip()
    if not normalized_hold_id:
        return True
    if release_hold is None:
        from core.economy_settlement import release_hold as release_hold_impl

        release_hold = release_hold_impl
    release_kwargs: dict[str, Any] = {}
    revision = str(expected_authoring_revision or "").strip()
    if revision:
        release_kwargs["expected_authoring_revision"] = revision
    released = await release_hold(
        normalized_hold_id,
        f"{project_id}:{job_name}",
        **release_kwargs,
    )
    return bool(released)


def build_media_restyle_spend_plans(
    project_dir: Path,
    *,
    expected_authoring_revision: str,
    target_media_style: str | None = None,
) -> tuple[Any, ...]:
    """Build the exact restyle + dependent clip plans for one queue job.

    Restyle units are hydrated production-image paths and cannot be derived by
    the generic Story Atom stage classifier. Clips are a second paid child in
    the same bridge job, so explicit style-change consent and the single wallet
    hold must cover both immutable plans before either provider can run.
    """
    from pipeline.ensemble.spend import (
        SpendAuthorizationError,
        build_spend_plan,
        finalize_spend_plan,
        stage_spend_required,
    )
    from pipeline.media.restyle import build_restyle_spend_plan
    from pipeline.storyatom.graph_handle import open_story_atom_graph

    revision = str(expected_authoring_revision or "").strip()
    if not revision:
        raise SpendAuthorizationError(
            "media_restyle requires an expected authoring revision"
        )
    restyle_plan = build_restyle_spend_plan(
        project_dir,
        expected_authoring_revision=revision,
        target_media_style=target_media_style,
    )
    if str(getattr(restyle_plan, "authoring_revision", "") or "").strip() != revision:
        raise SpendAuthorizationError(
            "restyle plan authoring revision does not match the queue fence"
        )

    story_atom = open_story_atom_graph(project_dir)
    artifacts = (
        story_atom.production.get("artifacts")
        if story_atom.ready and isinstance(story_atom.production, dict)
        else {}
    )
    has_rendered_clips = any(
        isinstance(row, dict)
        and bool(str(row.get("video_artifact_id") or "").strip())
        for row in (artifacts or {}).values()
    )
    clips_required = stage_spend_required(None, "clips", project_dir=project_dir)
    plans: list[Any] = [restyle_plan]
    if target_media_style is not None and has_rendered_clips:
        # Prospective style-change planning runs before the fenced prelaunch
        # mutates production. Every durable clip will become STALE in that
        # commit, so enumerate those exact package rows now instead of reading
        # their currently-COMPLETE status as a zero. The resulting plan is
        # byte-identical to the normal package census after prelaunch.
        from pipeline.storyatom.packages import resolve_package_authority
        from pipeline.storyatom.packages.planner import COMPLETE, STALE, plan_packages

        authority = resolve_package_authority(
            project_dir,
            expected_authoring_revision=revision,
        )
        if authority.registry is None:
            raise SpendAuthorizationError(
                "rendered clips require a current package handoff before restyle"
            )
        planned = plan_packages(
            project_dir,
            authority.registry,
            kinds={"clip"},
        )
        selected = [
            item
            for item in planned
            if item.readiness in {COMPLETE, STALE}
            and str(item.production.get("video_artifact_id") or "").strip()
        ]
        rendered_paths = {
            str(row.get("video_artifact_id") or "").strip()
            for row in (artifacts or {}).values()
            if isinstance(row, dict)
            and str(row.get("video_artifact_id") or "").strip()
            and not str(row.get("artifact_alias_of") or "").strip()
        }
        covered_paths = {
            str(item.production.get("video_artifact_id") or "").strip()
            for item in selected
        }
        if not selected or not rendered_paths.issubset(covered_paths):
            raise SpendAuthorizationError(
                "rendered clips are not covered by executable current packages"
            )
        clip_plan = finalize_spend_plan(
            project_id=project_dir.name,
            stage="clips",
            authoring_hash=revision,
            authoring_revision=revision,
            items=tuple(f"clip:{item.identity}" for item in selected),
        )
        plans.append(clip_plan)
    elif clips_required:
        clip_plan = build_spend_plan(
            None,
            "clips",
            project_dir=project_dir,
        )
        if str(getattr(clip_plan, "authoring_revision", "") or "").strip() != revision:
            raise SpendAuthorizationError(
                "clip restyle plan authoring revision does not match the queue fence"
            )
        plans.append(clip_plan)
    elif has_rendered_clips:
        # apply_style_change must mark every old-style clip stale before this
        # planner runs. Reusing a settled/old authorization here would let the
        # restyle child charge and then strand the job at its clip child.
        raise SpendAuthorizationError(
            "rendered clips were not invalidated for the media style change"
        )
    return tuple(plans)


def combined_spend_plan_ceiling_usd(plans: Sequence[Any]) -> float:
    """One queue hold ceiling for every paid child in a bridge job."""
    return round(
        sum(float(getattr(plan, "estimated_max_usd", 0.0) or 0.0) for plan in plans),
        6,
    )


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

    director = (job.get("payload") or {}).get("ms_director")
    if isinstance(director, dict) and director.get("mode") == "ms.director":
        await persistence.rpc("morpheuswire_request_production_stop", {
            "p_run_id": director["run_id"], "p_owner_user_id": requester.get("id"),
            "p_original_job_id": job["id"]})
        return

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
