from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel
from web.checkpoint_authority import CheckpointCommand


class UIApprovalRequest(BaseModel):
    gate: str
    commandId: str | None = None
    expectedApprovalRevision: int | None = None
    reviewBinding: dict[str, Any] | None = None

    def command(self) -> CheckpointCommand | None:
        if self.commandId is None and self.expectedApprovalRevision is None and self.reviewBinding is None:
            return None
        from web.checkpoint_authority import require_command
        return require_command({
            "commandId": self.commandId,
            "expectedApprovalRevision": self.expectedApprovalRevision,
            "reviewBinding": self.reviewBinding,
        })


class UIChangeRequest(UIApprovalRequest):
    feedback: str


@dataclass(frozen=True)
class SkeletonRouteDependencies:
    assert_project: Callable[[str], Path]
    load_json: Callable[[Path, Any], Any]
    workspace_snapshot: Callable[[str], dict[str, Any]]
    workspace_snapshot_async: Callable[[str], Awaitable[dict[str, Any]]]
    spawn_pipeline_phase_job: Callable[..., Awaitable[dict[str, Any]]]
    continue_workflow_gate: Callable[[str, str], Awaitable[dict[str, Any]]]
    workspace_state: Callable[[], dict[str, Any]]
    refresh_checkpoint_state: Callable[[str, dict[str, Any]], Awaitable[dict[str, Any]]]
    save_workspace_state_file: Callable[[dict[str, Any]], None]
    sync_checkpoint_state_to_supabase: Callable[..., Awaitable[None]]
    approval_key: Callable[[str], str]
    approval_keys_to_revoke: Callable[[str], tuple[str, ...]]
    current_gate_for_approval_gate: Callable[[str], str | None]
    target_phase_threshold_for_gate_revoke: Callable[[str], int | None]
    mark_pipeline_invalidation: Callable[..., Any]
    record_approval_revocations: Callable[..., Any]
    active_queue_jobs: Callable[[str], Awaitable[list[dict[str, Any]] | None]]
    cancel_queue_job: Callable[..., Awaitable[None]]
    log_exception: Callable[..., None]
    log_event: Callable[..., None]
    # Executes a review-gate change request through the Morpheus agent
    # (pre-approved execute tier) and records the exchange in chat.
    # Optional so tests and minimal wiring keep working.
    run_checkpoint_change_request: Callable[[str, str], Any] | None = None
    checkpoint_command: Callable[..., Awaitable[dict[str, Any]]] | None = None


def _assert_skeleton_ready(project_dir: Path, load_json: Callable[[Path, Any], Any]) -> None:
    """Reject skeleton runs when no source script can be resolved."""
    onboarding = load_json(project_dir / "source_files" / "onboarding_config.json", {})
    declared = onboarding.get("sourceFiles") or []
    for rel_path in declared:
        if not isinstance(rel_path, str) or not rel_path:
            continue
        if (project_dir / rel_path).exists():
            return
    for legacy in ("source_files/story_seed.txt", "source_files/pitch.md"):
        legacy_path = project_dir / legacy
        if legacy_path.exists() and legacy_path.stat().st_size > 0:
            return
    source_dir = project_dir / "source_files"
    if source_dir.is_dir():
        for entry in source_dir.iterdir():
            if not entry.is_file():
                continue
            if entry.name in {"onboarding_config.json", "scene_map.json", "context_review.md"}:
                continue
            if entry.stat().st_size == 0:
                continue
            return
    raise HTTPException(
        status_code=400,
        detail=(
            "No story source found. Upload a script, treatment, or seed "
            "file (or set onboarding_config.json:sourceFiles) before "
            "starting the creative outline."
        ),
    )


def create_skeleton_router(deps: SkeletonRouteDependencies) -> APIRouter:
    router = APIRouter()

    @router.get("/api/projects/{project_id}/skeleton")
    async def get_project_skeleton(project_id: str) -> Any:
        return deps.workspace_snapshot(project_id)["skeletonPlan"]

    @router.post("/api/projects/{project_id}/skeleton/generate")
    async def generate_project_skeleton(project_id: str) -> dict[str, Any]:
        project_dir = deps.assert_project(project_id)
        # New project_ work is admitted by the durable launch RPC, which reads
        # the ready receipt, owner, inputs and confirmed Storage identities.
        # A server-local scaffold is only scratch and cannot prove launch
        # readiness. Legacy project IDs retain their existing validation.
        if not project_id.startswith("project_"):
            _assert_skeleton_ready(project_dir, deps.load_json)
        job = await deps.spawn_pipeline_phase_job(
            "atom_outline",
            1,
            display_name="Atom Outline",
            skeleton_only=True,
        )
        return {
            "jobId": job["id"],
            "status": job["status"],
            "message": job["message"],
        }

    @router.post("/api/projects/{project_id}/skeleton/approve")
    async def approve_project_skeleton(project_id: str, req: UIApprovalRequest | None = None) -> dict[str, Any]:
        if req is not None:
            return await deps.continue_workflow_gate(project_id, "skeleton", command=req.command())
        return await deps.continue_workflow_gate(project_id, "skeleton")

    @router.post("/api/projects/{project_id}/approve")
    async def approve_project_gate(project_id: str, req: UIApprovalRequest) -> dict[str, Any]:
        gate = str(req.gate or "").strip().lower()
        if deps.checkpoint_command is not None:
            return await deps.continue_workflow_gate(project_id, gate, command=req.command())
        return await deps.continue_workflow_gate(project_id, gate)

    @router.post("/api/projects/{project_id}/approval-command")
    async def approve_checkpoint_command(project_id: str, req: UIApprovalRequest) -> dict[str, Any]:
        if deps.checkpoint_command is None:
            raise HTTPException(503, "Canonical checkpoint authority unavailable")
        return await deps.continue_workflow_gate(
            project_id, req.gate, command=req.command(), command_only=True,
        )

    @router.post("/api/projects/{project_id}/request-changes")
    async def request_project_changes(
        project_id: str,
        req: UIChangeRequest,
        request: Request,
    ) -> dict[str, Any]:
        project_dir = deps.assert_project(project_id)
        normalized_gate = str(req.gate).strip().lower()
        approval_keys_to_revoke = deps.approval_keys_to_revoke(req.gate)
        if deps.checkpoint_command is not None:
            receipt = await deps.checkpoint_command(
                project_id, normalized_gate, req.command(),
                action="revoke", feedback=req.feedback,
            )
            # Durable withdrawal/cancellation committed before all cache,
            # invalidation and optional edit side effects. Replay never edits.
            state = dict(deps.workspace_state())
            state["approvals"] = dict(receipt.get("approvals") or {})
            state["approvalRevision"] = receipt["approvalRevision"]
            deps.save_workspace_state_file(state)
            agent_response_text: str | None = None
            if not receipt.get("replayed"):
                threshold = deps.target_phase_threshold_for_gate_revoke(req.gate)
                if threshold is not None:
                    deps.mark_pipeline_invalidation(
                        project_dir, threshold, f"Approval revoked: {normalized_gate}",
                        source="checkpoint_change_request", subject_type="approval_gate",
                        subject_id=normalized_gate, clear_approvals=approval_keys_to_revoke,
                    )
                if deps.run_checkpoint_change_request is not None and req.feedback.strip():
                    try:
                        result = await asyncio.to_thread(
                            deps.run_checkpoint_change_request, normalized_gate, req.feedback,
                        )
                        agent_response_text = str(getattr(result, "text", "") or "") or None
                    except Exception as exc:
                        deps.log_exception("Chat", "request_changes_agent_failed", exc,
                                           project_id=project_id, gate=normalized_gate)
            snapshot = await deps.workspace_snapshot_async(project_id)
            snapshot["approvalCommandReplayed"] = bool(receipt.get("replayed"))
            snapshot["checkpointCommand"] = receipt
            if agent_response_text:
                snapshot["checkpointEditResponse"] = agent_response_text
            return snapshot
        # A freshly deployed pod may have an empty or stale approval cache.
        # Read durable authority before revoking only this gate and successors.
        state = await deps.refresh_checkpoint_state(project_id, deps.workspace_state())
        # The immutable ledger is the readiness authority. Persist the whole
        # cascade before changing workspace state or queue jobs; a real ledger
        # write failure must abort this request.
        deps.record_approval_revocations(
            project_id,
            normalized_gate,
            approval_keys_to_revoke,
            str(req.feedback).strip(),
        )
        requests = list(state.get("changeRequests") or [])
        request_timestamp = datetime.now(timezone.utc).isoformat()
        requests.append(
            {
                "gate": normalized_gate,
                "feedback": str(req.feedback).strip(),
                "timestamp": request_timestamp,
            }
        )
        state["changeRequests"] = requests
        approvals = dict(state.get("approvals") or {})
        for approval_key in approval_keys_to_revoke:
            approvals.pop(approval_key, None)
        state["approvals"] = approvals
        deps.save_workspace_state_file(state)
        threshold = deps.target_phase_threshold_for_gate_revoke(req.gate)
        if threshold is not None:
            deps.mark_pipeline_invalidation(
                project_dir,
                threshold,
                f"Approval revoked: {normalized_gate}",
                source="checkpoint_change_request",
                subject_type="approval_gate",
                subject_id=normalized_gate,
                clear_approvals=approval_keys_to_revoke,
            )
            deps.log_event(
                logging.getLogger("PipelineApproval"),
                logging.WARNING,
                "approval_ladder_revoked",
                project_id=project_id,
                gate=normalized_gate,
                dirty_from_phase=threshold,
                cleared_approval_keys=list(approval_keys_to_revoke),
            )
        await deps.sync_checkpoint_state_to_supabase(
            project_id,
            approvals,
            current_gate=deps.current_gate_for_approval_gate(req.gate),
        )

        if threshold is not None:
            try:
                active_jobs = await deps.active_queue_jobs(project_id) or []
            except Exception as exc:  # noqa: BLE001 - queue cleanup is advisory
                deps.log_exception(
                    "Queue",
                    "request_changes_active_jobs_lookup_failed",
                    exc,
                    level=logging.WARNING,
                    project_id=project_id,
                    gate=str(req.gate),
                )
                active_jobs = []
            cancelled_keys: list[str] = []
            for job in active_jobs:
                target_phase = int(job.get("target_phase") or 0)
                if target_phase < threshold:
                    continue
                try:
                    await deps.cancel_queue_job(
                        job,
                        reason=f"Approval revoked: {normalized_gate}",
                        request=request,
                    )
                    cancelled_keys.append(str(job.get("job_key") or ""))
                except Exception as exc:  # noqa: BLE001 - queue cleanup is advisory
                    deps.log_exception(
                        "Queue",
                        "request_changes_cancel_failed",
                        exc,
                        level=logging.WARNING,
                        project_id=project_id,
                        gate=str(req.gate),
                        job_key=str(job.get("job_key") or ""),
                        target_phase=target_phase,
                    )
            if cancelled_keys:
                deps.log_event(
                    logging.getLogger("Queue"),
                    logging.WARNING,
                    "request_changes_jobs_cancelled",
                    project_id=project_id,
                    gate=normalized_gate,
                    threshold_target_phase=threshold,
                    cancelled_job_keys=cancelled_keys,
                )

        # Fire the change request through the agent's execute tier so the
        # requested edit actually happens. Before this, the feedback was
        # persisted to workspace state and never consumed by anything —
        # the UI acknowledged an edit that never fired. The agent runs
        # BEFORE the snapshot is built so the response reflects the edit.
        agent_response_text: str | None = None
        if deps.run_checkpoint_change_request is not None and str(req.feedback).strip():
            try:
                result = await asyncio.to_thread(
                    deps.run_checkpoint_change_request,
                    str(req.gate),
                    str(req.feedback),
                )
                agent_response_text = str(getattr(result, "text", "") or "") or None
            except Exception as exc:  # noqa: BLE001 — surface, but keep the gate flow intact
                deps.log_exception(
                    "Chat",
                    "request_changes_agent_failed",
                    exc,
                    level=logging.WARNING,
                    project_id=project_id,
                    gate=str(req.gate),
                )
        snapshot = await deps.workspace_snapshot_async(project_id)
        if agent_response_text:
            snapshot["checkpointEditResponse"] = agent_response_text
        return snapshot

    @router.post("/api/projects/{project_id}/skeleton/edit-request")
    async def request_project_skeleton_edit(project_id: str, payload: dict[str, Any]) -> Any:
        project_dir = deps.assert_project(project_id)
        feedback = str(payload.get("feedback") or "").strip()
        requests_path = project_dir / "logs" / "ui_skeleton_feedback.json"
        existing = deps.load_json(requests_path, [])
        if not isinstance(existing, list):
            existing = []
        existing.append(
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "feedback": feedback,
            }
        )
        requests_path.parent.mkdir(parents=True, exist_ok=True)
        requests_path.write_text(json.dumps(existing, indent=2) + "\n", encoding="utf-8")
        # Apply the outline edit through the agent (pre-approved execute tier);
        # the feedback log above is an audit trail, not the execution path.
        if deps.run_checkpoint_change_request is not None and feedback:
            try:
                await asyncio.to_thread(deps.run_checkpoint_change_request, "skeleton", feedback)
            except Exception as exc:  # noqa: BLE001 — keep the gate flow intact
                deps.log_exception(
                    "Chat",
                    "skeleton_edit_request_agent_failed",
                    exc,
                    level=logging.WARNING,
                    project_id=project_id,
                )
        return deps.workspace_snapshot(project_id)["skeletonPlan"]

    return router
