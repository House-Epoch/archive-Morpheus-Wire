from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

APPROVAL_KEYS = {
    "skeleton": "skeletonApprovedAt",
    "entity": "preAssetsApprovedAt",
    "entity_review": "preAssetsApprovedAt",
    "pre_asset": "preAssetsApprovedAt",
    "pre_assets": "preAssetsApprovedAt",
    "references": "referencesApprovedAt",
    "reference": "referencesApprovedAt",
    "timeline": "timelineApprovedAt",
    "video": "videoApprovedAt",
}

CURRENT_GATES = {
    "skeleton": "skeleton",
    "entity": "pre_assets",
    "entity_review": "pre_assets",
    "pre_asset": "pre_assets",
    "pre_assets": "pre_assets",
    "reference": "references",
    "references": "references",
    "timeline": "timeline",
    "video": "video",
}

REVOKE_TARGET_PHASE_THRESHOLDS = {
    "skeleton": 2,
    "entity": 4,
    "entity_review": 4,
    "pre_asset": 4,
    "pre_assets": 4,
    "reference": 5,
    "references": 5,
    "timeline": 6,
}


def normalize_gate(gate: str) -> str:
    return str(gate or "").strip().lower()


def approval_key(gate: str) -> str:
    normalized = normalize_gate(gate)
    if normalized not in APPROVAL_KEYS:
        raise ValueError(f"Unknown approval gate: {gate}")
    return APPROVAL_KEYS[normalized]


def current_gate_for_approval_gate(gate: str) -> str | None:
    return CURRENT_GATES.get(normalize_gate(gate))


def target_phase_threshold_for_gate_revoke(gate: str) -> int | None:
    return REVOKE_TARGET_PHASE_THRESHOLDS.get(normalize_gate(gate))


def apply_gate_approval(state: dict[str, Any], gate: str, *, now_iso: str | None = None) -> dict[str, Any]:
    approvals = dict(state.get("approvals") or {})
    approvals[approval_key(gate)] = now_iso or datetime.now(timezone.utc).isoformat()
    state["approvals"] = approvals
    return approvals
