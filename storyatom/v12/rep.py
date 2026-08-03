"""Bounded REP coordination — runtime loop; AI owns creative revisions.

Majority voting is no longer creative authority. The AI REP role (or frame
agents) supplies explicit patches. Runtime only enforces max rounds,
oscillation detection, and protected ID/reference fields.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Callable

from storyatom.v12.contracts import stable_hash

# Paths AI may revise via explicit patches (not majority vote).
PATCH_ALLOWLIST = {
    "camera.shot_scale",
    "camera.focal_length",
    "camera.movement",
    "staging.screen_position",
    "staging.gaze",
    "pacing.hold_seconds",
    "focus_target",
    "shot_description",
    "decision_summary",
    "atmosphere",
}
# Technical / story truth — never rewritten by REP runtime
FORBIDDEN_ROOTS = {
    "id",
    "dialogue",
    "dialogue_turn_id",
    "event_order",
    "event_outcome",
    "checkpoint",
    "state",
    "holder",
    "location_id",
    "evidence",
    "constraints",
    "coverage_slot_id",
    "event_id",
    "parent_beat_id",
    "parent_scene_id",
}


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


def build_coordination_graph(
    frames: list[dict[str, Any]], semantic_edges: list[dict[str, str]] | None = None
) -> dict[str, list[dict[str, str]]]:
    edges: list[dict[str, str]] = []
    for left, right in zip(frames, frames[1:]):
        edges.append({"from": left["id"], "to": right["id"], "kind": "sequential"})
        edges.append({"from": right["id"], "to": left["id"], "kind": "sequential"})
    for edge in semantic_edges or []:
        if edge["from"] == edge["to"]:
            continue  # skip self; semantic not hard-fail
        edges.append(dict(edge))
    adjacency: dict[str, list[dict[str, str]]] = {frame["id"]: [] for frame in frames}
    for edge in edges:
        adjacency.setdefault(edge["from"], []).append(edge)
    return adjacency


def rep_message(
    frame_id: str,
    decision: dict[str, Any],
    sensitivities: list[dict[str, Any]],
    *,
    confidence: float,
) -> dict[str, Any]:
    conf = float(confidence)
    if not 0 <= conf <= 1:
        conf = max(0.0, min(1.0, conf))
    # Filter sensitivities to allowlist without raising (AI review notes for others)
    legal: list[dict[str, Any]] = []
    notes: list[dict[str, Any]] = []
    for sensitivity in sensitivities:
        var = sensitivity.get("coordination_variable")
        if var in PATCH_ALLOWLIST:
            legal.append(deepcopy(sensitivity))
        else:
            notes.append({"code": "REP_SENSITIVITY_OUTSIDE_ALLOWLIST", "variable": var})
    body = {
        "frame_id": frame_id,
        "decision": deepcopy(decision),
        "decision_summary": str(decision.get("summary", "")),
        "confidence": conf,
        "sensitivities": legal,
        "ai_review_notes": notes,
    }
    body["message_hash"] = stable_hash(body)
    return body


def validate_patch(patch: dict[str, Any], locks: dict[str, Any]) -> tuple[bool, str]:
    path = patch.get("path", "")
    # Allowlist first (creative paths AI may revise)
    if path and path not in PATCH_ALLOWLIST:
        return False, "outside_rep_authority"
    if path in locks:
        return False, "hard_lock"
    root = path.split(".")[0]
    if root in FORBIDDEN_ROOTS or path in FORBIDDEN_ROOTS:
        return False, "canonical_truth_locked"
    return True, "allowed"


def aggregate_sensitivities(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Deprecated creative majority vote — returns empty; AI supplies patches."""
    del messages
    return []


def explicit_patches_from_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Collect AI-authored preferred adjustments without majority voting."""
    patches: list[dict[str, Any]] = []
    for message in messages:
        for sensitivity in message.get("sensitivities") or []:
            path = sensitivity.get("coordination_variable")
            if not path or "preferred_adjustment" not in sensitivity:
                continue
            for frame_id in sensitivity.get("affected_neighbor_ids") or [message.get("frame_id")]:
                if not frame_id:
                    continue
                patches.append(
                    {
                        "frame_id": frame_id,
                        "path": path,
                        "value": sensitivity["preferred_adjustment"],
                        "source_frame_id": message.get("frame_id"),
                        "authority": "ai",
                    }
                )
    return patches


def apply_ai_patches(
    frames: list[dict[str, Any]],
    patches: list[dict[str, Any]],
    *,
    locks_by_frame: dict[str, dict[str, Any]] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Apply only explicit AI patches; never majority-vote creative fields."""
    state = {frame["id"]: deepcopy(frame) for frame in frames}
    locks_by_frame = locks_by_frame or {}
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    for patch in patches:
        frame_id = patch.get("frame_id")
        if frame_id not in state:
            rejected.append({**patch, "reason": "unknown_frame"})
            continue
        allowed, reason = validate_patch(patch, locks_by_frame.get(frame_id, {}))
        record = {**patch, "reason": reason}
        if allowed and _path_get(state[frame_id], patch["path"]) != patch["value"]:
            _path_set(state[frame_id], patch["path"], patch["value"])
            accepted.append(record)
        else:
            rejected.append(record)
    ordered = [state[f["id"]] for f in frames if f["id"] in state]
    return ordered, accepted, rejected


def coordinate(
    frames: list[dict[str, Any]],
    adjacency: dict[str, list[dict[str, str]]],
    message_builder: Callable[[dict[str, Any], list[dict[str, Any]], int], dict[str, Any]],
    *,
    locks_by_frame: dict[str, dict[str, Any]] | None = None,
    max_rounds: int = 4,
    ai_patches: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Bounded REP loop. Creative revisions come from AI patches / messages only."""
    if max_rounds < 1:
        max_rounds = 1
    if max_rounds > 4:
        max_rounds = 4
    state = {frame["id"]: deepcopy(frame) for frame in frames}
    lineage: list[dict[str, Any]] = []
    signatures: list[str] = []
    exit_reason = "max_rounds"
    locks_by_frame = locks_by_frame or {}

    # Round 0: apply explicit AI role patches first
    if ai_patches:
        ordered = [state[f["id"]] for f in frames]
        ordered, accepted, rejected = apply_ai_patches(ordered, ai_patches, locks_by_frame=locks_by_frame)
        state = {frame["id"]: frame for frame in ordered}
        lineage.append(
            {
                "round": 0,
                "messages": {},
                "accepted_patches": accepted,
                "rejected_patches": rejected,
                "authority": "ai_rep_role",
            }
        )

    for round_number in range(1, max_rounds + 1):
        messages = {
            frame_id: message_builder(
                state[frame_id],
                [state[edge["to"]] for edge in adjacency.get(frame_id, []) if edge["to"] in state],
                round_number,
            )
            for frame_id in sorted(state)
        }
        # Explicit AI preferred adjustments from this round's messages (no majority)
        patches = explicit_patches_from_messages(list(messages.values()))
        ordered = [state[f["id"]] for f in frames if f["id"] in state]
        ordered, accepted, rejected = apply_ai_patches(ordered, patches, locks_by_frame=locks_by_frame)
        state = {frame["id"]: frame for frame in ordered}
        round_row = {
            "round": round_number,
            "messages": deepcopy(messages),
            "accepted_patches": accepted,
            "rejected_patches": rejected,
            "authority": "ai",
        }
        lineage.append(round_row)
        signature = stable_hash(state)
        changed = bool(accepted)
        if not changed:
            exit_reason = "converged"
            break
        if signature in signatures:
            exit_reason = "oscillation_detected"
            break
        signatures.append(signature)

    return {
        "schema_version": "1.2",
        "state": state,
        "lineage": lineage,
        "rounds": len(lineage),
        "exit_reason": exit_reason,
        "converged": exit_reason == "converged",
        "escalation": None
        if exit_reason == "converged"
        else {"reason": exit_reason, "frozen": True, "round_budget": max_rounds},
        "coordination_hash": stable_hash({"state": state, "lineage": lineage}),
        "authority": "ai",
    }


def affected_neighborhood(
    changed_frame_ids: list[str], adjacency: dict[str, list[dict[str, str]]]
) -> list[str]:
    seen = set(changed_frame_ids)
    for frame_id in list(changed_frame_ids):
        for edge in adjacency.get(frame_id, []):
            seen.add(edge["to"])
    return sorted(seen)
