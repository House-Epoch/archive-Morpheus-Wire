"""Mechanical default camera pack â€” interior orbitals + exterior angles.

Always deterministic. No LLM. Used after WorldForm construct / zoom ladder to
produce a standard set of PNG stills:

Interior (primary room leaf)
  - 4 orbital eye-level angles (NE / SE / SW / NW)
  - 2 mid-elevation orbitals
  - 2 high-elevation orbitals
  - 1 total-interior birdseye (full room overview)

Exterior (root plate / building when not a bare room)
  - street / front
  - wide corner
  - birdseye massing
  - aerial top

Files land under ``<run>/views/cam_<id>.png`` and are listed on the zoom
manifest as ``cameras`` + ``views[camera_pack:<id>]``.
"""

from __future__ import annotations

import math
import os
import re
from typing import Any, Optional


# Interior: azimuth_deg, elevation_m, radius as fraction of room half-diagonal
INTERIOR_ORBIT_RECIPES: tuple[dict[str, Any], ...] = (
    {"id": "int_ne_eye", "label": "Interior NE eye", "az_deg": 45, "y_m": 1.55, "r_frac": 0.92, "fov": 55},
    {"id": "int_se_eye", "label": "Interior SE eye", "az_deg": 135, "y_m": 1.55, "r_frac": 0.92, "fov": 55},
    {"id": "int_sw_eye", "label": "Interior SW eye", "az_deg": 225, "y_m": 1.55, "r_frac": 0.92, "fov": 55},
    {"id": "int_nw_eye", "label": "Interior NW eye", "az_deg": 315, "y_m": 1.55, "r_frac": 0.92, "fov": 55},
    {"id": "int_ne_mid", "label": "Interior NE mid elev", "az_deg": 45, "y_m": 2.35, "r_frac": 1.00, "fov": 52},
    {"id": "int_sw_mid", "label": "Interior SW mid elev", "az_deg": 225, "y_m": 2.35, "r_frac": 1.00, "fov": 52},
    {"id": "int_se_high", "label": "Interior SE high elev", "az_deg": 135, "y_m": 3.15, "r_frac": 1.12, "fov": 48},
    {"id": "int_nw_high", "label": "Interior NW high elev", "az_deg": 315, "y_m": 3.15, "r_frac": 1.12, "fov": 48},
    {"id": "int_total_birdseye", "label": "Interior total birdseye", "shot": "birdseye", "fov": 42},
)

# Exterior sample angles (shot presets on root / building)
EXTERIOR_RECIPES: tuple[dict[str, Any], ...] = (
    {"id": "ext_street", "label": "Exterior street", "shot": "street", "fov": 50},
    {"id": "ext_corner", "label": "Exterior corner", "shot": "corner", "fov": 48},
    {"id": "ext_birdseye", "label": "Exterior birdseye", "shot": "birdseye", "fov": 42},
    {"id": "ext_aerial", "label": "Exterior aerial", "shot": "aerial", "fov": 40},
)


def _slug(s: str) -> str:
    out = re.sub(r"[^a-zA-Z0-9_-]+", "_", (s or "").strip().lower()).strip("_")
    return out[:48] or "cam"


def _unwrap(construct: dict[str, Any]) -> dict[str, Any]:
    if isinstance(construct.get("world"), dict) and "nodes" in construct["world"]:
        return construct
    if "nodes" in construct:
        return {"world": construct}
    return {"world": construct}


def _primary_room_id(world: dict[str, Any]) -> Optional[str]:
    nodes = world.get("nodes") or {}
    meta = world.get("meta") or {}
    leaf = str(meta.get("detail_leaf_id") or "")
    if leaf and isinstance(nodes.get(leaf), dict) and nodes[leaf].get("kind") == "room":
        return leaf
    root = str(world.get("root") or "")
    rn = nodes.get(root) if isinstance(nodes.get(root), dict) else {}
    if rn.get("kind") == "room":
        return root
    # first room under first building child
    for bid in rn.get("children") or []:
        b = nodes.get(bid) if isinstance(nodes.get(bid), dict) else {}
        for cid in b.get("children") or []:
            c = nodes.get(cid)
            if isinstance(c, dict) and c.get("kind") == "room":
                return str(cid)
    for nid, n in nodes.items():
        if isinstance(n, dict) and n.get("kind") == "room":
            return str(nid)
    return None


def _room_half_extents_m(node: dict[str, Any]) -> tuple[float, float]:
    payload = node.get("payload") if isinstance(node, dict) else None
    env = (payload or {}).get("env") if isinstance(payload, dict) else {}
    grid = (env or {}).get("grid") if isinstance(env, dict) else {}
    w = float((grid or {}).get("width") or 8.0)
    d = float((grid or {}).get("depth") or 8.0)
    # also try footprint
    if w <= 0 or d <= 0:
        fp = (node or {}).get("footprint") or {}
        w = max(w, float(fp.get("w") or 8.0))
        d = max(d, float(fp.get("d") or 8.0))
    return max(1.0, w / 2.0), max(1.0, d / 2.0)


def _orbit_eye(az_deg: float, y_m: float, r_frac: float,
               half_w: float, half_d: float) -> tuple[dict[str, float], dict[str, float]]:
    half_diag = math.hypot(half_w, half_d)
    r = max(1.5, half_diag * float(r_frac))
    rad = math.radians(float(az_deg))
    # MapCog room plane: +x east, +z south
    ex = r * math.sin(rad)
    ez = r * math.cos(rad)
    # keep slightly inside footprint for eye-level shots
    max_x = half_w * 0.92
    max_z = half_d * 0.92
    if abs(ex) > max_x or abs(ez) > max_z:
        scale = min(max_x / max(abs(ex), 1e-6), max_z / max(abs(ez), 1e-6))
        # for mid/high allow slightly outside for better orbit
        if y_m < 2.0:
            ex *= scale
            ez *= scale
    eye = {"x": float(ex), "y": float(y_m), "z": float(ez)}
    look = {"x": 0.0, "y": 1.05, "z": 0.0}
    return eye, look


def render_default_camera_pack(
    construct: dict[str, Any],
    out_dir: str,
    *,
    width: int = 900,
    include_interior: bool = True,
    include_exterior: bool = True,
    sky: Optional[dict[str, Any]] = None,
    budget: str = "full",
) -> dict[str, Any]:
    """Render mechanical interior orbit + exterior sample PNGs.

    ``budget``: full | lite | exterior. Large city/region packs auto-downgrade
    so the single delivery worker is not killed by soft-GL cost.

    Returns ``{"cameras": [...], "views": {...}, "errors": [...]}``.
    """
    from pipeline.spatial.native3d import engine

    wrapped = _unwrap(construct)
    world = wrapped["world"]
    nodes = world.get("nodes") or {}
    root = str(world.get("root") or "")
    root_node = nodes.get(root) if isinstance(nodes.get(root), dict) else {}
    root_scale = str((root_node or {}).get("scale") or "")
    n_nodes = len(nodes)
    # Auto budget for dense packs
    if budget == "full" and (n_nodes >= 40 or root_scale in ("city", "regional", "provenance")):
        budget = "lite" if n_nodes < 80 else "exterior"
    interior_recipes = INTERIOR_ORBIT_RECIPES
    exterior_recipes = EXTERIOR_RECIPES
    if budget == "lite":
        interior_recipes = tuple(
            r for r in INTERIOR_ORBIT_RECIPES
            if r["id"] in {
                "int_ne_eye", "int_se_eye", "int_sw_eye", "int_nw_eye",
                "int_total_birdseye",
            }
        )
        exterior_recipes = tuple(
            r for r in EXTERIOR_RECIPES if r["id"] in {"ext_street", "ext_birdseye"}
        )
    elif budget == "exterior":
        interior_recipes = ()
        include_interior = False
        exterior_recipes = EXTERIOR_RECIPES

    # Soft-GL cost grows with pixel count; keep camera pack modest.
    cam_width = max(160, min(int(width or 900), 640))
    if root_scale in ("regional", "city", "provenance") or budget == "exterior":
        cam_width = min(cam_width, 512)
    views_dir = os.path.join(out_dir, "views")
    os.makedirs(views_dir, exist_ok=True)
    h = max(64, int(cam_width * 0.625))
    cameras: list[dict[str, Any]] = []
    views: dict[str, str] = {}
    errors: list[str] = []
    width = cam_width  # local render width for this pack

    room_id = _primary_room_id(world) if include_interior else None
    if include_interior and room_id and interior_recipes:
        rnode = nodes.get(room_id) or {}
        half_w, half_d = _room_half_extents_m(rnode)
        for rec in interior_recipes:
            cid = _slug(str(rec["id"]))
            path = os.path.join(views_dir, f"cam_{cid}.png")
            entry: dict[str, Any] = {
                "id": cid,
                "label": rec.get("label") or cid,
                "scope": "interior",
                "root_id": room_id,
                "kind": "orbit" if rec.get("az_deg") is not None else "overview",
            }
            try:
                ropts: dict[str, Any] = {
                    "width": width,
                    "height": h,
                    "style": "product",
                    "built": True,
                    "fov": float(rec.get("fov") or 50),
                }
                if sky:
                    ropts["sky"] = sky
                if rec.get("shot"):
                    ropts["shot"] = str(rec["shot"])
                    ropts["force_shot"] = True
                else:
                    eye, look = _orbit_eye(
                        float(rec["az_deg"]),
                        float(rec["y_m"]),
                        float(rec["r_frac"]),
                        half_w,
                        half_d,
                    )
                    ropts["camera"] = {
                        "eye": eye,
                        "look": look,
                        "fov": float(rec.get("fov") or 50),
                    }
                    entry["eye"] = eye
                    entry["look"] = look
                    entry["az_deg"] = rec.get("az_deg")
                    entry["elevation_m"] = rec.get("y_m")
                engine.render_world3d(wrapped, room_id, out_path=path, opts=ropts)
                entry["path"] = path
                views[f"camera_pack:{cid}"] = path
                cameras.append(entry)
            except Exception as exc:  # noqa: BLE001
                msg = f"{cid}: {type(exc).__name__}: {exc}"
                entry["error"] = msg
                errors.append(msg)
                cameras.append(entry)

    # Exterior only when root is larger than a single room shell.
    # Regional/city exteriors are already in the zoom ladder â€” skip duplicate
    # soft-GL massing shots that previously OOM-killed the delivery process.
    root_is_room = bool(root_node and root_node.get("kind") == "room")
    skip_large_exterior = root_scale in ("regional", "city", "provenance")
    if (
        include_exterior
        and root
        and not (root_is_room and room_id == root)
        and not skip_large_exterior
    ):
        ext_root = root
        # prefer first building for exterior dollhouse if present
        for bid in (root_node or {}).get("children") or []:
            b = nodes.get(bid)
            if isinstance(b, dict) and str(b.get("scale") or "") in (
                "floorplan", "building_level", "provenance", "city",
            ):
                # keep plate root for massing context on city/suburb
                break
        for rec in exterior_recipes:
            cid = _slug(str(rec["id"]))
            path = os.path.join(views_dir, f"cam_{cid}.png")
            entry = {
                "id": cid,
                "label": rec.get("label") or cid,
                "scope": "exterior",
                "root_id": ext_root,
                "kind": "exterior",
                "shot": rec.get("shot"),
            }
            try:
                built = str((root_node or {}).get("scale") or "") in (
                    "floorplan", "building_level",
                )
                ropts = {
                    "width": width,
                    "height": h,
                    "style": "product",
                    "shot": str(rec.get("shot") or "birdseye"),
                    "force_shot": True,
                    "built": built,
                    "fov": float(rec.get("fov") or 48),
                }
                if sky:
                    ropts["sky"] = sky
                engine.render_world3d(wrapped, ext_root, out_path=path, opts=ropts)
                entry["path"] = path
                views[f"camera_pack:{cid}"] = path
                cameras.append(entry)
            except Exception as exc:  # noqa: BLE001
                msg = f"{cid}: {type(exc).__name__}: {exc}"
                entry["error"] = msg
                errors.append(msg)
                cameras.append(entry)
    elif include_exterior and root_is_room:
        # Bare room: exterior sample = outside-looking-in street-like orbits
        # slightly outside footprint using exterior elevation recipes on room
        half_w, half_d = _room_half_extents_m(root_node or {})
        bare_ext = (
            {"id": "ext_street", "label": "Exterior street-like", "az_deg": 180, "y_m": 1.7, "r_frac": 1.35, "fov": 50},
            {"id": "ext_corner", "label": "Exterior corner-like", "az_deg": 45, "y_m": 2.0, "r_frac": 1.45, "fov": 48},
            {"id": "ext_birdseye", "label": "Exterior birdseye", "shot": "birdseye", "fov": 42},
            {"id": "ext_aerial", "label": "Exterior aerial", "shot": "aerial", "fov": 40},
        )
        if budget == "lite":
            bare_ext = tuple(r for r in bare_ext if r["id"] in {"ext_street", "ext_birdseye"})
        for rec in bare_ext:
            cid = _slug(str(rec["id"]))
            path = os.path.join(views_dir, f"cam_{cid}.png")
            entry = {
                "id": cid,
                "label": rec.get("label") or cid,
                "scope": "exterior",
                "root_id": root,
                "kind": "exterior",
            }
            try:
                ropts = {
                    "width": width,
                    "height": h,
                    "style": "product",
                    "built": True,
                    "fov": float(rec.get("fov") or 48),
                }
                if rec.get("shot"):
                    ropts["shot"] = str(rec["shot"])
                    ropts["force_shot"] = True
                else:
                    eye, look = _orbit_eye(
                        float(rec["az_deg"]), float(rec["y_m"]), float(rec["r_frac"]),
                        half_w, half_d,
                    )
                    # push outside walls for exterior feel
                    eye["x"] *= 1.15
                    eye["z"] *= 1.15
                    ropts["camera"] = {"eye": eye, "look": look, "fov": float(rec.get("fov") or 50)}
                    entry["eye"] = eye
                engine.render_world3d(wrapped, root, out_path=path, opts=ropts)
                entry["path"] = path
                views[f"camera_pack:{cid}"] = path
                cameras.append(entry)
            except Exception as exc:  # noqa: BLE001
                msg = f"{cid}: {type(exc).__name__}: {exc}"
                entry["error"] = msg
                errors.append(msg)
                cameras.append(entry)

    return {
        "cameras": cameras,
        "views": views,
        "errors": errors,
        "budget": budget,
        "interior_root": room_id,
        "exterior_root": root if not root_is_room or room_id == root else root,
        "count": len([c for c in cameras if c.get("path")]),
    }


__all__ = [
    "INTERIOR_ORBIT_RECIPES",
    "EXTERIOR_RECIPES",
    "render_default_camera_pack",
]
