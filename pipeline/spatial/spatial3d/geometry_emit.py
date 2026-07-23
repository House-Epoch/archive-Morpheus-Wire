"""Geometry-first mock encoder — keywords → +mesh symbols, never scene kits.

Replaces plate shorthand (``!mc1 @t`` / ``@c`` / …) with an explicit blank
room shell plus catalog static meshes. Fail-open to a minimal table+chair room
when the brief is empty of furniture nouns.
"""

from __future__ import annotations

import re
from typing import Iterable


# noun / phrase → worldform static alias (must exist in STATICS catalog)
_FURNITURE_MAP: tuple[tuple[tuple[str, ...], str], ...] = (
    (("tea set", "teaset", "teapot"), "tea_set"),
    (("nightstand", "night stand"), "cabinet"),
    (("wardrobe", "armoire"), "cabinet"),
    (("bookshelf", "bookcase", "book case"), "shelf"),
    (("counter", "worktop"), "counter"),
    (("fridge", "refrigerator"), "fridge"),
    (("stove", "oven", "range"), "stove"),
    (("toilet", "wc"), "toilet"),
    (("sink",), "sink"),
    (("bathtub", "tub"), "tub"),
    (("sofa", "couch"), "sofa"),
    (("bench",), "bench"),
    (("stool",), "stool"),
    (("desk", "workstation"), "desk"),
    (("table", "dining table"), "table"),
    (("chair", "seat"), "chair"),
    (("shelf", "shelves", "rack", "racks"), "shelf"),
    (("cabinet", "cupboard"), "cabinet"),
    (("crate", "box crate"), "crate"),
    (("lamp", "lantern", "light"), "lamp"),
    (("plant", "bonsai", "tree pot"), "plant"),
    (("mat", "tatami", "rug"), "mat"),
    (("stall", "kiosk"), "stall"),
    (("sign", "signage"), "sign"),
    (("tree", "trees"), "tree"),
    (("bed",), "bed"),
    (("screen", "shoji"), "screen"),
    (("door",), "door"),
    (("stairs", "stair"), "stairs"),
    (("fence",), "fence"),
    (("railing",), "railing"),
    (("bush", "shrub"), "bush"),
    (("car", "sedan"), "car"),
    (("truck", "lorry"), "truck"),
    (("building", "mass"), "building"),
    (("house",), "house"),
)


def _room_dims(brief: str) -> tuple[float, float, float]:
    t = (brief or "").lower()
    # explicit "12x10x4" or "12 x 10"
    m = re.search(
        r"(\d+(?:\.\d+)?)\s*[x×]\s*(\d+(?:\.\d+)?)(?:\s*[x×]\s*(\d+(?:\.\d+)?))?",
        t,
    )
    if m:
        w, d = float(m.group(1)), float(m.group(2))
        h = float(m.group(3) or 3.0)
        return (max(3.0, w), max(3.0, d), max(2.4, min(h, 8.0)))
    if any(k in t for k in ("warehouse", "hangar", "factory", "industrial")):
        return (14.0, 12.0, 5.0)
    if any(k in t for k in ("hall", "ballroom", "gym", "market", "plaza")):
        return (12.0, 10.0, 4.0)
    if any(k in t for k in ("closet", "booth", "toilet", "bath")):
        return (4.0, 3.5, 2.8)
    if any(k in t for k in ("office", "bedroom", "studio", "kitchen")):
        return (8.0, 6.0, 3.0)
    return (8.0, 6.0, 3.0)


def _meshes_from_brief(brief: str) -> list[str]:
    t = (brief or "").lower()
    found: list[str] = []
    seen: set[str] = set()
    for keys, alias in _FURNITURE_MAP:
        if any(k in t for k in keys) and alias not in seen:
            seen.add(alias)
            found.append(alias)
    return found


def _layout_placements(aliases: Iterable[str]) -> list[str]:
    """Deterministic ring/grid placements so each mesh is distinct in space."""
    items = list(aliases)
    if not items:
        items = ["table", "chair"]
    # simple authored layouts
    coords = [
        (0.0, 0.0),
        (-1.6, 0.8),
        (1.6, 0.8),
        (0.0, -1.8),
        (2.4, -1.5),
        (-2.4, -1.5),
        (2.6, 1.8),
        (-2.6, 1.8),
        (0.0, 2.2),
        (1.2, -0.4),
        (-1.2, -0.4),
        (3.0, 0.0),
    ]
    out: list[str] = []
    for i, alias in enumerate(items):
        x, z = coords[i % len(coords)]
        # slight stagger for overflow
        if i >= len(coords):
            x += 0.4 * (i // len(coords))
            z -= 0.4 * (i // len(coords))
        out.append(f"+{alias}@{x:g},{z:g}")
    return out


def mock_emit_geometry(brief: str) -> str:
    """Encode brief → geometry-first ``!mc1`` command (no scene kits)."""
    w, d, h = _room_dims(brief)
    meshes = _meshes_from_brief(brief)
    # domain defaults when no furniture nouns matched
    t = (brief or "").lower()
    if not meshes:
        if any(k in t for k in ("warehouse", "industrial", "factory")):
            meshes = ["shelf", "shelf", "crate", "crate", "lamp", "path"]
        elif any(k in t for k in ("office", "desk")):
            meshes = ["desk", "chair", "shelf", "lamp"]
        elif any(k in t for k in ("bedroom", "sleep")):
            meshes = ["bed", "cabinet", "lamp", "mat"]
        elif any(k in t for k in ("kitchen", "cook")):
            meshes = ["counter", "sink", "stove", "fridge", "stool"]
        elif any(k in t for k in ("bath", "toilet")):
            meshes = ["toilet", "sink", "tub", "mat"]
        elif any(k in t for k in ("park", "outdoor", "garden")):
            meshes = ["tree", "tree", "bench", "path", "lamp"]
        elif any(k in t for k in ("street", "alley", "road")):
            meshes = ["path", "lamp", "sign", "tree"]
        else:
            meshes = ["table", "chair", "lamp"]

    # path/road are static aliases — ok
    parts = [f"!mc1 @r:room({w:g},{d:g},{h:g})", *_layout_placements(meshes)]
    return " ".join(parts)


__all__ = ["mock_emit_geometry"]
