"""Dependency-closed Frame Context Packet compiler."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from storyatom.v12.contracts import stable_hash


def compile_frame_context(*, target_ids: dict[str, str], ancestry: dict[str, Any], evidence_excerpt: dict[str, Any], coverage_slot: dict[str, Any], checkpoint_before: dict[str, Any], checkpoint_after: dict[str, Any], resolved_appearances: dict[str, Any], prop_ledger_state: dict[str, Any], location_view: dict[str, Any], staging_preview: dict[str, Any], scene_shot_plan: dict[str, Any], previous_frames: list[dict[str, Any]], next_slots: list[dict[str, Any]], shot_signature_history: list[str], locks: dict[str, Any], writable_fields: list[str], scope_obligation: dict[str, Any], validation_findings: list[dict[str, Any]], immutable_registry: dict[str, Any]) -> dict[str, Any]:
    required_ids = list(target_ids.values()) + [coverage_slot["id"], checkpoint_before["id"], checkpoint_after["id"], scene_shot_plan["id"]]
    missing = [node_id for node_id in required_ids if node_id not in immutable_registry]
    if missing:
        raise ValueError(f"Frame context dependency closure failed: {sorted(missing)}")
    packet = {"schema_version": "1.2", "target_ids": deepcopy(target_ids), "ancestry": deepcopy(ancestry), "evidence_excerpt": deepcopy(evidence_excerpt), "coverage_slot": deepcopy(coverage_slot), "checkpoint_before": deepcopy(checkpoint_before), "checkpoint_after": deepcopy(checkpoint_after), "resolved_appearances": deepcopy(resolved_appearances), "prop_ledger_state": deepcopy(prop_ledger_state), "location_view": deepcopy(location_view), "staging_preview": deepcopy(staging_preview), "scene_shot_plan": deepcopy(scene_shot_plan), "previous_accepted_frames": deepcopy(previous_frames[-2:]), "next_planned_coverage": deepcopy(next_slots[:2]), "shot_signature_history": list(shot_signature_history), "locks": deepcopy(locks), "writable_fields": sorted(set(writable_fields)), "scope_obligation": deepcopy(scope_obligation), "validation_findings": deepcopy(validation_findings)}
    packet["context_manifest"] = {"schema_version": "1.2", "dependency_ids": sorted(set(required_ids)), "dependency_hashes": {node_id: stable_hash(immutable_registry[node_id]) for node_id in sorted(set(required_ids))}}
    packet["packet_hash"] = stable_hash(packet)
    return packet

