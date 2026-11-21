from __future__ import annotations

from pathlib import Path

from graph.schema import (
    CastFrameState,
    CastNode,
    DialogueNode,
    EdgeType,
    GraphEdge,
    LocationFrameState,
    LocationNode,
    NarrativeGraph,
    PropFrameState,
    PropNode,
    Provenance,
    SceneNode,
    FrameNode,
)
from graph.store import GraphStore

from .models import CandidateOperation, CandidateOpType, MergeDecision, MergeDecisionType
from .workspace import SwarmWorkspace


NODE_MODELS = {
    "cast": (CastNode, "cast", "cast_id"),
    "location": (LocationNode, "locations", "location_id"),
    "prop": (PropNode, "props", "prop_id"),
    "scene": (SceneNode, "scenes", "scene_id"),
    "frame": (FrameNode, "frames", "frame_id"),
    "dialogue": (DialogueNode, "dialogue", "dialogue_id"),
}

STATE_MODELS = {
    "cast_frame_state": (CastFrameState, "cast_frame_states", lambda d: f"{d['cast_id']}@{d['frame_id']}"),
    "prop_frame_state": (PropFrameState, "prop_frame_states", lambda d: f"{d['prop_id']}@{d['frame_id']}"),
    "location_frame_state": (LocationFrameState, "location_frame_states", lambda d: f"{d['location_id']}@{d['frame_id']}"),
}


def _fallback_provenance(op: CandidateOperation) -> dict:
    return {
        "source_prose_chunk": op.provenance_excerpt or (op.source_refs[0].excerpt if op.source_refs else ""),
        "generated_by": op.agent_id,
        "confidence": op.confidence,
        "created_at": op.created_at,
        "last_modified_at": op.created_at,
        "last_modified_by": op.agent_id,
    }


def _ensure_provenance(data: dict, op: CandidateOperation) -> dict:
    payload = dict(data)
    if not payload.get("provenance"):
        payload["provenance"] = _fallback_provenance(op)
    return payload


def _set_order(graph: NarrativeGraph, target_type: str, target_id: str) -> None:
    if target_type == "frame" and target_id not in graph.frame_order:
        graph.frame_order.append(target_id)
    elif target_type == "scene" and target_id not in graph.scene_order:
        graph.scene_order.append(target_id)
    elif target_type == "dialogue" and target_id not in graph.dialogue_order:
        graph.dialogue_order.append(target_id)


def apply_candidate_operation(graph: NarrativeGraph, op: CandidateOperation) -> str:
    if op.op_type == CandidateOpType.UPSERT_NODE:
        if op.target_type not in NODE_MODELS:
            raise ValueError(f"Unsupported target_type for node op: {op.target_type}")
        model_cls, registry_name, id_field = NODE_MODELS[op.target_type]
        payload = _ensure_provenance(op.payload, op)
        node = model_cls.model_validate(payload)
        target_id = getattr(node, id_field)
        getattr(graph, registry_name)[target_id] = node
        _set_order(graph, op.target_type, target_id)
        return target_id
    if op.op_type == CandidateOpType.UPSERT_FRAME_STATE:
        if op.target_type not in STATE_MODELS:
            raise ValueError(f"Unsupported target_type for state op: {op.target_type}")
        model_cls, registry_name, key_builder = STATE_MODELS[op.target_type]
        payload = _ensure_provenance(op.payload, op)
        state = model_cls.model_validate(payload)
        key = key_builder(payload)
        getattr(graph, registry_name)[key] = state
        return key
    if op.op_type == CandidateOpType.CREATE_EDGE:
        payload = _ensure_provenance(op.payload, op)
        if payload.get("edge_type") and not isinstance(payload["edge_type"], EdgeType):
            payload["edge_type"] = EdgeType(payload["edge_type"])
        payload["provenance"] = Provenance.model_validate(payload["provenance"])
        edge = GraphEdge.model_validate(payload)
        graph.edges.append(edge)
        return edge.edge_id or ""
    if op.op_type == CandidateOpType.PATCH_GRAPH:
        for key, value in op.payload.items():
            if not hasattr(graph, key):
                raise ValueError(f"Graph has no attribute '{key}' for patch_graph op")
            setattr(graph, key, value)
        return "graph_patched"
    raise ValueError(f"Unsupported candidate op type: {op.op_type}")


def apply_merge_decisions(project_dir: str | Path, decision_paths: list[Path]) -> dict:
    project_dir = Path(project_dir)
    workspace = SwarmWorkspace(project_dir)
    store = GraphStore(project_dir)
    graph = store.load()

    op_index: dict[str, CandidateOperation] = {}
    for wave_dir in workspace.waves_dir.iterdir():
        if not wave_dir.is_dir():
            continue
        for file_path in workspace.list_jsonl_files(wave_dir / "candidate_ops"):
            for op in workspace.read_jsonl_models(file_path, CandidateOperation):
                op_index[op.op_id] = op

    decisions: list[MergeDecision] = []
    for path in decision_paths:
        decisions.extend(workspace.read_jsonl_models(path, MergeDecision))

    results = {"applied": 0, "accepted": 0, "rewritten": 0, "deferred": 0, "rejected": 0}
    for decision in decisions:
        if decision.decision == MergeDecisionType.DEFER:
            results["deferred"] += 1
            continue
        if decision.decision == MergeDecisionType.REJECT:
            results["rejected"] += 1
            continue

        ops_to_apply = decision.rewritten_ops or [op_index[op_id] for op_id in decision.op_ids if op_id in op_index]
        if decision.decision == MergeDecisionType.ACCEPT:
            results["accepted"] += len(ops_to_apply)
        if decision.decision == MergeDecisionType.REWRITE:
            results["rewritten"] += len(ops_to_apply)

        if not decision.apply_to_graph:
            continue

        for op in ops_to_apply:
            apply_candidate_operation(graph, op)
            results["applied"] += 1

    store.save(graph)
    return results
