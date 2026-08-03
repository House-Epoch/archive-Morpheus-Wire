"""Replayable composite cast and prop temporal state reducer."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from storyatom.v12.contracts import stable_hash


PERSISTENT_CAST_AXES = {"wardrobe_state_id", "condition_state_id", "grooming_state_id", "transformation_state_id"}


def initial_timeline(*, timeline_id: str, cast: list[dict[str, Any]], props: list[dict[str, Any]], story_time_id: str | None = None) -> dict[str, Any]:
    cast_state = {item["cast_id"]: {key: deepcopy(value) for key, value in item.items() if key not in {"performance_state", "pose"}} for item in cast}
    prop_state = {item["prop_id"]: deepcopy(item) for item in props}
    return {"schema_version": "1.2", "timeline_id": timeline_id, "story_time_id": story_time_id or f"story_time_{timeline_id}", "sequence": 0, "cast": cast_state, "props": prop_state, "checkpoints": [], "mutations": []}


def _checkpoint(timeline: dict[str, Any], event_id: str, moment: str, *, transition_ids: list[str] | None = None, transient: dict[str, Any] | None = None, transition_index: int | None = None) -> dict[str, Any]:
    body = {"timeline_id": timeline["timeline_id"], "story_time_id": timeline["story_time_id"], "sequence": timeline["sequence"], "event_id": event_id, "moment": moment, "transition_index": transition_index, "cast": deepcopy(timeline["cast"]), "props": deepcopy(timeline["props"]), "transition_ids": list(transition_ids or []), "transient": deepcopy(transient or {})}
    body["id"] = "checkpoint_" + stable_hash(body)[:16]
    return body


def reduce_event(timeline: dict[str, Any], event: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Apply ordered triggered mutations and emit before/during/after checkpoints."""
    out = deepcopy(timeline)
    event_id = event["id"]
    mutations = list(event.get("state_mutations") or event.get("mutations") or [])
    for mutation in mutations:
        if not mutation.get("trigger"):
            raise ValueError("Every state mutation requires a trigger")
    _require_assertions(out, event.get("preconditions") or [], "precondition")
    before = _checkpoint(out, event_id, "before")
    during_points: list[dict[str, Any]] = []
    for transition_index, mutation in enumerate(mutations, start=1):
        mid = mutation["id"]
        transient: dict[str, Any] = {}
        kind = mutation["kind"]
        if kind == "cast_axis":
            axis = mutation["axis"]
            if axis == "age_id" and mutation.get("trigger_type") != "time_jump":
                raise ValueError("Age changes require a time-jump/age-transition trigger")
            if axis not in PERSISTENT_CAST_AXES | {"age_id"}:
                raise ValueError("Performance and pose are not persistent cast axes")
            out["cast"][mutation["cast_id"]][axis] = mutation["value"]
        elif kind == "prop_transfer":
            _require_reachable(mutation)
            prop = out["props"][mutation["prop_id"]]
            if prop.get("holder_id") != mutation.get("from_holder_id"):
                raise ValueError("Prop transfer precondition holder does not match")
            transient[mid] = {"both_hands_contact": True, "from_holder_id": mutation["from_holder_id"], "to_holder_id": mutation["to_holder_id"]}
            prop["holder_id"] = mutation["to_holder_id"]
        elif kind in {"prop_condition", "prop_location", "prop_containment", "prop_visibility"}:
            field = {"prop_condition": "condition_state_id", "prop_location": "location_id", "prop_containment": "container_id", "prop_visibility": "visible"}[kind]
            out["props"][mutation["prop_id"]][field] = mutation["value"]
        else:
            raise ValueError(f"Unknown mutation kind {kind!r}")
        out["mutations"].append(deepcopy(mutation))
        during_points.append(_checkpoint(out, event_id, "during", transition_ids=[mid], transient=transient, transition_index=transition_index))
    if not during_points:
        during_points.append(_checkpoint(out, event_id, "during", transition_ids=[], transition_index=0))
    out["sequence"] += 1
    _require_assertions(out, event.get("postconditions") or [], "postcondition")
    after = _checkpoint(out, event_id, "after", transition_ids=[mutation["id"] for mutation in mutations])
    checkpoints = [before, *during_points, after]
    out["checkpoints"].extend(checkpoints)
    return out, checkpoints


def scene_checkpoint(timeline: dict[str, Any], scene_id: str, moment: str) -> dict[str, Any]:
    if moment not in {"scene_entry", "scene_exit"}:
        raise ValueError("Scene checkpoint moment must be scene_entry or scene_exit")
    return _checkpoint(timeline, scene_id, moment)


def _require_reachable(mutation: dict[str, Any]) -> None:
    sectors = {0, 60, 120, 180, 240, 300}
    source = mutation.get("from_sector")
    target = mutation.get("to_sector")
    if source is None or target is None:
        raise ValueError("Prop transfer requires explicit coarse-sector reachability evidence")
    if source not in sectors or target not in sectors:
        raise ValueError("Transfer reachability requires legal coarse sectors")
    distance = abs(source - target)
    if min(distance, 360 - distance) > 60:
        raise ValueError("Prop transfer participants are not reachable in coarse geometry")


def _assertion_value(timeline: dict[str, Any], assertion: dict[str, Any]) -> Any:
    kind = assertion.get("kind")
    if kind == "cast_axis":
        axis = assertion.get("axis")
        if axis not in PERSISTENT_CAST_AXES | {"age_id"}:
            raise ValueError("Invalid cast-axis assertion")
        return timeline["cast"][assertion["cast_id"]].get(axis)
    if kind == "prop_field":
        field = assertion.get("field")
        if field not in {"holder_id", "condition_state_id", "location_id", "container_id", "visible"}:
            raise ValueError("Invalid prop-field assertion")
        return timeline["props"][assertion["prop_id"]].get(field)
    raise ValueError("State assertions must be typed cast_axis or prop_field records")


def _require_assertions(timeline: dict[str, Any], assertions: list[Any], label: str) -> None:
    for assertion in assertions:
        if not isinstance(assertion, dict) or "equals" not in assertion:
            raise ValueError(f"Event {label}s must be deterministic typed assertions")
        actual = _assertion_value(timeline, assertion)
        if actual != assertion["equals"]:
            raise ValueError(f"Event {label} failed for {assertion.get('cast_id') or assertion.get('prop_id')}")


def bind_coverage_slot(slot: dict[str, Any], before: dict[str, Any], after: dict[str, Any], *, moment_within_event: str, transition_ids: list[str] | None = None) -> dict[str, Any]:
    if before["timeline_id"] != after["timeline_id"] or before["event_id"] != after["event_id"]:
        raise ValueError("Coverage checkpoints must share timeline and event")
    out = deepcopy(slot)
    out.update({"checkpoint_before_id": before["id"], "checkpoint_after_id": after["id"], "transition_ids": list(transition_ids or []), "moment_within_event": moment_within_event})
    return out


def resolve_frame_state(checkpoint: dict[str, Any], *, visible_cast_ids: list[str], visible_prop_ids: list[str], performance: dict[str, dict[str, Any]] | None = None, poses: dict[str, str] | None = None) -> dict[str, Any]:
    performance = performance or {}; poses = poses or {}
    cast = []
    for cast_id in visible_cast_ids:
        persistent = deepcopy(checkpoint["cast"][cast_id])
        persistent["performance_state"] = deepcopy(performance.get(cast_id) or {})
        persistent["pose"] = poses.get(cast_id)
        carried = sorted(prop_id for prop_id, prop in checkpoint["props"].items() if prop.get("holder_id") == cast_id)
        persistent["carried_prop_ids"] = carried
        cast.append(persistent)
    return {"checkpoint_id": checkpoint["id"], "cast": cast, "props": [deepcopy(checkpoint["props"][prop_id]) for prop_id in visible_prop_ids]}
