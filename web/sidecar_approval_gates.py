"""Approval gate mapping helpers for sidecar workflow routes."""
from __future__ import annotations


APPROVAL_KEY_BY_GATE = {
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

CURRENT_GATE_BY_APPROVAL_GATE = {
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

TARGET_PHASE_THRESHOLD_BY_GATE_REVOKE = {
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


def approval_key(gate: str) -> str | None:
    return APPROVAL_KEY_BY_GATE.get(normalize_gate(gate))


def current_gate_for_approval_gate(gate: str) -> str | None:
    return CURRENT_GATE_BY_APPROVAL_GATE.get(normalize_gate(gate))


def target_phase_threshold_for_gate_revoke(gate: str) -> int | None:
    return TARGET_PHASE_THRESHOLD_BY_GATE_REVOKE.get(normalize_gate(gate))
