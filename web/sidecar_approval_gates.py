"""Approval gate mapping helpers for sidecar workflow routes."""
from __future__ import annotations

import logging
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

# Approving a rung implies every rung below it. Approving skeleton no longer
# auto-stamps preAssetsApprovedAt: the entity gate is the reference-upload
# park, and stamping it early would skip the park entirely.
IMPLIED_APPROVAL_KEYS_BY_GATE = {
    "skeleton": ("skeletonApprovedAt",),
    "entity": ("skeletonApprovedAt", "preAssetsApprovedAt"),
    "entity_review": ("skeletonApprovedAt", "preAssetsApprovedAt"),
    "pre_asset": ("skeletonApprovedAt", "preAssetsApprovedAt"),
    "pre_assets": ("skeletonApprovedAt", "preAssetsApprovedAt"),
    "reference": ("skeletonApprovedAt", "preAssetsApprovedAt", "referencesApprovedAt"),
    "references": ("skeletonApprovedAt", "preAssetsApprovedAt", "referencesApprovedAt"),
    "script": (
        "skeletonApprovedAt",
        "preAssetsApprovedAt",
        "referencesApprovedAt",
        "scriptApprovedAt",
    ),
    "script_review": (
        "skeletonApprovedAt",
        "preAssetsApprovedAt",
        "referencesApprovedAt",
        "scriptApprovedAt",
    ),
    "timeline": (
        "skeletonApprovedAt",
        "preAssetsApprovedAt",
        "referencesApprovedAt",
        "scriptApprovedAt",
        "timelineApprovedAt",
    ),
    "video": (
        "skeletonApprovedAt",
        "preAssetsApprovedAt",
        "referencesApprovedAt",
        "scriptApprovedAt",
        "timelineApprovedAt",
        "videoApprovedAt",
    ),
}

CURRENT_GATE_BY_APPROVAL_GATE = {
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


async def sync_checkpoint_state_to_supabase(
    project_id: str,
    approvals: dict[str, Any] | None,
    *,
    current_gate: str | None,
    persistence: Any,
    log_exception: Callable[..., None],
) -> None:
    if persistence is None:
        return
    try:
        await persistence.update_user_project_checkpoint_state(
            project_id,
            approvals or {},
            current_gate=current_gate,
        )
    except Exception as exc:
        log_exception(
            "SupabasePersistence",
            "checkpoint_state_sync_failed",
            exc,
            level=logging.WARNING,
            project_id=project_id,
            current_gate=current_gate,
        )
