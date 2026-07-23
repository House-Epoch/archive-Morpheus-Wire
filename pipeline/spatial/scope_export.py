"""Build the legacy-shaped local S0 scope audit payload from graph state."""

from __future__ import annotations

from typing import Any, Mapping, Optional, Sequence

from pipeline.spatial.mapcog_client import project_token_for
from pipeline.spatial.world_export import _loc_payload


def build_scope_scene_request(
    graph: Any,
    scene_id: str,
    *,
    project_id: str = "",
    run_id: str = "",
    frame_ids: Optional[Sequence[str]] = None,
) -> dict[str, Any]:
    """Assemble a serializable local Gate A scope draft; no request is sent."""
    sid = str(scene_id or "").strip()
    world = getattr(graph, "world", None)
    w: dict[str, Any] = {}
    if world is not None:
        if hasattr(world, "model_dump"):
            w = world.model_dump(mode="json")
        elif isinstance(world, Mapping):
            w = dict(world)

    # Scene node or beat-as-scene
    scenes = getattr(graph, "scene_nodes", None) or {}
    beats = getattr(graph, "beats", None) or {}
    scene = None
    if isinstance(scenes, Mapping):
        scene = scenes.get(sid)
    if scene is None and isinstance(beats, Mapping):
        scene = beats.get(sid)

    loc_id = str(
        getattr(scene, "primary_location", None)
        or (scene.get("primary_location") if isinstance(scene, Mapping) else "")
        or ""
    )
    locations_reg = getattr(graph, "locations", None) or {}
    loc_list: list[dict[str, Any]] = []
    if loc_id and isinstance(locations_reg, Mapping) and loc_id in locations_reg:
        loc_list.append(_loc_payload(locations_reg[loc_id]))
    elif loc_id:
        loc_list.append({"id": loc_id, "label": loc_id, "kind_hint": "unknown"})

    # Beats under scene
    beat_nodes: list[Any] = []
    if scene is not None and getattr(scene, "beat_ids", None):
        for bid in scene.beat_ids or []:
            if isinstance(beats, Mapping) and bid in beats:
                beat_nodes.append(beats[bid])
    elif scene is not None and getattr(scene, "node_kind", "scene") in {"scene", ""}:
        # v1: the scene *is* the beat-shaped node
        beat_nodes = [scene]
    elif isinstance(beats, Mapping) and sid in beats:
        beat_nodes = [beats[sid]]

    cast_reg = getattr(graph, "cast", None) or {}
    prop_reg = getattr(graph, "props", None) or {}
    beats_payload: list[dict[str, Any]] = []
    for i, b in enumerate(beat_nodes):
        bid = str(getattr(b, "beat_id", None) or getattr(b, "id", None) or sid)
        cast_ids = list(getattr(b, "cast_present", None) or getattr(b, "cast_in_frame", None) or [])
        prop_ids = list(getattr(b, "props_present", None) or getattr(b, "prop_in_frame", None) or [])
        cast_items = []
        for cid in cast_ids:
            node = cast_reg.get(cid) if isinstance(cast_reg, Mapping) else None
            cast_items.append(
                {
                    "id": cid,
                    "name": str(
                        getattr(node, "display_name", None)
                        or getattr(node, "name", None)
                        or cid
                    ),
                    "posture": "standing",
                    "facing_intent": "south",
                    "role": "subject",
                }
            )
        prop_items = []
        for pid in prop_ids:
            node = prop_reg.get(pid) if isinstance(prop_reg, Mapping) else None
            prop_items.append(
                {
                    "id": pid,
                    "name": str(getattr(node, "name", None) or pid),
                    "anchor_hint": "",
                }
            )
        beats_payload.append(
            {
                "beat_id": bid,
                "ordinal": i + 1,
                "kind_hint": str(getattr(b, "kind_hint", None) or "action"),
                "line": str(getattr(b, "line", None) or getattr(b, "what_happens", None) or ""),
                "event": str(getattr(b, "what_happens", None) or ""),
                "location_id": str(getattr(b, "primary_location", None) or loc_id),
                "cast": cast_items,
                "props": prop_items,
                "has_dialogue": bool(getattr(b, "has_dialogue", False)),
                "cam_direction_hint": None,
            }
        )

    frames_reg = getattr(graph, "frames", None) or {}
    frames_payload: list[dict[str, Any]] = []
    fids = list(frame_ids or [])
    if not fids and beat_nodes:
        for b in beat_nodes:
            fids.extend(list(getattr(b, "frame_ids", None) or []))
    for fid in fids:
        fr = frames_reg.get(fid) if isinstance(frames_reg, Mapping) else None
        frames_payload.append(
            {
                "frame_id": fid,
                "beat_id": str(getattr(fr, "parent_beat_id", None) or sid) if fr else sid,
                "rank": int(getattr(fr, "rank", 1) or 1) if fr else 1,
                "shot_kind_hint": str(getattr(fr, "visual_flow_element", None) or "medium")
                if fr
                else "medium",
            }
        )

    pid = project_id or str(
        getattr(getattr(graph, "project", None), "project_id", None) or "project"
    )
    return {
        "project_token": project_token_for(pid),
        "run_id": run_id or "scope_s0",
        "scene_id": sid,
        "mode": "draft",
        "world_slice": {
            "era": str(w.get("era") or ""),
            "culture": str(w.get("culture") or ""),
            "architecture_style": str(w.get("architecture_style") or ""),
            "technology_level": str(w.get("technology_level") or ""),
            "principles": str(w.get("principles") or ""),
            "style_tags": [],
        },
        "locations": loc_list,
        "beats": beats_payload,
        "frames": frames_payload,
        "options": {
            "render_draft": True,
            "include_cameras": "optional_draft",
            "max_frames": 24,
        },
    }


__all__ = ["build_scope_scene_request"]
