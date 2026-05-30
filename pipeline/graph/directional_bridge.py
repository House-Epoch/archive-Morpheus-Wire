"""Bridge: LLM room-intent → deterministic directional engine.

Maps the LLM-authored room-intent (LocationNode.floorplan + FrameNode.scene_intent)
onto the directional engine's solve_frame(env, entities, camera) input, solves the
geometry, and exposes the per-entity projection onto the active FrameCastVisible
blocking fields. Optional/additive: returns None when no room-intent is authored,
so the legacy LLM screen-space path applies unchanged.

This module is the only place that couples the graph schema to the engine; the
engine package (pipeline/directional) stays graph-agnostic.
"""
from __future__ import annotations

from typing import Any, Optional


def build_engine_inputs(location: Any, frame: Any) -> Optional[tuple[dict, list, dict]]:
    """Map (location.floorplan, frame.scene_intent) → engine (env, entities, camera).

    Returns None unless a floorplan, scene_intent, and camera are all present.
    """
    floorplan = getattr(location, "floorplan", None)
    intent = getattr(frame, "scene_intent", None)
    if not floorplan or not intent or not getattr(intent, "camera", None):
        return None

    env = {
        "id": str(getattr(location, "location_id", "") or "loc"),
        "grid": {"width": float(getattr(floorplan, "grid_width", 8.0)),
                 "depth": float(getattr(floorplan, "grid_depth", 8.0))},
        "walls": [
            {"side": w.side, "desc": w.desc,
             "openings": [{"type": "opening", "offset": 0, "desc": o} for o in (w.openings or [])]}
            for w in (floorplan.walls or [])
        ],
        "structures": [
            {"id": o.object_id, "pos": {"x": float(o.x), "z": float(o.z)},
             "desc": o.desc, "landmark": bool(o.landmark)}
            for o in (floorplan.objects or [])
        ],
    }

    entities = [
        {"id": p.entity_id,
         "kind": "cast" if str(p.entity_id).startswith("cast_") else "prop",
         "pos": {"x": float(p.x), "z": float(p.z)},
         "facing": p.facing or "",
         "looking_at": p.looking_at or ""}
        for p in (intent.placements or [])
    ]

    cam = intent.camera
    if (cam.mode or "global") == "focus":
        camera = {"mode": "focus", "on": cam.on or "", "ots": cam.ots or ""}
    else:
        camera = {"mode": "global", "pos": {"x": float(cam.x), "z": float(cam.z)},
                  "facing": cam.facing or "north"}
    return env, entities, camera


def solve_frame_geometry(location: Any, frame: Any, provider: Any = None) -> Optional[dict]:
    """Solve the frame's screen geometry from its room-intent. None → legacy path."""
    inputs = build_engine_inputs(location, frame)
    if inputs is None:
        return None
    env, entities, camera = inputs
    if provider is None:
        from pipeline.directional import DirectionalProvider
        provider = DirectionalProvider()
    return provider.solve_frame(env, entities, camera)


def blocking_by_entity(solve: dict) -> dict[str, dict]:
    """Project an engine solve onto {entity_id: FrameCastVisible blocking fields}."""
    from pipeline.directional import to_frame_cast_fields
    out: dict[str, dict] = {}
    for e in (solve or {}).get("entities", []) or []:
        eid = e.get("id")
        if eid:
            out[str(eid)] = to_frame_cast_fields(e)
    return out


__all__ = ["build_engine_inputs", "solve_frame_geometry", "blocking_by_entity"]
