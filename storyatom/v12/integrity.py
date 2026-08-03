"""Typed ownership, graph closure, raw-id, and package-gate checks."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Any, Iterable

from storyatom.v12.findings import ContractError, Finding, PackageRejected, hard_findings


CONTAINER_TYPES = {
    "cast": "cast",
    "ages": "age",
    "locations": "location",
    "sub_locations": "sub_location",
    "props": "prop",
    "factions": "faction",
    "allowed_states": "prop_state",
    "narratives": "narrative",
    "scenes": "scene",
    "beats": "beat",
    "events": "event",
    "dialogue_turns": "dialogue_turn",
    "state_checkpoints": "checkpoint",
    "checkpoints": "checkpoint",
    "snapshots": "checkpoint",
    "mutations": "transition",
    "state_mutations": "transition",
    "coverage_slots": "coverage_slot",
    "coverage_obligations": "scope_obligation",
    "frames": "frame",
    "frame_sensitivities": "frame_sensitivity",
    "frame_patches": "frame_patch",
    "prompt_projections": "prompt_projection",
    "source_evidence": "evidence",
    "evidence": "evidence",
    "creative_deltas": "creative_delta",
    "obligations": "scope_obligation",
}

REFERENCE_TYPES: dict[str, tuple[str, ...]] = {
    "cast_id": ("cast",),
    "speaker_id": ("cast",),
    "speaker_cast_id": ("cast",),
    "listener_cast_id": ("cast",),
    "narrative_id": ("narrative",),
    "faction_id": ("faction",),
    "entity_id": ("cast", "prop", "location", "faction"),
    "age_id": ("age",),
    "prop_id": ("prop",),
    "holder_id": ("cast", "location", "container"),
    "from_holder_id": ("cast", "location", "container"),
    "to_holder_id": ("cast", "location", "container"),
    "location_id": ("location",),
    "main_location_id": ("location",),
    "sub_location_id": ("sub_location",),
    "scene_id": ("scene",),
    "parent_scene_id": ("scene",),
    "beat_id": ("beat",),
    "parent_beat_id": ("beat",),
    "event_id": ("event",),
    "ordered_event_id": ("event",),
    "coverage_slot_id": ("coverage_slot",),
    "dialogue_turn_id": ("dialogue_turn",),
    "checkpoint_before_id": ("checkpoint",),
    "checkpoint_after_id": ("checkpoint",),
    "prior_snapshot_id": ("checkpoint",),
    "checkpoint_id": ("checkpoint",),
    "frame_id": ("frame",),
    "previous_frame_id": ("frame",),
    "next_frame_id": ("frame",),
    "semantic_neighbor_id": ("frame",),
    "affected_neighbor_id": ("frame",),
    "source_frame_id": ("frame",),
    "transition_id": ("transition",),
    "evidence_id": ("evidence",),
    "creative_delta_id": ("creative_delta",),
    "scope_obligation_id": ("scope_obligation",),
    "obligation_id": ("scope_obligation",),
    "container_id": ("prop", "location"),
}

# Composite cast/prop axis tokens are runtime values, not separate owned nodes.
EXTERNAL_REFERENCE_FIELDS = {
    "project_id",
    "source_id",
    "budget_allocation_id",
    "creative_policy_id",
    "scope_contract_id",
    "scope_plan_id",
    "budget_ledger_id",
    "asset_id",
    "hard_constraint_ref",
    "finding_id",
    "mandatory_anchor_id",
    "selected_anchor_id",
    "selected_moment_id",
    "affected_id",
    "wardrobe_state_id",
    "condition_state_id",
    "grooming_state_id",
    "transformation_state_id",
    "story_time_id",
    "timeline_id",
    "packet_hash",
    "canon_hash",
    "coordination_hash",
    "context_packet_hash",
    "frame_hash",
    "prompt_hash",
    "plan_hash",
    "message_hash",
    "contract_hash",
    "content_sha256",
}

PHASE_BY_REFERENCE = {
    "cast": "canon",
    "age": "canon",
    "cast_state": "state",
    "prop_state": "state",
    "prop": "canon",
    "location": "canon",
    "sub_location": "canon",
    "narrative": "canon",
    "scene": "scenes",
    "beat": "beats",
    "event": "beats",
    "dialogue_turn": "dialogue",
    "checkpoint": "state",
    "transition": "state",
    "coverage_slot": "coverage",
    "frame": "frame",
    "evidence": "evidence",
    "creative_delta": "canon",
    "scope_obligation": "scope",
}


@dataclass(frozen=True)
class OwnedNode:
    node_id: str
    node_type: str
    path: str


def _child_owner_type(key: str, current_type: str | None) -> str | None:
    if key == "states":
        if current_type in {"cast", "age", "cast_state"}:
            return "cast_state"
        if current_type in {"prop", "prop_state"}:
            return "prop_state"
    return CONTAINER_TYPES.get(key)


def build_owner_index(document: Any) -> tuple[dict[str, list[OwnedNode]], list[Finding]]:
    owners: dict[str, list[OwnedNode]] = defaultdict(list)

    def walk(
        value: Any,
        path: str,
        owner_type: str | None = None,
        context_type: str | None = None,
    ) -> None:
        if isinstance(value, dict):
            node_id = value.get("id")
            if owner_type and isinstance(node_id, str) and node_id:
                owners[node_id].append(OwnedNode(node_id, owner_type, f"{path}.id"))
            active_context = owner_type or context_type
            for key, child in value.items():
                child_type = _child_owner_type(key, active_context)
                if isinstance(child, list):
                    for index, item in enumerate(child):
                        walk(item, f"{path}.{key}[{index}]", child_type, child_type or active_context)
                elif isinstance(child, dict):
                    walk(child, f"{path}.{key}", child_type, child_type or active_context)
        elif isinstance(value, list):
            for index, item in enumerate(value):
                walk(item, f"{path}[{index}]", owner_type, context_type)

    walk(document, "$")
    duplicates: list[Finding] = []
    for node_id, declarations in owners.items():
        if len(declarations) <= 1:
            continue
        duplicates.append(
            Finding(
                severity="error",
                code="GRAPH_DUPLICATE_ID",
                phase_owner=PHASE_BY_REFERENCE.get(declarations[0].node_type, "package"),
                path=declarations[-1].path,
                affected_ids=(node_id,),
                evidence={
                    "id": node_id,
                    "declarations": [
                        {"path": declaration.path, "node_type": declaration.node_type}
                        for declaration in declarations
                    ],
                },
                repair_route=PHASE_BY_REFERENCE.get(declarations[0].node_type, "package"),
                message=f"Owned node id {node_id!r} is declared more than once",
            )
        )
    return owners, duplicates


def validate_raw_owned_ids(document: Any, *, phase_owner: str) -> None:
    _, duplicates = build_owner_index(document)
    if duplicates:
        adjusted = [
            Finding(
                severity=item.severity,
                code=item.code,
                phase_owner=phase_owner,
                path=item.path,
                affected_ids=item.affected_ids,
                evidence=item.evidence,
                repair_route=phase_owner,
                message=item.message,
            )
            for item in duplicates
        ]
        raise ContractError("reference", adjusted)


def _state_reference_types(path: str) -> tuple[str, ...]:
    if ".prop_state" in path or ".props_visible" in path:
        return ("prop_state",)
    if ".cast_age_state" in path or ".entities_visible" in path:
        return ("cast_state",)
    return ("cast_state", "prop_state")


def _iter_references(value: Any, path: str = "$"):
    if isinstance(value, dict):
        for field, child in value.items():
            child_path = f"{path}.{field}"
            if field in EXTERNAL_REFERENCE_FIELDS:
                continue
            if field.endswith("_id") and field != "id" and isinstance(child, str) and child:
                yield child_path, field, child
            elif field.endswith("_ids") and isinstance(child, list):
                singular = field[:-1]
                for index, target in enumerate(child):
                    if isinstance(target, str) and target:
                        yield f"{child_path}[{index}]", singular, target
            yield from _iter_references(child, child_path)
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from _iter_references(child, f"{path}[{index}]")


def validate_graph_integrity(graph: dict[str, Any], *, phase_owner: str = "package") -> list[Finding]:
    owners, findings = build_owner_index(graph)
    for path, field, target in _iter_references(graph):
        expected = _state_reference_types(path) if field == "state_id" else REFERENCE_TYPES.get(field)
        # Scene entry/exit checkpoints reuse the event_id field for the scene id.
        if field == "event_id" and ("state_checkpoint" in path or "checkpoints" in path):
            expected = ("event", "scene")
        if not expected:
            findings.append(
                Finding(
                    severity="error", code="GRAPH_UNCLASSIFIED_REFERENCE", phase_owner=phase_owner,
                    path=path, affected_ids=(target,), evidence={"field": field, "target": target},
                    repair_route=phase_owner, message="Reference field has no declared owner class",
                )
            )
            continue
        declarations = owners.get(target) or []
        actual_types = {declaration.node_type for declaration in declarations}
        owner_phase = PHASE_BY_REFERENCE.get(expected[0], phase_owner)
        if not declarations:
            findings.append(
                Finding(
                    severity="error",
                    code="GRAPH_DANGLING_REFERENCE",
                    phase_owner=owner_phase,
                    path=path,
                    affected_ids=(target,),
                    evidence={"field": field, "target": target, "expected_types": expected},
                    repair_route=owner_phase,
                    message=f"Reference {target!r} does not resolve to an owned node",
                )
            )
        elif actual_types.isdisjoint(expected):
            findings.append(
                Finding(
                    severity="error",
                    code="GRAPH_WRONG_REFERENCE_OWNER",
                    phase_owner=owner_phase,
                    path=path,
                    affected_ids=(target,),
                    evidence={
                        "field": field,
                        "target": target,
                        "expected_types": expected,
                        "actual_types": sorted(actual_types),
                        "declaration_paths": [item.path for item in declarations],
                    },
                    repair_route=owner_phase,
                    message=f"{field} resolves to the wrong owned node type",
                )
            )
    return findings


def require_package_acceptance(findings: Iterable[Finding]) -> dict[str, Any]:
    all_findings = list(findings)
    hard = hard_findings(all_findings)
    acceptance = {
        "schema_version": "1.2",
        "producer_version": "storyatom-v1.2",
        "hard_error_count": len(hard),
        "soft_finding_count": sum(1 for finding in all_findings if not finding.is_hard),
        "package_allowed": not hard,
        "finding_ids": [finding.id for finding in all_findings],
    }
    if hard:
        raise PackageRejected(hard)
    return acceptance
