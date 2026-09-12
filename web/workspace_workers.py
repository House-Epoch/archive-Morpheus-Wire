"""Queue workers attached to a gateway workspace snapshot.

The sidecar already injects this list after ``build_workspace_snapshot``.
Production Studio talks to the gateway, which previously returned the
snapshot's hardcoded empty ``workers`` array. The ProgressButton then
never saw the failed ``frame_generation`` row, so it stayed disabled on
"waiting to start" while the directory card already said Needs attention.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any

LOGGER = logging.getLogger("morpheuswire-gateway")

STATUS_UNAVAILABLE_WORKER_ID = "pipeline-queue-status"
_STATUS_UNAVAILABLE_DETAIL = (
    "Pipeline queue status is temporarily unavailable. Reconnecting…"
)


def workspace_status_unavailable_worker() -> dict[str, Any]:
    """Return a safe, non-queueable row when queue state cannot be read.

    An empty worker list means that the queue was read successfully and no
    work exists. Conflating that with a read failure made Studio infer state
    from the project phase and could present a transport control for work whose
    status was actually unknown. This sentinel is deliberately not a durable
    job id and therefore never offers Retry/Pause/Cancel.
    """
    return {
        "id": STATUS_UNAVAILABLE_WORKER_ID,
        "name": "Pipeline Queue",
        "status": "error",
        "progress": 0,
        "message": "Pipeline queue status unavailable",
        "cancellable": False,
        "subProgress": {
            "kind": "status_unavailable",
            "retryable": False,
            "lastFailureMessage": _STATUS_UNAVAILABLE_DETAIL,
        },
        "execution": {
            "state": "blocked",
            "readiness": None,
            "reasonCode": "pipeline_queue_status_unavailable",
            "displayMessage": _STATUS_UNAVAILABLE_DETAIL,
            "action": "wait",
            "retryable": False,
            "source": "pipeline_queue",
        },
    }


def _worker_expected_revision(worker: dict[str, Any]) -> str:
    execution = worker.get("execution") if isinstance(worker.get("execution"), dict) else {}
    revisions = (
        execution.get("revisions")
        if isinstance(execution.get("revisions"), dict)
        else {}
    )
    return str(
        worker.get("expectedAuthoringRevision")
        or worker.get("expected_authoring_revision")
        or revisions.get("expected")
        or ""
    ).strip()


def _sanitize_worker_capabilities(worker: dict[str, Any]) -> None:
    """Remove private execution-lease capability fields in-place."""
    for key in (
        "projectFenceToken",
        "project_fence_token",
        "fenceToken",
        "fence_token",
        "projectFence",
        "project_fence",
    ):
        worker.pop(key, None)
    if not isinstance(worker.get("execution"), dict):
        return
    execution = dict(worker["execution"])
    execution.pop("projectFence", None)
    execution.pop("project_fence", None)
    if isinstance(execution.get("fence"), dict):
        fence = dict(execution["fence"])
        for key in ("token", "fenceToken", "fence_token"):
            fence.pop(key, None)
        execution["fence"] = fence
    worker["execution"] = execution


def _aligned_execution_from_worker(
    worker: dict[str, Any],
    execution: dict[str, Any],
) -> dict[str, Any]:
    """Clear a historical revision failure once the durable fence is current."""
    status = str(worker.get("status") or "").strip().lower()
    state, reason_code, display_message, action, retryable = {
        "queued": (
            "queued",
            "already_queued",
            "Waiting in the generation queue.",
            "wait",
            False,
        ),
        "running": (
            "generating",
            "already_generating",
            "Generation is in progress.",
            "wait",
            False,
        ),
        "idle": (
            "idle",
            None,
            "Waiting for the next pipeline step.",
            "none",
            False,
        ),
        "paused": (
            "paused",
            "job_cancelled",
            "Generation is paused.",
            "resume",
            True,
        ),
        "error": (
            "failed",
            "execution_failed",
            "This step stopped before it finished.",
            "retry",
            True,
        ),
        "failed": (
            "failed",
            "execution_failed",
            "This step stopped before it finished.",
            "retry",
            True,
        ),
        "complete": (
            "complete",
            "complete",
            "This generation pass completed.",
            "none",
            False,
        ),
        "completed": (
            "complete",
            "complete",
            "This generation pass completed.",
            "none",
            False,
        ),
    }.get(
        status,
        (
            "idle",
            None,
            "Waiting for the next pipeline step.",
            "none",
            False,
        ),
    )
    return {
        **execution,
        "state": state,
        "readiness": None,
        "reasonCode": reason_code,
        "displayMessage": display_message,
        "action": action,
        "retryable": retryable,
        "replanRequired": False,
        "resolutionAction": None,
    }


def _clear_historical_failure_evidence(
    worker: dict[str, Any],
    execution: dict[str, Any],
) -> dict[str, Any]:
    """Discard exact failures from a superseded attempt or waiting state."""
    worker.pop("failedItems", None)
    worker.pop("retryTargets", None)
    if "failedCount" in worker:
        worker["failedCount"] = 0
    cleaned = dict(execution)
    cleaned.pop("retryTargets", None)
    return cleaned


def apply_worker_revision_overlay(
    workers: list[dict[str, Any]],
    *,
    current_revision: str | None,
    revision_available: bool = True,
) -> list[dict[str, Any]]:
    """Fold expected-vs-current revision evidence into typed worker DTOs.

    The queue row owns ``expectedAuthoringRevision`` while Story Atom owns the
    current revision. Gateway and sidecar must compare those facts before a
    workspace execution summary is selected; otherwise a raw ``queued`` status
    can hide the actionable replan fence. Project-fence waiting remains
    orthogonal and has higher transport precedence than revision recovery.
    """
    current = str(current_revision or "").strip()
    for worker in workers:
        if not isinstance(worker, dict):
            continue
        # The execution-fence token is a private lease capability. Only its
        # expiry and blocking job key are member-facing diagnostics.
        _sanitize_worker_capabilities(worker)

        expected = _worker_expected_revision(worker)
        if not expected:
            continue

        execution = (
            dict(worker.get("execution"))
            if isinstance(worker.get("execution"), dict)
            else {}
        )
        existing_revisions = (
            execution.get("revisions")
            if isinstance(execution.get("revisions"), dict)
            else {}
        )
        revisions = {
            **existing_revisions,
            "current": current or None,
            "expected": expected,
            "match": current == expected if current else None,
        }
        status = str(worker.get("status") or "").strip().lower()
        if status in {"complete", "completed", "success", "succeeded"}:
            # A finished job already executed against its expected revision.
            # A stale web-pod Story Atom tree must not reopen retry on it.
            revision_state = "current"
        elif status in {"error", "failed"}:
            from web.sidecar_pipeline_jobs import row_is_revision_retrack

            # A leftover mismatch is Story Atom recovery, not a member-facing
            # crash. Keep genuine provider errors as the recorded failure so
            # web-pod hash drift cannot invent a "story changed" retry.
            if row_is_revision_retrack(worker) or str(
                execution.get("reasonCode") or ""
            ).strip().lower() == "authoring_revision_mismatch":
                revision_state = (
                    "current" if current and current == expected else "stale"
                )
            else:
                revision_state = "current"
        elif status in {"running", "claimed", "processing", "in_progress"} and not (
            str(execution.get("reasonCode") or "").strip().lower()
            == "authoring_revision_mismatch"
            or str(worker.get("waitReason") or "").strip().lower()
            == "authoring_revision_mismatch"
        ):
            # Authoring jobs legitimately change Story Atom's tree while they
            # run.  The queue revision fences the input captured at claim time;
            # it is not an immutable hash of the job's own outputs.  Only a
            # mismatch persisted by the worker is actionable during execution.
            revision_state = "current"
        elif current:
            revision_state = "current" if current == expected else "stale"
        else:
            revision_state = "missing" if revision_available else "unavailable"

        worker["expectedAuthoringRevision"] = expected
        worker["currentAuthoringRevision"] = current or None
        worker["revisionState"] = revision_state
        worker["replanRequired"] = revision_state == "stale"

        if status in {"error", "failed"}:
            # Retain revision diagnostics without turning a terminal attempt
            # into an active refresh or replacing its classified repair action.
            worker["execution"] = {
                **execution,
                "revisions": revisions,
                "revisionState": revision_state,
                "replanRequired": revision_state == "stale",
            }
            if "resolutionAction" in execution:
                worker["resolutionAction"] = execution["resolutionAction"]
            continue

        wait_reason = str(worker.get("waitReason") or "").strip().lower()
        project_fence_wait = bool(
            wait_reason in {"project_fence", "project_execution_fence_busy"}
            or worker.get("blockedByJobKey")
        )
        if project_fence_wait:
            execution = _clear_historical_failure_evidence(worker, execution)
            worker["waitReason"] = "project_execution_fence_busy"
            worker["message"] = "Waiting for another task in this project to finish."
            worker["execution"] = {
                **execution,
                "state": "blocked",
                "reasonCode": "project_execution_fence_busy",
                "displayMessage": "Waiting for another task in this project to finish.",
                "action": "wait",
                "retryable": False,
                "revisions": revisions,
                "revisionState": revision_state,
                "replanRequired": revision_state == "stale",
                "fence": {
                    **(
                        execution.get("fence")
                        if isinstance(execution.get("fence"), dict)
                        else {}
                    ),
                    "expiresAt": worker.get("projectFenceExpiresAt"),
                    "blockedByJobKey": worker.get("blockedByJobKey"),
                },
            }
            continue

        if revision_state == "stale":
            execution = _clear_historical_failure_evidence(worker, execution)
            from web.sidecar_pipeline_jobs import REVISION_RETRACK_WAIT_COPY

            # Story Atom self-recovery is expected to move the fingerprint.
            # Keep this a wait, not a member retry, so Studio continues
            # instead of toasting a client-side failure.
            worker["resolutionAction"] = "wait_current_revision"
            worker["waitReason"] = "authoring_revision_mismatch"
            worker["message"] = REVISION_RETRACK_WAIT_COPY
            worker["execution"] = {
                **execution,
                "state": "replanning",
                "readiness": "stale",
                "reasonCode": "authoring_revision_mismatch",
                "displayMessage": REVISION_RETRACK_WAIT_COPY,
                "action": "wait",
                "retryable": False,
                "revisions": revisions,
                "revisionState": "stale",
                "replanRequired": True,
                "resolutionAction": "wait_current_revision",
            }
            continue

        if revision_state in {"missing", "unavailable"}:
            execution = _clear_historical_failure_evidence(worker, execution)
            worker["waitReason"] = "authoring_revision_unavailable"
            worker["message"] = (
                "Checking the current story revision before generation starts."
            )
            worker["execution"] = {
                **execution,
                "state": "blocked",
                "readiness": None,
                "reasonCode": "authoring_revision_unavailable",
                "displayMessage": (
                    "Checking the current story revision before generation starts."
                ),
                "action": "wait",
                "retryable": False,
                "revisions": revisions,
                "revisionState": revision_state,
                "replanRequired": False,
            }
            continue

        if (
            execution.get("reasonCode") == "authoring_revision_mismatch"
            or execution.get("revisionState") == "stale"
        ):
            execution = _clear_historical_failure_evidence(worker, execution)
            execution = _aligned_execution_from_worker(worker, execution)
            worker["resolutionAction"] = None
            worker["waitReason"] = execution.get("reasonCode")
            worker["message"] = execution["displayMessage"]
        worker["execution"] = {
            **execution,
            "revisions": revisions,
            "revisionState": "current",
            "replanRequired": False,
        }
    return workers


def overlay_project_worker_revisions(
    workers: list[dict[str, Any]],
    project_dir: Path,
) -> list[dict[str, Any]]:
    """Read Story Atom's authority once, then apply the shared overlay."""
    if not any(
        isinstance(worker, dict) and _worker_expected_revision(worker)
        for worker in workers
    ):
        # Still apply the capability scrub even when no revision-bound row
        # requires a Story Atom authority lookup.
        return apply_worker_revision_overlay(
            workers,
            current_revision=None,
            revision_available=True,
        )
    try:
        from pipeline.storyatom.consumption import resolve_presentation_revision

        current, _source, available = resolve_presentation_revision(project_dir)
    except Exception as exc:  # noqa: BLE001 - status becomes typed unavailable
        LOGGER.warning(
            "workspace_worker_revision_unavailable error_type=%s",
            type(exc).__name__,
        )
        return apply_worker_revision_overlay(
            workers,
            current_revision=None,
            revision_available=False,
        )
    overlaid = apply_worker_revision_overlay(
        workers,
        current_revision=current or None,
        revision_available=available,
    )
    try:
        from pipeline.storyatom.progression import (
            apply_classifications_to_workers,
            evaluate_progression,
        )

        snapshot = evaluate_progression(project_dir, jobs=overlaid)
        return apply_classifications_to_workers(overlaid, snapshot)
    except Exception:  # noqa: BLE001 - revision overlay is still valid
        LOGGER.warning(
            "workspace_worker_progression_overlay_failed dir=%s",
            project_dir,
            exc_info=True,
        )
        return overlaid


def _safe_failure_code(value: Any) -> str:
    text = str(value or "").strip()
    # Exception class and contract-code tokens are useful diagnostics without
    # exposing provider prose, URLs, paths, or response bodies in Studio.
    if re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]{1,79}", text):
        return text
    return "execution_failed"


def _failed_items_from_row(row: dict[str, Any]) -> list[dict[str, Any]]:
    payload = row.get("payload") if isinstance(row.get("payload"), dict) else {}
    candidates = (
        payload.get("failedItems"),
        payload.get("failed_items"),
        (row.get("result") or {}).get("failed") if isinstance(row.get("result"), dict) else None,
    )
    for value in candidates:
        if not isinstance(value, list):
            continue
        items: list[dict[str, Any]] = []
        for entry in value:
            if isinstance(entry, dict):
                item_id = str(entry.get("id") or entry.get("cid") or "").strip()
                if not item_id:
                    continue
                items.append(
                    {
                        "id": item_id,
                        "kind": str(entry.get("kind") or "media").strip() or "media",
                        "status": str(entry.get("status") or "failed").strip() or "failed",
                        "errorType": _safe_failure_code(
                            entry.get("errorCode")
                            or entry.get("code")
                            or entry.get("errorType")
                        ),
                        "reasonCode": _safe_failure_code(
                            entry.get("errorCode")
                            or entry.get("code")
                            or entry.get("errorType")
                        ),
                        "displayMessage": "This media item did not finish.",
                    }
                )
            else:
                item_id = str(entry or "").strip()
                if item_id:
                    items.append(
                        {
                            "id": item_id,
                            "kind": "media",
                            "status": "failed",
                            "errorType": "execution_failed",
                            "reasonCode": "execution_failed",
                            "displayMessage": "This media item did not finish.",
                        }
                    )
        if items:
            return items
    return []


async def workspace_queue_workers(
    project_id: str,
    *,
    http_client: Any | None = None,
) -> list[dict[str, Any]]:
    """Return Studio worker payloads for every durable queue row.

    Origin filtering is a claim-isolation rule, not a display rule: the
    operator must see a terminal error even if the row's worker_origin
    does not match this process.

    Failed media ids are promoted to ``retryTargets``. The retry endpoint may
    still enqueue the stage operation as one job, but the media workflow itself
    is expected-vs-durable and prices/renders only missing or stale units. This
    field tells Studio exactly what the recovery is about instead of presenting
    a 56-frame stage as one opaque failure.
    """
    if not str(project_id or "").strip():
        return []
    try:
        from persistence import get_pipeline_jobs_persistence
        from web.sidecar_pipeline_jobs import default_job_name, pipeline_job_status_from_row
        from web.sidecar_worker_payloads import (
            filter_superseded_pipeline_error_rows,
            supabase_job_to_worker_payload,
        )
    except Exception as exc:  # noqa: BLE001 - workspace must still open
        LOGGER.warning(
            "workspace_queue_workers_import_failed error_type=%s",
            type(exc).__name__,
        )
        return [workspace_status_unavailable_worker()]

    persistence = (
        get_pipeline_jobs_persistence(http_client)
        if http_client is not None
        else get_pipeline_jobs_persistence()
    )
    if persistence is None:
        return [workspace_status_unavailable_worker()]
    try:
        rows = await persistence.list_pipeline_jobs(project_id, include_terminal=True)
    except Exception as exc:  # noqa: BLE001 - status decoration must not fail open
        LOGGER.warning(
            "workspace_queue_workers_list_failed project_id=%s error_type=%s",
            project_id,
            type(exc).__name__,
        )
        return [workspace_status_unavailable_worker()]
    if not isinstance(rows, list):
        LOGGER.warning(
            "workspace_queue_workers_invalid_response project_id=%s",
            project_id,
        )
        return [workspace_status_unavailable_worker()]
    rows = filter_superseded_pipeline_error_rows(rows)
    workers: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        try:
            worker = supabase_job_to_worker_payload(
                row,
                queue_position=None,
                default_job_name=default_job_name,
                pipeline_job_status_from_row=pipeline_job_status_from_row,
                job_sub_progress=lambda *_args, **_kwargs: None,
            )
            failed_items = _failed_items_from_row(row)
            prior_execution = (
                worker.get("execution")
                if isinstance(worker.get("execution"), dict)
                else {}
            )
            # A requeued/replanned row can retain failedItems from its previous
            # attempt until the next heartbeat replaces the payload. Those
            # diagnostics must never turn a typed queue/fence/replan state back
            # into a red failure in the member API. Only the authoritative
            # execution state may promote exact retry targets.
            if failed_items and prior_execution.get("state") == "failed":
                worker["failedItems"] = failed_items
                worker["retryTargets"] = list(
                    dict.fromkeys(item["id"] for item in failed_items if item.get("id"))
                )
                worker["failedCount"] = max(
                    int(worker.get("failedCount") or 0), len(failed_items)
                )
                worker["execution"] = {
                    **prior_execution,
                    "retryTargets": list(worker["retryTargets"]),
                }
            workers.append(worker)
        except Exception as exc:  # noqa: BLE001 - one bad row must not hide the rest
            LOGGER.warning(
                "workspace_queue_workers_row_failed project_id=%s error_type=%s",
                project_id,
                type(exc).__name__,
            )
    return workers
