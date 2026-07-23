"""Deterministic SpatialLang BUILD to native3d environment projection.

The compiler validates SpatialLang syntax; this module supplies the missing
mechanical projection consumed by the in-process native geometry/render
kernel.  It deliberately uses only authored tokens and registry metadata.
"""

from __future__ import annotations

import hashlib
import math
import re
from typing import Any

from pipeline.spatial.spatiallang.compiler import CompiledSpatialDocument
from pipeline.spatial.spatiallang.registry import load_registry


_POSITION = re.compile(
    r"@(-?(?:\d+(?:\.\d+)?|\.\d+)),(-?(?:\d+(?:\.\d+)?|\.\d+)),(-?(?:\d+(?:\.\d+)?|\.\d+))"
)
_SIZE = re.compile(
    r"\bs!?=(-?(?:\d+(?:\.\d+)?|\.\d+)),(-?(?:\d+(?:\.\d+)?|\.\d+)),(-?(?:\d+(?:\.\d+)?|\.\d+))"
)
_RULE = re.compile(r"^R\s+([a-z][a-z0-9]{1,4})\(([^)]*)\)(?:\s+([^\s]+))?")


_DEFAULT_SIZE: dict[str, tuple[float, float, float]] = {
    "bx": (1.0, 1.0, 1.0), "cu": (1.0, 1.0, 1.0), "pl": (2.0, 0.1, 2.0),
    "sp": (0.8, 0.8, 0.8), "ch": (0.55, 0.95, 0.55), "tb": (1.8, 0.8, 0.9),
    "dk": (1.4, 0.8, 0.7), "bd": (2.0, 0.7, 1.5), "et": (0.55, 0.65, 0.55),
    "sf": (2.1, 0.9, 0.9), "tv": (1.4, 0.9, 0.2), "rm": (8.0, 3.0, 8.0),
    "hs": (12.0, 7.0, 10.0), "sy": (18.0, 32.0, 18.0), "rd": (24.0, 0.1, 4.0),
    "pz": (18.0, 0.1, 18.0), "bus": (2.6, 3.2, 12.0), "pn": (16.0, 5.0, 22.0),
    "boa": (5.0, 4.0, 16.0), "tn": (3.2, 4.0, 22.0), "cr": (1.9, 1.6, 4.5),
    "vn": (2.1, 2.2, 5.2), "tr": (2.0, 6.0, 2.0), "bu": (1.4, 1.5, 1.4),
}

_RULE_SIZE: dict[str, tuple[float, float, float]] = {
    "hs": (12.0, 7.0, 10.0), "city": (120.0, 24.0, 120.0),
    "stl": (120.0, 24.0, 120.0), "path": (36.0, 0.1, 4.0),
    "rom": (8.0, 3.0, 8.0), "sty": (16.0, 3.2, 14.0),
    "din": (3.4, 1.0, 3.0), "bed": (3.2, 1.0, 2.8),
    "stv": (4.5, 1.2, 3.2), "bus": (2.6, 3.2, 12.0),
    "pn": (16.0, 5.0, 22.0), "boa": (5.0, 4.0, 16.0),
    "tn": (3.2, 4.0, 22.0),
}


def _position(line: str, *, fallback: tuple[float, float, float]) -> tuple[float, float, float]:
    match = _POSITION.search(line)
    if not match:
        return fallback
    return tuple(float(item) for item in match.groups())  # type: ignore[return-value]


def _size(line: str, code: str, *, rule: bool = False) -> tuple[float, float, float]:
    match = _SIZE.search(line)
    if match:
        return tuple(max(0.05, abs(float(item))) for item in match.groups())  # type: ignore[return-value]
    return (_RULE_SIZE if rule else _DEFAULT_SIZE).get(code, (1.0, 1.0, 1.0))


def _stable_offset(identifier: str, index: int) -> tuple[float, float, float]:
    digest = hashlib.sha256(identifier.encode("utf-8")).digest()
    ring = 2.0 + (index % 5) * 1.25
    angle = math.radians((digest[0] + index * 67) % 360)
    return (round(math.cos(angle) * ring, 3), 0.0, round(math.sin(angle) * ring, 3))


def _structure(
    *, identifier: str, code: str, position: tuple[float, float, float],
    size: tuple[float, float, float], source: str, parent: str = "",
) -> dict[str, Any]:
    return {
        "id": identifier,
        "label": identifier,
        "code": code,
        "kind": "spatiallang_rule" if source.startswith("R ") else "spatiallang_object",
        "pos": {"x": position[0], "y": position[1], "z": position[2]},
        "size": {"w": size[0], "h": size[1], "d": size[2]},
        "parent": parent,
        "source": source,
    }


def _arrangement_children(code: str, parent: str, origin: tuple[float, float, float], source: str) -> list[dict[str, Any]]:
    ox, oy, oz = origin
    specs: list[tuple[str, str, float, float]] = []
    if code == "din":
        specs = [("table", "tb", 0, 0), ("chair_n", "ch", 0, -1.0), ("chair_s", "ch", 0, 1.0),
                 ("chair_e", "ch", 1.25, 0), ("chair_w", "ch", -1.25, 0)]
    elif code == "bed":
        specs = [("bed", "bd", 0, 0), ("end_e", "et", 1.35, -0.35), ("end_w", "et", -1.35, -0.35)]
    elif code == "stv":
        specs = [("sofa", "sf", 0, 1.0), ("television", "tv", 0, -1.2)]
    return [
        _structure(
            identifier=f"{parent}.{suffix}", code=child_code,
            position=(ox + dx, oy, oz + dz), size=_DEFAULT_SIZE[child_code],
            source=source, parent=parent,
        )
        for suffix, child_code, dx, dz in specs
    ]


def compile_native_engine_env(
    location_id: str,
    document: CompiledSpatialDocument,
) -> dict[str, Any]:
    """Project a validated BUILD document into the native3d room contract."""
    if document.profile != "BUILD":
        raise ValueError("native environment projection requires a BUILD document")
    registry = load_registry()
    structures: list[dict[str, Any]] = []
    spawn_anchors: dict[str, str] = {}
    time_of_day = "day"
    scope = "lot"

    for index, line in enumerate(document.statements):
        tokens = line.split()
        if not tokens:
            continue
        if tokens[0] == "W":
            values = {part.split("=", 1)[0]: part.split("=", 1)[1] for part in tokens[1:] if "=" in part}
            time_of_day = values.get("tod", time_of_day)
            scope = values.get("scope", scope)
            continue
        if tokens[0] == "P" and len(tokens) >= 3:
            code = registry.canonical_code(tokens[1])
            identifier = tokens[2]
            structures.append(
                _structure(
                    identifier=identifier,
                    code=code,
                    position=_position(line, fallback=_stable_offset(identifier, index)),
                    size=_size(line, code),
                    source=line,
                )
            )
            continue
        if tokens[0] == "R":
            match = _RULE.match(line)
            if not match:
                continue
            code = registry.canonical_code(match.group(1))
            identifier = str(match.group(3) or f"{code}_{index:02d}")
            origin = _position(line, fallback=_stable_offset(identifier, index))
            structures.append(
                _structure(
                    identifier=identifier,
                    code=code,
                    position=origin,
                    size=_size(line, code, rule=True),
                    source=line,
                )
            )
            structures.extend(_arrangement_children(code, identifier, origin, line))
            continue
        if tokens[0] == "C" and len(tokens) >= 2:
            target = ""
            for token in tokens[2:]:
                if token.startswith("@") and not _POSITION.match(token):
                    target = token[1:]
                    break
            spawn_anchors[tokens[1]] = target

    if not structures:
        # A cast-only authored room still needs a real collision boundary.  The
        # room shell is mechanical, not inferred from prose.
        structures.append(
            _structure(
                identifier=f"{location_id}_floor",
                code="pl",
                position=(0.0, 0.0, 0.0),
                size=(8.0, 0.1, 8.0),
                source="mechanical empty BUILD floor",
            )
        )

    half_w = max(abs(float(item["pos"]["x"])) + float(item["size"]["w"]) / 2 for item in structures)
    half_d = max(abs(float(item["pos"]["z"])) + float(item["size"]["d"]) / 2 for item in structures)
    margin = 8.0 if scope in {"region", "city"} else 3.0
    width = max(8.0, min(400.0, 2 * (half_w + margin)))
    depth = max(8.0, min(400.0, 2 * (half_d + margin)))
    walls = [
        {"id": f"wall_{side}", "side": side, "openings": []}
        for side in ("north", "south", "east", "west")
    ]
    return {
        "id": location_id,
        "provider": "spatiallang-native3d",
        "registry_hash": document.registry_hash,
        "source_hash": document.source_hash,
        "scope": scope,
        "time_of_day": time_of_day,
        "grid": {"width": round(width, 3), "depth": round(depth, 3), "cell": 1.0},
        "walls": walls,
        "structures": structures,
        "marks": [],
        "spawn_anchors": spawn_anchors,
    }


__all__ = ["compile_native_engine_env"]
