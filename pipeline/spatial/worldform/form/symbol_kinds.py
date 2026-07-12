"""Mindmap symbol kinds → WorldForm / ActForm surfaces.

Source model: docs/MAPCOG_PRODUCT_MODEL.md (from Mapcog.mmap).
"""

from __future__ import annotations

from typing import Any


# mindmap kind → mechanical surface
SYMBOL_KINDS: dict[str, dict[str, Any]] = {
    "static_mesh": {
        "prefix": "+",
        "family": "static",
        "examples": ["+t", "+c", "+sh", "+dk"],
        "role": "points to placement geometry + static mesh kind (STRUCT_SHAPES)",
    },
    "dynamic_mesh": {
        "prefix": "&",
        "family": "actor",
        "examples": ["&h@tt:w(i,j)", "&p:host@tea_table:w"],
        "role": "points to fiducial geometry + mannequin/dynamic mesh",
    },
    "function": {
        "prefix": "@",
        "family": "scene",
        "examples": ["@c", "@f", "@v"],
        "role": "seeded process / PCG / terrain rules → geometry graph (+ mass meshes)",
        "note": "plate.pcg and plate.terrain presets",
    },
    "state": {
        "prefix": None,
        "family": "params",
        "examples": ["i", "n", "e", "~s", "~t", "~k"],
        "role": "posture + interaction edge type",
    },
    "domain": {
        "prefix": "@",
        "family": "scene",
        "examples": ["@t", "@a", "@u", "@q", "@k", "@o"],
        "role": "place kit / multi-room plate → geometry + kit mesh expand",
    },
    "fiducial": {
        "prefix": None,
        "family": "anchor",
        "examples": ["tt", "tea_table", "desk:n"],
        "role": "named socket on geometry (optional default mesh if catalog-tied)",
    },
    "camera": {
        "prefix": "^",
        "family": "camera",
        "examples": ["^g", "^f>g", "^rg@0,2>h"],
        "role": "deterministic view (geometry aim only; no body mesh)",
    },
    "mannequin": {
        "prefix": "&",
        "family": "actor",
        "examples": ["&h", "&g", "&p:nova"],
        "role": "dynamic mesh instance + placement geometry",
    },
    "pose": {
        "prefix": None,
        "family": "params",
        "examples": ["i", "n", "e", "w", "r", "c", "k", "y"],
        "role": "posture token (micro or full word) for dynamic mesh",
    },
}


def symbol_kind_primer_block() -> str:
    lines = [
        "Symbol kinds (mindmap model — each maps to a locked registry surface):",
    ]
    for kind, row in SYMBOL_KINDS.items():
        ex = " ".join(row["examples"][:3])
        pref = row.get("prefix") or "arg"
        lines.append(f"  {kind:14} prefix={pref!s:4}  e.g. {ex}  — {row['role']}")
    return "\n".join(lines)


def catalog_kind_coverage() -> dict[str, list[str]]:
    """High-level coverage report for product range."""
    return {
        "static_mesh": ["furniture.*", "fixture.*", "prop.*"],
        "domain": ["room.*", "plate.*"],
        "function": ["plate.*.pcg", "plate.*.terrain"],
        "mannequin_pose_state": ["actor.person@1 postures + micro tokens"],
        "camera": ["camera.global@1", "camera.focus@1", "camera.rig@1"],
        "dynamic_mesh_timeline": ["!a / !ma1 ActForm + ~ interact"],
        "fiducial": ["structure ids + ANCHOR_MICRO + side sockets"],
    }
