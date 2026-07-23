# Factored from MapCog.ai directional_engine at commit
# 1d0424f530db229c817ce5950206a3a00fe822fe; kept deterministic and in-process.
"""Agent-facing contract: a JSON Schema for a *scene* and tool specifications.

The point of this package as an "agent tool for LLM agent flow of building
environment" is that an LLM emits a scene (room + cast/props + camera) as
structured JSON, and the engine deterministically solves the spatial geometry
and renders it. This module hands the agent the exact shape it must produce.

``tool_spec()`` returns an Anthropic/OpenAI-style function-tool definition the
host can register directly; ``SCENE_JSON_SCHEMA`` is the raw input schema.
"""

from __future__ import annotations

from typing import Any

from .vocab import (
    CAM_DIRECTION_VOCAB,
    EDGE_REL_VOCAB,
    FOOTPRINT_SHAPES,
    NODE_KINDS,
    SCALE_LADDER,
    STRUCT_SHAPES,
)

_VEC = {
    "type": "object",
    "description": "World coordinate, room-center origin, +x=east +z=south.",
    "properties": {"x": {"type": "number"}, "z": {"type": "number"}},
    "required": ["x", "z"],
}

SCENE_JSON_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "DirectionalScene",
    "description": "A top-down room, the cast/props in it, and the shot camera.",
    "type": "object",
    "properties": {
        "env": {
            "type": "object",
            "description": "The room as a top-down model.",
            "properties": {
                "id": {"type": "string"},
                "grid": {
                    "type": "object",
                    "description": "Room footprint in world units.",
                    "properties": {"width": {"type": "number"}, "depth": {"type": "number"}},
                },
                "exterior": {"type": "string", "description": "What lies outside (for window/arch views)."},
                "walls": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "side": {"enum": ["north", "south", "east", "west"]},
                            "desc": {"type": "string"},
                            "height": {"type": "number"},
                            "openings": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "type": {"enum": ["door", "window", "arch", "passage", "opening"]},
                                        "desc": {"type": "string"},
                                        "offset": {"type": "number", "description": "-1..1 along the wall (0=center)."},
                                    },
                                },
                            },
                        },
                        "required": ["side"],
                    },
                },
                "structures": {
                    "type": "array",
                    "description": "Fixed features / furniture.",
                    "items": {
                        "type": "object",
                        "properties": {
                            "id": {"type": "string"},
                            "pos": _VEC,
                            "desc": {"type": "string"},
                            "shape": {"enum": list(STRUCT_SHAPES)},
                            "size": {"type": "object", "properties": {
                                "w": {"type": "number"}, "d": {"type": "number"}, "h": {"type": "number"}}},
                            "height": {"type": "number"},
                            "landmark": {"type": "boolean"},
                            "color": {"type": "string", "description": "#RRGGBB"},
                            "label": {"type": "string"},
                        },
                        "required": ["id", "pos"],
                    },
                },
            },
            "required": ["grid", "walls"],
        },
        "entities": {
            "type": "array",
            "description": "Cast members and props to place and orient.",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string", "description": "cast_* for people, anything else = prop."},
                    "kind": {"enum": ["cast", "prop"]},
                    "pos": _VEC,
                    "anchor": {"type": "string",
                               "description": "Alternative to pos: a name in the anchor grammar, e.g. 'table:n' "
                                              "(one step north of the table) or another entity id."},
                    "facing": {"type": "string",
                               "description": "A cardinal, 'camera', or the id of an entity/structure to face."},
                    "looking_at": {"type": "string", "description": "'camera', a target id, or 'scene'."},
                    "posture": {"enum": ["standing", "walking", "running", "leaning", "hunched", "striking",
                                          "sitting", "crouching", "kneeling", "lying", "falling"]},
                    "surface": {"type": "string",
                                "description": "'floor', a structure id (sit ON its top), or a wall side (wall-cling)."},
                    "shape": {"enum": list(STRUCT_SHAPES)},
                    "size": {"type": "object", "properties": {
                        "w": {"type": "number"}, "d": {"type": "number"}, "h": {"type": "number"}}},
                    "color": {"type": "string", "description": "#RRGGBB"},
                    "label": {"type": "string"},
                },
                "required": ["id"],
            },
        },
        "camera": {
            "type": "object",
            "description": ("The shot camera. global = pos + cardinal facing; rig = a named "
                            "position anchor + facing + height, framing targets; focus = orbit a subject."),
            "properties": {
                "mode": {"enum": ["global", "rig", "focus"]},
                "pos": _VEC,
                "facing": {"enum": list(CAM_DIRECTION_VOCAB),
                           "description": "global/rig: the wall the camera looks toward. focus: bias the background wall."},
                "position": {"type": "string",
                             "description": "rig: anchor for the camera location, e.g. 'room:south' or "
                                            "'obj_low_table:south:0.6' (base:cardinal:world-unit-step)."},
                "height_m": {"type": "number", "description": "rig/focus: camera eye height in metres."},
                "targets": {"type": "array", "items": {"type": "string"},
                            "description": "rig: the entity ids the shot frames."},
                "on": {"type": "string", "description": "focus: the subject entity id."},
                "ots": {"type": "string", "description": "focus: shoot over this entity's shoulder."},
                "angle": {"enum": ["front", "back", "left", "right",
                                    "front-left", "front-right", "back-left", "back-right"]},
                "dist": {"type": "number", "description": "focus: camera distance in world units."},
                "also": {"type": "array", "items": {"type": "string"},
                         "description": "focus: extra subjects also in the shot."},
            },
        },
    },
    "required": ["env", "camera"],
}


def tool_spec(name: str = "build_directional_scene") -> dict[str, Any]:
    """An Anthropic/OpenAI-style function-tool definition for an agent host."""
    return {
        "name": name,
        "description": (
            "Build and spatially solve a 3D scene from a top-down room description. "
            "Given a room (grid, walls with doors/windows, structures), the cast/props "
            "in it, and a camera, returns deterministic blocking: camera facing, each "
            "subject's on-screen position / depth / body+head facing / gaze, and the "
            "per-cardinal location views. Optionally renders a 3D camera-POV image. Use "
            "this to ground where everything is and which way it faces before generating "
            "or describing a shot."
        ),
        "input_schema": SCENE_JSON_SCHEMA,
    }


# ---------------------------------------------------------------------------
# Multi-scale world graph schema (the t2PV expansion). The room payload re-uses
# SCENE_JSON_SCHEMA verbatim, so the leaf contract is embedded, not duplicated.
# ---------------------------------------------------------------------------
_VEC3I = {
    "type": "object",
    "description": "Integer world µu offset inside the parent (1 room-world-unit = 1000 µu = 1 mm).",
    "properties": {"x": {"type": "integer"}, "y": {"type": "integer"}, "z": {"type": "integer"}},
}

_FRAME = {
    "type": "object",
    "description": "Placement inside the parent: integer-µu origin + 90°-step yaw.",
    "properties": {
        "origin_uu": _VEC3I,
        "rot_quarter": {"enum": [0, 1, 2, 3],
                        "description": "Parent-relative yaw in 90° steps (exact integer transform)."},
    },
}

_FOOTPRINT = {
    "type": "object",
    "description": "Top-down extent in this node's own display units.",
    "properties": {
        "shape": {"enum": list(FOOTPRINT_SHAPES)},
        "w": {"type": "number"}, "d": {"type": "number"}, "r": {"type": "number"},
        "pts": {"type": "array", "items": {"type": "array", "items": {"type": "number"}}},
    },
    "required": ["shape"],
}

_NODE = {
    "type": "object",
    "description": "One scope node. kind=='room' carries a leaf scene payload; "
                   "'map' is a region; 'feature' is a named point/area.",
    "properties": {
        "id": {"type": "string"},
        "scale": {"enum": list(SCALE_LADDER)},
        "kind": {"enum": list(NODE_KINDS)},
        "label": {"type": "string"},
        "frame": _FRAME,
        "footprint": _FOOTPRINT,
        "features": {"type": "array", "items": {"type": "string"},
                     "description": "Child feature-node ids (same scale)."},
        "children": {"type": "array", "items": {"type": "string"},
                     "description": "Child scope-node ids (strictly finer scale)."},
        "tags": {"type": "array", "items": {"type": "string"}},
        "expand": {"enum": ["lazy", "eager"]},
        "terrain": {"type": "object", "description": "Optional terrain (slopes/water/elevation)."},
        "payload": {**SCENE_JSON_SCHEMA,
                    "description": "ONLY for kind=='room': the leaf scene (env+entities+camera)."},
    },
    "required": ["id", "scale", "kind"],
}

_LINK = {
    "type": "object",
    "description": "A cross-node / cross-scale edge.",
    "properties": {
        "from": {"type": "string", "description": "source ref (node id, node://id, or id#feature)"},
        "to": {"type": "string", "description": "target ref"},
        "rel": {"enum": list(EDGE_REL_VOCAB)},
        "via": {"type": "string"},
        "len_uu": {"type": "integer", "description": "optional explicit length in µu"},
    },
    "required": ["from", "to", "rel"],
}

WORLD_JSON_SCHEMA: dict[str, Any] = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "T2PVWorld",
    "description": "One connected, zoomable, multi-scale DAG map graph (galactic → room).",
    "type": "object",
    "properties": {
        "world": {
            "type": "object",
            "properties": {
                "schema": {"const": "t2pv/1"},
                "root": {"type": "string", "description": "id of the top (coarsest) node."},
                "nodes": {
                    "type": "object",
                    "description": "Map of node id -> node.",
                    "additionalProperties": _NODE,
                },
                "edges": {"type": "array", "items": _LINK},
            },
            "required": ["root", "nodes"],
        },
    },
    "required": ["world"],
}


def world_tool_spec(name: str = "build_t2pv_world") -> dict[str, Any]:
    """An Anthropic/OpenAI-style function-tool definition for authoring a world."""
    return {
        "name": name,
        "description": (
            "Author or edit a multi-scale t2PV map world: one connected DAG of scope "
            "nodes from galactic down to a single room. Each node has an integer-µu local "
            "frame and is a 'map' region, a 'feature' point/area, or a 'room' whose payload "
            "is a full directional scene (env + entities + camera). Returns the normalized "
            "world with exact world coordinates so an agent can measure distances, zoom to a "
            "scope, and hand a room off to the 3D renderer."
        ),
        "input_schema": WORLD_JSON_SCHEMA,
    }


__all__ = ["SCENE_JSON_SCHEMA", "tool_spec", "WORLD_JSON_SCHEMA", "world_tool_spec"]
