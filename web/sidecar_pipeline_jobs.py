"""Pipeline job utility helpers used by the sidecar app."""
from __future__ import annotations

import json
import re
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID

from pipeline.ensemble.spec import PIPELINE_OPERATIONS

STYLE_MAINTENANCE_OPERATIONS = frozenset(
    {"media_style_change", "media_restyle"}
)

REVISION_RETRACK_CAUSES = frozenset(
    {
        "authoring_revision_mismatch",
        "authoring_revision_replan_required",
    }
)
REVISION_RETRACK_WAIT_COPY = (
    "Story Atom is refreshing the package. Waiting to continue on the current revision."
)
_REVISION_RETRACK_ACTIONS = frozenset(
    {
        "retry_current_revision",
        "replan_retry",
        "wait_current_revision",
    }
)


def _row_payload_dict(row: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(row, dict):
        return {}
    payload = row.get("payload")
    return payload if isinstance(payload, dict) else {}


def row_is_revision_retrack(row: dict[str, Any] | None) -> bool:
    """True when a queue row is only waiting to follow a new Story Atom revision.

    Durable completion facts outrank leftover attempts. A running or errored
    row with this marker is a retrack wait, not a member-facing failure.
    """
    if not isinstance(row, dict):
        return False
    payload = _row_payload_dict(row)
    cause = str(
        payload.get("failure_cause")
        or payload.get("failureCause")
        or payload.get("reason_code")
        or payload.get("reasonCode")
        or payload.get("wait_reason")
        or payload.get("waitReason")
        or row.get("reason_code")
        or row.get("waitReason")
        or ""
    ).strip().lower()
    if cause in REVISION_RETRACK_CAUSES:
        return True
    if bool(payload.get("replanRequired") or payload.get("replan_required")):
        return True
    revision_state = str(
        payload.get("revisionState")
        or payload.get("revision_state")
        or row.get("revisionState")
        or row.get("revision_state")
        or ""
    ).strip().lower()
    if revision_state == "stale":
        return True
    resolution = str(
        payload.get("resolutionAction")
        or payload.get("resolution_action")
        or row.get("resolutionAction")
        or ""
    ).strip().lower()
    if resolution in _REVISION_RETRACK_ACTIONS:
        return True
    message = str(row.get("message") or payload.get("message") or "").lower()
    return "story changes were detected" in message or "revision changed" in message


PREREQUISITE_REFUSAL_CAUSE = "worker_prerequisite_incomplete"
PREREQUISITE_RECOVERY_WAIT_COPY = (
    "An earlier stage finished. Waiting to continue this step."
)
_CONSUMER_REQUIRED_FACTS = {
    "script_generation": "references_complete",
    "frame_generation": "beats_compiled",
}
_CONSUMER_PRODUCER_RECOVERY = {
    "script_generation": ("reference_build", 4, "references"),
    "frame_generation": ("script_generation", 5, "script"),
    "video_generation": ("frame_generation", 5, "frames"),
}
_STALE_RECOVERY_ACTIONS = frozenset({"replan", "retry"})
_STALE_RECOVERY_REASONS = frozenset(
    {
        "artifact_fingerprint_changed",
        "authoring_revision_mismatch",
        "package_stale",
    }
)


def row_is_prerequisite_refusal(row: dict[str, Any] | None) -> bool:
    """True when the worker refused to start because an upstream stage looked incomplete.

    That refusal is a supervisor wait, not a creative failure. Once the
    durable producer fact is true, catchup may re-enqueue the consumer
    instead of asking the member to Retry.
    """
    if not isinstance(row, dict):
        return False
    payload = _row_payload_dict(row)
    execution = row.get("execution") if isinstance(row.get("execution"), dict) else {}
    haystack = " ".join(
        str(part or "").strip().lower()
        for part in (
            payload.get("failure_cause"),
            payload.get("failureCause"),
            payload.get("reason_code"),
            payload.get("reasonCode"),
            payload.get("wait_reason"),
            payload.get("waitReason"),
            payload.get("exception_message"),
            row.get("failureCause"),
            row.get("waitReason"),
            row.get("reason_code"),
            execution.get("reasonCode"),
            row.get("message"),
            payload.get("message"),
        )
        if str(part or "").strip()
    )
    return PREREQUISITE_REFUSAL_CAUSE in haystack


def consumer_producer_fact_ready(project_dir: Path, job_key: str) -> bool:
    """Whether the durable producer fact for this consumer job is already true."""
    required_fact: str | None
    if job_key == "script_generation":
        required_fact = _CONSUMER_REQUIRED_FACTS["script_generation"]
    elif job_key == "frame_generation":
        required_fact = _CONSUMER_REQUIRED_FACTS["frame_generation"]
    elif job_key == "video_generation":
        try:
            from pipeline.storyatom.adapter import storyatom_authors_pages

            required_fact = (
                "stage4_packaged"
                if storyatom_authors_pages(project_dir)
                else "frames_rendered"
            )
        except Exception:
            required_fact = "frames_rendered"
    else:
        return False
    try:
        from pipeline.storyatom.graph_handle import open_story_atom_graph

        story_atom = open_story_atom_graph(project_dir)
        if not story_atom.ready:
            return False
        return bool(story_atom.gate_facts().get(required_fact))
    except Exception:
        return False


def producer_recovery_for_consumer(job_key: str) -> tuple[str, int, str] | None:
    """Producer job, phase, and recovery lane for a blocked consumer."""
    return _CONSUMER_PRODUCER_RECOVERY.get(str(job_key or "").strip())


def stale_lane_retry_targets(recovery: Any, lane: str) -> list[str]:
    """Scoped retry targets when a recovery lane is stale/replanning, not hard-failed.

    ``reconcile_storyatom_production`` emits ``stale`` / ``retryTargets``
    without the workspace-only ``action`` / ``reasonCode`` overlay. Accept
    either shape so catchup can replan from the durable set.
    """
    row = recovery.get(lane) if isinstance(recovery, dict) else None
    if not isinstance(row, dict) or row.get("ready"):
        return []
    action = str(row.get("action") or "").strip().lower()
    reason = str(row.get("reasonCode") or row.get("reason_code") or "").strip().lower()
    stale = row.get("stale") if isinstance(row.get("stale"), list) else []
    targets = row.get("retryTargets") or row.get("retry_targets") or stale
    if not isinstance(targets, list):
        targets = []
    if (
        not stale
        and action not in _STALE_RECOVERY_ACTIONS
        and reason not in _STALE_RECOVERY_REASONS
    ):
        return []
    return list(
        dict.fromkeys(str(item).strip() for item in targets if str(item).strip())
    )


def failed_job_blocks_automatic_catchup(
    row: dict[str, Any] | None,
    *,
    producer_fact_ready: bool,
) -> bool:
    """Whether an error row should keep catchup from re-enqueueing.

    Genuine provider/credit failures still need an explicit Retry. A stale
    prerequisite refusal does not, once the producer fact later completed.
    """
    if row is None:
        return False
    if row_is_prerequisite_refusal(row) and producer_fact_ready:
        return False
    from core.replicate_retry_window import (
        replicate_retry_window_allows_requeue,
        row_is_provider_transient,
    )

    if row_is_provider_transient(row) and replicate_retry_window_allows_requeue(row):
        return False
    return True


def producer_job_blocks_approval(
    row: dict[str, Any] | None,
    *,
    fact_true: bool,
) -> bool:
    """Whether a producer queue row should keep the next review gate closed.

    Durable completion facts outrank leftover attempts. A leftover error,
    or a running row that is only retracing a new authoring revision, must
    not block once the durable gate fact is already true.
    """
    if row is None:
        return not fact_true
    status = str(row.get("status") or "").strip().lower()
    if status in {"complete", "completed", "success", "succeeded"}:
        return False
    if fact_true and status in {"error", "failed"}:
        return False
    if fact_true and row_is_revision_retrack(row):
        return False
    return status not in {"", "complete", "completed", "success", "succeeded"}


def revision_retrack_wait_payload(job_key: str) -> dict[str, Any]:
    return {
        "status": "waiting",
        "jobKey": job_key,
        "reasonCode": "authoring_revision_mismatch",
        "resolutionAction": "wait_current_revision",
        "message": REVISION_RETRACK_WAIT_COPY,
    }


def in_progress_wait_payload(job_key: str) -> dict[str, Any]:
    return {
        "status": "waiting",
        "jobKey": job_key,
        "reasonCode": "already_generating",
        "resolutionAction": "wait",
        "message": "This step is still in progress. Waiting to continue.",
    }


def is_style_maintenance_operation(operation: str) -> bool:
    """Return whether an operation changes style without advancing a phase.

    Style maintenance currently runs in the phase-6 execution environment,
    but it is not a film-render completion and must never inherit the phase-6
    label or approval rewind solely from that scheduling detail.
    """
    return str(operation or "").strip() in STYLE_MAINTENANCE_OPERATIONS


def pipeline_status_for_phase(phase_number: int, job_name: str = "") -> str:
    if job_name == "script_generation":
        return "generating_script"
    if phase_number <= 3:
        return "generating_assets"
    if phase_number == 4:
        return "generating_references"
    if phase_number == 5:
        return "generating_frames"
    return "generating_video"


def _is_atom_outline_job(job_name: str) -> bool:
    return job_name in {"atom_outline", "skeleton_generation"}


def atom_outline_phase_list(scopes: Sequence[str] | None) -> str:
    """The stage-1 waves this scope actually runs, as display text.

    Story Atom v1.5 runs a different stage-1 wave plan per scope
    (``pipeline.storyatom.adapter._SCOPE_STAGE_WAVES``): trailer and comic stop
    after wave 3.5 (containers land in stage 3 as cuts/pages); film includes
    wave 4 (scenes). The progress line must not invent a film-shaped plan for
    a non-film scope — that read as a lost scope during the checks meant to
    catch one.

    Returns "" when the scope is unknown, so the caller can stay silent about
    the phase list rather than guess the film one.
    """
    from pipeline.storyatom.adapter import map_scope, stage_phases

    names = [str(scope or "").strip().lower() for scope in (scopes or [])]
    primary = next((name for name in names if name), "")
    if not primary:
        return ""
    return " → ".join(stage_phases(map_scope(primary))[0])


def default_job_name(job_name: str, target_phase: int) -> str:
    if job_name == "media_style_change":
        return "Media Style Change"
    if job_name == "media_restyle":
        return "Media Style Conversion"
    if _is_atom_outline_job(job_name):
        return "Atom Outline"
    if job_name == "preproduction_build" or target_phase == 3:
        return "Spatial Scene Plan"
    if job_name == "reference_build" or target_phase == 4:
        return "Entity Reference Rendering"
    if job_name == "script_generation":
        return "Script Authoring"
    if job_name == "frame_generation" or target_phase == 5:
        return "Story Atom Frame Images"
    if job_name == "video_generation" or target_phase == 6:
        return "Film Render"
    return job_name.replace("_", " ").title()


def default_job_running_message(
    job_name: str,
    target_phase: int,
    active_phase: int,
    scopes: Sequence[str] | None = None,
) -> str:
    if job_name == "media_style_change":
        return "Applying the selected media style..."
    if job_name == "media_restyle":
        return "Applying the selected style and regenerating affected media..."
    if _is_atom_outline_job(job_name):
        phases = atom_outline_phase_list(scopes)
        return (
            f"Running Story Atom outline ({phases})..."
            if phases
            else "Running Story Atom outline..."
        )
    if job_name == "preproduction_build" or target_phase == 3:
        if active_phase <= 0:
            return "Preparing the spatial scene plan..."
        if active_phase == 1:
            return "Drafting the scene outline..."
        if active_phase == 2:
            return "Building the spatial scene plan..."
        return "Validating the spatial scene graph..."
    if job_name == "reference_build" or target_phase == 4:
        return "Rendering entity reference images..."
    if job_name == "script_generation":
        return "Authoring per-scene beats for script review..."
    if job_name == "frame_generation" or target_phase == 5:
        return "Rendering Story Atom frame images..."
    if job_name == "video_generation" or target_phase == 6:
        return "Rendering film clips from approved frames..."
    return f"Running pipeline phase {active_phase}"


def default_job_complete_message(job_name: str, target_phase: int) -> str:
    if job_name == "media_style_change":
        return "Media style updated"
    if job_name == "media_restyle":
        return "Media style conversion completed"
    if _is_atom_outline_job(job_name):
        return "Atom outline completed (Story Atom stages 1–4)"
    if job_name == "preproduction_build" or target_phase == 3:
        return "Spatial scene plan completed"
    if job_name == "reference_build" or target_phase == 4:
        return "Entity reference rendering completed"
    if job_name == "script_generation":
        return "Script authoring completed"
    if job_name == "frame_generation" or target_phase == 5:
        return "Story Atom frame images completed"
    if job_name == "video_generation" or target_phase == 6:
        return "Film render completed"
    if target_phase >= 0:
        return f"Phase {target_phase} completed"
    return "Pipeline phases completed"


def prelaunch_failure_detail(exc: BaseException) -> str:
    """Render a prelaunch exception for the persisted job row.

    Deliberately only ``str(exc)``: the result is persisted to both the job
    message and ``payload.prelaunchError``, so anything richer (duck-typing on
    ``to_dict``, copying exception attributes) risks lifting a token, endpoint
    or email off an HTTP/storage client straight into a row shown to the user.

    The narrative-graph schema-drift diagnostics this used to unpack died with
    the graphs that raised them.
    """
    return str(exc) or exc.__class__.__name__


#: First phase a user may stop. Every phase the pipeline runs is interruptible:
#: a run the user no longer wants is wasted wall-clock and wasted spend
#: whichever phase it is in, and phase 1 (the Story Atom outline) is one of the
#: longest single stretches in the ladder.
#:
#: This used to be 4, on the reasoning that phase 4 is the first pass to spend
#: real money on image generation. That confused "expensive to let run" with
#: "allowed to stop": phases 1-3 got no Stop button at all
#: (``WorkerStopButton`` hides itself when nothing reports ``cancellable``), so
#: an outline that had gone wrong could only be waited out. It also made the
#: Studio's bridge fallback unreachable for exactly those phases, because that
#: fallback only fires from the button the gate had already hidden.
USER_STOPPABLE_MIN_TARGET_PHASE = 1


def target_phase_is_user_stoppable(target_phase: int, operation: str = "") -> bool:
    """Whether Stop is offered for a job — and honoured when pressed.

    One rule, read by the button and by the endpoint behind it. They used to
    disagree. The worker payload marked every running job from phase 4 up
    ``cancellable``, while the cancel route acted only on the phases that also
    have an approval rollback (5, 6, script authoring). Entity reference
    rendering is phase 4, so Stop was offered for the whole image-generation
    pass, the route skipped the job, and the endpoint answered 200 with an
    empty ``cancelled`` list — no error for the client to fall back on, and the
    render carried on to completion with the button reporting success.

    Stopping and rolling approvals back are separate questions.
    :func:`stop_phase_and_approvals_for_target_phase` answers the second, and
    it is allowed to say "nothing to roll back" about a phase that is still
    perfectly stoppable — a phase-1..4 stop kills the run and keeps whatever
    was produced, because there is no gate above it to retract.
    """
    if operation == "script_generation":
        return True
    return int(target_phase or 0) >= USER_STOPPABLE_MIN_TARGET_PHASE


def stop_phase_and_approvals_for_target_phase(
    target_phase: int,
    operation: str = "",
) -> tuple[int, tuple[str, ...]] | None:
    """Which phase a stop rewinds to, and the approvals it retracts.

    ``None`` means "stop it, but there is nothing to invalidate" — not "this
    cannot be stopped". See :func:`target_phase_is_user_stoppable`.
    """
    if is_style_maintenance_operation(operation):
        return None
    if operation == "script_generation":
        return 5, ("scriptApprovedAt", "timelineApprovedAt", "videoApprovedAt")
    if target_phase >= 6:
        return 6, ("videoApprovedAt",)
    if target_phase == 5:
        return 5, ("timelineApprovedAt", "videoApprovedAt")
    return None


def _video_render_scope_active(project_dir: Path, config: dict[str, Any]) -> bool:
    """Whether the active scope mix renders video (and so ships a final export).

    Mirrors ``sidecar_app._video_render_scope_active``. Scope is an onboarding
    fact, not a graph fact, so it reads the same whether or not the Story Atom
    graph has been authored yet.
    """
    from pipeline.project_runtime_config import project_scopes_from_config

    return bool(
        set(project_scopes_from_config(config)) & {"film", "short_story", "trailer"}
    )


def _comic_render_scope_active(project_dir: Path, config: dict[str, Any]) -> bool:
    """Whether the active scope mix ships the comic deliverable (pages + PDF)."""
    from pipeline.project_runtime_config import project_scopes_from_config

    return "comic" in project_scopes_from_config(config)


def build_pipeline_job_command(
    *,
    executable: str,
    project_id: str,
    target_phase: int,
    operation: str = "",
    skeleton_only: bool = False,
    project_dir: Path | None = None,
) -> list[str]:
    if project_dir is None:
        raise ValueError("project_dir is required to build a pipeline job command")
    config_path = project_dir / "source_files" / "onboarding_config.json"
    try:
        config = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        config = {}
    command = [
        executable,
        "-m",
        "pipeline.ensemble.worker_bridge",
        "--project-dir",
        str(project_dir),
        "--project-id",
        project_id,
        "--target-phase",
        str(target_phase),
    ]
    if operation in PIPELINE_OPERATIONS:
        command.extend(["--operation", operation])
    if skeleton_only:
        command.append("--skeleton-only")
    # Per-scope phase-6 ladder: video scopes render clips and ship the
    # final export; the comic scope renders pages and ships the comic
    # export. worker_bridge derives the child plan from these flags —
    # comic-only mixes drop the clip render but keep the export
    # (render_export assembles the pages zip + PDF).
    if target_phase == 6:
        if _video_render_scope_active(project_dir, config):
            command.append("--compat-through-export")
        if _comic_render_scope_active(project_dir, config):
            command.append("--comic-pages")
    return command


_EXECUTION_STATES = {
    "idle",
    "awaiting_user_gate",
    "queued",
    "replanning",
    "generating",
    "blocked",
    "failed",
    "complete",
    "paused",
}

_REASON_ALIASES = {
    "stale_revision": "worker_build_revision_mismatch",
    "stale_revision_cleared": "worker_build_revision_mismatch",
    "worker_revision_mismatch": "worker_build_revision_mismatch",
    "sidecar_preflight": "sidecar_preflight_wait",
    "preflight": "sidecar_preflight_wait",
    "next_eligible": "retry_backoff",
    "backoff": "retry_backoff",
    "revision_mismatch": "authoring_revision_mismatch",
    "project_fence_busy": "project_execution_fence_busy",
    "project_fence": "project_execution_fence_busy",
}

_REASON_COPY = {
    "storyatom_checkpoint_policy": "Saved story settings need system repair. Restore the original cloud checkpoint settings before continuing; existing work is preserved.",
    "storyatom_output_capacity": "Story authoring needs a capacity repair before another request can be purchased.",
    "storyatom_source_authority": "Story source identity needs repair. Preserved work will not be purchased again.",
    "storyatom_repair_limit": "Story repair stopped at its spending limit. Preserved work needs system review.",
    "storyatom_outcome_unknown": "A previous story request needs reconciliation before work can continue.",
    "storyatom_authoring_incomplete": "Story authoring needs repair. Chronology or another story section is incomplete. Automatic continuation stopped. Preserved work is available for system repair.",
    "authoring_revision_mismatch": REVISION_RETRACK_WAIT_COPY,
    "worker_build_revision_mismatch": "Waiting for an updated worker to become available.",
    "project_execution_fence_busy": "Waiting for another task in this project to finish.",
    "sidecar_preflight_wait": "Checking that generation is ready to start.",
    "retry_backoff": "Waiting briefly before trying again.",
    "gate_authorization_required": "Review and approve this step to continue.",
    "required_reference_missing": "Waiting for required reference media.",
    "parent_artifact_missing": "Waiting for an earlier generated item.",
    "execution_failed": "This step stopped before it finished.",
    "media_authorization_missing": (
        "Morpheus received the authored package, but its media authorization "
        "handoff was missing. No provider call was started."
    ),
    "media_partial_failure": (
        "Some media items did not finish. Morpheus will retry only those "
        "items from the durable checkpoint."
    ),
    "project_path_too_long": (
        "A generated project path exceeded the local Windows path limit. "
        "Restart local development with a shorter data directory, then retry."
    ),
    "provider_configuration_missing": (
        "A required generation provider is not configured. Add the missing "
        "provider credential to the worker, then retry this step."
    ),
    "project_files_missing": (
        "This operation could not find a required project file. Verify the "
        "project's durable data, then retry."
    ),
    "project_files_unreadable": (
        "The worker could not read required project files. Check file access, "
        "then retry."
    ),
    "project_data_invalid": (
        "A required project data file is invalid. Restore or re-author that "
        "project data, then retry."
    ),
    "operation_timed_out": (
        "This operation exceeded its execution time limit. Retry the operation; "
        "if it repeats, inspect the worker activity log."
    ),
    "job_cancelled": "Generation is paused.",
    "already_queued": "Waiting in the generation queue.",
    "already_generating": "Generation is in progress.",
    "complete": "This generation pass completed.",
    "provider_transient": (
        "Things are busy right now. Retrying leftover references shortly."
    ),
    "waiting_for_story_atom": (
        "Some clips are waiting for Story Atom. Ready clips already rendered."
    ),
}

_STORY_ATOM_FAILURE_REASONS = frozenset(
    {
        "waiting_for_story_atom",
        "storyatom_authoring_problem",
        "storyatom_authoring_incomplete",
        "storyatom_repair_limit",
        "storyatom_output_capacity",
        "storyatom_source_authority",
        "storyatom_checkpoint_policy",
        "storyatom_outcome_unknown",
        "storyatom_package_incomplete",
        "storyatom_wrap_incomplete",
        "storyatom_timeout",
    }
)
_MORPHEUS_FAILURE_REASONS = frozenset(
    {
        "authoring_revision_mismatch",
        "authoring_revision_replan_required",
        "media_authorization_missing",
        "media_path_validation",
        "project_execution_fence_busy",
        "project_files_missing",
        "project_files_unreadable",
        "project_path_too_long",
        "sidecar_preflight_wait",
        "supabase_timeout",
        "worker_build_revision_mismatch",
        "worker_prerequisite_incomplete",
    }
)
_PROVIDER_FAILURE_REASONS = frozenset(
    {
        "provider_configuration_missing",
        "media_partial_failure",
        "provider_output_invalid",
        "provider_transient",
        "provider_transport_timeout",
        "replicate_api",
        "xai_api",
    }
)
_ACCOUNT_FAILURE_REASONS = frozenset(
    {"credit_stop", "credits_exhausted", "insufficient_credits", "wallet_exhausted"}
)


def failure_owner_for_reason(reason_code: str) -> str | None:
    """Return the subsystem that owns a typed failure, never guess unknowns."""
    reason = str(reason_code or "").strip().lower()
    if reason in _STORY_ATOM_FAILURE_REASONS:
        return "story_atom"
    if reason in _MORPHEUS_FAILURE_REASONS:
        return "morpheus"
    if reason in _PROVIDER_FAILURE_REASONS:
        return "provider"
    if reason in _ACCOUNT_FAILURE_REASONS:
        return "account"
    return None


_SAFE_FAILURE_CLASSES: dict[str, tuple[str, str]] = {
    "FileNotFoundError": ("project_files_missing", _REASON_COPY["project_files_missing"]),
    "NotADirectoryError": ("project_files_missing", _REASON_COPY["project_files_missing"]),
    "PermissionError": ("project_files_unreadable", _REASON_COPY["project_files_unreadable"]),
    "JSONDecodeError": ("project_data_invalid", _REASON_COPY["project_data_invalid"]),
    "TimeoutError": ("operation_timed_out", _REASON_COPY["operation_timed_out"]),
    "TimeoutExpired": ("operation_timed_out", _REASON_COPY["operation_timed_out"]),
}


def _safe_failure_diagnostic(
    row: dict[str, Any], payload: dict[str, Any]
) -> tuple[str, str, str] | None:
    """Classify a terminal exception without returning paths or raw prose.

    Queue ``message`` is operator evidence and can contain local paths,
    provider bodies, or source excerpts. Studio receives only an allow-listed
    exception class, stable reason code, and recovery copy.
    """
    declared = _row_payload_text(
        row,
        payload,
        "failure_class",
        "failureClass",
        "error_type",
        "errorType",
    )
    candidates = [declared] if declared else []
    message = str(row.get("message") or "")[:4096]
    candidates.extend(
        match.group(1)
        for match in re.finditer(
            r"(?:^|[\s:(])([A-Z][A-Za-z0-9_]*(?:Error|Exception|Expired))(?=[:\s])",
            message,
        )
    )
    for failure_class in candidates:
        mapped = _SAFE_FAILURE_CLASSES.get(failure_class)
        if mapped is not None:
            reason_code, display_message = mapped
            return reason_code, display_message, failure_class
    return None


def _payload_text(payload: dict[str, Any], *keys: str) -> str:
    for key in keys:
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _row_payload_text(row: dict[str, Any], payload: dict[str, Any], *keys: str) -> str:
    """Read a durable column first, then its payload compatibility mirror."""
    value = _payload_text(row, *keys)
    return value or _payload_text(payload, *keys)


def _ms_pending_review(row: dict[str, Any], payload: dict[str, Any]) -> bool:
    """Recognize the worker's parked review protocol, never arbitrary error prose."""
    binding = payload.get("ms_director")
    result = payload.get("ms_director_result")
    if (
        row.get("status") not in {"error", "failed"}
        or payload.get("requiresUserInput") is not True
        or not isinstance(binding, dict)
        or not isinstance(result, dict)
        or binding.get("mode") != "ms.director"
        or binding.get("operation") not in {"prepare", "frames", "clips"}
        or row.get("job_key") != {
            "prepare": "production_prepare", "frames": "frame_generation", "clips": "video_generation",
        }.get(binding.get("operation"))
        or result.get("format") != "ms.director_runtime_result/v1"
        or result.get("status") != "pending_review"
        or result.get("run_id") != binding.get("run_id")
        or result.get("stage") != binding.get("operation")
    ):
        return False
    try:
        UUID(result["run_id"])
        UUID(result["review_id"])
    except (ValueError, TypeError, KeyError, AttributeError):
        return False
    stored_result = row.get("result")
    return stored_result is None or (
        isinstance(stored_result, dict)
        and all(stored_result.get(key) == result.get(key) for key in (
            "format", "status", "run_id", "stage", "review_id",
        ))
    )


def pipeline_execution_state_from_row(row: dict[str, Any] | None) -> dict[str, Any] | None:
    """Project one queue row into a stable, user-safe execution DTO."""
    if not isinstance(row, dict):
        return None
    status = str(row.get("status") or "").strip().lower()
    if not status:
        return None
    payload = row.get("payload") if isinstance(row.get("payload"), dict) else {}
    raw_reason = _row_payload_text(
        row,
        payload,
        "reason_code",
        "reasonCode",
        "wait_reason",
        "waitReason",
        "failure_cause",
        "failureCause",
    ).lower()
    reason_code = _REASON_ALIASES.get(raw_reason, raw_reason)
    pending_review = reason_code == "ms_director_pending_review" and _ms_pending_review(row, payload)
    explicit_state = _payload_text(payload, "execution_state", "executionState").lower()
    cancel_requested = bool(row.get("cancel_requested"))
    revision_state = _row_payload_text(
        row,
        payload,
        "revision_state",
        "revisionState",
    ).lower()
    replan_required = bool(
        payload.get("replanning")
        or payload.get("replan_required")
        or payload.get("replanRequired")
    )

    if cancel_requested or status in {"cancel_requested", "cancelled"}:
        state, reason_code = "paused", reason_code or "job_cancelled"
        if reason_code == "ms_director_pending_review":
            reason_code = "job_cancelled"
    elif reason_code == "authoring_revision_mismatch" or replan_required:
        # Revision fences are a planning transition, even when the durable
        # attempt row is terminal `error`. Calling this a provider failure
        # gives Studio the wrong affordance (Retry instead of refresh/replan).
        state, reason_code = "replanning", "authoring_revision_mismatch"
    elif reason_code == "provider_transient":
        from core.replicate_retry_window import replicate_retry_window_is_waiting

        if replicate_retry_window_is_waiting(row):
            state, reason_code = "blocked", "provider_transient"
        else:
            state, reason_code = "failed", "provider_transient"
    elif reason_code == "waiting_for_story_atom":
        # Leftover Story Atom clips are a wait, never a retry/block. Ready
        # siblings already rendered in this produce claim.
        state, reason_code = "blocked", "waiting_for_story_atom"
    elif pending_review:
        state = "awaiting_user_gate"
    elif explicit_state in _EXECUTION_STATES:
        state = explicit_state
    elif status in {"error", "failed"}:
        state, reason_code = "failed", reason_code or "execution_failed"
    elif status in {"complete", "completed", "success", "succeeded"}:
        state, reason_code = "complete", reason_code or "complete"
    elif reason_code == "gate_authorization_required":
        state = "awaiting_user_gate"
    elif reason_code in {
        "worker_build_revision_mismatch",
        "project_execution_fence_busy",
        "sidecar_preflight_wait",
        "retry_backoff",
        "required_reference_missing",
        "parent_artifact_missing",
    }:
        state = "blocked"
    elif status == "queued":
        state, reason_code = "queued", reason_code or "already_queued"
    elif status == "running":
        state, reason_code = "generating", reason_code or "already_generating"
    else:
        state = "idle"

    safe_failure = (
        _safe_failure_diagnostic(row, payload)
        if state == "failed"
        and reason_code in {"", "unknown", "unclassified", "execution_failed"}
        else None
    )
    if safe_failure is not None:
        reason_code = safe_failure[0]

    retryable = bool(
        payload.get(
            "retryable",
            state in {"failed", "paused"}
            and not bool(payload.get("dead_lettered")),
        )
    )
    resolution_action = _payload_text(
        payload,
        "resolution_action",
        "resolutionAction",
    )
    if state == "replanning" and reason_code == "authoring_revision_mismatch":
        # A terminal attempt has no worker left to perform an implicit replan.
        # Preserve the supported action instead of inventing active recovery.
        retryable = status in {"error", "failed"} and not bool(payload.get("dead_lettered"))
        resolution_action = "retry_current_revision" if retryable else "wait_current_revision"
    if reason_code == "provider_transient":
        from core.replicate_retry_window import WAIT_PROVIDER_RETRY

        retryable = True
        if state == "blocked":
            if resolution_action in {"", "retry"}:
                resolution_action = WAIT_PROVIDER_RETRY
        else:
            resolution_action = "retry"
    if reason_code == "waiting_for_story_atom":
        retryable = False
        resolution_action = "wait_story_atom"
    if pending_review and state == "awaiting_user_gate":
        retryable = False
        resolution_action = "review_production"
    action = {
        "awaiting_user_gate": "review_gate",
        "replanning": "wait",
        "failed": "retry",
        "paused": "resume",
    }.get(state, "wait" if state in {"queued", "generating", "blocked"} else "none")
    if state == "replanning" and retryable:
        action = "retry"
    requires_user_input = payload.get("requires_user_input", payload.get("requiresUserInput"))
    recovery_mode = payload.get("recovery_mode", payload.get("recoveryMode"))
    if reason_code in {"storyatom_authoring_incomplete", "storyatom_repair_limit", "storyatom_outcome_unknown", "storyatom_output_capacity", "storyatom_source_authority", "storyatom_checkpoint_policy"} and state == "failed":
        requires_user_input = False
        recovery_mode = recovery_mode if recovery_mode in {"automatic", "system"} else "system"
    if requires_user_input is False and recovery_mode in {"automatic", "system"}:
        retryable, action = False, "none"
        resolution_action = "system_contract_repair"
    current_revision = _row_payload_text(
        row,
        payload,
        "current_authoring_revision",
        "currentAuthoringRevision",
    )
    input_revision = _row_payload_text(
        row,
        payload,
        "input_authoring_revision",
        "inputAuthoringRevision",
    )
    package_revision = _row_payload_text(
        row,
        payload,
        "package_authoring_revision",
        "packageAuthoringRevision",
    )
    expected_revision = _row_payload_text(
        row,
        payload,
        "job_expected_authoring_revision",
        "jobExpectedAuthoringRevision",
        "expected_authoring_revision",
        "expectedAuthoringRevision",
        "authoring_revision",
        "authoringRevision",
    )
    retry_scope_revision = _row_payload_text(
        row,
        payload,
        "retry_scope_revision",
        "retryScopeRevision",
    )
    comparison_revision = expected_revision or input_revision or package_revision
    compared = bool(current_revision and comparison_revision)
    revisions = {
        "current": current_revision or None,
        "package": package_revision or None,
        "input": input_revision or None,
        "expected": expected_revision or None,
        "retryScope": retry_scope_revision or None,
        "match": current_revision == comparison_revision if compared else None,
    }
    fence_version = row.get("project_fence_version")
    fence_expires_at = _row_payload_text(
        row,
        payload,
        "project_fence_expires_at",
        "projectFenceExpiresAt",
    )
    blocked_by_job_key = _row_payload_text(
        row,
        payload,
        "blocked_by_job_key",
        "blockedByJobKey",
    )
    fence = (
        {
            "version": fence_version,
            "expiresAt": fence_expires_at or None,
            "blockedByJobKey": blocked_by_job_key or None,
        }
        if fence_version is not None or fence_expires_at or blocked_by_job_key
        else None
    )
    projected = {
        "state": state,
        "readiness": _payload_text(payload, "package_readiness", "packageReadiness", "readiness")
        or ("stale" if state == "replanning" else None),
        "reasonCode": reason_code or None,
        "failureOwner": failure_owner_for_reason(reason_code),
        "requiresUserInput": requires_user_input if isinstance(requires_user_input, bool) else None,
        "recoveryMode": recovery_mode if recovery_mode in {"automatic", "system"} else None,
        "displayMessage": (
            "Review the generated production draft to continue."
            if pending_review and state == "awaiting_user_gate"
            else safe_failure[1]
            if safe_failure is not None
            else (
                "Story changes need a new plan. Resume this step to continue."
                if state == "replanning" and retryable
                else "Things are busy right now. Try again when provider capacity recovers."
                if reason_code == "provider_transient" and state == "failed"
                else _REASON_COPY.get(reason_code)
            )
        )
        or {
            "queued": _REASON_COPY["already_queued"],
            "generating": _REASON_COPY["already_generating"],
            "complete": _REASON_COPY["complete"],
            "failed": _REASON_COPY["execution_failed"],
        }.get(state, "Waiting for the next pipeline step."),
        "action": action,
        "retryable": retryable,
        "lane": _payload_text(
            payload,
            "selected_execution_lane",
            "selectedExecutionLane",
            "execution_lane",
            "executionLane",
            "lane",
        )
        or None,
        "jobKey": str(row.get("job_key") or row.get("id") or "").strip() or None,
        "packageId": _payload_text(payload, "package_id", "packageId") or None,
        "revisions": revisions,
        "revisionState": revision_state or None,
        "replanRequired": replan_required,
        "resolutionAction": resolution_action or None,
        "fence": fence,
        "updatedAt": str(row.get("updated_at") or row.get("updatedAt") or "").strip()
        or None,
    }
    if safe_failure is not None:
        projected["failureClass"] = safe_failure[2]
    return projected


def pipeline_job_status_from_row(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if not isinstance(row, dict):
        return None
    status = str(row.get("status") or "").strip().lower()
    if not status:
        return None
    payload = row.get("payload") if isinstance(row.get("payload"), dict) else {}
    return {
        "status": status,
        "updated_at": str(row.get("updated_at") or ""),
        "message": str(row.get("message") or ""),
        "payload": payload,
        "cancel_requested": bool(row.get("cancel_requested")),
        "execution": pipeline_execution_state_from_row(row),
    }


def parse_utc_datetime(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def queue_completion_covers_dirty_state(
    row: dict[str, Any] | None,
    *,
    target_phase: int,
    invalidations: dict[str, Any],
) -> bool:
    if str((row or {}).get("status") or "").strip().lower() != "complete":
        return False
    try:
        completed_target = int((row or {}).get("target_phase") or 0)
    except (TypeError, ValueError):
        completed_target = 0
    if completed_target < target_phase:
        return False

    completed_at = parse_utc_datetime(
        (row or {}).get("updated_at")
        or (row or {}).get("completed_at")
        or (row or {}).get("created_at")
    )
    if completed_at is None:
        return False

    for key, payload in (invalidations or {}).items():
        text_key = str(key)
        if not text_key.startswith("phase_") or not text_key[6:].isdigit():
            continue
        phase_number = int(text_key.split("_", 1)[1])
        if phase_number > target_phase:
            continue
        dirty_at = parse_utc_datetime((payload or {}).get("dirtyAt"))
        if dirty_at is None or dirty_at > completed_at:
            return False
    return True
