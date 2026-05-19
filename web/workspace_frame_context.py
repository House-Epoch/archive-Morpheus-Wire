from __future__ import annotations

from pathlib import Path
from typing import Any

from web.workspace_dialogue import _frame_dialogue_records_from_graph
from web.workspace_graph import load_graph


def build_frame_context(project_dir: Path, frame_id: str) -> dict[str, Any] | None:
    graph = load_graph(project_dir)
    frames = graph.get("frames") or {}
    if not isinstance(frames, dict):
        return None
    frame = frames.get(frame_id)
    if not isinstance(frame, dict):
        return None

    scenes = graph.get("scenes") or {}
    frame_scene = scenes.get(frame.get("scene_id")) if isinstance(scenes, dict) else None
    frame_dialogue = _frame_dialogue_records_from_graph(frame, graph)

    frame_cast_states = [
        state for state in (frame.get("cast_visible") or [])
        if isinstance(state, dict)
    ]
    frame_cast_states.sort(key=lambda item: str(item.get("cast_id") or ""))

    frame_prop_states = [
        state for state in (frame.get("prop_visible") or [])
        if isinstance(state, dict)
    ]
    frame_prop_states.sort(key=lambda item: str(item.get("prop_id") or ""))

    frame_location_states = []
    if frame.get("location_id"):
        frame_location_states.append({
            "location_id": frame.get("location_id"),
            "frame_id": frame_id,
            "condition_modifiers": frame.get("location_condition_modifiers") or [],
            "atmosphere_override": frame.get("location_atmosphere_override") or "",
            "lighting_override": frame.get("location_lighting_override") or "",
            "damage_level": frame.get("location_damage_level") or "none",
        })

    return {
        "frame": frame,
        "scene": frame_scene if isinstance(frame_scene, dict) else None,
        "dialogue": frame_dialogue,
        "castStates": frame_cast_states,
        "propStates": frame_prop_states,
        "locationStates": frame_location_states,
    }
