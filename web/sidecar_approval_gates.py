"""Approval gate mapping helpers for sidecar workflow routes."""
from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime, timezone
from typing import Any


APPROVAL_KEY_BY_GATE = {
    "skeleton": "skeletonApprovedAt",
    "entity": "preAssetsApprovedAt",
    "entity_review": "preAssetsApprovedAt",
    "pre_asset": "preAssetsApprovedAt",
    "pre_assets": "preAssetsApprovedAt",
    "references": "referencesApprovedAt",
    "reference": "referencesApprovedAt",
    "script": "scriptApprovedAt",
    "script_review": "scriptApprovedAt",
    "timeline": "timelineApprovedAt",
    "video": "videoApprovedAt",
}

APPROVAL_LADDER = (
    "skeletonApprovedAt",
    "preAssetsApprovedAt",
    "referencesApprovedAt",
    "scriptApprovedAt",
    "timelineApprovedAt",
    "videoApprovedAt",
)

IMPLIED_APPROVAL_KEYS_BY_GATE = {
    "skeleton": APPROVAL_LADDER[:1],
    "entity": APPROVAL_LADDER[:2],
    "entity_review": APPROVAL_LADDER[:2],
    "pre_asset": APPROVAL_LADDER[:2],
    "pre_assets": APPROVAL_LADDER[:2],
    "reference": APPROVAL_LADDER[:3],
    "references": APPROVAL_LADDER[:3],
    "script": APPROVAL_LADDER[:4],
    "script_review": APPROVAL_LADDER[:4],
    "timeline": APPROVAL_LADDER[:5],
    "video": APPROVAL_LADDER[:6],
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
