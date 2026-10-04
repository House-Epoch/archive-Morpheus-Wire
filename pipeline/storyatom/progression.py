"""One progression policy for every Story Atom Studio stage.

Authority, highest first:

    AUTHORED     Story Atom story revision through scenes/beats/events
    PRODUCTION   durable Morpheus artifacts and completion facts
    EXECUTION    active worker/job state only
    PRESENTATION workspace overlay and Studio

A stale queue row never overrides a durable completion fact. A web pod that
cannot reconstruct a package never rewrites a worker result. Studio is a
projection of this policy, not another authority.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Mapping

from pipeline.storyatom.consumption import ConsumedHandoff, consume_handoff
from pipeline.storyatom.diagnostics import ExecutionDiagnostic
from pipeline.storyatom.operation_contracts import target_phase_for_operation

LOGGER = logging.getLogger(__name__)

AUTHORITY_AUTHORED = "authored"
AUTHORITY_PRODUCTION = "production"
AUTHORITY_EXECUTION = "execution"
AUTHORITY_PRESENTATION = "presentation"

STATUS_COMPLETE = "complete"
STATUS_FAILED_BLOCKING = "failed_blocking"
STATUS_FAILED_NONBLOCKING = "failed_nonblocking"
STATUS_INCOMPLETE = "incomplete"
STATUS_WAITING = "waiting"
STATUS_DEGRADED = "degraded"
STATUS_CANCELLED = "cancelled"
STATUS_CREDIT_STOP = "credit_stop"
STATUS_GENERATING = "generating"
STATUS_QUEUED = "queued"
STATUS_AWAITING_GATE = "awaiting_user_gate"

ACTIVE_JOB_STATUSES = frozenset({"queued", "running", "idle"})
FAILED_JOB_STATUSES = frozenset({"error", "failed"})
COMPLETE_JOB_STATUSES = frozenset({"complete", "completed", "success", "succeeded"})
CANCELLED_JOB_STATUSES = frozenset({"cancelled", "canceled", "paused"})

CREDIT_STOP_CODES = frozenset(
    {
        "insufficient_credits",
        "credit_stop",
        "wallet_exhausted",
        "credits_exhausted",
    }
)
CANCEL_CODES = frozenset(
    {"job_cancelled", "cancelled", "canceled", "user_stop", "user_cancelled"}
)

_APPROVAL_KEYS = {
    "outline": "skeletonApprovedAt",
    "entity": "preAssetsApprovedAt",
    "references": "referencesApprovedAt",
    "script": "scriptApprovedAt",
    "timeline": "timelineApprovedAt",
    "video": "videoApprovedAt",
}

_JOB_TO_STAGE = {
    "atom_outline": "outline",
    "skeleton_generation": "outline",
    "preproduction_build": "entity",
    "reference_build": "references",
    "script_generation": "script",
    "frame_generation": "frames",
    "video_generation": "video",
    "export": "export",
}

CONSUMER_UPSTREAM_OPERATIONS = {
    "script_generation": ("reference_build",),
    "frame_generation": ("script_generation",),
    "video_generation": ("script_generation", "frame_generation"),
}
PREREQUISITE_REFUSAL_CODE = "worker_prerequisite_incomplete"
PREREQUISITE_RECOVERY_WAIT_COPY = (
    "An earlier stage finished. Waiting to continue this step."
)

# Operation identity is authoritative. Numeric phases are compatibility/display
# metadata read from the same OperationContract used by gates and queue routing.
_STAGE_TO_JOB = {
    "outline": ("atom_outline", target_phase_for_operation("atom_outline")),
    "entity": ("preproduction_build", target_phase_for_operation("preproduction_build")),
    "references": ("reference_build", target_phase_for_operation("reference_build")),
    "script": ("script_generation", target_phase_for_operation("script_generation")),
    "frames": ("frame_generation", target_phase_for_operation("frame_generation")),
    "video": ("video_generation", target_phase_for_operation("video_generation")),
    "export": ("export", target_phase_for_operation("export")),
}

_STATUS_TO_WORKSPACE = {
    "outline": "skeleton_review",
    "entity": "entity_review",
    "references": "reference_review",
    "script": "script_review",
    "frames": "timeline_review",
    "video": "video_review",
    "export": "complete",
}

_STATUS_PROGRESS = {
    "onboarding": 2,
    "skeleton_review": 20,
    "generating_assets": 30,
    "entity_review": 42,
    "generating_references": 50,
    "reference_review": 58,
    "generating_script": 62,
    "script_review": 66,
    "generating_frames": 70,
    "timeline_review": 75,
    "generating_video": 85,
    "video_review": 92,
    "generating_export": 96,
    "complete": 100,
}

# Durable machine states. Retries live inside operations; they do not rename
# the project's progression state.
_WORKSPACE_TO_MACHINE = {
    "onboarding": "OUTLINE_RUNNING",
    "skeleton_review": "OUTLINE_READY",
    "generating_assets": "PREPRODUCTION_RUNNING",
    "entity_review": "ENTITY_READY",
    "generating_references": "REFERENCES_RUNNING",
    "reference_review": "REFERENCES_READY",
    "generating_script": "SCRIPT_RUNNING",
    "script_review": "SCRIPT_READY",
    "generating_frames": "FRAMES_RUNNING",
    "timeline_review": "TIMELINE_READY",
    "generating_video": "VIDEO_RUNNING",
    "video_review": "VIDEO_READY",
    "generating_export": "EXPORTING",
    "complete": "EXPORTED",
}


def _text(value: Any) -> str:
    return str(value or "").strip()


def _approved(approvals: Mapping[str, Any], gate: str) -> bool:
    # A later timestamp cannot grant an earlier review, especially after a
    # withdrawal. Retained exact stamps still work; holes need reconciliation.
    keys = tuple(_APPROVAL_KEYS)
    return all(_text(approvals.get(_APPROVAL_KEYS[name])) for name in keys[:keys.index(gate) + 1])


def uses_legacy_prelaunch(project_dir: Path | str) -> bool:
    """Whether the retired v5 review prelaunch may run.

    Story Atom package execution does not apply GraphStore review hooks.
    Those hooks stamp ``prelaunchPending`` and can crash on schema drift,
    which is an execution policy, not a per-stage workaround.
    """
    try:
        from pipeline.storyatom.agent_edit import is_story_atom_project

        if is_story_atom_project(project_dir):
            return False
    except Exception:  # noqa: BLE001
        pass
    consumed = consume_handoff(project_dir)
    return not consumed.package_native


@dataclass(frozen=True)
class JobClassification:
    operation: str
    stage: str
    status: str
    blocking: bool
    retryable: bool
    active: bool
    reason_code: str = ""
    display_message: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "operation": self.operation,
            "stage": self.stage,
            "status": self.status,
            "statusClass": self.status,
            "blocking": self.blocking,
            "retryable": self.retryable,
            "active": self.active,
            "reasonCode": self.reason_code or None,
            "displayMessage": self.display_message,
        }


def _job_codes(job: Mapping[str, Any]) -> str:
    payload = job.get("payload") if isinstance(job.get("payload"), dict) else {}
    execution = job.get("execution") if isinstance(job.get("execution"), dict) else {}
    parts = [
        job.get("status"),
        job.get("waitReason"),
        job.get("reasonCode"),
        execution.get("reasonCode"),
        payload.get("failureClass"),
        payload.get("failure_class"),
        payload.get("failure_cause"),
        payload.get("failureCause"),
        payload.get("error"),
        payload.get("code"),
        job.get("failureCause"),
        job.get("message"),
    ]
    return " ".join(_text(part).lower() for part in parts if _text(part))


def job_is_prerequisite_refusal(job: Mapping[str, Any] | None) -> bool:
    """True when a consumer row failed only because an upstream stage looked unread."""
    if not isinstance(job, dict):
        return False
    return PREREQUISITE_REFUSAL_CODE in _job_codes(job)


def upstream_operations_complete(
    operation: str,
    complete_by_operation: Mapping[str, bool],
) -> bool:
    upstream = CONSUMER_UPSTREAM_OPERATIONS.get(operation)
    if not upstream:
        return False
    return all(bool(complete_by_operation.get(key)) for key in upstream)


def classify_job(
    job: Mapping[str, Any] | None,
    *,
    completion_true: bool,
) -> JobClassification:
    """Classify one queue row against the durable completion fact.

    Historical failed attempts are ``failed_nonblocking`` once the authored
    operation later completed. Only active queued/running work, or a failed
    required attempt with no later success, may block progression.
    """
    row = job if isinstance(job, dict) else {}
    operation = _text(row.get("id") or row.get("job_key") or row.get("jobKey"))
    stage = _JOB_TO_STAGE.get(operation, "")
    status = _text(row.get("status")).lower()
    codes = _job_codes(row)
    payload = row.get("payload") if isinstance(row.get("payload"), dict) else {}
    terminal_outline = stage == "outline" and status in FAILED_JOB_STATUSES and (
        payload.get("systemReconciliationRequired") is True
        or payload.get("retryable") is False
    )
    if terminal_outline:
        return JobClassification(
            operation=operation,
            stage=stage,
            status=STATUS_FAILED_NONBLOCKING if completion_true else STATUS_FAILED_BLOCKING,
            blocking=not completion_true,
            retryable=False,
            active=False,
            reason_code="historical_failed_attempt" if completion_true else "system_reconciliation_required",
            display_message=(
                "An earlier attempt failed. The durable result later completed."
                if completion_true else
                "System reconciliation is required before this operation can be retried."
            ),
        )

    if any(token in codes for token in CREDIT_STOP_CODES):
        return JobClassification(
            operation=operation,
            stage=stage,
            status=STATUS_CREDIT_STOP,
            blocking=True,
            retryable=True,
            active=False,
            reason_code="credit_stop",
            display_message="Generation stopped because the wallet is exhausted.",
        )
    if status in CANCELLED_JOB_STATUSES or any(token in codes for token in CANCEL_CODES):
        return JobClassification(
            operation=operation,
            stage=stage,
            status=STATUS_CANCELLED,
            blocking=False,
            retryable=True,
            active=False,
            reason_code="cancelled",
            display_message="Generation was stopped.",
        )
    if status in COMPLETE_JOB_STATUSES:
        return JobClassification(
            operation=operation,
            stage=stage,
            status=STATUS_COMPLETE if completion_true else STATUS_INCOMPLETE,
            blocking=False,
            retryable=not completion_true,
            active=False,
            reason_code="complete" if completion_true else "completion_fact_missing",
            display_message=(
                "This operation is complete."
                if completion_true
                else "The queue row is complete, but the durable fact is not."
            ),
        )
    if status in ACTIVE_JOB_STATUSES:
        generating = status == "running"
        return JobClassification(
            operation=operation,
            stage=stage,
            status=STATUS_GENERATING if generating else STATUS_QUEUED,
            blocking=True,
            retryable=False,
            active=True,
            reason_code="already_generating" if generating else "already_queued",
            display_message=(
                "Generation is in progress."
                if generating
                else "Waiting in the generation queue."
            ),
        )
    if status in FAILED_JOB_STATUSES:
        if completion_true:
            return JobClassification(
                operation=operation,
                stage=stage,
                status=STATUS_FAILED_NONBLOCKING,
                blocking=False,
                retryable=False,
                active=False,
                reason_code="historical_failed_attempt",
                display_message=(
                    "An earlier attempt failed. The durable result later completed."
                ),
            )
        if "waiting_for_story_atom" in codes:
            return JobClassification(
                operation=operation,
                stage=stage,
                status=STATUS_WAITING,
                blocking=False,
                retryable=False,
                active=False,
                reason_code="waiting_for_story_atom",
                display_message=(
                    "Some clips are waiting for Story Atom. "
                    "Ready clips already rendered."
                ),
            )
        return JobClassification(
            operation=operation,
            stage=stage,
            status=STATUS_FAILED_BLOCKING,
            blocking=True,
            retryable=True,
            active=False,
            reason_code=_text(
                (row.get("execution") or {}).get("reasonCode")
                if isinstance(row.get("execution"), dict)
                else ""
            )
            or "execution_failed",
            display_message="Required work failed.",
        )
    if completion_true:
        return JobClassification(
            operation=operation,
            stage=stage,
            status=STATUS_COMPLETE,
            blocking=False,
            retryable=False,
            active=False,
            reason_code="complete",
            display_message="This operation is complete.",
        )
    return JobClassification(
        operation=operation,
        stage=stage,
        status=STATUS_INCOMPLETE,
        blocking=False,
        retryable=True,
        active=False,
        reason_code="incomplete",
        display_message="Required authored work has not happened yet.",
    )


@dataclass(frozen=True)
class StageEvaluation:
    stage: str
    operation: str
    status: str
    blocking: bool
    retryable: bool
    completion_fact: str
    completion_true: bool
    authoring_revision: str
    approval_gate: str = ""
    approved: bool = False
    diagnostic: ExecutionDiagnostic | None = None
    ignored_stale_job_ids: tuple[str, ...] = ()
    active_job_ids: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        payload = {
            "stage": self.stage,
            "operation": self.operation,
            "status": self.status,
            "statusClass": self.status,
            "blocking": self.blocking,
            "retryable": self.retryable,
            "completionFact": self.completion_fact,
            "completionTrue": self.completion_true,
            "authoringRevision": self.authoring_revision or None,
            "approvalGate": self.approval_gate or None,
            "approved": self.approved,
            "ignoredStaleJobIds": list(self.ignored_stale_job_ids),
            "activeJobIds": list(self.active_job_ids),
        }
        if self.diagnostic is not None:
            payload["diagnostic"] = self.diagnostic.as_dict()
        return payload


@dataclass(frozen=True)
class AttemptRecord:
    """One worker/queue attempt. Never the project's operation truth."""

    attempt_id: str
    operation: str
    status: str
    blocking: bool
    retryable: bool

    def as_dict(self) -> dict[str, Any]:
        return {
            "attemptId": self.attempt_id,
            "operation": self.operation,
            "status": self.status,
            "blocking": self.blocking,
            "retryable": self.retryable,
        }


@dataclass(frozen=True)
class OperationRecord:
    """Durable operation. Attempts are history underneath it."""

    operation: str
    status: str
    completion_true: bool
    attempts: tuple[AttemptRecord, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "operation": self.operation,
            "status": self.status,
            "completionTrue": self.completion_true,
            "attempts": [attempt.as_dict() for attempt in self.attempts],
        }


@dataclass(frozen=True)
class ProgressionSnapshot:
    authoring_revision: str
    revision_source: str
    package_native: bool
    readable: bool
    stages: tuple[StageEvaluation, ...]
    next_operation: str | None
    next_stage: str | None
    workspace_status: str
    progress: int
    machine_state: str = ""
    operations: tuple[OperationRecord, ...] = ()
    diagnostic: ExecutionDiagnostic | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        payload = {
            "authority": [
                AUTHORITY_AUTHORED,
                AUTHORITY_PRODUCTION,
                AUTHORITY_EXECUTION,
                AUTHORITY_PRESENTATION,
            ],
            "authoringRevision": self.authoring_revision or None,
            "revisionSource": self.revision_source,
            "packageNative": self.package_native,
            "readable": self.readable,
            "machineState": self.machine_state or _WORKSPACE_TO_MACHINE.get(
                self.workspace_status, ""
            ),
            "stages": [stage.as_dict() for stage in self.stages],
            "operations": [operation.as_dict() for operation in self.operations],
            "nextOperation": self.next_operation,
            "nextStage": self.next_stage,
            "workspaceStatus": self.workspace_status,
            "progress": self.progress,
        }
        if self.diagnostic is not None:
            payload["diagnostic"] = self.diagnostic.as_dict()
        payload.update(self.extra)
        return payload


def _lane_ready(recovery: Mapping[str, Any] | None, lane: str) -> bool:
    row = (recovery or {}).get(lane) if isinstance(recovery, Mapping) else None
    return bool(isinstance(row, dict) and row.get("ready"))


def _lane_started(recovery: Mapping[str, Any] | None, lane: str) -> bool:
    row = (recovery or {}).get(lane) if isinstance(recovery, Mapping) else None
    if not isinstance(row, dict):
        return False
    return int(row.get("complete") or 0) > 0


def _jobs_for_operation(
    jobs: Iterable[Mapping[str, Any]] | None,
    operation: str,
) -> list[dict[str, Any]]:
    matched: list[dict[str, Any]] = []
    for job in jobs or []:
        if not isinstance(job, Mapping):
            continue
        key = _text(job.get("id") or job.get("job_key") or job.get("jobKey"))
        if key == operation:
            matched.append(dict(job))
    return matched


def _stage_completion(
    stage: str,
    *,
    facts: Mapping[str, Any],
    recovery: Mapping[str, Any] | None,
    renders_comic: bool,
    renders_video: bool,
    primary_authors_pages: bool = False,
) -> tuple[bool, str]:
    if stage == "outline":
        if "outline_authored" in facts:
            return bool(facts.get("outline_authored")), "outline_authored"
        return bool(facts.get("has_story")), "has_story"
    if stage == "entity":
        if "outline_authored" in facts and not facts.get("outline_authored"):
            return False, "outline_authored"
        return bool(facts.get("has_cast") or facts.get("has_locations")), "entities_authored"
    if stage == "references":
        ready = _lane_ready(recovery, "references") or bool(facts.get("references_complete"))
        return ready, "references_complete"
    if stage == "script":
        # Story Atom's active production authority ends after waves 4-5:
        # scope containers plus beats/events. Picture leaves and video plans are
        # legacy observations only and must never hold the Script gate closed.
        if "script_authored" in facts:
            return bool(facts.get("script_authored")), "script_authored"
        ready = (
            _lane_ready(recovery, "script")
            or bool(facts.get("beats_authored"))
            or bool(facts.get("beats_compiled"))
        )
        return ready, "script_authored"
    if stage == "frames":
        if primary_authors_pages or (renders_comic and not renders_video):
            ready = (
                _lane_ready(recovery, "pages")
                or bool(facts.get("pages_rendered"))
                or bool(facts.get("stage4_packaged"))
            )
            return ready, "pages_rendered"
        ready = _lane_ready(recovery, "frames") or bool(facts.get("frames_rendered"))
        return ready, "frames_rendered"
    if stage == "video":
        if renders_comic and not renders_video:
            ready = _lane_ready(recovery, "pages") or bool(facts.get("pages_rendered"))
            return ready, "pages_rendered"
        ready = _lane_ready(recovery, "clips") or bool(facts.get("clips_complete"))
        return ready, "clips_complete"
    if stage == "export":
        ready = _lane_ready(recovery, "exports") or bool(facts.get("exports_done"))
        return ready, "exports_done"
    return False, "unknown"


def _workspace_status(
    *,
    stages: Mapping[str, StageEvaluation],
    approvals: Mapping[str, Any],
    recovery: Mapping[str, Any] | None,
    renders_comic: bool,
    renders_video: bool,
    has_story: bool,
    primary_authors_pages: bool = False,
    outline_authored: bool | None = None,
) -> str:
    if stages.get("export") and stages["export"].completion_true:
        return "complete"
    if _approved(approvals, "video"):
        return "generating_export"
    # An in-flight job occupies its wave until the child exits. Beats landing
    # mid-script must not open a gate while the Story Atom wave-5 child is still
    # running. Media work is Morpheus-owned beyond this boundary.
    if stages.get("video") and stages["video"].active_job_ids and _approved(
        approvals, "timeline"
    ):
        return "generating_video"
    if stages.get("frames") and stages["frames"].active_job_ids and _approved(
        approvals, "script"
    ):
        return "generating_frames"
    if stages.get("script") and stages["script"].active_job_ids and _approved(
        approvals, "references"
    ):
        return "generating_script"
    video_ready = bool(stages.get("video") and stages["video"].completion_true)
    pages_ready = _lane_ready(recovery, "pages")
    if (renders_video and video_ready) or (renders_comic and pages_ready):
        return "video_review"
    if renders_video and _lane_started(recovery, "clips"):
        return "generating_video"
    if _approved(approvals, "timeline"):
        return "generating_video"
    frames_ready = bool(stages.get("frames") and stages["frames"].completion_true)
    if (renders_video or renders_comic) and frames_ready and _approved(approvals, "script"):
        return "timeline_review"
    if _approved(approvals, "script"):
        return "generating_frames"
    if stages.get("script") and stages["script"].completion_true and _approved(
        approvals, "references"
    ):
        return "script_review"
    if _approved(approvals, "references"):
        return "generating_script"
    if stages.get("references") and stages["references"].completion_true:
        return "reference_review"
    if _approved(approvals, "entity"):
        return "generating_references"
    if _approved(approvals, "outline"):
        return "entity_review"
    outline_ready = has_story if outline_authored is None else bool(outline_authored)
    if outline_ready:
        return "skeleton_review"
    return "onboarding"


def evaluate(
    *,
    authoring_revision: str,
    revision_source: str,
    package_native: bool,
    approvals: Mapping[str, Any] | None = None,
    jobs: Iterable[Mapping[str, Any]] | None = None,
    facts: Mapping[str, Any] | None = None,
    recovery: Mapping[str, Any] | None = None,
    renders_comic: bool = False,
    renders_video: bool = True,
    primary_authors_pages: bool = False,
    consumed: ConsumedHandoff | None = None,
) -> ProgressionSnapshot:
    """Pure evaluation. Callers supply facts; this function does not infer story."""
    stamps = approvals or {}
    known = facts or {}
    revision = _text(authoring_revision)
    evaluations: list[StageEvaluation] = []
    operations: list[OperationRecord] = []
    for stage, (operation, _phase) in _STAGE_TO_JOB.items():
        approval_gate = {
            "outline": "outline",
            "entity": "entity",
            "references": "references",
            "script": "script",
            "frames": "timeline",
            "video": "video",
            "export": "",
        }[stage]
        complete, fact_name = _stage_completion(
            stage,
            facts=known,
            recovery=recovery,
            renders_comic=renders_comic,
            renders_video=renders_video,
            primary_authors_pages=primary_authors_pages,
        )
        matched = _jobs_for_operation(jobs, operation)
        classifications = [
            classify_job(job, completion_true=complete) for job in matched
        ]
        active = [item for item in classifications if item.active]
        stale_failed = [
            item
            for item in classifications
            if item.status == STATUS_FAILED_NONBLOCKING
        ]
        blocking_failed = [
            item
            for item in classifications
            if item.status in {STATUS_FAILED_BLOCKING, STATUS_CREDIT_STOP}
        ]
        waiting = [item for item in classifications if item.status == STATUS_WAITING]
        cancelled = [item for item in classifications if item.status == STATUS_CANCELLED]
        if complete:
            status = (
                STATUS_FAILED_NONBLOCKING if stale_failed else STATUS_COMPLETE
            )
            blocking = False
            retryable = False
        elif active:
            status = active[0].status
            blocking = True
            retryable = False
        elif waiting:
            status = STATUS_WAITING
            leftover_wait = all(
                item.reason_code == "waiting_for_story_atom" for item in waiting
            )
            blocking = not leftover_wait
            retryable = False if leftover_wait else waiting[0].retryable
        elif blocking_failed:
            status = blocking_failed[0].status
            blocking = True
            retryable = blocking_failed[0].retryable
        elif cancelled and not complete:
            status = STATUS_CANCELLED
            blocking = False
            retryable = True
        elif approval_gate and not _approved(stamps, approval_gate) and complete is False:
            # Waiting for this stage's work is distinct from waiting for the
            # previous gate. Approval of the previous gate is checked when
            # choosing next_operation.
            status = STATUS_INCOMPLETE
            blocking = False
            retryable = True
        else:
            status = STATUS_INCOMPLETE
            blocking = False
            retryable = True
        diagnostic = ExecutionDiagnostic(
            operation=operation,
            stage=stage,
            authoring_revision=revision,
            status=status,
            blocking=blocking,
            retryable=retryable,
            failure_class=(
                blocking_failed[0].reason_code
                if blocking_failed
                else stale_failed[0].reason_code
                if stale_failed
                else ""
            ),
        )
        evaluations.append(
            StageEvaluation(
                stage=stage,
                operation=operation,
                status=status,
                blocking=blocking,
                retryable=retryable,
                completion_fact=fact_name,
                completion_true=complete,
                authoring_revision=revision,
                approval_gate=approval_gate,
                approved=bool(approval_gate and _approved(stamps, approval_gate)),
                diagnostic=diagnostic,
                ignored_stale_job_ids=tuple(item.operation for item in stale_failed),
                active_job_ids=tuple(item.operation for item in active),
            )
        )
        attempts = tuple(
            AttemptRecord(
                attempt_id=_text(
                    job.get("attempt_id")
                    or job.get("attemptId")
                    or job.get("updated_at")
                    or f"{operation}:{index}"
                ),
                operation=operation,
                status=classified.status,
                blocking=classified.blocking,
                retryable=classified.retryable,
            )
            for index, (job, classified) in enumerate(
                zip(matched, classifications, strict=False)
            )
        )
        operations.append(
            OperationRecord(
                operation=operation,
                status=STATUS_COMPLETE if complete else status,
                completion_true=complete,
                attempts=attempts,
            )
        )

    by_stage = {item.stage: item for item in evaluations}
    workspace = _workspace_status(
        stages=by_stage,
        approvals=stamps,
        recovery=recovery,
        renders_comic=renders_comic,
        renders_video=renders_video,
        has_story=bool(known.get("has_story")),
        primary_authors_pages=primary_authors_pages,
        outline_authored=(
            bool(known.get("outline_authored"))
            if "outline_authored" in known
            else None
        ),
    )
    next_status_to_op = {
        "generating_references": "reference_build",
        "generating_script": "script_generation",
        "generating_frames": "frame_generation",
        "generating_video": "video_generation",
        "generating_export": "export",
    }
    next_operation = next_status_to_op.get(workspace)
    next_stage = _JOB_TO_STAGE.get(next_operation or "", None)
    extra: dict[str, Any] = {}
    if consumed is not None:
        extra["consumed"] = consumed.as_dict()
    script_authored = bool(
        known.get("script_authored", known.get("beats_authored", known.get("beats_compiled")))
    )
    extra["graphReadiness"] = {
        "outlineAuthored": bool(known.get("outline_authored", known.get("has_story"))),
        "scriptAuthored": script_authored,
        "storyPlanReady": script_authored,
        # Legacy observation only. This is intentionally not a progression gate.
        "picturesPackaged": bool(known.get("pictures_packaged", known.get("stage4_packaged"))),
    }
    return ProgressionSnapshot(
        authoring_revision=revision,
        revision_source=revision_source,
        package_native=package_native,
        readable=True,
        stages=tuple(evaluations),
        next_operation=next_operation,
        next_stage=next_stage,
        workspace_status=workspace,
        progress=int(_STATUS_PROGRESS.get(workspace, 0)),
        machine_state=_WORKSPACE_TO_MACHINE.get(workspace, ""),
        operations=tuple(operations),
        extra=extra,
    )


def evaluate_progression(
    project_dir: Path | str,
    *,
    approvals: Mapping[str, Any] | None = None,
    jobs: Iterable[Mapping[str, Any]] | None = None,
    facts: Mapping[str, Any] | None = None,
    recovery: Mapping[str, Any] | None = None,
    completed_job_revision: str | None = None,
) -> ProgressionSnapshot:
    """Gather project facts and evaluate the shared policy.

    Failures reading Story Atom become a readable snapshot plus diagnostic.
    They never raise into ``/workspace``.
    """
    root = Path(project_dir)
    stamps = dict(approvals or {})
    try:
        consumed = consume_handoff(
            root,
            completed_job_revision=completed_job_revision,
        )
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning("progression_consume_failed error=%s", type(exc).__name__)
        consumed = consume_handoff(root)

    known = dict(facts or {})
    recovered = recovery
    renders_comic = False
    renders_video = True
    primary_authors_pages = False
    try:
        from pipeline.project_runtime_config import (
            project_scopes_from_config,
            read_onboarding_config,
        )
        from pipeline.storyatom.graph_handle import open_story_atom_graph
        from pipeline.storyatom.recovery import reconcile_storyatom_production

        config = read_onboarding_config(root)
        scopes = set(project_scopes_from_config(config))
        renders_comic = "comic" in scopes
        renders_video = bool(scopes & {"film", "short_story", "trailer"})
        if not known or recovered is None:
            sa = open_story_atom_graph(root)
            if sa.ready:
                if not known:
                    known = sa.gate_facts()
                if recovered is None:
                    recovered = reconcile_storyatom_production(
                        root,
                        graph=sa,
                        approvals=stamps,
                    )
        try:
            from pipeline.storyatom.adapter import storyatom_authors_pages

            primary_authors_pages = bool(storyatom_authors_pages(root, config))
        except Exception:
            primary_authors_pages = "comic" in scopes and "film" not in scopes
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning("progression_facts_unreadable error=%s", type(exc).__name__)
        return ProgressionSnapshot(
            authoring_revision=consumed.authoring_revision,
            revision_source=consumed.revision_source,
            package_native=consumed.package_native,
            readable=True,
            stages=(),
            next_operation=None,
            next_stage=None,
            workspace_status="onboarding",
            progress=2,
            diagnostic=ExecutionDiagnostic(
                operation="evaluate_progression",
                status=STATUS_INCOMPLETE,
                blocking=False,
                retryable=True,
                failure_class=type(exc).__name__,
                failure_detail="Progression facts could not be fully read.",
            ),
            extra={"consumed": consumed.as_dict()},
        )

    return evaluate(
        authoring_revision=consumed.authoring_revision,
        revision_source=consumed.revision_source,
        package_native=consumed.package_native,
        approvals=stamps,
        jobs=jobs,
        facts=known,
        recovery=recovered,
        renders_comic=renders_comic,
        renders_video=renders_video,
        primary_authors_pages=primary_authors_pages,
        consumed=consumed,
    )


def next_pipeline_job(
    project_dir: Path | str,
    approvals: Mapping[str, Any] | None = None,
    *,
    jobs: Iterable[Mapping[str, Any]] | None = None,
) -> tuple[str, int] | None:
    """Earliest incomplete or actively failed operation for this revision."""
    snapshot = evaluate_progression(project_dir, approvals=approvals, jobs=jobs)
    if not snapshot.next_operation:
        return None
    operation, phase = _STAGE_TO_JOB.get(
        snapshot.next_stage or "",
        (snapshot.next_operation, 0),
    )
    return operation, phase


def apply_classifications_to_workers(
    workers: list[dict[str, Any]],
    snapshot: ProgressionSnapshot,
) -> list[dict[str, Any]]:
    """Stamp typed status onto queue DTOs. Does not rewrite durable results."""
    complete_by_operation = {
        stage.operation: stage.completion_true for stage in snapshot.stages
    }
    for worker in workers:
        if not isinstance(worker, dict):
            continue
        operation = _text(worker.get("id") or worker.get("job_key"))
        classified = classify_job(
            worker,
            completion_true=bool(complete_by_operation.get(operation)),
        )
        execution = (
            dict(worker.get("execution"))
            if isinstance(worker.get("execution"), dict)
            else {}
        )
        execution["statusClass"] = classified.status
        execution["blocking"] = classified.blocking
        execution["retryable"] = classified.retryable
        if classified.status == STATUS_FAILED_NONBLOCKING:
            execution["reasonCode"] = classified.reason_code
            execution["displayMessage"] = classified.display_message
            execution["action"] = "none"
            worker["message"] = classified.display_message
        elif (
            classified.status == STATUS_FAILED_BLOCKING
            and job_is_prerequisite_refusal(worker)
        ):
            execution["state"] = "blocked"
            execution["statusClass"] = STATUS_WAITING
            execution["blocking"] = False
            execution["retryable"] = False
            execution["action"] = "wait"
            execution["reasonCode"] = PREREQUISITE_REFUSAL_CODE
            execution["displayMessage"] = PREREQUISITE_RECOVERY_WAIT_COPY
            execution["resolutionAction"] = "wait_producer_ready"
            worker["message"] = PREREQUISITE_RECOVERY_WAIT_COPY
            worker["waitReason"] = PREREQUISITE_REFUSAL_CODE
            worker["statusClass"] = STATUS_WAITING
            worker["blocking"] = False
            worker["execution"] = execution
            continue
        worker["execution"] = execution
        worker["statusClass"] = classified.status
        worker["blocking"] = classified.blocking
    return workers


__all__ = [
    "ACTIVE_JOB_STATUSES",
    "AUTHORITY_AUTHORED",
    "AUTHORITY_EXECUTION",
    "AUTHORITY_PRESENTATION",
    "AUTHORITY_PRODUCTION",
    "COMPLETE_JOB_STATUSES",
    "FAILED_JOB_STATUSES",
    "AttemptRecord",
    "JobClassification",
    "OperationRecord",
    "ProgressionSnapshot",
    "STATUS_AWAITING_GATE",
    "STATUS_CANCELLED",
    "STATUS_COMPLETE",
    "STATUS_CREDIT_STOP",
    "STATUS_DEGRADED",
    "STATUS_FAILED_BLOCKING",
    "STATUS_FAILED_NONBLOCKING",
    "STATUS_GENERATING",
    "STATUS_INCOMPLETE",
    "STATUS_QUEUED",
    "STATUS_WAITING",
    "StageEvaluation",
    "apply_classifications_to_workers",
    "classify_job",
    "evaluate",
    "evaluate_progression",
    "job_is_prerequisite_refusal",
    "next_pipeline_job",
    "upstream_operations_complete",
    "uses_legacy_prelaunch",
]
