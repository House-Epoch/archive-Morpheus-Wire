# Factored from MapCog.ai directional_engine at commit
# 1d0424f530db229c817ce5950206a3a00fe822fe; kept deterministic and in-process.
"""Placeable asset library — the cast and props an agent drops into a scene.

The environment (the world graph + its rooms) is the stage; this module is the
*prop and casting department*. Each builder returns a ready entity dict that
slots straight into a room's ``payload.entities`` and is solved/rendered by the
existing leaf engine — so an agent places by name + a few enums instead of
hand-authoring geometry.

  * **actors** (mannequins) — color-coded, size-enum scaled, posture-posed.
  * **objects** (props) — shape + size enum presets, color-coded, labelled.

Everything is a closed, enumerable vocabulary so the placement surface stays a
finite contract (see :func:`catalog`). Pure module: no I/O, no randomness.
"""

from __future__ import annotations

from typing import Any, Optional

from .vocab import STRUCT_SHAPES

# Size-manipulation enum -> uniform scale factor (props) -------------------
SIZE_ENUM: dict[str, float] = {"xs": 0.7, "s": 0.85, "m": 1.0, "l": 1.2, "xl": 1.4}

# Actor heights (metres) per size enum -> drives mannequin scaling.
ACTOR_HEIGHT_M: dict[str, float] = {"xs": 1.35, "s": 1.6, "m": 1.74, "l": 1.9, "xl": 2.1}

# Posture enum (mirrors the scene schema's closed set).
POSTURE_ENUM: tuple[str, ...] = (
    "standing", "walking", "running", "leaning", "hunched", "striking",
    "sitting", "crouching", "kneeling", "lying", "falling",
)

# Named, color-coded actor identities (an agent can also pass a raw #RRGGBB).
ACTOR_COLORS: dict[str, str] = {
    "azure": "#4f8fe0", "vermilion": "#e0654f", "jade": "#5fbf8f",
    "amber": "#d9a441", "violet": "#8f6fe0", "slate": "#8fa0c0",
    "rose": "#e07a9f", "teal": "#3fb6b6",
}

# Object presets: shape + nominal size (metres) + color, scaled by the size enum.
OBJECT_PRESETS: dict[str, dict[str, Any]] = {
    "crate":    {"shape": "box",      "size": {"w": 0.8, "d": 0.8, "h": 0.8}, "color": "#8a6a3a"},
    "chest":    {"shape": "box",      "size": {"w": 1.0, "d": 0.6, "h": 0.6}, "color": "#6a4a2a"},
    "barrel":   {"shape": "cylinder", "size": {"w": 0.6, "d": 0.6, "h": 0.9}, "color": "#6a5030"},
    "table":    {"shape": "low_box",  "size": {"w": 1.4, "d": 0.9, "h": 0.5}, "color": "#7a5a3a"},
    "stool":    {"shape": "cylinder", "size": {"w": 0.4, "d": 0.4, "h": 0.45}, "color": "#5a4a36"},
    "pillar":   {"shape": "pillar",   "size": {"w": 0.5, "d": 0.5, "h": 2.4}, "color": "#8a8a8a"},
    "orb":      {"shape": "sphere",   "size": {"w": 0.5, "d": 0.5, "h": 0.5}, "color": "#9fb4d8"},
    "marker":   {"shape": "cone",     "size": {"w": 0.5, "d": 0.5, "h": 0.7}, "color": "#d9a441"},
    "screen":   {"shape": "box",      "size": {"w": 1.6, "d": 0.12, "h": 1.8}, "color": "#3a4660"},
    "tea_set":  {"shape": "low_box",  "size": {"w": 0.5, "d": 0.5, "h": 0.18}, "color": "#cfd6e4"},
    "cart":     {"shape": "box",      "size": {"w": 2.2, "d": 1.1, "h": 0.8}, "color": "#7a5634"},
    "car":      {"shape": "box",      "size": {"w": 4.2, "d": 1.8, "h": 1.4}, "color": "#38506f"},
    "boat":     {"shape": "low_box",  "size": {"w": 3.2, "d": 1.2, "h": 0.55}, "color": "#5f6f82"},
}


def _color(name_or_hex: str) -> str:
    return ACTOR_COLORS.get(name_or_hex, name_or_hex)


def actor(id: str, *, color: str = "azure", size: str = "m", posture: str = "standing",
          pos: Optional[dict] = None, anchor: Optional[str] = None,
          facing: str = "", looking_at: str = "", surface: str = "floor",
          label: Optional[str] = None) -> dict[str, Any]:
    """Build a cast (mannequin) entity. ``id`` is normalized to ``cast_*``.

    ``size`` scales the mannequin via its height; ``color`` is a name from
    :data:`ACTOR_COLORS` or a raw ``#RRGGBB``; ``posture`` poses it; position is
    ``pos`` (world {x,z}) or ``anchor`` (the anchor grammar); ``facing`` /
    ``looking_at`` orient it (a cardinal, ``camera``, or another entity id).
    """
    if posture not in POSTURE_ENUM:
        raise ValueError(f"unknown posture {posture!r}; one of {POSTURE_ENUM}")
    if size not in ACTOR_HEIGHT_M:
        raise ValueError(f"unknown size {size!r}; one of {sorted(ACTOR_HEIGHT_M)}")
    eid = id if str(id).startswith("cast_") else f"cast_{id}"
    e: dict[str, Any] = {
        "id": eid, "kind": "cast", "posture": posture, "surface": surface,
        "color": _color(color), "size": {"h": ACTOR_HEIGHT_M[size]},
        "label": label or eid[len("cast_"):].replace("_", " ").title(),
    }
    if pos is not None:
        e["pos"] = pos
    if anchor:
        e["anchor"] = anchor
    if facing:
        e["facing"] = facing
    if looking_at:
        e["looking_at"] = looking_at
    return e


def obj(id: str, preset: str, *, pos: Optional[dict] = None, anchor: Optional[str] = None,
        size: str = "m", color: Optional[str] = None, surface: str = "floor",
        label: Optional[str] = None) -> dict[str, Any]:
    """Build a prop entity from an :data:`OBJECT_PRESETS` preset, scaled by ``size``."""
    p = OBJECT_PRESETS.get(preset)
    if p is None:
        raise ValueError(f"unknown object preset {preset!r}; one of {sorted(OBJECT_PRESETS)}")
    if size not in SIZE_ENUM:
        raise ValueError(f"unknown size {size!r}; one of {sorted(SIZE_ENUM)}")
    f = SIZE_ENUM[size]
    sz = {k: round(v * f, 3) for k, v in p["size"].items()}
    e: dict[str, Any] = {
        "id": id, "kind": "prop", "shape": p["shape"], "size": sz,
        "color": color or p["color"], "surface": surface, "label": label or preset.replace("_", " "),
    }
    if pos is not None:
        e["pos"] = pos
    if anchor:
        e["anchor"] = anchor
    return e


def catalog() -> dict[str, Any]:
    """The placeable-asset contract: every name + enum an agent may use."""
    return {
        "actors": {
            "colors": sorted(ACTOR_COLORS), "sizes": sorted(ACTOR_HEIGHT_M),
            "postures": list(POSTURE_ENUM),
        },
        "objects": {
            "presets": sorted(OBJECT_PRESETS), "sizes": sorted(SIZE_ENUM),
            "shapes": list(STRUCT_SHAPES),
        },
    }


__all__ = [
    "SIZE_ENUM", "ACTOR_HEIGHT_M", "POSTURE_ENUM", "ACTOR_COLORS", "OBJECT_PRESETS",
    "actor", "obj", "catalog",
]
