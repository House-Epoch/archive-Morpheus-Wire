"""Approval gate mapping helpers for sidecar workflow routes."""
from __future__ import annotations

import logging
import os
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any

from pipeline.ensemble.spec import GATE_CONTRACTS

APPROVAL_KEY_BY_GATE = {
    alias: contract.approval_key
    for contract in GATE_CONTRACTS
    for alias in {contract.gate, contract.studio_gate}
}
APPROVAL_KEY_BY_GATE.update(
    {
        # The entity rung is the reference-upload park (a real human gate
        # again). These aliases cover older stored gate strings.
        "pre_asset": "preAssetsApprovedAt",
        "pre_assets": "preAssetsApprovedAt",
        "reference": "referencesApprovedAt",
        "script_review": "scriptApprovedAt",
    }
)

APPROVAL_LADDER = tuple(contract.approval_key for contract in GATE_CONTRACTS)

def _implied_up_to(key: str) -> tuple[str, ...]:
    """Ladder prefix through ``key`` — approving a rung implies every rung
    below it. Derived from APPROVAL_LADDER so inserting a rung in the spec
    (like the entity reference-upload park) updates every gate here at once.
    Skeleton maps to its own rung only: it must NOT imply preAssetsApprovedAt,
    or the reference-upload park would be skipped."""
    return APPROVAL_LADDER[: APPROVAL_LADDER.index(key) + 1]


IMPLIED_APPROVAL_KEYS_BY_GATE = {
    "outline": _implied_up_to("skeletonApprovedAt"),
    "skeleton": _implied_up_to("skeletonApprovedAt"),
    "entity": _implied_up_to("preAssetsApprovedAt"),
    "entity_review": _implied_up_to("preAssetsApprovedAt"),
    "pre_asset": _implied_up_to("preAssetsApprovedAt"),
    "pre_assets": _implied_up_to("preAssetsApprovedAt"),
    "reference": _implied_up_to("referencesApprovedAt"),
    "references": _implied_up_to("referencesApprovedAt"),
    "script": _implied_up_to("scriptApprovedAt"),
    "script_review": _implied_up_to("scriptApprovedAt"),
    "timeline": _implied_up_to("timelineApprovedAt"),
    "video": _implied_up_to("videoApprovedAt"),
}

CURRENT_GATE_BY_APPROVAL_GATE = {
    "outline": "skeleton",
    "skeleton": "skeleton",
    "entity": "entity_review",
    "entity_review": "entity_review",
    "pre_asset": "entity_review",
    "pre_assets": "entity_review",
    "reference": "references",
    "references": "references",
    "script": "script_review",
    "script_review": "script_review",
    "timeline": "timeline",
    "video": "video",
}

TARGET_PHASE_THRESHOLD_BY_GATE_REVOKE = {
    "outline": 2,
    "skeleton": 2,
    "entity": 4,
    "entity_review": 4,
    "pre_asset": 4,
    "pre_assets": 4,
    "reference": 5,
    "references": 5,
    "script": 5,
    "script_review": 5,
    "timeline": 6,
    "video": 6,
}


def normalize_gate(gate: str) -> str:
    return str(gate or "").strip().lower()


def approval_key(gate: str) -> str | None:
    return APPROVAL_KEY_BY_GATE.get(normalize_gate(gate))


def implied_approval_keys(gate: str) -> tuple[str, ...]:
    return tuple(IMPLIED_APPROVAL_KEYS_BY_GATE.get(normalize_gate(gate)) or ())


def missing_prior_approval_keys(
    gate: str,
    approvals: dict[str, Any] | None,
) -> tuple[str, ...]:
    """Return earlier ladder rungs that an approval request would skip.

    ``apply_gate_approval`` still backfills for retained projects whose old
    state stores only a high-water approval.  Active Story Atom requests use
    this check before reaching that compatibility behavior, so a stale client
    cannot turn one later-gate click into several unobserved human approvals.
    """
    key = approval_key(gate)
    if key is None:
        return ()
    present = approvals if isinstance(approvals, dict) else {}
    index = APPROVAL_LADDER.index(key)
    missing = tuple(
        prior_key
        for prior_key in APPROVAL_LADDER[:index]
        if not present.get(prior_key)
    )
    # New ensemble runs fold script authoring into reference_build, so the
    # retained script rung must not block timeline/video approvals. Keep the
    # script key available for legacy rows and old script-review requests, but
    # treat referencesApprovedAt as the active authoring high-water mark.
    if normalize_gate(gate) in {"timeline", "video"} and present.get(
        "referencesApprovedAt"
    ):
        missing = tuple(
            key for key in missing if key != "scriptApprovedAt"
        )
    return missing


def approval_keys_to_revoke(gate: str) -> tuple[str, ...]:
    """Return the selected approval rung and every dependent rung above it."""
    key = approval_key(gate)
    if key is None:
        return ()
    return APPROVAL_LADDER[APPROVAL_LADDER.index(key) :]


def current_gate_for_approval_gate(gate: str) -> str | None:
    return CURRENT_GATE_BY_APPROVAL_GATE.get(normalize_gate(gate))


def target_phase_threshold_for_gate_revoke(gate: str) -> int | None:
    return TARGET_PHASE_THRESHOLD_BY_GATE_REVOKE.get(normalize_gate(gate))


def apply_gate_approval(
    state: dict[str, Any],
    gate: str,
    *,
    save_workspace_state_file: Callable[[dict[str, Any]], None],
    now_iso: Callable[[], str] | None = None,
) -> dict[str, Any]:
    key = approval_key(gate)
    if key is None:
        raise ValueError(f"Unknown approval gate: {gate}")
    approvals = dict(state.get("approvals") or {})
    clock = now_iso or (lambda: datetime.now(timezone.utc).isoformat())
    timestamp = clock()
    for implied_key in implied_approval_keys(gate) or (key,):
        approvals.setdefault(implied_key, timestamp)
    approvals[key] = approvals.get(key) or timestamp
    state["approvals"] = approvals
    save_workspace_state_file(state)
    return approvals


class CheckpointStateSyncError(RuntimeError):
    """The durable gate-approval row could not be written.

    Approvals are durable rows, never only files (Reliability Contract rule
    9). Callers must not spawn the paid job this approval unlocks until the
    row is confirmed; the sidecar routes turn this into a retryable 503.
    """


def _unconfigured_supabase_allowed() -> bool:
    return str(os.getenv("MORPHEUSWIRE_ALLOW_UNCONFIGURED_SUPABASE") or "").strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


async def sync_checkpoint_state_to_supabase(
    project_id: str,
    approvals: dict[str, Any] | None,
    *,
    current_gate: str | None,
    persistence: Any,
    log_exception: Callable[..., None],
) -> None:
    """Write the approval state to ``user_projects``; raise when it did not land.

    Before 2026-09-04 a failed write was logged at WARNING and the caller
    spawned the paid job anyway; the next pod then re-read the durable row,
    saw no approval, and re-offered the gate while the job had already spent
    (2026-09-04 Production Audit, D-4).
    """
    if persistence is None:
        if _unconfigured_supabase_allowed():
            # Offline harnesses (the CI package smoke) boot without Supabase
            # on purpose; there is no durable row to write there.
            return
        raise CheckpointStateSyncError("persistence unavailable; approval not durable")
    try:
        await persistence.update_user_project_checkpoint_state(
            project_id,
            approvals or {},
            current_gate=current_gate,
        )
        # The user acted: the "waiting for you" reminder chain ends here.
        # Best effort — a failed clear costs one extra reminder, never a gate.
        clear_waiting = getattr(persistence, "clear_gate_waiting", None)
        if callable(clear_waiting):
            try:
                await clear_waiting(project_id)
            except Exception as clear_exc:  # noqa: BLE001 - reminder bookkeeping only
                log_exception(
                    "SupabasePersistence",
                    "gate_waiting_clear_failed",
                    clear_exc,
                    level=logging.DEBUG,
                    project_id=project_id,
                )
    except Exception as exc:
        log_exception(
            "SupabasePersistence",
            "checkpoint_state_sync_failed",
            exc,
            level=logging.ERROR,
            project_id=project_id,
            current_gate=current_gate,
        )
        raise CheckpointStateSyncError(f"{type(exc).__name__}: {exc}") from exc
