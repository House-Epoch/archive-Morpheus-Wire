"""Owner-bound web adapter for canonical Supabase checkpoint commands.

Workspace files and the SQLite workflow ledger are read models. Neither can
grant, replay, or withdraw execution authority on a different replica.
"""
from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, Field, ConfigDict, ValidationError


class CheckpointCommand(BaseModel):
    model_config = ConfigDict(extra="forbid")
    commandId: UUID
    expectedApprovalRevision: int = Field(ge=0, le=9223372036854775807, strict=True)
    reviewBinding: dict[str, Any]


def require_command(command: CheckpointCommand | dict[str, Any] | None) -> CheckpointCommand:
    if command is None:
        raise HTTPException(428, detail={
            "error": "checkpoint_command_required",
            "message": "Refresh the workspace and review this step before approving it.",
        })
    try:
        return command if isinstance(command, CheckpointCommand) else CheckpointCommand.model_validate(command)
    except ValidationError as exc:
        raise HTTPException(422, "A command UUID, nonnegative approval revision and reviewed evidence are required") from exc


def checkpoint_problem(exc: Exception) -> HTTPException:
    # Never return raw database errors: they may contain private evidence.
    message = str(exc)
    try:
        body = exc.response.json()
        if isinstance(body, dict):
            message = str(body.get("message") or message)
    except (AttributeError, ValueError, TypeError):
        pass
    for marker, code, public in (
        ("approval_owner_or_project_mismatch", "checkpoint_forbidden", "Project is unavailable to this user."),
        ("approval_job_owner_mismatch", "checkpoint_forbidden", "Project is unavailable to this user."),
        ("approval_job_owner_immutable", "checkpoint_forbidden", "Project is unavailable to this user."),
        ("approval_paused_admission_identity_immutable", "checkpoint_dispatch_pending", "Reconcile the previous paused operation before continuing, then retry the same command."),
        ("approval_admitted_job_id_immutable", "checkpoint_dispatch_pending", "Reconcile the admitted operation before continuing, then retry the same command."),
        ("approval_paid_job_owner_mismatch", "checkpoint_forbidden", "Project is unavailable to this user."),
        ("approval_command_identity_conflict", "checkpoint_idempotency_conflict", "This command was already used with different review inputs."),
        ("approval_revision_conflict", "checkpoint_revision_conflict", "Approval state changed. Refresh and review the current step."),
        ("approval_authority_stale", "checkpoint_revision_conflict", "This operation's approval changed. Refresh before continuing."),
        ("approval_authority_revision_invalid", "checkpoint_revision_conflict", "This operation has an invalid approval revision. Refresh before continuing."),
        ("approval_paid_revision_invalid", "checkpoint_revision_conflict", "This operation has an invalid approval revision. Refresh before continuing."),
        ("approval_source_drift", "checkpoint_source_changed", "Story source changed. Reconcile its reviews before continuing."),
        ("approval_source_context_drift", "checkpoint_source_changed", "Story source changed. Reconcile its reviews before continuing."),
        ("approval_asset_drift", "checkpoint_evidence_changed", "Reviewed output changed. Refresh and review it again."),
        ("approval_reconciliation", "checkpoint_reconciliation_needed", "This project's historical reviews need reconciliation before continuing."),
        ("approval_prior", "checkpoint_reconciliation_needed", "Review each required prior step before continuing."),
        ("approval_publication", "checkpoint_reconciliation_needed", "Current producer evidence is unavailable. Reconcile the completed stage."),
        ("approval_producer", "checkpoint_evidence_changed", "The reviewed producer changed or is incomplete."),
        ("approval_busy", "checkpoint_busy", "Project authority is changing. Retry the same command shortly."),
        ("approval_authority_busy", "checkpoint_busy", "Project authority is changing. Retry the same command shortly."),
        ("approval_withdrawn", "checkpoint_withdrawn", "Approval was withdrawn. Refresh before continuing."),
    ):
        if marker in message:
            return HTTPException(403 if code == "checkpoint_forbidden" else 409,
                                 detail={"error": code, "message": public})
    return HTTPException(503, detail={
        "error": "checkpoint_authority_unavailable",
        "message": "Could not confirm the command. Retry the same command to recover its receipt.",
    })


async def read_authority(persistence: Any, project_id: str, actor_id: str) -> dict[str, Any]:
    if not persistence or not actor_id:
        raise HTTPException(401 if not actor_id else 503, "Checkpoint authority is unavailable")
    try:
        row = await persistence.checkpoint_review(project_id, actor_id)
        if not isinstance(row, dict):
            raise RuntimeError("checkpoint read returned no result")
        return row
    except Exception as exc:
        raise checkpoint_problem(exc) from exc


async def commit_command(
    persistence: Any, project_id: str, actor_id: str, gate: str,
    command: CheckpointCommand | dict[str, Any] | None,
    *, action: str = "approve", feedback: str = "",
) -> dict[str, Any]:
    command = require_command(command)
    if not actor_id:
        raise HTTPException(401, "Authentication required")
    if persistence is None:
        raise HTTPException(503, "Checkpoint authority is unavailable")
    evidence = dict(command.reviewBinding)
    # Feedback is command identity, too: a repeated key cannot change an edit.
    if action == "revoke":
        evidence["feedback"] = feedback.strip()
    try:
        result = await persistence.checkpoint_command(
            project_id=project_id, actor_user_id=actor_id,
            command_id=str(command.commandId), action=action, gate=gate,
            expected_revision=command.expectedApprovalRevision, evidence=evidence,
        )
        if not isinstance(result, dict):
            raise RuntimeError("checkpoint command returned no receipt")
        return result
    except Exception as exc:
        raise checkpoint_problem(exc) from exc


async def is_recorded(persistence: Any, project_id: str, command: CheckpointCommand) -> bool:
    """Read only a locator. The RPC still checks actor and exact replay payload."""
    if persistence is None:
        return False
    try:
        return bool(await persistence.fetch_checkpoint_command(project_id, str(command.commandId)))
    except Exception as exc:
        raise checkpoint_problem(exc) from exc
