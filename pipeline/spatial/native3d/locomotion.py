# Factored from MapCog.ai directional_engine at commit
# 1d0424f530db229c817ce5950206a3a00fe822fe; kept deterministic and in-process.
"""Deterministic act locomotion helpers.

The act system stays beat-based, but a beat may now carry a movement segment:
``path``/``waypoints`` or ``move: {from?, to?, path?, duration_s?}``. This
module normalizes those segments into exact world-µu paths, speed metadata, and
sampleable positions without owning rendering or validation.
"""

from __future__ import annotations

import math
from typing import Any, Callable, Optional


DEFAULT_SPEED_MPS = {
    "walk": 1.3,
    "run": 3.2,
    "ground": 4.0,
    "drive": 6.0,
    "water": 3.0,
    "air": 12.0,
}


def movement_domain(kind_id: Optional[str]) -> Optional[str]:
    kid = str(kind_id or "")
    if kid.startswith("vehicle.ground") or kid.startswith("ground_vehicle."):
        return "ground"
    if kid.startswith("vehicle.water") or kid.startswith("water_vehicle."):
        return "water"
    if kid.startswith("vehicle.air") or kid.startswith("air_vehicle."):
        return "air"
    if kid:
        try:
            from .world_vocab import WorldTaxonomyRegistry
            reg = WorldTaxonomyRegistry.core()
            spec = reg.get_spec(kid)
            props = reg.effective(spec, "typical_properties") or {}
            domain = props.get("movement_domain") or props.get("locomotion")
            if isinstance(domain, str) and "|" not in domain:
                return domain
        except Exception:
            return None
    return None


def dist_uu(a: dict[str, int], b: dict[str, int]) -> int:
    dx = int(a.get("x", 0)) - int(b.get("x", 0))
    dy = int(a.get("y", 0)) - int(b.get("y", 0))
    dz = int(a.get("z", 0)) - int(b.get("z", 0))
    return math.isqrt(dx * dx + dy * dy + dz * dz)


def path_length_uu(points_uu: list[dict[str, int]]) -> int:
    return sum(dist_uu(a, b) for a, b in zip(points_uu, points_uu[1:]))


def infer_mode(kind: str, kind_id: Optional[str] = None,
               posture: Optional[str] = None) -> str:
    domain = movement_domain(kind_id)
    if domain in ("ground", "water", "air"):
        return domain
    if str(kind) == "vehicle":
        return "ground"
    if str(posture or "").lower() == "running":
        return "run"
    return "walk"


def default_speed_mps(kind: str, kind_id: Optional[str] = None,
                      posture: Optional[str] = None) -> float:
    return DEFAULT_SPEED_MPS[infer_mode(kind, kind_id, posture)]


def _move_payload(patch: dict[str, Any], base: dict[str, Any]) -> dict[str, Any]:
    mv = patch.get("move")
    if mv is None:
        mv = base.get("move")
    if isinstance(mv, dict):
        return dict(mv)
    return {}


def raw_path_specs(patch: dict[str, Any], base: dict[str, Any], *,
                   previous_at: Any = None) -> list[Any]:
    """Return the authored waypoint specs for this movement, if any."""
    mv = _move_payload(patch, base)
    path = mv.get("path", mv.get("waypoints"))
    if path is None:
        path = patch.get("path", patch.get("waypoints"))
    if path is not None:
        return list(path)
    to = mv.get("to")
    if to is None:
        return []
    start = mv.get("from", previous_at)
    return ([start] if start is not None else []) + [to]


def resolve_path(specs: list[Any],
                 resolver: Callable[[Any], dict[str, int]]) -> list[dict[str, int]]:
    return [resolver(p) for p in specs if p is not None]


def movement_metadata(kind: str, kind_id: Optional[str], patch: dict[str, Any],
                      base: dict[str, Any], points_uu: list[dict[str, int]],
                      *, posture: Optional[str] = None) -> dict[str, Any]:
    mv = _move_payload(patch, base)
    mode = str(mv.get("mode") or patch.get("mode") or base.get("mode")
               or infer_mode(kind, kind_id, posture))
    speed = mv.get("speed_mps", patch.get("speed_mps",
                                          base.get("speed_mps")))
    try:
        speed_mps = float(speed) if speed is not None else \
            DEFAULT_SPEED_MPS.get(mode, default_speed_mps(kind, kind_id,
                                                         posture))
    except (TypeError, ValueError):
        speed_mps = default_speed_mps(kind, kind_id, posture)
    duration = mv.get("duration_s", patch.get("duration_s",
                                             base.get("duration_s")))
    try:
        duration_s = float(duration) if duration is not None else None
    except (TypeError, ValueError):
        duration_s = None
    distance = path_length_uu(points_uu)
    out: dict[str, Any] = {
        "mode": mode,
        "speed_mps": round(speed_mps, 3),
        "distance_uu": distance,
        "distance_m": round(distance / 1000.0, 3),
    }
    if duration_s is not None:
        out["duration_s"] = duration_s
    if points_uu:
        out["segments"] = max(0, len(points_uu) - 1)
    return out


def heading_vec(points_uu: list[dict[str, int]]) -> Optional[dict[str, float]]:
    if len(points_uu) < 2:
        return None
    a, b = points_uu[-2], points_uu[-1]
    dx = int(b["x"]) - int(a["x"])
    dz = int(b["z"]) - int(a["z"])
    mag = math.hypot(dx, dz)
    if mag < 1e-6:
        return None
    return {"x": round(dx / mag, 6), "z": round(dz / mag, 6)}


def sample_path(points_uu: list[dict[str, int]], t: float) -> dict[str, int]:
    """Sample a path at normalized t in [0,1] by arc length."""
    if not points_uu:
        return {"x": 0, "y": 0, "z": 0}
    if len(points_uu) == 1:
        return dict(points_uu[0])
    t = max(0.0, min(1.0, float(t)))
    total = path_length_uu(points_uu)
    if total <= 0:
        return dict(points_uu[-1])
    target = int(round(total * t))
    walked = 0
    for a, b in zip(points_uu, points_uu[1:]):
        seg = dist_uu(a, b)
        if walked + seg >= target:
            frac = 0.0 if seg <= 0 else (target - walked) / seg
            return {
                "x": int(round(a["x"] + (b["x"] - a["x"]) * frac)),
                "y": int(round(a["y"] + (b["y"] - a["y"]) * frac)),
                "z": int(round(a["z"] + (b["z"] - a["z"]) * frac)),
            }
        walked += seg
    return dict(points_uu[-1])


def terrain_violations(world: dict[str, Any], item: dict[str, Any]) -> list[dict[str, Any]]:
    """Soft terrain-awareness checks from typed path refs.

    Ground/walk movement should not explicitly target water nodes; water
    vehicles should target waterways/waterbodies when refs are provided. Air
    ignores terrain. This is intentionally conservative: unknown/custom refs
    are allowed rather than rejected.
    """
    movement = item.get("movement") or {}
    mode = str(movement.get("mode") or infer_mode(
        item.get("kind", ""), item.get("kind_id"))).lower()
    if mode == "air":
        return []
    refs = [r for r in movement.get("path_refs") or [] if isinstance(r, str)]
    if not refs:
        return []
    from . import worldgraph
    out: list[dict[str, Any]] = []
    for ref in refs:
        try:
            resolved = worldgraph.resolve_ref(ref, world)
        except Exception:
            continue
        kid = str(resolved.get("kind_id") or "")
        cat = kid.split(".", 1)[0]
        if mode in ("walk", "run", "ground", "drive") and \
                cat in ("waterway", "waterbody"):
            out.append({"kind": "terrain", "item": item.get("id"),
                        "ref": ref, "mode": mode,
                        "detail": f"{mode} movement targets water kind {kid!r}"})
        if mode == "water" and kid and cat not in ("waterway", "waterbody"):
            out.append({"kind": "terrain", "item": item.get("id"),
                        "ref": ref, "mode": mode,
                        "detail": f"water movement targets non-water kind {kid!r}"})
    return out


__all__ = [
    "DEFAULT_SPEED_MPS",
    "default_speed_mps",
    "dist_uu",
    "heading_vec",
    "infer_mode",
    "movement_domain",
    "movement_metadata",
    "path_length_uu",
    "raw_path_specs",
    "resolve_path",
    "sample_path",
    "terrain_violations",
]
