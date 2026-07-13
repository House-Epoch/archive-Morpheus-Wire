"""Per-scale render budgets — keep soft-GL under the delivery worker's ceiling.

High-ROI crash mitigations:
  * smaller pixel windows on city/region plates
  * fewer room zoom leaves on dense packs
  * lite/exterior camera packs instead of full orbital sets
"""

from __future__ import annotations

from typing import Any, Mapping, Optional


# scale / shell → default 3D width, plan width, max room zooms, camera budget
_SCALE_POLICY: dict[str, dict[str, Any]] = {
    "room": {"width_3d": 720, "width_plan": 720, "max_rooms": 12, "camera": "full"},
    "floorplan": {"width_3d": 640, "width_plan": 720, "max_rooms": 8, "camera": "lite"},
    "building_level": {"width_3d": 640, "width_plan": 720, "max_rooms": 8, "camera": "lite"},
    "provenance": {"width_3d": 560, "width_plan": 640, "max_rooms": 6, "camera": "lite"},
    "city": {"width_3d": 480, "width_plan": 560, "max_rooms": 4, "camera": "exterior"},
    "regional": {"width_3d": 448, "width_plan": 512, "max_rooms": 2, "camera": "exterior"},
    "default": {"width_3d": 640, "width_plan": 720, "max_rooms": 8, "camera": "lite"},
}


def policy_for_scale(scale: str) -> dict[str, Any]:
    s = (scale or "").strip().lower()
    return dict(_SCALE_POLICY.get(s) or _SCALE_POLICY["default"])


def policy_for_world(world: Mapping[str, Any]) -> dict[str, Any]:
    """Pick budget from root scale + node count."""
    nodes = world.get("nodes") or {}
    root = str(world.get("root") or "")
    root_node = nodes.get(root) if isinstance(nodes.get(root), dict) else {}
    scale = str((root_node or {}).get("scale") or "")
    if not scale and isinstance(root_node, dict):
        if root_node.get("kind") == "room":
            scale = "room"
    pol = policy_for_scale(scale)
    n = len(nodes) if isinstance(nodes, dict) else 0
    # escalate when graph is denser than scale implies
    if n >= 80:
        pol["width_3d"] = min(int(pol["width_3d"]), 480)
        pol["width_plan"] = min(int(pol["width_plan"]), 560)
        pol["max_rooms"] = min(int(pol["max_rooms"]), 4)
        pol["camera"] = "exterior"
    elif n >= 40:
        pol["width_3d"] = min(int(pol["width_3d"]), 560)
        pol["max_rooms"] = min(int(pol["max_rooms"]), 6)
        if pol["camera"] == "full":
            pol["camera"] = "lite"
    pol["scale"] = scale or "default"
    pol["node_count"] = n
    return pol


def clamp_request_width(requested: int, *, scale: str = "") -> int:
    """Hard ceiling so UI cannot request a 2k city soft-GL frame."""
    req = max(160, min(int(requested or 900), 1024))
    pol = policy_for_scale(scale)
    return min(req, int(pol["width_3d"]) + 160)  # slight headroom for room hero


def width_for_zoom(scale: str, *, base_width: int, kind: str = "3d") -> tuple[int, int]:
    """Return (width, height) for one zoom still."""
    pol = policy_for_scale(scale)
    key = "width_plan" if kind == "plan" else "width_3d"
    w = min(int(base_width or 900), int(pol[key]))
    w = max(160, w)
    h = max(64, int(w * 0.625))
    return w, h


def max_rooms_for_world(world: Mapping[str, Any], requested: Optional[int] = None) -> int:
    pol = policy_for_world(world)
    cap = int(pol["max_rooms"])
    if requested is None:
        return cap
    return max(1, min(int(requested), cap))


def camera_budget_for_world(world: Mapping[str, Any]) -> str:
    return str(policy_for_world(world).get("camera") or "lite")


__all__ = [
    "policy_for_scale",
    "policy_for_world",
    "clamp_request_width",
    "width_for_zoom",
    "max_rooms_for_world",
    "camera_budget_for_world",
]
