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

    # Prefer rich SA cast_blocking projection; fall back to cast_visible / bound_states.
    cast_blocking = [
        state for state in (frame.get("cast_blocking") or frame.get("cast_visible") or [])
        if isinstance(state, dict) and (state.get("cast_id") or state.get("entity_id"))
    ]
    if not cast_blocking:
        for binding in frame.get("bound_states") or []:
            if not isinstance(binding, dict):
                continue
            entity_id = str(binding.get("entity_id") or "")
            if entity_id.startswith("cast_") or entity_id in {
                str(item.get("cast_id") or "")
                for item in (graph.get("cast") or {}).values()
                if isinstance(item, dict)
            }:
                cast_blocking.append(
                    {
                        "cast_id": entity_id,
                        "age_id": binding.get("age_id") or "",
                        "state_id": binding.get("state_id") or "",
                    }
                )
    cast_blocking.sort(key=lambda item: str(item.get("cast_id") or item.get("entity_id") or ""))

    prop_blocking = [
        state for state in (frame.get("prop_blocking") or frame.get("prop_visible") or [])
        if isinstance(state, dict) and (state.get("prop_id") or state.get("entity_id"))
    ]
    prop_blocking.sort(key=lambda item: str(item.get("prop_id") or item.get("entity_id") or ""))

    authored = frame.get("authored_camera") if isinstance(frame.get("authored_camera"), dict) else {}
    camera = frame.get("camera") if isinstance(frame.get("camera"), dict) else {}

    frame_location_states = []
    if frame.get("location_id"):
        frame_location_states.append({
            "location_id": frame.get("location_id"),
            "sublocation_id": frame.get("sublocation_id") or "",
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
        "castStates": cast_blocking,
        "propStates": prop_blocking,
        "locationStates": frame_location_states,
        "shotDescription": frame.get("shot_description") or frame.get("image_prompt") or "",
        "camera": {
            "angle": authored.get("angle") or frame.get("camera_angle") or camera.get("role") or "",
            "focus": authored.get("focus") or frame.get("camera_focus") or "",
            "focal_length": authored.get("focal_length") or frame.get("camera_focal_length") or "",
            "role": camera.get("role") or frame.get("camera_role") or "",
        },
        "timeOfDay": frame.get("time_of_day") or frame.get("time_of_day_note") or "",
        "imageArtifactId": frame.get("composed_image_path") or frame.get("image_artifact_id") or "",
    }
