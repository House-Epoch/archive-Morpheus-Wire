from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from web.sidecar_pipeline_jobs import parse_utc_datetime, target_phase_is_user_stoppable
from web.sidecar_worker_payloads import WORKER_HEALTH_TABLE, positive_int_env


_FAILED_MEDIA_MESSAGE_RE = re.compile(
    r"\b(?P<id>(?:clip|frame|page|reference)_[A-Za-z0-9_-]+)\s+"
    r"\((?P<kind>clip|frame|page|reference)\)\s*:"
)


def _completed_script_has_unfinished_calls(project_dir: Path, job: dict[str, Any]) -> bool:
    """Recover historical false completion through normal retry accounting.

    This does not authorize reauthoring a completed story. Only an explicit
    unfinished picture-authoring call in the owned cloud-hydrated checkpoint
    can make the existing script job eligible.
    """
    if job.get('status') != 'complete' or job.get('job_key') != 'script_generation':
        return False
    from pipeline.storyatom.story_patch import pending_project_asks
    if pending_project_asks(project_dir):
        # A saved SDK edit is explicit authoring work even if the previous
        # package still carries beats_compiled. Use the normal fenced retry.
        return True
    # Historical consumer reconciliation proved only beats_compiled, not the
    # script's final artifact. Preserve that audit and use fenced retry rather
    # than treating the inferred completion as a finished export.
    payload = job.get("payload") or {}
    result = job.get("result") or {}
    if (isinstance(payload, dict) and isinstance(result, dict)
        and result.get("recovered") is True
        and result.get("gate_fact") == "beats_compiled"
        and payload.get("recoveredFromTerminalProducer") is True
        and payload.get("recoveryReason") == "durable_gate_fact_complete"
        and payload.get("priorProducerStatus") in {"error", "failed"}):
        return True
    from pipeline.storyatom.graph_handle import open_story_atom_graph
    from pipeline.storyatom.v15_graph import story_atom_graph_read_scope
    from pipeline.storyatom.adapter import project_scope
    with story_atom_graph_read_scope():
        graph = open_story_atom_graph(project_dir)
        scope = project_scope(project_dir)
        return graph.ready and any(
            row.get('scope') == scope and str(row.get('wave')) in {'6', '7', '8'}
            and row.get('status') in {'started', 'incomplete', 'failed'}
            for row in graph.graph.get('unfinished_authoring_calls', [])
            if isinstance(row, dict)
        )


def _completed_outline_has_source_repair(project_dir: Path, job: dict[str, Any]) -> bool:
    """A fenced source correction invalidates its downstream authoring suffix."""
    if job.get('status') != 'complete' or job.get('job_key') != 'atom_outline':
        return False
    from pipeline.storyatom.adapter import read_onboarding_config, project_scope, stage1_waves_for_config
    from pipeline.storyatom.graph_handle import open_story_atom_graph
    from pipeline.storyatom.v15_graph import story_atom_graph_read_scope
    config = read_onboarding_config(project_dir)
    scope = project_scope(project_dir, config)
    waves = stage1_waves_for_config(scope, config)
    # The gateway hydrates the graph projection, not the worker's SQLite
    # checkpoint. Keep this read off the event loop (the caller uses to_thread).
    with story_atom_graph_read_scope():
        graph = open_story_atom_graph(project_dir)
        if not graph.ready:
            return False
        affected = {str(node.get('wave')) for node in graph.graph.get('nodes', [])
            if node.get('scope') in (None, scope) and node.get('stale')
            and str(node.get('stale_reason', '')).startswith('Dialogue source claim restored;')} & set(waves)
        if not affected:
            return False
        first = min(waves.index(wave) for wave in affected)
        return not any(row.get('scope') in (None, '', scope) and str(row.get('wave')) in waves[:first]
            for row in graph.graph.get('unfinished_authoring_calls', []))


# Payload keys /clear-failure deliberately removes. These are ALSO passed to
# `update_pipeline_job(payload_drop_keys=...)`: most of them live in the
# persistence preserve list, and that pass re-fills any key merely ABSENT from
# the written payload. Dropping them from the dict alone was therefore a no-op
# -- the row came back with `circuit_breaker`, `dead_lettered` and
# `failure_cause` intact, which is why clear-failure never actually cleared
# anything and a quarantined job stayed unrecoverable through the UI.
_CLEAR_FAILURE_DROP_KEYS: frozenset[str] = frozenset(
    {
        "dead_lettered",
        "dead_lettered_at",
        "dead_lettered_by",
        "failure_cause",
        "failure_detail",
        "replicateRetryWindowStartedAt",
        "replicateRetryAttempt",
        "replicateRetryLastQueuedAt",
        "failedItemIds",
        "stderr_excerpt",
        "failed_items_summary",
        "output_fingerprints",
        "repeated_failure_alert",
        "attempt_count",
        "last_claim_at",
        # Drop build-revision pins so a web-service retry after a worker
        # redeploy is claimable. Web stamps RAILWAY_DEPLOYMENT_ID (or git sha);
        # worker may have a different concrete revision and would otherwise
        # claim->release-stale in a loop.
        "dispatch_revision",
        "dispatchRevision",
        "required_worker_revision",
        "stale_worker_revision",
        "stale_revision_released_at",
        # Cancel bookkeeping. Left in place, a cleared row keeps rendering as
        # "Paused by user" and the next run inherits a cancel marker it never
        # asked for.
        "cancelRequested",
        "cancelled_at",
        "cancelled_by",
        "cancel_finalized_at",
        "cancel_finalized_by",
        "cancel_finalized_reason",
        "cancel_prior_worker_name",
        "cancel_prior_updated_at",
        "cancel_wedged_age_seconds",
        # Circuit-breaker quarantine. This is THE operator reset, so it has to
        # clear the breaker too -- the worker re-reads it at claim time and
        # re-quarantines before spawning the subprocess.
        "circuit_breaker",
    }
)


_BLOCKED_PHASE_RETRY_TARGETS: dict[int, tuple[str, int]] = {
    1: ("atom_outline", 1),
    2: ("preproduction_build", 3),
    3: ("preproduction_build", 3),
    4: ("reference_build", 4),
    5: ("frame_generation", 5),
    6: ("video_generation", 6),
    7: ("video_generation", 6),
}


# Identities a workflow report uses for a failure that is not one media unit:
# the package handoff itself, the stage, the gate. Live 2026-09-04 ("The Orchid
# and the Florist take 2"): frame_generation failed on the handoff
# (`report.fail("packages", ...)`), the Studio's retry scoped the next run to
# `only=("packages",)`, nothing matched, 0 of 48 frames rendered and the gate
# contract failed "after subprocess success". A pseudo identity is never a
# retry scope; with none left the retry is unscoped, as it is without details.
from pipeline.media.retry_identity import NON_MEDIA_RETRY_IDENTITIES as _NON_MEDIA_RETRY_IDENTITIES


def media_retry_target_ids(entries: list[Any]) -> tuple[str, ...]:
    """The durable media ids in a failed-items list, pseudo identities dropped."""
    targets: list[str] = []
    for entry in entries:
        if isinstance(entry, dict):
            target = str(entry.get("id") or entry.get("cid") or "").strip()
        else:
            target = str(entry or "").strip()
        if not target or target.lower() in _NON_MEDIA_RETRY_IDENTITIES:
            continue
        if target not in targets:
            targets.append(target)
    return tuple(targets)


def frame_generation_retry_targets(
    worker_id: str,
    targets: Sequence[str] | None,
    frame_intents: Sequence[dict] | None = None,
) -> tuple[str, ...] | None:
    """Map Story Atom event CIDs onto coverage frame_ids for the frames lane.

    Source ``evt_*`` retry scope must never become an unscoped sequential
    resume: the director lane is keyed by coverage ``frame_id``s. When
    authored intents are attached, this is the uniform adapter for every
    project. Without intents, source IDs are retained for strict cloud resolution at claim.
    """
    if targets is None:
        return None
    if str(worker_id or "").strip().lower() != "frame_generation":
        return tuple(dict.fromkeys(str(item).strip() for item in targets if str(item).strip()))
    from pipeline.directing.frame_identity import sanitize_frame_lane_targets
    cleaned = sanitize_frame_lane_targets(list(targets), frame_intents, fail_closed=False)
    return tuple(cleaned) if cleaned is not None else None


def _blocked_manifest_retry_target(manifest: dict[str, Any], worker_id: str) -> int | None:
    phases = manifest.get("phases") if isinstance(manifest, dict) else None
    if not isinstance(phases, dict):
        return None
    for phase_number in range(7, 0, -1):
        phase = phases.get(f"phase_{phase_number}")
        if not isinstance(phase, dict):
            continue
        if str(phase.get("status") or "").strip().lower() != "blocked":
            continue
        expected_worker, target_phase = _BLOCKED_PHASE_RETRY_TARGETS[phase_number]
        return target_phase if worker_id == expected_worker else None
    return None


@dataclass(frozen=True)
class WorkerRouteDependencies:
    assert_project: Callable[[str], Path]
    ensure_pipeline_catchup: Callable[[str], Awaitable[None]]
    project_workers_payload: Callable[[str], Awaitable[list[dict[str, Any]]]]
    get_pipeline_events_persistence: Callable[[], Any]
    get_pipeline_jobs_persistence: Callable[[], Any]
    get_economy_persistence: Callable[[], Any]
    pipeline_events_table: str
    log_exception: Callable[..., None]
    queue_execution_enabled: Callable[[], bool]
    active_queue_jobs: Callable[[str], Awaitable[list[dict[str, Any]] | None]]
    queue_job_stop_phase_and_approvals: Callable[[dict[str, Any]], tuple[int, tuple[str, ...]] | None]
    cancel_queue_job: Callable[..., Awaitable[None]]
    running_cancellable_jobs: Callable[[], list[dict[str, Any]]]
    cancel_ui_pipeline_job: Callable[..., Awaitable[None]]
    ui_pipeline_jobs: dict[str, dict[str, Any]]
    load_json: Callable[[Path, Any], Any]
    maybe_heal_stale_rep_converge_block: Callable[..., Awaitable[dict[str, Any] | None]]
    catchup_last_run: dict[str, Any]
    current_request_user_ctx: Callable[[], dict[str, str]]
    resolve_worker_origin: Callable[[], str]
    failed_queue_job: Callable[[str, str], Awaitable[dict[str, Any] | None]]
    spawn_pipeline_phase_job: Callable[..., Awaitable[dict[str, Any]]]
    pipeline_spawn_kwargs: Callable[[str, int], dict[str, Any]]
    # Records the operator's spend consent for a paid stage server-side. Retry
    # previously relied on the Studio calling the media-spend endpoint first,
    # which is frontend-only: a direct API caller bypassed it entirely, and even
    # via the UI that endpoint wrote no gate voucher.
    authorize_paid_stage_spend: (
        Callable[[Path, str, Sequence[str] | None, str], Awaitable[None]] | None
    ) = None
    authoring_revision_from_completed_jobs: (
        Callable[[str], Awaitable[str]] | None
    ) = None
    # Hands the retry implementation back to the app so pipeline catch-up can
    # replan a revision-mismatch row itself (the Studio hides Retry behind a
    # "wait" state for that cause, and nothing else retraces the revision).
    register_retry_worker: (
        Callable[[Callable[[str, str], Awaitable[dict[str, Any]]]], None] | None
    ) = None


def _cancel_row_owner(row: dict[str, Any], payload: dict[str, Any]) -> str:
    """Worker name recorded on a cancel_requested row, if any."""
    return (
        str(row.get("worker_name") or "").strip()
        or str(row.get("claimed_by") or "").strip()
        or str(payload.get("last_worker_host") or "").strip()
        or str(payload.get("workerName") or "").strip()
    )


def _cancel_row_still_draining(row: dict[str, Any]) -> bool:
    """True only while a cancel_requested row is still a live drain."""
    grace = max(60, positive_int_env("MORPHEUSWIRE_CANCEL_DRAIN_GRACE_SECONDS", default=90))
    updated_at = parse_utc_datetime(row.get("updated_at"))
    if updated_at is None:
        return False
    now = datetime.now(timezone.utc)
    if (now - updated_at).total_seconds() >= grace:
        return False
    expires_at = parse_utc_datetime(row.get("project_fence_expires_at"))
    if expires_at is None:
        return False
    return expires_at > now


async def _worker_is_heartbeating(persistence: Any, worker_name: str) -> bool:
    """Mirror the worker sweeper's `worker_health_signals` freshness check.

    `repair_wedged_cancel_requested_jobs` leaves a cancel alone while the
    worker that owns it is still publishing heartbeats, because that worker is
    mid-drain and will write the terminal shape itself. The operator escape
    hatch below has to honour the same rule or it races a healthy worker and
    both sides write the row.

    Fail-open: a health lookup that errors must not block the escape hatch that
    exists precisely for when the queue is misbehaving.
    """
    if not worker_name:
        return False
    select_rows = getattr(persistence, "select_rows", None)
    if select_rows is None:
        return False
    stale_seconds = positive_int_env("MORPHEUSWIRE_WORKER_HEALTH_STALE_SECONDS", default=90)
    threshold = (datetime.now(timezone.utc) - timedelta(seconds=stale_seconds)).isoformat()
    try:
        rows = await select_rows(
            WORKER_HEALTH_TABLE,
            columns="worker_name,updated_at",
            filters={
                "service_name": "eq.worker",
                "worker_name": f"eq.{worker_name}",
                "updated_at": f"gte.{threshold}",
                "limit": "1",
            },
        )
    except Exception:  # noqa: BLE001 - fail open, see docstring
        return False
    return bool(rows)


def _promote_event_trace_fields(row: dict[str, Any]) -> dict[str, Any]:
    details: dict[str, Any] = row.get("details") or {}
    promoted = dict(row)
    if "correlation_id" not in promoted:
        cid = details.get("correlation_id")
        if cid:
            promoted["correlation_id"] = cid
    if "trace_id" not in promoted:
        tid = details.get("trace_id")
        if tid:
            promoted["trace_id"] = tid
    return promoted


def create_worker_router(deps: WorkerRouteDependencies) -> APIRouter:
    router = APIRouter()

    async def _retry_targets(
        row: dict[str, Any] | None,
        project_dir: Path,
        worker_id: str,
        *,
        allow_persisted_targets: bool = True,
    ) -> tuple[str, ...] | None:
        """Return the durable failed media ids that this retry can execute.

        Worker progress stores structured ``failedItems`` in the payload. A
        retry without those details is intentionally unscoped for compatibility;
        a retry with them must not reserve the already-complete remainder of the
        stage.
        """
        # Director frames and clips resume from their durable board and exact
        # paid-attempt ledger. Story Atom failed-item IDs are not Director
        # decision IDs; passing them as `only` rejects pre-decision failures.
        if _director_bound_job(row) and worker_id in {'frame_generation', 'video_generation'}:
            return None
        payload = (
            row.get("payload")
            if isinstance(row, dict) and isinstance(row.get("payload"), dict)
            else {}
        )
        result = (
            row.get("result")
            if isinstance(row, dict) and isinstance(row.get("result"), dict)
            else {}
        )
        # Resolve against durable run coverage at claim, never a web-pod directory.
        frame_intents = None
        if allow_persisted_targets:
            candidates = (
                payload.get("failedItems"),
                payload.get("failed_items"),
                result.get("failed"),
                payload.get("retryTargets"),
            )
            for candidate in candidates:
                if not isinstance(candidate, list):
                    continue
                targets = media_retry_target_ids(candidate)
                if targets:
                    return frame_generation_retry_targets(worker_id, targets, frame_intents)
        # Some media failures happen after the provider artifact is durable
        # (for example dialogue transcript QA). The CLI's structured report
        # can be outside the worker's bounded stdout tail, leaving
        # ``failedItems`` empty, while the terminal message still carries the
        # exact item id. Recover that explicit scope before durable-artifact
        # reconciliation incorrectly concludes there is nothing to retry.
        message = str(row.get("message") or "") if isinstance(row, dict) else ""
        message_targets = tuple(
            dict.fromkeys(match.group("id") for match in _FAILED_MEDIA_MESSAGE_RE.finditer(message))
        )
        if message_targets:
            return frame_generation_retry_targets(worker_id, message_targets, frame_intents)
        # Older terminal rows predate failedItems. Reconstruct the exact media
        # scope from authored expectations versus durable artifacts rather than
        # widening that retry back to the whole paid stage.
        lanes = {
            "reference_build": ("references",),
            "frame_generation": ("frames",),
            "video_generation": ("clips", "pages"),
        }.get(str(worker_id or "").strip().lower(), ())
        if not lanes:
            return None
        try:
            from pipeline.storyatom.recovery import reconcile_storyatom_production

            recovery = await asyncio.to_thread(reconcile_storyatom_production, project_dir)
            recovered = tuple(
                dict.fromkeys(
                    str(target).strip()
                    for lane in lanes
                    for target in (recovery.get(lane) or {}).get("retryTargets") or ()
                    if str(target).strip()
                )
            )
            return frame_generation_retry_targets(worker_id, recovered, frame_intents) if recovered else None
        except Exception:
            logging.getLogger(__name__).warning(
                "retry_target_reconciliation_failed worker=%s",
                worker_id,
                exc_info=True,
            )
        return None

    def _job_expected_authoring_revision(row: dict[str, Any] | None) -> str:
        if not isinstance(row, dict):
            return ""
        payload = row.get("payload") if isinstance(row.get("payload"), dict) else {}
        return str(
            row.get("expected_authoring_revision")
            or payload.get("expected_authoring_revision")
            or payload.get("expectedAuthoringRevision")
            or ""
        ).strip()

    def _observed_authoring_revision(row: dict[str, Any] | None) -> str:
        if not isinstance(row, dict):
            return ""
        payload = row.get("payload") if isinstance(row.get("payload"), dict) else {}
        return str(
            payload.get("current_authoring_revision")
            or payload.get("currentAuthoringRevision")
            or payload.get("output_authoring_revision")
            or payload.get("outputAuthoringRevision")
            or ""
        ).strip()

    async def _authoritative_retry_revision(
        project_id: str,
        project_dir: Path,
        failed_job: dict[str, Any] | None,
    ) -> tuple[str, str]:
        """Bind retry to the worker-stamped completed revision.

        The web pod's ``storyatom revision`` hash can drift from the hydrated
        worker tree. Completed authoring jobs already recorded the fingerprint
        the worker will see again. That value is the project authority.
        """
        payload = (
            failed_job.get("payload")
            if isinstance(failed_job, dict) and isinstance(failed_job.get("payload"), dict)
            else {}
        )
        failure_cause = str(payload.get("failure_cause") or "").strip()
        observed = _observed_authoring_revision(failed_job)
        if failure_cause == "authoring_revision_replan_required" and observed:
            # The worker explicitly reported that execution moved Story Atom
            # from expected A to current B. Preferring an older completed-job
            # fingerprint here creates an A -> B -> retry-A loop.
            return observed, "observed_replan"
        inherited = ""
        getter = deps.authoring_revision_from_completed_jobs
        if getter is not None:
            try:
                inherited = str(await getter(project_id) or "").strip()
            except Exception:
                inherited = ""
        try:
            from pipeline.storyatom.consumption import consume_handoff

            consumed = consume_handoff(
                project_dir,
                completed_job_revision=inherited or None,
            )
            if consumed.authoring_revision:
                return consumed.authoring_revision, consumed.revision_source
        except Exception:
            logging.getLogger(__name__).warning(
                "retry_revision_consumption_failed project=%s",
                project_id,
                exc_info=True,
            )
        if inherited:
            return inherited, "inherited"
        if observed:
            return observed, "observed"
        return "", "unavailable"

    def _current_retry_authoring_revision(
        project_dir: Path,
        failed_job: dict[str, Any] | None = None,
        *,
        prefer_observed: bool = True,
    ) -> str:
        observed = _observed_authoring_revision(failed_job)
        if prefer_observed and observed:
            return observed
        try:
            from pipeline.storyatom.consumption import resolve_presentation_revision

            revision, _source, available = resolve_presentation_revision(project_dir)
            if revision:
                return revision
            if observed:
                return observed
            if available:
                return revision
        except Exception as exc:  # noqa: BLE001 - paid retry fails closed
            if observed:
                return observed
            try:
                from pipeline.storyatom.graph_handle import open_story_atom_graph

                active = bool(open_story_atom_graph(project_dir).ready)
            except Exception:  # noqa: BLE001
                active = False
            if active:
                raise HTTPException(
                    status_code=409,
                    detail={
                        "error": "authoring_revision_unavailable",
                        "message": (
                            "Cannot retry paid work because the current Story Atom "
                            "revision could not be resolved."
                        ),
                    },
                ) from exc
            return ""
        return observed

    async def _release_stale_retry_hold(
        project_id: str,
        worker_id: str,
        current_revision: str,
    ) -> None:
        """Release a held reservation for another authored revision."""
        if not current_revision:
            return
        try:
            economy = deps.get_economy_persistence()
            if economy is None:
                return
            job_ref = f"{project_id}:{worker_id}"
            hold = await economy.get_active_hold_for_job(job_ref)
            if not isinstance(hold, dict):
                return
            hold_revision = str(hold.get("authoring_revision") or "").strip()
            from core.economy_settlement import release_hold

            released = await release_hold(
                str(hold.get("id") or ""),
                job_ref,
                expected_authoring_revision=hold_revision or None,
            )
            if not released:
                raise RuntimeError("stale revision credit hold could not be released")
        except HTTPException:
            raise
        except Exception as exc:  # noqa: BLE001 - never fund B from A
            raise HTTPException(
                status_code=503,
                detail={
                    "error": "stale_authoring_hold_release_failed",
                    "expectedAuthoringRevision": current_revision,
                    "message": (
                        "The previous revision's credit hold could not be released, "
                        "so the retry was not queued."
                    ),
                },
            ) from exc

    async def _authorize_retry_spend(
        project_dir: Path,
        worker_id: str,
        retry_targets: Sequence[str] | None = None,
        expected_authoring_revision: str = "",
        allow_no_payable_tail: bool = False,
    ) -> None:
        """Record spend consent for a paid retry before the job is spawned.

        Retrying a paid worker IS the spend yes for the stages it renders -- the
        client already says so. But the retry endpoint spawned the job directly,
        so the only record came from the Studio calling the media-spend endpoint
        first, and that endpoint wrote no gate voucher. Every retry therefore
        produced a plan-bound authorization with nothing to rebind against once
        the job re-authored its frames and moved the plan hash.

        The stages are asked for per project, not looked up in a constant map.
        A job does not map to a fixed stage: `video_generation` renders clips
        for a film, PAGES for a comic, and both for a comic+trailer mix. The old
        map answered "clips" for every video_generation, so retrying a comic
        priced a lane it does not render -- `build_spend_plan` raised "clips
        plan has no payable items", the endpoint 409'd, and the Studio showed
        "Could not retry project". Live 2026-08-05 on `Interknotted ep 1`, which
        could not be restarted at all.

        See pipeline.ensemble.spend.paid_stages_for_job -- the same definition
        the spawn handler and the gate use.
        """
        if deps.authorize_paid_stage_spend is None:
            return
        from pipeline.media.items import paid_stage_scopes_for_job

        for stage, stage_only in paid_stage_scopes_for_job(
            project_dir,
            worker_id,
            only=retry_targets,
        ):
            try:
                if expected_authoring_revision:
                    await deps.authorize_paid_stage_spend(
                        project_dir,
                        stage,
                        stage_only,
                        expected_authoring_revision,
                    )
                else:
                    # Rolling compatibility for legacy projects and injected
                    # route tests: the fourth argument was added solely for an
                    # active Story Atom revision fence.
                    await deps.authorize_paid_stage_spend(
                        project_dir,
                        stage,
                        stage_only,
                    )
            except Exception as exc:
                if allow_no_payable_tail and "no payable items" in str(exc).lower():
                    logging.getLogger(__name__).info(
                        "retry_unpaid_tail stage=%s worker=%s",
                        stage,
                        worker_id,
                    )
                    continue
                raise

    def _director_bound_job(row: dict[str, Any] | None) -> bool:
        """A director job already holds its stage grant on the production run."""
        payload = row.get("payload") if isinstance(row, dict) and isinstance(row.get("payload"), dict) else {}
        director = payload.get("ms_director")
        return (
            isinstance(director, dict)
            and director.get("mode") == "ms.director"
            and bool(str(director.get("run_id") or "").strip())
        )

    def _is_unpaid_post_provider_tail(row: dict[str, Any] | None) -> bool:
        """True when paid renders succeeded and only deterministic assembly remains."""
        if not isinstance(row, dict):
            return False
        message = str(row.get("message") or "").lower()
        return "gate contract failed after subprocess success" in message

    async def _clear_circuit_breaker_for_retry(
        project_id: str, worker_id: str, row: dict[str, Any]
    ) -> bool:
        """Retire prior-attempt diagnostics before an operator retry runs.

        Retry IS an explicit operator reset, exactly like /clear-failure, and it
        has to clear the same gate. It did not: the breaker stayed in the
        payload, persistence preserved it across the requeue
        (_PIPELINE_PAYLOAD_PRESERVE_KEYS), and the worker re-read it at claim
        time and re-quarantined *before spawning the subprocess*.

        Live on 2026-07-28: interknotted frame_generation was retried on the
        deploy that shipped the /clear-failure fix (f4fcfc806b49) and still died
        0.6s after being claimed -- because the Studio's button calls /retry,
        not /clear-failure, so the fix never applied. Each of those retries also
        placed a fresh 9-credit hold for a job that never ran (16 holds / 226
        credits on that project alone).

        Forensics are preserved as `prior_circuit_breaker` and
        `prior_failure_cause`, matching /clear-failure. Attempt-specific tails
        and fingerprints must not describe the newly running attempt.
        """
        payload_raw = row.get("payload")
        payload = dict(payload_raw) if isinstance(payload_raw, dict) else {}
        breaker = payload.get("circuit_breaker")
        prior_failure_cause = str(payload.get("failure_cause") or "").strip()
        attempt_diagnostics = {
            "failure_cause",
            "failure_detail",
            "stderr_excerpt",
            "failed_items_summary",
            "output_fingerprints",
            "repeated_failure_alert",
        }
        if (not isinstance(breaker, dict) or not breaker) and not any(
            key in payload for key in attempt_diagnostics
        ):
            return False
        persistence = deps.get_pipeline_jobs_persistence()
        if persistence is None:
            return False
        update_pipeline_job = getattr(persistence, "update_pipeline_job", None)
        if update_pipeline_job is None:
            return False
        payload.pop("circuit_breaker", None)
        if isinstance(breaker, dict) and breaker:
            payload["prior_circuit_breaker"] = breaker
        for key in attempt_diagnostics:
            payload.pop(key, None)
        if prior_failure_cause:
            payload["prior_failure_cause"] = prior_failure_cause
        payload["circuit_breaker_cleared_at"] = datetime.now(timezone.utc).isoformat()
        await update_pipeline_job(
            project_id=project_id,
            job_key=worker_id,
            status=str(row.get("status") or "error"),
            progress=int(row.get("progress") or 0),
            message=str(row.get("message") or ""),
            active_phase=int(row.get("active_phase") or 0) or None,
            target_phase=int(row.get("target_phase") or 0) or None,
            payload=payload,
            # Declare the removal. `circuit_breaker` is in the persistence
            # preserve list, and that pass re-fills any key merely ABSENT from
            # the payload -- so without this the breaker is merged straight
            # back in and the next claim re-quarantines. Measured live
            # 2026-07-28: retry on the deploy carrying this fix still died in
            # 0.46s with the breaker intact and no `prior_circuit_breaker`.
            payload_drop_keys=frozenset({"circuit_breaker"}) | attempt_diagnostics,
        )
        return True

    def _retry_spawn_kwargs(
        project_dir: Path,
        worker_id: str,
        target_phase: int,
        retry_targets: Sequence[str] | None = None,
        expected_authoring_revision: str | None = None,
    ) -> dict[str, Any]:
        kwargs = deps.pipeline_spawn_kwargs(worker_id, target_phase)
        if retry_targets:
            # Only paid media jobs consume an item-level execution scope.
            # Authoring retries stay stage-level even when an old payload
            # happens to contain similarly shaped diagnostic rows.
            from pipeline.media.items import paid_stages_for_job

            if paid_stages_for_job(project_dir, worker_id):
                kwargs["retry_targets"] = tuple(retry_targets)
        if expected_authoring_revision:
            kwargs["expected_authoring_revision"] = expected_authoring_revision
            kwargs["retry_scope_revision"] = expected_authoring_revision
        if target_phase == 6:
            kwargs["force_phase6_regeneration"] = True
        # Operator retry must be claimable by the current worker fleet, not
        # pinned to the web pod's deploy SHA. Rolling deploys otherwise leave
        # the job queued until a watchdog marks it failed with no frames.
        kwargs["pin_dispatch_revision"] = False
        return kwargs

    def _retry_revision_response(
        prior_revision: str,
        current_revision: str,
        revision_matches: bool,
    ) -> dict[str, Any]:
        if not (prior_revision or current_revision):
            return {}
        return {
            "expectedAuthoringRevision": current_revision or None,
            "currentAuthoringRevision": current_revision or None,
            "previousExpectedAuthoringRevision": prior_revision or None,
            "retryTargetsRevision": current_revision or None,
            "revisionState": "current" if revision_matches else "replanned",
            "replanRequired": False,
        }

    @router.get("/api/projects/{project_id}/workers")
    async def get_project_workers(project_id: str) -> list[dict[str, Any]]:
        deps.assert_project(project_id)
        await deps.ensure_pipeline_catchup(project_id)
        return await deps.project_workers_payload(project_id)

    @router.get("/api/projects/{project_id}/events")
    async def get_project_events(
        project_id: str,
        level: str | None = None,
        event: str | None = None,
        since: str | None = None,
        limit: int = 50,
    ) -> dict[str, Any]:
        deps.assert_project(project_id)
        persistence = deps.get_pipeline_events_persistence()
        if persistence is None:
            return {"items": [], "supported": False}
        try:
            rows = await persistence.list_pipeline_events(
                project_id,
                level=level,
                event=event,
                since=since,
                limit=max(1, min(int(limit or 50), 500)),
            )
        except Exception as exc:  # noqa: BLE001 - event feed degrades gracefully
            deps.log_exception(
                "SupabasePersistence",
                "pipeline_events_read_failed",
                exc,
                level=logging.WARNING,
                project_id=project_id,
            )
            return {"items": [], "supported": True, "error": "read_failed"}
        return {"items": [_promote_event_trace_fields(r) for r in rows], "supported": True}

    @router.get("/api/projects/{project_id}/events/{event_id}")
    async def get_project_event_detail(project_id: str, event_id: str) -> dict[str, Any]:
        deps.assert_project(project_id)
        persistence = deps.get_pipeline_events_persistence()
        if persistence is None:
            raise HTTPException(status_code=503, detail="Persistence unavailable")
        try:
            rows = await persistence.select_rows(
                deps.pipeline_events_table,
                filters={"id": f"eq.{event_id}", "project_id": f"eq.{project_id}", "limit": "1"},
            )
        except Exception as exc:  # noqa: BLE001 - mapped to legacy 500
            deps.log_exception(
                "SupabasePersistence",
                "pipeline_event_detail_failed",
                exc,
                level=logging.WARNING,
                project_id=project_id,
            )
            raise HTTPException(status_code=500, detail="read_failed") from exc
        if not rows:
            raise HTTPException(status_code=404, detail="Event not found")
        return _promote_event_trace_fields(rows[0])

    @router.post("/api/projects/{project_id}/workers/cancel")
    async def cancel_project_workers(project_id: str, request: Request) -> dict[str, list[str]]:
        deps.assert_project(project_id)
        cancelled_ids: list[str] = []
        if deps.queue_execution_enabled():
            for job in await deps.active_queue_jobs(project_id):
                # Stoppable, not rewindable. This used to skip every job with
                # no approval rollback — which is all of phase 4, the entity
                # reference render — and answer 200 with an empty list, so the
                # client had no error to fall back on and the images kept
                # coming. cancel_queue_job already treats "nothing to roll
                # back" as a no-op and still writes cancel_requested, which is
                # what the worker polls to kill its subprocess tree.
                if not target_phase_is_user_stoppable(
                    int(job.get("target_phase") or 0), str(job.get("job_key") or "")
                ):
                    continue
                await deps.cancel_queue_job(job, request=request)
                cancelled_ids.append(str(job.get("job_key") or ""))
            return {"cancelled": cancelled_ids}

        for job in list(deps.running_cancellable_jobs()):
            await deps.cancel_ui_pipeline_job(job)
            cancelled_ids.append(str(job.get("id") or ""))
        return {"cancelled": cancelled_ids}

    @router.post("/api/workers/{worker_id}/cancel")
    async def cancel_worker(worker_id: str, request: Request) -> dict[str, str]:
        if deps.queue_execution_enabled():
            persistence = deps.get_pipeline_jobs_persistence()
            if persistence is None:
                raise HTTPException(status_code=503, detail="Queue persistence is unavailable")
            job = await persistence.find_pipeline_job_by_key(worker_id)
            if job is None:
                raise HTTPException(status_code=404, detail=f"Worker '{worker_id}' not found")
            status = str(job.get("status") or "")
            if status not in {"queued", "running"} or not target_phase_is_user_stoppable(
                int(job.get("target_phase") or 0), str(job.get("job_key") or "")
            ):
                raise HTTPException(status_code=409, detail=f"Worker '{worker_id}' cannot be stopped")
            await deps.cancel_queue_job(job, request=request)
            return {"cancelled": worker_id}

        job = deps.ui_pipeline_jobs.get(worker_id)
        if job is None:
            raise HTTPException(status_code=404, detail=f"Worker '{worker_id}' not found")
        # {queued, running}, matching the queue-mode branch above and the
        # `cancellable` flag the local worker payload publishes.
        if str(job.get("status") or "") not in {"running", "queued"} or not target_phase_is_user_stoppable(
            int(job.get("targetPhase") or job.get("target_phase") or 0),
            # A local job carries its operation as `id`.
            str(job.get("job_key") or job.get("id") or ""),
        ):
            raise HTTPException(status_code=409, detail=f"Worker '{worker_id}' cannot be stopped")
        await deps.cancel_ui_pipeline_job(job)
        return {"cancelled": worker_id}

    @router.post("/api/projects/{project_id}/heal-rep-converge")
    async def heal_rep_converge_block(project_id: str) -> dict[str, Any]:
        project_dir = deps.assert_project(project_id)
        persistence = deps.get_pipeline_events_persistence()
        manifest = deps.load_json(project_dir / "project_manifest.json", {})
        result = await deps.maybe_heal_stale_rep_converge_block(
            project_id,
            manifest,
            persistence,
            force=True,
        )
        if result is None:
            raise HTTPException(
                status_code=409,
                detail={
                    "error": "not_blocked_on_rep_converge",
                    "message": (
                        "Project is not currently blocked on phase_2 with "
                        "reason='rep_did_not_converge'."
                    ),
                },
            )
        deps.catchup_last_run.pop(project_id, None)
        return {
            "projectId": project_id,
            "healed": True,
            "fromVersion": result["from_version"],
            "toVersion": result["to_version"],
            "priorCap": result["prior_cap"],
            "clearedJobKeys": result["cleared_job_keys"],
            "healedAt": result["healed_at"],
            "nextStep": (
                "Catch-up will re-queue Phase 2 (preproduction_build) on the "
                "next workspace poll."
            ),
        }

    @router.post("/api/projects/{project_id}/workers/{worker_id}/clear-failure")
    async def clear_worker_failure(project_id: str, worker_id: str) -> dict[str, Any]:
        deps.assert_project(project_id)

        if not deps.queue_execution_enabled():
            raise HTTPException(
                status_code=503,
                detail="Queue execution is disabled; clear-failure only applies to queue-mode jobs.",
            )

        persistence = deps.get_pipeline_events_persistence()
        if persistence is None:
            raise HTTPException(status_code=503, detail="Queue persistence is unavailable")

        get_pipeline_job = getattr(persistence, "get_pipeline_job", None)
        if get_pipeline_job is None:
            raise HTTPException(status_code=503, detail="Queue persistence is unavailable")

        row = await get_pipeline_job(project_id, worker_id)
        if row is None:
            raise HTTPException(status_code=404, detail=f"Worker '{worker_id}' not found")

        payload = dict(row.get("payload") or {}) if isinstance(row.get("payload"), dict) else {}
        status = str(row.get("status") or "").strip().lower()
        is_dead_lettered = bool(payload.get("dead_lettered"))
        is_error = status == "error"
        # Operator escape hatch for a wedged cancel. `cancel_requested` is a
        # request addressed to a worker; if the row was cancelled before any
        # claim (or its worker died mid-cancel) nothing transitions it out and
        # the job key stays unusable for the project. The worker-side sweeper
        # (repair_wedged_cancel_requested_jobs) finalizes these on its own
        # cadence, but an operator should not have to wait for it.
        is_wedged_cancel = status == "cancel_requested"
        if is_wedged_cancel:
            # Same liveness gate the sweeper applies: a cancel a healthy worker
            # is still draining is not wedged, and clearing it here would race
            # the worker's own terminal write.
            owner = _cancel_row_owner(row, payload)
            if await _worker_is_heartbeating(persistence, owner):
                raise HTTPException(
                    status_code=409,
                    detail={
                        "error": "cancel_in_progress",
                        "job_key": worker_id,
                        "status": status,
                        "worker_name": owner,
                        "message": (
                            f"Worker '{owner}' is still heartbeating and draining the "
                            f"cancel for '{worker_id}' - wait for it to finalize."
                        ),
                    },
                )

        if not is_dead_lettered and not is_error and not is_wedged_cancel:
            raise HTTPException(
                status_code=409,
                detail={
                    "error": "not_failed",
                    "job_key": worker_id,
                    "status": status,
                    "message": (
                        f"Worker '{worker_id}' has status '{status}' - "
                        "clear-failure only applies to failed / dead-lettered / "
                        "stuck-cancel rows."
                    ),
                },
            )

        prior_failure_cause = str(payload.get("failure_cause") or "").strip() or None
        prior_attempt_count = int(payload.get("attempt_count") or row.get("attempt_count") or 0)
        cleared_payload = {
            key: value for key, value in payload.items() if key not in _CLEAR_FAILURE_DROP_KEYS
        }
        prior_breaker = payload.get("circuit_breaker")
        if isinstance(prior_breaker, dict) and prior_breaker:
            # Keep the quarantine forensics; just stop them from gating the run.
            cleared_payload["prior_circuit_breaker"] = prior_breaker
        if prior_failure_cause:
            cleared_payload["prior_failure_cause"] = prior_failure_cause
        cleared_payload["failure_cleared_at"] = datetime.now(timezone.utc).isoformat()
        cleared_payload["failure_cleared_prior_attempts"] = prior_attempt_count
        cleared_payload["revision_pin_cleared_at"] = cleared_payload["failure_cleared_at"]
        if not cleared_payload.get("worker_origin"):
            cleared_payload["worker_origin"] = deps.resolve_worker_origin()

        active_phase = int(row.get("active_phase") or 0) or None
        target_phase = int(row.get("target_phase") or 0) or None

        clear_owner = deps.current_request_user_ctx()
        updated = await persistence.update_pipeline_job(
            project_id=project_id,
            job_key=worker_id,
            status="error",
            progress=int(row.get("progress") or 0),
            message=(
                f"Failure cleared (prior attempts: {prior_attempt_count}). "
                "Call /retry to re-queue."
            ),
            active_phase=active_phase,
            target_phase=target_phase,
            cancel_requested=False,
            payload=cleared_payload,
            result=dict(row.get("result") or {}) if isinstance(row.get("result"), dict) else {},
            worker_name=str(row.get("worker_name") or ""),
            owner_user_id=clear_owner.get("id") or None,
            owner_email=clear_owner.get("email") or None,
            attempt_count=0,
            next_eligible_at=None,
            # Without this the preserve pass re-adds every key the dict
            # comprehension above just removed, and clear-failure clears nothing.
            payload_drop_keys=_CLEAR_FAILURE_DROP_KEYS,
        )

        try:
            await persistence.append_pipeline_event(
                project_id=project_id,
                event="worker_job_failure_cleared",
                level="info",
                job_key=worker_id,
                message=(
                    f"Operator cleared failure on '{worker_id}' "
                    f"(prior_attempts={prior_attempt_count}, "
                    f"prior_failure_cause={prior_failure_cause or 'none'})"
                ),
                details={
                    "prior_attempts": prior_attempt_count,
                    "prior_failure_cause": prior_failure_cause,
                    "dead_lettered_was": is_dead_lettered,
                },
            )
        except Exception as exc:  # pragma: no cover - observability only
            deps.log_exception(
                "Queue",
                "worker_job_failure_cleared_event_failed",
                exc,
                level=logging.WARNING,
                project_id=project_id,
                job_key=worker_id,
            )

        return {
            "jobKey": worker_id,
            "projectId": project_id,
            "status": str(updated.get("status") or "error"),
            "priorStatus": status,
            "priorAttemptCount": prior_attempt_count,
            "priorFailureCause": prior_failure_cause,
            "deadLetteredCleared": is_dead_lettered,
            "nextStep": f"POST /api/projects/{project_id}/workers/{worker_id}/retry",
        }

    @router.post("/api/projects/{project_id}/workers/{worker_id}/retry")
    async def retry_worker(project_id: str, worker_id: str) -> dict[str, Any]:
        project_dir = deps.assert_project(project_id)

        if deps.queue_execution_enabled():
            failed_job = await deps.failed_queue_job(project_id, worker_id)
            if failed_job is None:
                persistence = deps.get_pipeline_jobs_persistence()
                if persistence is None:
                    raise HTTPException(status_code=503, detail="Queue persistence is unavailable")
                get_pipeline_job = getattr(persistence, "get_pipeline_job", None)
                job = await get_pipeline_job(project_id, worker_id) if get_pipeline_job is not None else None
                if job is None:
                    raise HTTPException(status_code=404, detail=f"Worker '{worker_id}' not found")
                from web.sidecar_pipeline_jobs import (
                    in_progress_wait_payload,
                    revision_retrack_wait_payload,
                    row_is_revision_retrack,
                )

                job_status = str(job.get("status") or "").strip().lower()
                if job_status in {"running", "queued"}:
                    if row_is_revision_retrack(job):
                        return revision_retrack_wait_payload(worker_id)
                    return in_progress_wait_payload(worker_id)
                # Resume pressed while the stop is still draining. The row only
                # becomes retryable once the owning worker finalizes it to
                # status='error' + cancel_requested=True, which takes at most
                # one worker poll. "Not in a retryable failed state" reads as a
                # bug to anyone who just pressed Stop; say what is actually
                # happening so the Studio can surface a wait, not a failure.
                if str(job.get("status") or "").strip().lower() == "cancel_requested":
                    if _cancel_row_still_draining(job):
                        raise HTTPException(
                            status_code=409,
                            detail={
                                "error": "cancel_in_progress",
                                "job_key": worker_id,
                                "status": "cancel_requested",
                                "message": (
                                    f"Worker '{worker_id}' is still stopping. Wait a moment "
                                    "and resume again."
                                ),
                            },
                        )
                    payload = (
                        dict(job.get("payload") or {})
                        if isinstance(job.get("payload"), dict)
                        else {}
                    )
                    now = datetime.now(timezone.utc)
                    updated_at = parse_utc_datetime(job.get("updated_at"))
                    wedged_age_seconds = (
                        int((now - updated_at).total_seconds()) if updated_at else None
                    )
                    finalize_payload = dict(payload)
                    finalize_payload.update(
                        {
                            "cancelRequested": True,
                            "cancel_finalized_at": now.isoformat(),
                            "cancel_finalized_by": "retry_worker",
                            "cancel_finalized_reason": "cancel_requested_without_worker_heartbeat",
                            "cancel_prior_worker_name": _cancel_row_owner(job, payload) or None,
                            "cancel_prior_updated_at": job.get("updated_at"),
                            "cancel_wedged_age_seconds": wedged_age_seconds,
                        }
                    )
                    fence_expires_at = parse_utc_datetime(
                        job.get("project_fence_expires_at")
                    )
                    fence_token = str(job.get("project_fence_token") or "").strip() or None
                    try:
                        fence_version = (
                            int(job.get("project_fence_version"))
                            if job.get("project_fence_version") is not None
                            else None
                        )
                    except (TypeError, ValueError):
                        fence_version = None
                    progress = int(job.get("progress") or 0)
                    message = str(job.get("message") or "").strip() or "Stopped by user"
                    active_phase = (
                        int(job.get("active_phase") or job.get("target_phase") or 0)
                        or None
                    )
                    target_phase = int(job.get("target_phase") or 0) or None
                    result = (
                        dict(job.get("result") or {})
                        if isinstance(job.get("result"), dict)
                        else {}
                    )
                    held_unexpired = (
                        fence_expires_at is not None and fence_expires_at > now
                    )
                    try:
                        if held_unexpired:
                            transition = getattr(
                                persistence, "transition_pipeline_job_if_owned", None
                            )
                            if not callable(transition):
                                raise HTTPException(
                                    status_code=503,
                                    detail="Queue persistence is unavailable",
                                )
                            finalized = await transition(
                                project_id=project_id,
                                job_key=worker_id,
                                worker_name=_cancel_row_owner(job, payload),
                                project_fence_token=fence_token,
                                project_fence_version=fence_version,
                                status="error",
                                progress=progress,
                                message=message,
                                active_phase=active_phase,
                                target_phase=target_phase,
                                cancel_requested=True,
                                payload=finalize_payload,
                                result=result,
                            )
                        else:
                            recover = getattr(
                                persistence, "recover_stale_pipeline_claim", None
                            )
                            if not callable(recover):
                                raise HTTPException(
                                    status_code=503,
                                    detail="Queue persistence is unavailable",
                                )
                            finalized = await recover(
                                project_id=project_id,
                                job_key=worker_id,
                                observed_lease_token=fence_token,
                                observed_fence_version=fence_version,
                                stale_before=now.isoformat(),
                                status="error",
                                progress=progress,
                                message=message,
                                cancel_requested=True,
                                payload=finalize_payload,
                                result=result,
                            )
                    except HTTPException:
                        raise
                    except Exception:
                        # Fence RPCs return false on decline; a raised 40001
                        # (or any other write failure) must still be 409.
                        raise HTTPException(
                            status_code=409,
                            detail=f"Worker '{worker_id}' is not in a retryable failed state",
                        ) from None
                    if not finalized:
                        raise HTTPException(
                            status_code=409,
                            detail=f"Worker '{worker_id}' is not in a retryable failed state",
                        )
                    failed_job = dict(job)
                    failed_job["status"] = "error"
                    failed_job["cancel_requested"] = True
                    failed_job["payload"] = finalize_payload
                    if job.get("target_phase") is not None:
                        failed_job["target_phase"] = job.get("target_phase")
                if failed_job is None and await asyncio.to_thread(
                    _completed_script_has_unfinished_calls, project_dir, job
                ):
                    # Keep the actual prior completion record. The existing
                    # retry path below still authorizes spend and checks the
                    # current authoring revision before fenced queue dispatch.
                    failed_job = dict(job)
                if failed_job is None and await asyncio.to_thread(
                    _completed_outline_has_source_repair, project_dir, job
                ):
                    failed_job = dict(job)
                if failed_job is None:
                    raise HTTPException(
                        status_code=409,
                        detail=f"Worker '{worker_id}' is not in a retryable failed state",
                    )

            target_phase = int(failed_job.get("target_phase") or 0)
            if target_phase <= 0:
                raise HTTPException(
                    status_code=409,
                    detail=f"Worker '{worker_id}' does not have a retryable target phase",
                )
            # Clear the quarantine BEFORE authorizing spend. Authorizing first
            # would place a credit hold for a job the worker was still going to
            # refuse at claim time -- which is exactly how 16 holds / 226
            # credits accumulated on interknotted.
            prior_revision = _job_expected_authoring_revision(failed_job)
            current_revision, revision_source = await _authoritative_retry_revision(
                project_id, project_dir, failed_job
            )
            revision_matches = bool(
                not current_revision or prior_revision == current_revision
            )
            retry_targets = await _retry_targets(
                failed_job,
                project_dir,
                worker_id,
                allow_persisted_targets=revision_matches,
            )
            await _clear_circuit_breaker_for_retry(project_id, worker_id, failed_job)
            await _release_stale_retry_hold(project_id, worker_id, current_revision)
            # The director stage grant is the spend consent. A legacy gate
            # authorization is a newer row for the same stage and would hide it.
            if not _director_bound_job(failed_job):
                await _authorize_retry_spend(
                    project_dir,
                    worker_id,
                    retry_targets,
                    current_revision,
                    _is_unpaid_post_provider_tail(failed_job),
                )
            revision_after_authorization = _current_retry_authoring_revision(
                project_dir, failed_job, prefer_observed=False
            ) or current_revision
            if (
                revision_source == "local"
                and current_revision
                and revision_after_authorization != current_revision
            ):
                # The revision changed after the captured-A authorization.
                # Compensate any reservation an injected authorizer may have
                # created; an A authorization remains audit evidence but can
                # never finance B because the plan revision is exact-matched.
                await _release_stale_retry_hold(
                    project_id, worker_id, revision_after_authorization
                )
                from web.sidecar_pipeline_jobs import revision_retrack_wait_payload

                return revision_retrack_wait_payload(worker_id)
            spawned = await deps.spawn_pipeline_phase_job(
                worker_id,
                target_phase,
                **_retry_spawn_kwargs(
                    project_dir,
                    worker_id,
                    target_phase,
                    retry_targets,
                    current_revision,
                ),
            )
            return {
                **spawned,
                **_retry_revision_response(
                    prior_revision, current_revision, revision_matches
                ),
            }

        job = deps.ui_pipeline_jobs.get(worker_id)
        retry_job: dict[str, Any] | None = job
        if job is not None:
            if str(job.get("status") or "").strip().lower() != "error":
                raise HTTPException(
                    status_code=409,
                    detail=f"Worker '{worker_id}' is not in a retryable failed state",
                )
            target_phase = int(job.get("targetPhase") or 0)
        else:
            # Local-subprocess state is intentionally in memory while a job
            # is live, but a sidecar restart must not erase the operator's
            # ability to retry a terminal failure. Recover the target from
            # the durable mirrored row first, then from an explicit blocked
            # manifest for installations where local Supabase sync is off.
            persisted_job: dict[str, Any] | None = None
            persistence = deps.get_pipeline_jobs_persistence()
            get_pipeline_job = getattr(persistence, "get_pipeline_job", None)
            if get_pipeline_job is not None:
                persisted_job = await get_pipeline_job(project_id, worker_id)

            if (
                isinstance(persisted_job, dict)
                and str(persisted_job.get("status") or "").strip().lower() == "error"
            ):
                target_phase = int(persisted_job.get("target_phase") or 0)
                retry_job = persisted_job
            else:
                manifest = deps.load_json(project_dir / "project_manifest.json", {})
                target_phase = _blocked_manifest_retry_target(manifest, worker_id) or 0

            if target_phase <= 0:
                if persisted_job is None:
                    raise HTTPException(status_code=404, detail=f"Worker '{worker_id}' not found")
                raise HTTPException(
                    status_code=409,
                    detail=f"Worker '{worker_id}' is not in a retryable failed state",
                )

        if target_phase <= 0:
            raise HTTPException(
                status_code=409,
                detail=f"Worker '{worker_id}' does not have a retryable target phase",
            )
        prior_revision = _job_expected_authoring_revision(retry_job)
        current_revision, revision_source = await _authoritative_retry_revision(
            project_id, project_dir, retry_job
        )
        revision_matches = bool(not current_revision or prior_revision == current_revision)
        retry_targets = await _retry_targets(
            retry_job,
            project_dir,
            worker_id,
            allow_persisted_targets=revision_matches,
        )
        await _release_stale_retry_hold(project_id, worker_id, current_revision)
        if not _director_bound_job(retry_job):
            await _authorize_retry_spend(
                project_dir,
                worker_id,
                retry_targets,
                current_revision,
                _is_unpaid_post_provider_tail(retry_job),
            )
        revision_after_authorization = _current_retry_authoring_revision(
            project_dir, retry_job, prefer_observed=False
        ) or current_revision
        if (
            revision_source == "local"
            and current_revision
            and revision_after_authorization != current_revision
        ):
            await _release_stale_retry_hold(
                project_id, worker_id, revision_after_authorization
            )
            from web.sidecar_pipeline_jobs import revision_retrack_wait_payload

            return revision_retrack_wait_payload(worker_id)
        spawned = await deps.spawn_pipeline_phase_job(
            worker_id,
            target_phase,
            **_retry_spawn_kwargs(
                project_dir,
                worker_id,
                target_phase,
                retry_targets,
                current_revision,
            ),
        )
        return {
            **spawned,
            **_retry_revision_response(
                prior_revision, current_revision, revision_matches
            ),
        }

    if deps.register_retry_worker is not None:
        deps.register_retry_worker(retry_worker)

    return router
