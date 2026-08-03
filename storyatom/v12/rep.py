"""Model-independent bounded REP coordination protocol."""

from __future__ import annotations

from collections import Counter, defaultdict
from copy import deepcopy
from typing import Any, Callable

from storyatom.v12.contracts import stable_hash


PATCH_ALLOWLIST = {"camera.shot_scale", "camera.focal_length", "camera.movement", "staging.screen_position", "staging.gaze", "pacing.hold_seconds", "focus_target"}
FORBIDDEN_ROOTS = {"id", "dialogue", "dialogue_turn_id", "event_order", "event_outcome", "checkpoint", "state", "holder", "location_id", "evidence", "constraints", "view_sector"}


def _path_get(value: dict[str, Any], path: str) -> Any:
    current: Any = value
    for part in path.split("."):
        if not isinstance(current, dict):
            return None
        current = current.get(part)
    return current


def _path_set(value: dict[str, Any], path: str, replacement: Any) -> None:
    parts = path.split(".")
    current = value
    for part in parts[:-1]:
        child = current.get(part)
        if not isinstance(child, dict):
            child = {}
            current[part] = child
        current = child
    current[parts[-1]] = deepcopy(replacement)


def build_coordination_graph(frames: list[dict[str, Any]], semantic_edges: list[dict[str, str]] | None = None) -> dict[str, list[dict[str, str]]]:
    edges: list[dict[str, str]] = []
    for left, right in zip(frames, frames[1:]):
        edges.append({"from": left["id"], "to": right["id"], "kind": "sequential"})
        edges.append({"from": right["id"], "to": left["id"], "kind": "sequential"})
    for edge in semantic_edges or []:
        if edge["from"] == edge["to"]:
            raise ValueError("REP self edge is not useful")
        edges.append(dict(edge))
    adjacency: dict[str, list[dict[str, str]]] = {frame["id"]: [] for frame in frames}
    for edge in edges:
        adjacency.setdefault(edge["from"], []).append(edge)
    return adjacency


def rep_message(frame_id: str, decision: dict[str, Any], sensitivities: list[dict[str, Any]], *, confidence: float) -> dict[str, Any]:
    if not 0 <= confidence <= 1:
        raise ValueError("REP confidence must be in [0,1]")
    for sensitivity in sensitivities:
        if sensitivity["coordination_variable"] not in PATCH_ALLOWLIST:
            raise ValueError("Sensitivity targets a variable outside REP authority")
    body = {"frame_id": frame_id, "decision": deepcopy(decision), "decision_summary": str(decision.get("summary", "")), "confidence": confidence, "sensitivities": deepcopy(sensitivities)}
    body["message_hash"] = stable_hash(body)
    return body


def validate_patch(patch: dict[str, Any], locks: dict[str, Any]) -> tuple[bool, str]:
    path = patch.get("path", "")
    if path not in PATCH_ALLOWLIST:
        return False, "outside_rep_authority"
    if path in locks:
        return False, "hard_lock"
    if path.split(".")[0] in FORBIDDEN_ROOTS:
        return False, "canonical_truth_locked"
    return True, "allowed"


def aggregate_sensitivities(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for message in messages:
        for sensitivity in message.get("sensitivities", []):
            grouped[sensitivity["coordination_variable"]].append(sensitivity)
    patches: list[dict[str, Any]] = []
    for path, rows in sorted(grouped.items()):
        values = [row["preferred_adjustment"] for row in rows]
        counts = Counter(str(value) for value in values)
        selected_text = sorted(counts, key=lambda item: (-counts[item], item))[0]
        selected = next(value for value in values if str(value) == selected_text)
        patches.append({"path": path, "value": selected, "support": counts[selected_text], "source_frame_ids": sorted({frame_id for row in rows for frame_id in row.get("affected_neighbor_ids", [])})})
    return patches


def coordinate(frames: list[dict[str, Any]], adjacency: dict[str, list[dict[str, str]]], message_builder: Callable[[dict[str, Any], list[dict[str, Any]], int], dict[str, Any]], *, locks_by_frame: dict[str, dict[str, Any]] | None = None, max_rounds: int = 4) -> dict[str, Any]:
    if not 1 <= max_rounds <= 4:
        raise ValueError("REP round budget must be between one and four")
    state = {frame["id"]: deepcopy(frame) for frame in frames}
    lineage: list[dict[str, Any]] = []
    signatures: list[str] = []
    exit_reason = "max_rounds"
    locks_by_frame = locks_by_frame or {}
    for round_number in range(1, max_rounds + 1):
        messages = {frame_id: message_builder(state[frame_id], [state[edge["to"]] for edge in adjacency.get(frame_id, []) if edge["to"] in state], round_number) for frame_id in sorted(state)}
        changed = False
        round_row = {"round": round_number, "messages": deepcopy(messages), "accepted_patches": [], "rejected_patches": []}
        for frame_id in sorted(state):
            neighbors = [messages[edge["to"]] for edge in adjacency.get(frame_id, []) if edge["to"] in messages]
            for patch in aggregate_sensitivities(neighbors):
                allowed, reason = validate_patch(patch, locks_by_frame.get(frame_id, {}))
                record = {"frame_id": frame_id, **patch, "reason": reason}
                if allowed and _path_get(state[frame_id], patch["path"]) != patch["value"]:
                    _path_set(state[frame_id], patch["path"], patch["value"]); changed = True; round_row["accepted_patches"].append(record)
                elif not allowed:
                    round_row["rejected_patches"].append(record)
        lineage.append(round_row)
        signature = stable_hash(state)
        if not changed:
            exit_reason = "converged"; break
        if signature in signatures:
            exit_reason = "oscillation_detected"; break
        signatures.append(signature)
    return {"schema_version": "1.2", "state": state, "lineage": lineage, "rounds": len(lineage), "exit_reason": exit_reason, "converged": exit_reason == "converged", "escalation": None if exit_reason == "converged" else {"reason": exit_reason, "frozen": True, "round_budget": max_rounds}, "coordination_hash": stable_hash({"state": state, "lineage": lineage})}


def affected_neighborhood(changed_frame_ids: list[str], adjacency: dict[str, list[dict[str, str]]]) -> list[str]:
    return sorted(set(changed_frame_ids) | {edge["to"] for frame_id in changed_frame_ids for edge in adjacency.get(frame_id, [])})
