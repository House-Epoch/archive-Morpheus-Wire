# Factored from MapCog.ai directional_engine at commit
# 1d0424f530db229c817ce5950206a3a00fe822fe; kept deterministic and in-process.
"""Top-down multi-scale MAP renderer (Phase 3).

Draws any scope node of a :mod:`directional_engine.worldgraph` world as a
top-down plan, in scale: the node's footprint, its child nodes placed at their
exact world-µu positions (rooms drawn from their grid, with their structures and
wall openings as furniture/marks), feature markers, and ``road`` link edges — plus
a scale bar derived from the canonical µu units, a compass, and a color-key legend.

This is the map-scale counterpart to the leaf renderers: a building floor reads as
a floor plan, a city block reads as an area map, all sharing one coordinate truth.
No 3D — pure 2D drawing on Pillow (no ``softgl``, no NumPy), so it stays light at
every scale from a room up to a continent. Map convention: north = up, east = right.
"""

from __future__ import annotations

import math
import os
from typing import Any, Optional

from PIL import Image, ImageDraw, ImageFont

from . import geometry, scales, worldgraph

# Palette — shares the leaf schematic's language (render_svg.py).
BG = (14, 17, 22)
FOOT_FILL = (27, 34, 48)
FOOT_EDGE = (58, 70, 96)
ROOM_FILL = (38, 52, 78)
ROOM_EDGE = (110, 140, 190)
# Distinct room fills so MAP KEY swatches are not all the same blue.
ROOM_PALETTE = [
    ((42, 72, 110), (130, 175, 220)),
    ((48, 86, 78), (140, 200, 175)),
    ((72, 58, 96), (180, 155, 220)),
    ((86, 68, 48), (210, 175, 130)),
    ((48, 70, 100), (150, 185, 230)),
    ((70, 80, 54), (175, 200, 140)),
    ((90, 52, 64), (220, 150, 165)),
    ((40, 62, 88), (145, 180, 215)),
]
SUBMAP_FILL = (44, 58, 82)
SUBMAP_EDGE = (90, 120, 170)
STRUCT_FILL = (122, 110, 96)
STRUCT_EDGE = (150, 140, 120)
FEATURE = (217, 164, 65)
ROAD = (120, 130, 150)
DOOR = (217, 164, 65)
WINDOW = (159, 180, 216)
GRID = (32, 40, 56)
TEXT = (205, 213, 230)
TEXT_DIM = (140, 156, 184)
COMPASS = (143, 168, 208)
WHITE = (245, 248, 252)

HINT_STYLES = {
    "road_polyline": (ROAD, WHITE),
    "route_polyline": (ROAD, WHITE),
    "water_polyline": ((64, 132, 190), (170, 210, 240)),
    "water_polygon": ((45, 100, 155), (170, 210, 240)),
    "greenspace_polygon": ((54, 112, 76), (130, 190, 145)),
    "vegetation_scatter": ((45, 92, 62), (120, 170, 120)),
    "building_mass": (SUBMAP_FILL, SUBMAP_EDGE),
    "fortification_mass": ((70, 72, 80), (150, 152, 160)),
    "room_scene": (ROOM_FILL, ROOM_EDGE),
    "struct_shape": (STRUCT_FILL, STRUCT_EDGE),
    "interactive_furniture": ((122, 95, 72), (184, 148, 108)),
    "vehicle_body": ((92, 118, 132), (170, 200, 210)),
    "vehicle_ground": ((92, 118, 132), (170, 200, 210)),
    "vehicle_water": ((50, 120, 155), (168, 218, 235)),
    "vehicle_air": ((118, 118, 145), (200, 200, 226)),
    "utility_point": (FEATURE, WHITE),
    "planting_point": ((68, 124, 78), (150, 208, 150)),
}

_FONT_CACHE: dict[int, Any] = {}


def _font(size: int):
    if size in _FONT_CACHE:
        return _FONT_CACHE[size]
    for name in ("arial.ttf", "DejaVuSans.ttf", "segoeui.ttf"):
        try:
            f = ImageFont.truetype(name, size)
            _FONT_CACHE[size] = f
            return f
        except (OSError, IOError):
            continue
    try:
        f = ImageFont.load_default(size)
    except TypeError:
        f = ImageFont.load_default()
    _FONT_CACHE[size] = f
    return f


def _esc(s: Any) -> str:
    return str("" if s is None else s)


def _rendering_hint(kind_id: Any) -> str:
    if not kind_id:
        return ""
    try:
        from .world_vocab import WorldTaxonomyRegistry
        reg = WorldTaxonomyRegistry.core()
        spec = reg.get_spec(str(kind_id))
        return str(reg.effective(spec, "rendering_hint") or "")
    except Exception:
        return ""


def _style_for_kind(kind_id: Any, fill, edge):
    hint = _rendering_hint(kind_id)
    if hint in HINT_STYLES:
        return HINT_STYLES[hint]
    return fill, edge


def _child_units_to_root(dim: float, child_scale: str, root_scale: str) -> float:
    """A footprint dimension in the child's display units, expressed in root units."""
    return dim * scales.unit_uu(child_scale) / scales.unit_uu(root_scale)


def _room_world_uu(room: dict, x_m: float, z_m: float) -> tuple[int, int]:
    """World µu (x, z) of a room-local point (metres, room-center origin)."""
    wo = room["_world_uu"]
    rot = room.get("_world_rot", 0)
    rx, _, rz = worldgraph._rotate_quarter(
        (scales.units_to_uu(x_m, "room"), 0, scales.units_to_uu(z_m, "room")), rot)
    return wo["x"] + rx, wo["z"] + rz


def _footprint_extent(node: dict) -> tuple[float, float]:
    """(half-width, half-depth) of a node in ITS OWN display units."""
    fp = node.get("footprint")
    if isinstance(fp, dict):
        shape = str(fp.get("shape") or "rect")
        if shape == "disc":
            r = float(fp.get("r") or 0.0)
            return r, r
        if shape == "poly" and fp.get("pts"):
            xs = [float(p[0]) for p in fp["pts"]]
            zs = [float(p[1]) for p in fp["pts"]]
            return (max(abs(min(xs)), abs(max(xs))), max(abs(min(zs)), abs(max(zs))))
        return float(fp.get("w") or 0.0) / 2, float(fp.get("d") or 0.0) / 2
    if str(node.get("kind")) == "room":
        ext = geometry.grid_extent((node.get("payload") or {}).get("env") or {})
        # grid is in room units (== root units only when root is room-scale); the
        # caller converts. Here we return half-extents in the node's own units.
        return ext["halfW"], ext["halfD"]
    return 0.0, 0.0


def _nice_round(x: float) -> float:
    """Round up to the nearest 1/2/5 × 10^k (for scale bars / grid spacing)."""
    if x <= 0:
        return 1.0
    k = math.floor(math.log10(x))
    base = 10 ** k
    for m in (1, 2, 5, 10):
        if x <= m * base:
            return m * base
    return 10 * base


def render_map(world: dict[str, Any], root_id: str, out_path: str | os.PathLike,
               opts: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    """Render a top-down map of node ``root_id`` to a PNG. Returns {path,width,height}.

    A ``floorplan`` whose children are stacked ``building_level`` floors is drawn
    as an **exploded floor set** (floors side-by-side at one shared scale) — since
    a top-down view cannot otherwise show vertically-stacked floors. Every other
    node renders as a single in-scale plan (children placed by world position).
    """
    opts = opts or {}
    w = worldgraph.build_world(world)
    nodes = w["nodes"]
    if root_id not in nodes:
        raise ValueError(f"no such node: {root_id!r}")
    root = nodes[root_id]
    child_ids = list(root.get("children") or []) + list(root.get("features") or [])
    children = [nodes[c] for c in child_ids if c in nodes]

    floors = [c for c in children if str(c.get("scale")) == "building_level"]
    if str(root.get("scale")) == "floorplan" and floors and len(floors) == len(children):
        return _render_building(w, root, floors, out_path, opts)
    return _render_scope(w, root, children, out_path, opts)


def _proj_child(node, rx, rz, unit_root, root_scale):
    """Child center + half-extents (cx, cz, hw, hd) in the root's display units."""
    cx = (node["_world_uu"]["x"] - rx) / unit_root
    cz = (node["_world_uu"]["z"] - rz) / unit_root
    hw, hd = _footprint_extent(node)
    hw = _child_units_to_root(hw, str(node.get("scale")), root_scale)
    hd = _child_units_to_root(hd, str(node.get("scale")), root_scale)
    return cx, cz, hw, hd


def _draw_children(d, children, px, py, root_scale, rx, rz, unit_root, opts, legend):
    """Draw a node's children (rooms/features/sub-regions) via the given projection."""
    show_interior = bool(opts.get("interior", True))
    room_i = 0
    for c in children:
        cx, cz, hw, hd = _proj_child(c, rx, rz, unit_root, root_scale)
        kind = str(c.get("kind"))
        label = _esc(c.get("label") or c["id"])
        if kind == "room":
            # Prefer distinct palette colours over the single room_scene tint
            # so MAP KEY swatches are readable.
            fill, edge = ROOM_PALETTE[room_i % len(ROOM_PALETTE)]
            room_i += 1
            hint = _rendering_hint(c.get("kind_id"))
            if hint and hint != "room_scene" and hint in HINT_STYLES:
                fill, edge = HINT_STYLES[hint]
            _draw_room(d, c, cx, cz, hw, hd, root_scale, px, py, show_interior,
                       fill=fill, edge=edge)
            legend.append((label, edge))
        elif kind == "feature":
            r = 5
            fill, edge = _style_for_kind(c.get("kind_id"), FEATURE, WHITE)
            d.ellipse([px(cx) - r, py(cz) - r, px(cx) + r, py(cz) + r],
                      fill=fill, outline=edge)
            _label(d, px(cx), py(cz) - 12, label, fill)
            legend.append((label, fill))
        else:  # map / floorplan / building_level region
            fill, edge = _style_for_kind(c.get("kind_id"), SUBMAP_FILL, SUBMAP_EDGE)
            _draw_footprint(d, c, cx, cz, hw, hd, px, py, fill, edge)
            _label(d, px(cx), py(cz), label, WHITE)
            legend.append((label, edge))


def _render_scope(w, root, children, out_path, opts):
    nodes = w["nodes"]
    root_id = root["id"]
    root_scale = str(root.get("scale"))
    unit_root = scales.unit_uu(root_scale)
    rx, rz = root["_world_uu"]["x"], root["_world_uu"]["z"]

    rhw, rhd = _footprint_extent(root)
    minx, maxx, minz, maxz = -rhw, rhw, -rhd, rhd
    for c in children:
        cx, cz, hw, hd = _proj_child(c, rx, rz, unit_root, root_scale)
        minx, maxx = min(minx, cx - hw), max(maxx, cx + hw)
        minz, maxz = min(minz, cz - hd), max(maxz, cz + hd)
    if maxx - minx < 1e-6:
        minx, maxx = minx - 1, maxx + 1
    if maxz - minz < 1e-6:
        minz, maxz = minz - 1, maxz + 1
    span = max(maxx - minx, maxz - minz)
    margin = 0.06 * span
    minx -= margin; maxx += margin; minz -= margin; maxz += margin

    pad = 36
    target = int(opts.get("size", 880))
    ppu = (target - 2 * pad) / max(maxx - minx, maxz - minz)
    W = int((maxx - minx) * ppu + 2 * pad)
    H = int((maxz - minz) * ppu + 2 * pad)
    legend_w = 168

    def px(ux): return pad + (ux - minx) * ppu
    def py(uz): return pad + (uz - minz) * ppu

    img = Image.new("RGB", (W + legend_w, H), BG)
    d = ImageDraw.Draw(img)
    root_fill, root_edge = _style_for_kind(root.get("kind_id"), FOOT_FILL, FOOT_EDGE)
    _draw_footprint(d, root, 0.0, 0.0, rhw, rhd, px, py,
                    root_fill, root_edge)
    d.text((pad, 8), f"{_esc(root.get('label') or root_id)}  ·  {root_scale} scale",
           font=_font(16), fill=WHITE)

    # Road / portal link edges between drawable nodes.
    drawn = {root_id: (0.0, 0.0)}
    for c in children:
        cx, cz, _, _ = _proj_child(c, rx, rz, unit_root, root_scale)
        drawn[c["id"]] = (cx, cz)
    for e in (w.get("edges") or []):
        if str(e.get("rel")) not in ("road", "portal"):
            continue
        a = worldgraph._ref_node_id(e.get("from"), nodes)
        b = worldgraph._ref_node_id(e.get("to"), nodes)
        if a in drawn and b in drawn:
            ax, az = drawn[a]; bx, bz = drawn[b]
            d.line([(px(ax), py(az)), (px(bx), py(bz))], fill=ROAD,
                   width=2 if str(e.get("rel")) == "portal" else 3)

    legend: list[tuple[str, tuple]] = []
    _draw_children(d, children, px, py, root_scale, rx, rz, unit_root, opts, legend)
    _draw_scale_bar(d, ppu, unit_root, root_scale, pad, H)
    _draw_compass(d, W, H, pad)
    if opts.get("legend", True):
        _draw_legend(d, legend, W, legend_w, H)

    abs_path = os.path.abspath(os.fspath(out_path))
    os.makedirs(os.path.dirname(abs_path) or ".", exist_ok=True)
    img.save(abs_path)
    return {"path": abs_path, "width": W + legend_w, "height": H, "scale": root_scale}


def _render_building(w, root, floors, out_path, opts):
    """Exploded floor-set: each floor as its own in-scale plan, side by side."""
    nodes = w["nodes"]
    unit = scales.unit_uu("building_level")

    # Shared bounding box across all floors (footprint + rooms), in metres.
    minx = minz = math.inf
    maxx = maxz = -math.inf
    per_floor = []
    for fl in floors:
        rooms = [nodes[c] for c in (fl.get("children") or []) if c in nodes]
        fhw, fhd = _footprint_extent(fl)
        bx0, bx1, bz0, bz1 = -fhw, fhw, -fhd, fhd
        frx, frz = fl["_world_uu"]["x"], fl["_world_uu"]["z"]
        for r in rooms:
            cx, cz, hw, hd = _proj_child(r, frx, frz, unit, "building_level")
            bx0, bx1 = min(bx0, cx - hw), max(bx1, cx + hw)
            bz0, bz1 = min(bz0, cz - hd), max(bz1, cz + hd)
        per_floor.append((fl, rooms, frx, frz))
        minx, maxx = min(minx, bx0), max(maxx, bx1)
        minz, maxz = min(minz, bz0), max(maxz, bz1)
    mgn = 0.06 * max(maxx - minx, maxz - minz)
    minx -= mgn; maxx += mgn; minz -= mgn; maxz += mgn

    ipad = 26
    panel_target = int(opts.get("panel", 460))
    ppu = (panel_target - 2 * ipad) / max(maxx - minx, maxz - minz)
    panel_w = int((maxx - minx) * ppu + 2 * ipad)
    panel_h = int((maxz - minz) * ppu + 2 * ipad)
    pad, gap, top, foot = 28, 26, 44, 40
    legend_w = 168
    n = len(per_floor)
    W = pad * 2 + n * panel_w + (n - 1) * gap
    H = top + panel_h + foot

    img = Image.new("RGB", (W + legend_w, H), BG)
    d = ImageDraw.Draw(img)
    d.text((pad, 10), f"{_esc(root.get('label') or root['id'])}  ·  building — {n} floors "
                      f"(exploded, shared scale)", font=_font(16), fill=WHITE)

    legend: list[tuple[str, tuple]] = []
    seen: set = set()
    for i, (fl, rooms, frx, frz) in enumerate(per_floor):
        x_off = pad + i * (panel_w + gap)

        def px(ux, x_off=x_off): return x_off + ipad + (ux - minx) * ppu
        def py(uz): return top + ipad + (uz - minz) * ppu

        fhw, fhd = _footprint_extent(fl)
        fill, edge = _style_for_kind(fl.get("kind_id"), FOOT_FILL, FOOT_EDGE)
        _draw_footprint(d, fl, 0.0, 0.0, fhw, fhd, px, py, fill, edge)
        d.text((x_off + ipad, top - 18), _esc(fl.get("label") or fl["id"]),
               font=_font(13), fill=COMPASS)
        floor_legend: list[tuple[str, tuple]] = []
        _draw_children(d, rooms, px, py, "building_level", frx, frz, unit, opts, floor_legend)
        for lab, col in floor_legend:
            if lab not in seen:
                seen.add(lab); legend.append((lab, col))

    _draw_scale_bar(d, ppu, unit, "building_level", pad, H)
    d.text((W - 14, top - 2), "N", font=_font(15), fill=COMPASS)
    d.text((W - 14, top + panel_h - 14), "S", font=_font(15), fill=COMPASS)
    if opts.get("legend", True):
        _draw_legend(d, legend, W, legend_w, H)

    abs_path = os.path.abspath(os.fspath(out_path))
    os.makedirs(os.path.dirname(abs_path) or ".", exist_ok=True)
    img.save(abs_path)
    return {"path": abs_path, "width": W + legend_w, "height": H, "scale": "floorplan"}


# ---------------------------------------------------------------------------
def _draw_footprint(d, node, cx, cz, hw, hd, px, py, fill, edge):
    fp = node.get("footprint") or {}
    if str(fp.get("shape")) == "disc" and hw > 0:
        d.ellipse([px(cx - hw), py(cz - hd), px(cx + hw), py(cz + hd)], fill=fill, outline=edge, width=2)
    else:
        d.rectangle([px(cx - hw), py(cz - hd), px(cx + hw), py(cz + hd)], fill=fill, outline=edge, width=2)


def _draw_room(d, room, cx, cz, hw, hd, root_scale, px, py, interior,
               fill=None, edge=None):
    # Caller-supplied palette wins; only fall back to kind_id when missing.
    if fill is None or edge is None:
        room_fill, room_edge = _style_for_kind(
            room.get("kind_id"), fill or ROOM_FILL, edge or ROOM_EDGE)
    else:
        room_fill, room_edge = fill, edge
    d.rectangle([px(cx - hw), py(cz - hd), px(cx + hw), py(cz + hd)],
                fill=room_fill, outline=room_edge, width=2)
    _label(d, px(cx), py(cz - hd) + 8, _esc(room.get("label") or room["id"]), WHITE)
    if not interior:
        return
    env = (room.get("payload") or {}).get("env") or {}
    # Structures (furniture) as small filled rects at their room-local positions.
    for s in (env.get("structures") or []):
        pos = s.get("pos") or {}
        sx_m, sz_m = float(pos.get("x", 0)), float(pos.get("z", 0))
        wx, wz = _room_world_uu(room, sx_m, sz_m)
        ux = (wx - room["_world_uu"]["x"]) / scales.unit_uu(root_scale) + cx
        uz = (wz - room["_world_uu"]["z"]) / scales.unit_uu(root_scale) + cz
        size = s.get("size") or {}
        sw = _child_units_to_root(float(size.get("w", 0.8)) / 2, "room", root_scale)
        sd = _child_units_to_root(float(size.get("d", 0.6)) / 2, "room", root_scale)
        fill, edge = _style_for_kind(s.get("kind_id"), STRUCT_FILL,
                                     STRUCT_EDGE)
        hint = _rendering_hint(s.get("kind_id"))
        box = [px(ux - sw), py(uz - sd), px(ux + sw), py(uz + sd)]
        if hint.startswith("vehicle_"):
            d.rounded_rectangle(box, radius=3, fill=fill, outline=edge)
        else:
            d.rectangle(box, fill=fill, outline=edge)
    # Wall openings as colored ticks on the room edge.
    for op in geometry.wall_openings(env):
        ox_m, oz_m = op["pos"]["x"], op["pos"]["z"]
        wx, wz = _room_world_uu(room, ox_m, oz_m)
        ux = (wx - room["_world_uu"]["x"]) / scales.unit_uu(root_scale) + cx
        uz = (wz - room["_world_uu"]["z"]) / scales.unit_uu(root_scale) + cz
        col = WINDOW if str(op.get("type")) == "window" else DOOR
        d.rectangle([px(ux) - 3, py(uz) - 3, px(ux) + 3, py(uz) + 3], fill=col)


def _label(d, x, y, text, color):
    f = _font(12)
    box = d.textbbox((0, 0), text, font=f)
    tw = box[2] - box[0]
    d.text((x - tw / 2, y), text, font=f, fill=color,
           stroke_width=2, stroke_fill=(10, 13, 18))


def _draw_scale_bar(d, ppu, unit_root, root_scale, pad, H):
    target_units = 130 / ppu
    nice = _nice_round(target_units)
    bar_px = nice * ppu
    y = H - pad + 6
    x0 = pad
    d.line([(x0, y), (x0 + bar_px, y)], fill=WHITE, width=3)
    for xx in (x0, x0 + bar_px):
        d.line([(xx, y - 4), (xx, y + 4)], fill=WHITE, width=2)
    disp = scales.format_length(round(nice * unit_root), zoom=root_scale)
    d.text((x0, y - 16), f"{disp['value']:g} {disp['unit']}", font=_font(12), fill=TEXT)


def _draw_compass(d, W, H, pad):
    f = _font(15)
    cx = W - 14
    d.text((cx, pad - 2), "N", font=f, fill=COMPASS)
    d.text((cx, H - pad - 14), "S", font=f, fill=COMPASS)


def _draw_legend(d, entries, W, legend_w, H):
    x0 = W + 8
    d.rectangle([x0, 8, x0 + legend_w - 12, min(H - 8, 28 + 18 * len(entries) + 8)],
                fill=(14, 17, 22), outline=(90, 105, 130))
    d.text((x0 + 8, 14), "MAP KEY", font=_font(13), fill=(220, 228, 245))
    cy = 36
    for label, col in entries:
        d.rectangle([x0 + 8, cy + 2, x0 + 19, cy + 13], fill=col, outline=(200, 200, 200))
        d.text((x0 + 26, cy), label[:20], font=_font(12), fill=TEXT)
        cy += 18


__all__ = ["render_map"]
