# Factored from MapCog.ai directional_engine at commit
# 1d0424f530db229c817ce5950206a3a00fe822fe; kept deterministic and in-process.
"""Multi-scale 3D environment renderer.

Generalizes the leaf 3D camera-POV renderer (:mod:`render3d`, one room + its cast)
up the scale ladder, so a whole *building* or a *city block* renders as a real
perspective 3D image — not just a top-down plan. Two levels, matching how the
world is authored:

  * **Building construction** — a ``floorplan`` (building) or ``building_level``
    (floor) renders as a 3D dollhouse. Each room is built by the SAME
    :func:`render3d.build_room_meshes` used for the close-up shot, so the rooms
    are the real rooms — walls + openings + furniture + the **mannequins** that
    live in them — placed at their true positions and stacked at their heights.
  * **Municipal area** — a ``provenance`` block (or any coarser region) renders as
    3D massing: each child building extruded to its height (its floor count),
    streets as ground ribbons, features as markers — the "zoom out" view.
  * **Scene + actions** — a ``room`` delegates to :mod:`render3d`.

The floor is a grayscale-by-depth grid (shared with the leaf renderer) for spatial
grounding, and the COLOR KEY lists only what is visible in the frame. All geometry
is placed from the graph's exact integer-µu coordinates, converted to the renderer's
metric frame (1 metre == 1000 µu) and centered on the viewed node.
"""

from __future__ import annotations

import math
import os
from typing import Any, Optional

import numpy as np
from PIL import Image, ImageDraw

from . import assets, figures, geometry, render3d, scales, softgl, worldgraph

M_PER_UU = 1.0 / 1000.0     # µu -> metres (renderer units)

# Act-overlay item colors (distinct from the greyscale construct).
OVERLAY_CAMC = (0.20, 0.80, 0.92)
OVERLAY_ROUTEC = (0.93, 0.55, 0.13)
DOLLHOUSE_WALL_H = 1.3      # low enough that mannequins read over the walls from above
FLOOR_HEIGHT_M = 3.5        # assumed storey height when extruding buildings
# Extra vertical separation between storeys in dollhouse views so stacked
# floors read clearly from bird's-eye (real µu y is still the base).
DOLLHOUSE_EXPLODE_M = 5.0

BG = (14, 17, 22)
WELLC = (0.62, 0.70, 0.85)
ROADC = (0.34, 0.38, 0.46)
EARTH = (0.19, 0.21, 0.25)      # extended ground beneath/beyond the footprint
                                # — a shade above BG so buildings never float
                                # against the void at low camera angles

# Product presentation (white unit grid + solid greys — not dark "wireframe")
PRODUCT_BG = (228, 230, 233)
PRODUCT_TILE = (0.965, 0.968, 0.972)
PRODUCT_GRID = (0.68, 0.70, 0.73)
PRODUCT_GRID_MINOR = (0.86, 0.87, 0.89)
PRODUCT_MASS = (0.36, 0.38, 0.42)       # solid building grey (reads on white)
PRODUCT_MASS_DIM = (0.55, 0.57, 0.60)   # dimmer neighbors / fillers
PRODUCT_ROAD = (0.78, 0.79, 0.81)
PRODUCT_LIGHTS = softgl.Lights(
    ambient=0.62,
    directional=[
        ((4, 10, 5), (1.0, 1.0, 1.0), 0.55),
        ((-5, 8, 3), (0.98, 0.98, 1.0), 0.38),
        ((0, 6, -6), (1.0, 1.0, 1.0), 0.28),
    ],
)


def _lights_from_sky(sky: dict[str, Any], *, product: bool) -> softgl.Lights:
    """Create deterministic native lights from persisted world-sky metadata."""
    elev = float(sky.get("sun_elevation_deg") or 42.0)
    az = float(sky.get("sun_azimuth_deg") or 215.0)
    ambient = float(sky.get("ambient_scale") or (0.62 if product else 0.45))
    elevation = math.radians(max(2.0, min(88.0, elev)))
    azimuth = math.radians(az)
    dx = math.sin(azimuth) * math.cos(elevation)
    dy = math.sin(elevation)
    dz = math.cos(azimuth) * math.cos(elevation)
    key = (dx * 8, dy * 12, dz * 8)
    fill = (-dx * 5, dy * 7, -dz * 4)
    rim = (-dx * 2, max(dy, 0.3) * 6, dz * 6)
    key_intensity = 0.70 if elev > 20 else 0.45
    sky_type = str(sky.get("sky_type") or "")
    if sky_type == "night":
        return softgl.Lights(
            ambient=min(ambient, 0.38),
            directional=[
                (key, (0.75, 0.80, 1.0), 0.25),
                (fill, (0.55, 0.60, 0.85), 0.22),
            ],
        )
    if sky_type in {"dusk", "dawn", "twilight"}:
        return softgl.Lights(
            ambient=ambient,
            directional=[
                (key, (1.0, 0.88, 0.72), key_intensity),
                (fill, (0.85, 0.80, 1.0), 0.32),
                (rim, (1.0, 0.95, 0.90), 0.20),
            ],
        )
    if product:
        return softgl.Lights(
            ambient=ambient,
            directional=[
                (key, (1.0, 1.0, 1.0), key_intensity * 0.9),
                (fill, (0.98, 0.98, 1.0), 0.36),
                (rim, (1.0, 1.0, 1.0), 0.24),
            ],
        )
    return softgl.Lights(
        ambient=ambient,
        directional=[
            (key, (1.0, 0.98, 0.95), key_intensity),
            (fill, (0.9, 0.92, 1.0), 0.35),
        ],
    )


def _product_floor_meshes(x0: float, x1: float, z0: float, z1: float, y: float = 0.0,
                          *, cell: float | None = None) -> list[softgl.Mesh]:
    """Solid white measurement floor + readable unit grid (product style).

    Majors are scale-aware (``cell``); 1 m minors only when the span is small
    enough that they stay a scale ruler — not a dense hatch over a city block.
    """
    span = max(x1 - x0, z1 - z0, 4.0)
    if cell is None:
        # ~8–12 major cells across the short span (readable at any zoom)
        cell = render3d._nice(span / 10)
    cell = max(float(cell), 1.0)
    # Cap major density so a municipal plate never becomes a wireframe hatch
    while span / cell > 28 and cell < span:
        cell = render3d._nice(cell * 2)
    meshes: list[softgl.Mesh] = [
        softgl.plane(x1 - x0, z1 - z0, PRODUCT_TILE)
        .transformed(softgl._T((x0 + x1) / 2, y - 0.02, (z0 + z1) / 2))
    ]
    # minor 1 m hairlines only on room/building-sized floors
    unit = 1.0
    if cell >= unit * 1.5 and span <= 48.0 and span / unit <= 80:
        lwm = max(0.014, unit * 0.014, span / 900)
        k = 1
        while x0 + k * unit < x1 - 1e-6:
            xu = x0 + k * unit
            meshes.append(softgl.box(lwm, 0.012, z1 - z0, PRODUCT_GRID_MINOR)
                          .transformed(softgl._T(xu, y + 0.006, (z0 + z1) / 2)))
            k += 1
        k = 1
        while z0 + k * unit < z1 - 1e-6:
            zu = z0 + k * unit
            meshes.append(softgl.box(x1 - x0, 0.012, lwm, PRODUCT_GRID_MINOR)
                          .transformed(softgl._T((x0 + x1) / 2, y + 0.006, zu)))
            k += 1
    lw = max(0.02, min(0.12, cell * 0.03))
    i = 0
    while x0 + i * cell <= x1 + 1e-6:
        xb = min(x1, x0 + i * cell)
        meshes.append(softgl.box(lw, 0.018, z1 - z0, PRODUCT_GRID)
                      .transformed(softgl._T(xb, y + 0.01, (z0 + z1) / 2)))
        i += 1
    j = 0
    while z0 + j * cell <= z1 + 1e-6:
        zb = min(z1, z0 + j * cell)
        meshes.append(softgl.box(x1 - x0, 0.018, lw, PRODUCT_GRID)
                      .transformed(softgl._T((x0 + x1) / 2, y + 0.01, zb)))
        j += 1
    return meshes


def _earth_meshes(eye, cx: float, cz: float, half: float) -> list[softgl.Mesh]:
    """Tessellated ground sheet — fine near the EYE, coarse to the horizon.

    One giant quad would be whole-triangle-culled the moment a vertex
    crosses the near plane (softgl culls conservatively), so eye-level and
    act-beat shots would lose the ground exactly where it matters. Small
    tiles under the camera cull only where they truly are behind it; the
    outer ring can afford coarse tiles because it is far from the near
    plane. Two rings keep the count ~250 quads — negligible for softgl."""
    ex, ez = float(eye[0]), float(eye[2])
    out: list[softgl.Mesh] = []
    inner_half = 24.0
    inner_tiles = 12                     # 4 m tiles under the camera
    step = (2 * inner_half) / inner_tiles
    for i in range(inner_tiles):
        for j in range(inner_tiles):
            tx = ex - inner_half + (i + 0.5) * step
            tz = ez - inner_half + (j + 0.5) * step
            out.append(softgl.plane(step, step, EARTH)
                       .transformed(softgl._T(tx, -0.05, tz)))
    outer_half = max(half, inner_half * 2)
    outer_tiles = 12
    ostep = (2 * outer_half) / outer_tiles
    for i in range(outer_tiles):
        for j in range(outer_tiles):
            tx = cx - outer_half + (i + 0.5) * ostep
            tz = cz - outer_half + (j + 0.5) * ostep
            # skip tiles the inner sheet already covers (center test is
            # enough: partial overlap just double-paints the same color)
            if (abs(tx - ex) < inner_half - ostep / 2
                    and abs(tz - ez) < inner_half - ostep / 2):
                continue
            out.append(softgl.plane(ostep, ostep, EARTH)
                       .transformed(softgl._T(tx, -0.06, tz)))
    return out
PCG_MASS = (0.22, 0.24, 0.29)   # dimmed procedural filler buildings (below the light-clip)

# Distinct masses for neighbouring buildings.
BUILDING_PALETTE = [
    (0.45, 0.55, 0.72), (0.66, 0.46, 0.40), (0.40, 0.60, 0.50),
    (0.62, 0.58, 0.40), (0.52, 0.46, 0.62), (0.40, 0.56, 0.64),
]

HINT_COLORS = {
    "utility_point": WELLC,
    "water_polyline": (0.25, 0.48, 0.68),
    "water_polygon": (0.20, 0.42, 0.66),
    "greenspace_polygon": (0.28, 0.50, 0.34),
    "vegetation_scatter": (0.24, 0.45, 0.28),
    "building_mass": BUILDING_PALETTE[0],
    "fortification_mass": (0.42, 0.43, 0.48),
    "interactive_furniture": (0.58, 0.44, 0.30),
    "struct_shape": render3d.PROP_DEFAULT,
    "vehicle_body": (0.36, 0.48, 0.55),
    "vehicle_ground": (0.36, 0.48, 0.55),
    "vehicle_water": (0.24, 0.52, 0.66),
    "vehicle_air": (0.48, 0.48, 0.62),
    "planting_point": (0.34, 0.56, 0.30),
}


class _BBox:
    def __init__(self):
        self.minx = self.minz = math.inf
        self.maxx = self.maxz = -math.inf
        self.maxy = 0.0

    def add(self, x, z, y=0.0):
        self.minx = min(self.minx, x); self.maxx = max(self.maxx, x)
        self.minz = min(self.minz, z); self.maxz = max(self.maxz, z)
        self.maxy = max(self.maxy, y)


def _rooms_of(node, nodes):
    return [nodes[c] for c in (node.get("children") or []) if c in nodes
            and str(nodes[c].get("kind")) == "room"]


def _foot_m(node):
    """Footprint half-extents in METRES (scales the node's display units to µu->m)."""
    fp = node.get("footprint") or {}
    unit_m = scales.unit_uu(str(node.get("scale"))) * M_PER_UU
    if str(fp.get("shape")) == "disc":
        r = float(fp.get("r") or 0.0) * unit_m
        return r, r
    return float(fp.get("w") or 0.0) / 2 * unit_m, float(fp.get("d") or 0.0) / 2 * unit_m


def _xf(place, pt):
    v = place @ np.array([pt[0], pt[1], pt[2], 1.0])
    return (float(v[0]), float(v[1]), float(v[2]))


def _to_local_m(spec, root_uu, world):
    """Resolve a camera point to root-local METRES.

    Accepts a ``{x,y,z}`` dict or ``"x,y,z"`` string (already root-local metres),
    or a node reference (``id`` / ``node://id`` / ``id#feature``) which is resolved
    to world µu and re-expressed relative to the viewed root.
    """
    rux, ruy, ruz = root_uu
    if isinstance(spec, dict):
        return (float(spec.get("x", 0.0)), float(spec.get("y", 0.0)), float(spec.get("z", 0.0)))
    s = str(spec).strip()
    if "," in s:
        try:
            parts = [float(p) for p in s.split(",")]
            if len(parts) >= 3:
                return (parts[0], parts[1], parts[2])
            if len(parts) == 2:
                return (parts[0], 0.0, parts[1])
        except ValueError:
            pass
    r = worldgraph.resolve_ref(s, world)
    wu = r["world_uu"]
    return ((wu["x"] - rux) * M_PER_UU, (wu["y"] - ruy) * M_PER_UU, (wu["z"] - ruz) * M_PER_UU)


def _resolve_camera(opts, root_uu, world, bb, cx, cz, span):
    """Return (eye, target, fov). A placed camera in ``opts['camera']`` overrides
    the auto bird's-eye: ``eye`` + optional ``look`` (points or node refs),
    ``eye_height`` (added to a placed eye), ``fov``, or a named ``shot`` preset."""
    cam = opts.get("camera") or {}
    if cam.get("eye") is not None:
        ex, ey, ez = _to_local_m(cam["eye"], root_uu, world)
        if cam.get("eye_height") is not None:
            ey += float(cam["eye_height"])
        if cam.get("look") is not None:
            target = _to_local_m(cam["look"], root_uu, world)
        else:
            target = (cx, bb.maxy * 0.4, cz)
        return (ex, ey, ez), target, float(cam.get("fov", opts.get("fov", 50.0)))

    shot = str(cam.get("shot") or opts.get("shot") or "birdseye")
    fov = float(cam.get("fov", opts.get("fov", 42.0)))
    if shot in ("aerial", "top"):
        return ((cx + 0.08 * span, max(span * 1.3, bb.maxy * 2.2) + span * 0.2, cz + 0.08 * span),
                (cx, 0.0, cz), fov)
    if shot == "corner":
        return ((cx + span * 0.92, max(span * 0.5, bb.maxy * 1.5), cz + span * 0.92),
                (cx, bb.maxy * 0.3, cz), fov)
    if shot in ("front", "street"):
        return ((cx, max(2.0, bb.maxy * 0.7), cz + span * 1.05),
                (cx, bb.maxy * 0.45, cz), fov)
    eye_y = max(span * 0.85, bb.maxy * 1.7) + span * 0.15
    return (cx + span * 0.55, eye_y, cz + span * 0.80), (cx, bb.maxy * 0.35, cz), fov


# ---------------------------------------------------------------------------
def render_world3d(world: dict[str, Any], root_id: str, out_path: str | os.PathLike,
                   opts: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    """Render a 3D perspective image of scope ``root_id`` to a PNG.

    ``opts["style"]``:
      * ``"debug"`` / ``"dark"`` — original dark depth-gradient floor
      * ``"product"`` (default) — white unit grid + solid greys (architecture
        delivery look; no floating void, no wireframe-ish hatch floor)
    """
    opts = opts or {}
    style = str(opts.get("style") or "product").lower()
    product = style in ("product", "greyscale", "delivery", "light")
    w = worldgraph.build_world(world)
    nodes = w["nodes"]
    if root_id not in nodes:
        raise ValueError(f"no such node: {root_id!r}")
    root = nodes[root_id]
    scale = str(root.get("scale"))

    # Room -> product leaf uses greyscale mapcog renderer with exterior when
    # available; otherwise dollhouse/act path.
    if str(root.get("kind")) == "room":
        overlay = opts.get("overlay") or []
        oc = opts.get("overlay_camera")
        if product and not overlay and not (oc and oc.get("eye_uu")):
            return _render_room_product(w, root, root_id, out_path, opts)
        if not overlay and not (oc and oc.get("eye_uu")):
            p = root.get("payload") or {}
            return render3d.render_capture(p.get("env") or {}, p.get("entities") or [],
                                           p.get("camera") or {}, out_path, opts=opts)
        # ...but an ACT staged inside the room draws the room as a dollhouse with
        # the act's cast overlaid and the beat's placed camera driving the shot,
        # so interior scenes show acting + camera the same way exterior ones do.
        return _render_room_act(w, root, root_id, overlay, oc, out_path, opts)

    rux, ruy, ruz = root["_world_uu"]["x"], root["_world_uu"]["y"], root["_world_uu"]["z"]
    meshes: list[softgl.Mesh] = []
    labels: list[tuple] = []
    legend: list[tuple] = []   # (label, rgb255, representative world point)
    bb = _BBox()
    floor_specs: list[tuple] = []  # (x0, x1, z0, z1, y) -> filled with grid after eye known

    child_ids = list(root.get("children") or []) + list(root.get("features") or [])
    children = [nodes[c] for c in child_ids if c in nodes]
    floors = [c for c in children if str(c.get("scale")) == "building_level"]
    direct_rooms = _rooms_of(root, nodes)

    if scale == "building_level" or (direct_rooms and not floors):
        mode = "dollhouse"
        floor_list = [(root, _rooms_of(root, nodes), 0.0)]
    elif floors:
        mode = "dollhouse"
        # Sort by true µu height, then explode for readable dollhouse layering.
        raw = sorted(
            ((fl, _rooms_of(fl, nodes), (fl["_world_uu"]["y"] - ruy) * M_PER_UU)
             for fl in floors),
            key=lambda t: t[2],
        )
        multi = len(raw) > 1
        floor_list = [
            (fl, rooms, (i * DOLLHOUSE_EXPLODE_M if multi else fy))
            for i, (fl, rooms, fy) in enumerate(raw)
        ]
    else:
        mode = "block"
        floor_list = []

    if mode == "dollhouse":
        for fl, rooms, fy in floor_list:
            fhw, fhd = _foot_m(fl)
            if fhw and fhd:
                floor_specs.append((-fhw, fhw, -fhd, fhd, fy))
                bb.add(-fhw, -fhd); bb.add(fhw, fhd, fy + 2.2)
            if fl is not root:
                # level tag on the west edge of this storey slab
                labels.append(((-fhw + 0.5, fy + 0.45, 0.0),
                               str(fl.get("label") or fl["id"]), "wall"))
            for room in rooms:
                _place_room(meshes, labels, legend, room, rux, ruz, fy, bb,
                            product=product)
    else:
        fhw, fhd = _foot_m(root)
        if fhw and fhd:
            floor_specs.append((-fhw, fhw, -fhd, fhd, 0.0))
            # Never seed the camera bbox from a huge empty municipal plate
            # (e.g. 400 m declared grid with three buildings on a 90 m strip) —
            # content from _add_block frames the shot. Seed only as fallback.
            if not product and not children:
                bb.add(-fhw, -fhd); bb.add(fhw, fhd)
        # Product block view = solid grey massing on white unit grid (not
        # open dollhouse interiors that read as a wireframe hatch from above).
        # Debug / act overlays can still request built interiors.
        if product and opts.get("built") is None:
            built = False
        else:
            built = bool(opts.get("built", True))
        if opts.get("overlay") and opts.get("built") is None:
            built = False
        _add_block(meshes, labels, legend, root, children, w, nodes, bb,
                   rux, ruy, ruz, floor_specs, built=built,
                   product=product)
        # Fallback if the block had no drawable children
        if bb.minx == math.inf and fhw and fhd:
            bb.add(-fhw, -fhd); bb.add(fhw, fhd)

    # --- act overlay: named dynamic items placed anywhere on the map --------
    overlay = opts.get("overlay") or []
    if overlay:
        _add_overlay(meshes, labels, legend, overlay, (rux, ruy, ruz), bb)

    if bb.minx == math.inf:
        bb.add(-2, -2); bb.add(2, 2, 2)

    # --- camera: a placed camera (opts['camera']) or a fitted bird's-eye -----
    cx, cz = (bb.minx + bb.maxx) / 2, (bb.minz + bb.maxz) / 2
    span = max(bb.maxx - bb.minx, bb.maxz - bb.minz, 4.0)
    W = int(opts.get("width", 960))
    H = int(opts.get("height", 600))
    far = span * 10 + 120
    eye, target, fov = _resolve_camera(opts, (rux, ruy, ruz), w, bb, cx, cz, span)
    oc = opts.get("overlay_camera")
    if oc and oc.get("eye_uu") and not opts.get("force_shot"):
        eye, target, fov = _overlay_camera(
            oc, (rux, ruy, ruz), fov, bb=bb, span=span)

    # Floor: product = solid white unit grid; debug = dark depth-gradient.
    floor_meshes: list[softgl.Mesh] = []
    if opts.get("ground", True):
        ext = float(opts.get("ground_extend", 1.6 if product else 3.0))
        pad = max(span * (0.45 if product else ext), 16.0 if product else 40.0)
        if product:
            # One continuous white measurement plane under the whole scene —
            # no floating islands, no dark wireframe hatch.
            floor_meshes.extend(_product_floor_meshes(
                bb.minx - pad, bb.maxx + pad,
                bb.minz - pad, bb.maxz + pad, 0.0,
                cell=render3d._nice(span / 10)))
        else:
            g = max(span * ext, 40.0)
            floor_meshes.extend(_earth_meshes(eye, cx, cz, g))
            for (x0, x1, z0, z1, y) in floor_specs:
                floor_meshes.extend(
                    render3d.floor_grid_meshes(x0, x1, z0, z1, y, eye))
    elif not product:
        for (x0, x1, z0, z1, y) in floor_specs:
            floor_meshes.extend(
                render3d.floor_grid_meshes(x0, x1, z0, z1, y, eye))
    else:
        for (x0, x1, z0, z1, y) in floor_specs:
            floor_meshes.extend(
                _product_floor_meshes(x0, x1, z0, z1, y))

    lights = PRODUCT_LIGHTS if product else render3d.ROOM_LIGHTS
    bg = PRODUCT_BG if product else BG
    # Optional global sun/sky from the persisted native construct metadata.
    sky = opts.get("sky")
    if sky is None and isinstance(opts.get("world_meta"), dict):
        sky = (opts.get("world_meta") or {}).get("sky")
    if isinstance(sky, dict) and sky.get("sun_elevation_deg") is not None:
        lights = _lights_from_sky(sky, product=product)
        st = str(sky.get("sky_type") or "")
        if st == "night" and not product:
            bg = (0.04, 0.05, 0.08)
        elif st in ("dusk", "dawn", "twilight") and not product:
            bg = (0.55, 0.48, 0.42)
    # Product: floor first, then solid masses so greys sit on the white grid.
    result = softgl.render(floor_meshes + meshes, eye, target, width=W, height=H,
                           fov_y=fov, far=far, lights=lights, bg=bg)
    img = Image.fromarray(result.rgb, "RGB")
    render3d._draw_labels(img, result.project, labels, W, H)

    if opts.get("legend", True) and not product:
        # Product architecture view is greyscale massing — skip multicolour key.
        rows: list[tuple] = []
        seen: set = set()
        for label, col, rep in legend:
            _, _, depth, vis = result.project(rep)
            if vis and math.isfinite(depth) and label not in seen:
                seen.add(label)
                rows.append((label, col))
        if rows:
            render3d._draw_legend(img, rows, W, H)
    _title(img, f"{root.get('label') or root_id}  ·  {scale} (3D {mode})",
           product=product)

    abs_path = os.path.abspath(os.fspath(out_path))
    os.makedirs(os.path.dirname(abs_path) or ".", exist_ok=True)
    img.save(abs_path)
    return {"path": abs_path, "width": W, "height": H, "scale": scale, "mode": mode}


# ---------------------------------------------------------------------------
def _render_room_act(w, root, root_id, overlay, oc, out_path, opts):
    """Render one room as a dollhouse with an act overlay + placed beat camera.

    The room is placed at the origin (walls + openings + furniture from the same
    builder used at building zoom), the act's resolved items (people/objects/
    cameras/routes) are drawn on top from their world µu, and the beat camera
    drives the shot. Same visual language as the exterior overlay path.
    """
    ro = root["_world_uu"]
    root_uu = (ro["x"], ro["y"], ro["z"])
    meshes: list[softgl.Mesh] = []
    labels: list[tuple] = []
    legend: list[tuple] = []
    bb = _BBox()
    # When an act is staged, hide static payload cast so only the beat's
    # people/props own the labels (avoids Nova/Kenji colliding with Ann).
    _place_room(meshes, labels, legend, root, root_uu[0], root_uu[2], 0.0, bb,
                with_cast=not bool(overlay), with_struct_legend=True)
    if overlay:
        _add_overlay(meshes, labels, legend, overlay, root_uu, bb)
    if bb.minx == math.inf:
        bb.add(-2, -2); bb.add(2, 2, 2)

    cx, cz = (bb.minx + bb.maxx) / 2, (bb.minz + bb.maxz) / 2
    span = max(bb.maxx - bb.minx, bb.maxz - bb.minz, 4.0)
    W = int(opts.get("width", 960))
    H = int(opts.get("height", 600))
    far = span * 10 + 120
    eye, target, fov = _resolve_camera(opts, root_uu, w, bb, cx, cz, span)
    if oc and oc.get("eye_uu") and not opts.get("force_shot"):
        eye, target, fov = _overlay_camera(oc, root_uu, fov, bb=bb, span=span)

    style = str(opts.get("style") or "product").lower()
    product = style in ("product", "greyscale", "delivery", "light")
    if product:
        pad = max(span * 0.5, 4.0)
        floor_meshes = _product_floor_meshes(
            bb.minx - pad, bb.maxx + pad, bb.minz - pad, bb.maxz + pad, 0.0)
        lights, bg = PRODUCT_LIGHTS, PRODUCT_BG
    else:
        floor_meshes = list(render3d.floor_grid_meshes(bb.minx, bb.maxx,
                                                       bb.minz, bb.maxz, 0.0, eye))
        if opts.get("ground", True):
            g = max(span * float(opts.get("ground_extend", 3.0)), 40.0)
            floor_meshes = _earth_meshes(eye, cx, cz, g) + floor_meshes
        lights, bg = render3d.ROOM_LIGHTS, BG
    result = softgl.render(list(floor_meshes) + meshes, eye, target, width=W, height=H,
                           fov_y=fov, far=far, lights=lights, bg=bg)
    img = Image.fromarray(result.rgb, "RGB")
    render3d._draw_labels(img, result.project, labels, W, H)
    if opts.get("legend", True) and not product:
        rows: list[tuple] = []
        seen: set = set()
        for label, col, rep in legend:
            _, _, depth, vis = result.project(rep)
            if vis and math.isfinite(depth) and label not in seen:
                seen.add(label)
                rows.append((label, col))
        if rows:
            render3d._draw_legend(img, rows, W, H)
    cam_tag = " · cam" if (oc and oc.get("eye_uu")) else ""
    _title(img, f"{root.get('label') or root_id}  ·  room (3D act{cam_tag})",
           product=product)

    abs_path = os.path.abspath(os.fspath(out_path))
    os.makedirs(os.path.dirname(abs_path) or ".", exist_ok=True)
    img.save(abs_path)
    return {"path": abs_path, "width": W, "height": H, "scale": "room",
            "mode": "act"}


# ---------------------------------------------------------------------------
def _place_room(meshes, labels, legend, room, rux, ruz, fy, bb,
                with_name=True, with_cast=True, with_struct_legend=True,
                product: bool = False):
    """Build one room (walls + openings + furniture + mannequins) in the building."""
    rcx = (room["_world_uu"]["x"] - rux) * M_PER_UU
    rcz = (room["_world_uu"]["z"] - ruz) * M_PER_UU
    yaw = -((room.get("_world_rot", 0)) % 4) * (math.pi / 2)
    payload = room.get("payload") or {}
    env = payload.get("env") or {}
    # At municipal zoom, drop static payload cast so act overlays own the labels.
    ents = (payload.get("entities") or []) if with_cast else []
    solve = geometry.solve_frame(env, ents, payload.get("camera") or {})
    place = softgl._T(rcx, fy, rcz) @ softgl._Ry(yaw)

    rmeshes, _rlabels, _ = render3d.build_room_meshes(env, ents, solve, place=place,
                                                      wall_h=DOLLHOUSE_WALL_H)
    if product:
        # Greyscale the dollhouse so product zooms stay solid greys, not rainbow.
        rmeshes = [_greyscale_mesh(m, 0.48) for m in rmeshes]
    meshes.extend(rmeshes)

    # Labels at building scale stay sparse: the room name + each cast member.
    # (Per-wall labels belong in the close-up; furniture lives in the color key.)
    if with_name:
        labels.append((_xf(place, (0, DOLLHOUSE_WALL_H * 0.5, 0)),
                       str(room.get("label") or room["id"]), "name"))

    for e in (solve.get("entities") or []):
        is_prop = e.get("kind") == "prop"
        col = (PRODUCT_MASS if product else render3d._hex_rgb(
            e.get("color"), render3d.PROP_DEFAULT if is_prop else render3d.CAST_DEFAULT))
        p = e.get("world_pos") or {"x": 0, "z": 0}
        if with_cast and not is_prop:
            labels.append((_xf(place, (p["x"], 1.95, p["z"])),
                           str(e.get("label") or e.get("id")), "name"))
        if (with_cast or is_prop) and not product:
            legend.append((str(e.get("label") or e.get("id")), render3d._rgb255(col),
                           _xf(place, (p["x"], 1.4, p["z"]))))
    if with_struct_legend and not product:
        for s in (env.get("structures") or []):
            p = s.get("pos") or {"x": 0, "z": 0}
            col = render3d._hex_rgb(
                s.get("color"), _vocab_color(s.get("kind_id"), (0.23, 0.30, 0.43)))
            legend.append((str(s.get("label") or s.get("id")), render3d._rgb255(col),
                           _xf(place, (p["x"], 0.6, p["z"]))))

    ext = geometry.grid_extent(env)
    gw, gd = ext["width"], ext["depth"]
    bb.add(rcx - gw / 2, rcz - gd / 2)
    bb.add(rcx + gw / 2, rcz + gd / 2, fy + 2.0)


def _greyscale_mesh(mesh: softgl.Mesh, target: float = 0.48) -> softgl.Mesh:
    """Map a mesh's flat color to a solid product grey (keep mild luminance)."""
    try:
        col = getattr(mesh, "color", None)
        if not col or len(col) < 3:
            return softgl.Mesh(mesh.verts, mesh.faces, (target, target, target))
        lum = 0.299 * float(col[0]) + 0.587 * float(col[1]) + 0.114 * float(col[2])
        g = max(0.28, min(0.72, target * (0.75 + 0.5 * lum)))
        return softgl.Mesh(mesh.verts, mesh.faces, (g, g, g))
    except Exception:
        return mesh


def _uu_to_local(pt_uu, root_uu):
    """world µu {x,y,z} -> view-root-local metres (x, y, z)."""
    return ((pt_uu["x"] - root_uu[0]) * M_PER_UU,
            (pt_uu["y"] - root_uu[1]) * M_PER_UU,
            (pt_uu["z"] - root_uu[2]) * M_PER_UU)


def _overlay_camera(oc, root_uu, fallback_fov, *, bb=None, span: float = 0.0):
    """Resolve an act beat's camera (world µu) to (eye, target, fov) in root-local m.

    Low eye-level cameras over a large outdoor span fill the frame with ground
    and make subjects unreadable — when that would happen we reframe to an
    elevated three-quarter that still looks toward the original subject.

    ``oc["strict"]`` (camera-view mode) keeps the authored lens: no salvage
    reframe, so validation can show the actual camera POV.
    """
    ex, ey, ez = _uu_to_local(oc["eye_uu"], root_uu)
    if oc.get("eye_height") is not None:
        ey += float(oc["eye_height"])
    if oc.get("look_uu"):
        target = _uu_to_local(oc["look_uu"], root_uu)
    else:
        target = (ex, max(0.0, ey - 1.0), ez - max(2.0, span * 0.15 if span else 2.0))
    # Prefer looking at torso height if look is still on the floor plane
    if target[1] < 0.4:
        target = (target[0], 1.4, target[2])
    fov = float(oc.get("fov") or fallback_fov or 50.0)

    maxy = float(bb.maxy) if bb is not None else 2.0
    strict = bool(oc.get("strict"))
    # Salvage unreadable ground-level outdoor shots (storyboard readability).
    # Skipped in strict camera-view mode — those frames must show the lens.
    if (not strict) and span and span > 18.0 and ey < max(3.5, span * 0.10):
        lx, _ly, lz = target
        dx, dz = ex - lx, ez - lz
        dist = math.hypot(dx, dz) or 1.0
        pull = max(dist * 1.15, min(span * 0.55, dist + span * 0.25))
        scale = pull / dist
        ex = lx + dx * scale
        ez = lz + dz * scale
        ey = max(ey, span * 0.32, maxy * 1.35 + 2.5)
        target = (lx, max(maxy * 0.35, 0.8), lz)
        fov = min(fov, 48.0)
    return (ex, ey, ez), target, fov


def _ribbon(meshes, ax, az, bx, bz, y, width, color):
    """A flat ground segment from (ax,az) to (bx,bz) — routes and aim lines."""
    dx, dz = bx - ax, bz - az
    length = math.hypot(dx, dz)
    if length < 1e-6:
        return 0.0
    mid = softgl._T((ax + bx) / 2, y, (az + bz) / 2)
    meshes.append(softgl.box(length, 0.05, width, color)
                  .transformed(mid @ softgl._Ry(math.atan2(-dz, dx))))
    return length


def _vocab_metadata(kind_id: str) -> dict[str, Any]:
    """Renderer-facing world-vocab metadata. Never raises."""
    tail = kind_id.split(".")[-1]
    try:
        from .world_vocab import WorldTaxonomyRegistry
        reg = WorldTaxonomyRegistry.core()
        spec = reg.get_spec(kind_id)
        render = reg.effective(spec, "render") or {}
        hint = reg.effective(spec, "rendering_hint") or ""
        return {"preset": str(render.get("preset") or tail),
                "rendering_hint": str(hint)}
    except Exception:
        return {"preset": tail, "rendering_hint": ""}


def _vocab_preset(kind_id: str) -> str:
    """Preset name for a world-vocab kind: the registry's render.preset if
    set, else the kind's tail (prop.table -> 'table'). Never raises — an
    unknown kind_id just yields a name OBJECT_PRESETS won't have."""
    return _vocab_metadata(kind_id)["preset"]


def _vocab_color(kind_id: Any, fallback):
    if not kind_id:
        return fallback
    hint = _vocab_metadata(str(kind_id)).get("rendering_hint") or ""
    return HINT_COLORS.get(hint, fallback)


def _add_overlay(meshes, labels, legend, items, root_uu, bb):
    """Draw resolved act items (person / camera / object / route) on the map.

    Items are colored + labelled by name so an agent can read the scene back.
    Everything is placed from the item's exact world µu, re-expressed relative to
    the viewed root — so the SAME overlay renders at any zoom.
    """
    for it in items:
        kind = str(it.get("kind") or "object")
        name = str(it.get("name") or it.get("id") or "")
        if kind == "route":
            pts = [_uu_to_local(p, root_uu) for p in (it.get("points_uu") or [])]
            total = 0.0
            for (ax, _ay, az), (bx, _by, bz) in zip(pts, pts[1:]):
                total += _ribbon(meshes, ax, az, bx, bz, 0.07, 0.5, OVERLAY_ROUTEC)
                bb.add(ax, az); bb.add(bx, bz)
            if pts:
                mx, _my, mz = pts[len(pts) // 2]
                tag = f"{name}  ({total:.1f} m)" if total else name
                labels.append(((mx, 0.6, mz), tag, "name"))
                legend.append((name, render3d._rgb255(OVERLAY_ROUTEC), (mx, 0.6, mz)))
            continue

        wp = it.get("world_uu")
        if not wp:
            continue
        x, y, z = _uu_to_local(wp, root_uu)

        if kind == "person":
            col = render3d._hex_rgb(assets.ACTOR_COLORS.get(str(it.get("color")),
                                                            it.get("color")),
                                    render3d.CAST_DEFAULT)
            h = assets.ACTOR_HEIGHT_M.get(str(it.get("size")), 1.74)
            facing = it.get("facing_vec") or {}
            if not facing and it.get("look_uu"):
                lx, _ly, lz = _uu_to_local(it["look_uu"], root_uu)
                dx, dz = lx - x, lz - z
                mag = math.hypot(dx, dz) or 1.0
                facing = {"x": dx / mag, "z": dz / mag}
            solved = {
                "world_pos": {"x": x, "z": z},
                "base_y": y,
                "posture": it.get("posture") or "standing",
                "world_facing": facing or {"x": 0.0, "z": 1.0},
                "size": {"h": h},
                "gait_phase": it.get("gait_phase"),
            }
            fig_meshes, head_top = figures.build_cast_figure(solved, col)
            meshes.extend(fig_meshes)
            labels.append(((x, y + h + 0.15, z), name, "name"))
            legend.append((name, render3d._rgb255(col), (x, y + h * 0.6, z)))
            bb.add(x, z, head_top)
        elif kind == "camera":
            meshes.append(softgl.box(0.34, 0.26, 0.5, OVERLAY_CAMC)
                          .transformed(softgl._T(x, y, z)))
            look = it.get("look_uu")
            if look:
                lx, _ly, lz = _uu_to_local(look, root_uu)
                # short aim line toward the subject
                dx, dz = lx - x, lz - z
                d = math.hypot(dx, dz) or 1.0
                _ribbon(meshes, x, z, x + dx / d * 1.6, z + dz / d * 1.6, y, 0.12,
                        OVERLAY_CAMC)
            labels.append(((x, y + 0.5, z), name, "name"))
            legend.append((name, render3d._rgb255(OVERLAY_CAMC), (x, y + 0.3, z)))
            bb.add(x, z, y + 0.6)
        else:  # object
            preset = assets.OBJECT_PRESETS.get(str(it.get("preset")))
            if preset is None and it.get("kind_id"):
                # world-vocab dispatch: the registry's render metadata is
                # the primary source; explicit preset above still wins
                preset = assets.OBJECT_PRESETS.get(
                    _vocab_preset(str(it["kind_id"])))
            if preset:
                sz = preset["size"]
                default_col = _vocab_color(it.get("kind_id"),
                                           render3d._hex_rgb(
                                               preset["color"],
                                               render3d.PROP_DEFAULT))
                col = render3d._hex_rgb(it.get("color"), default_col)
                mesh, yoff = render3d._shape_geom(preset["shape"], sz["w"], sz["h"],
                                                  sz["d"], col)
            else:
                col = render3d._hex_rgb(
                    it.get("color"),
                    _vocab_color(it.get("kind_id"), render3d.PROP_DEFAULT))
                mesh, yoff = render3d._shape_geom("box", 0.6, 0.6, 0.6, col)
            meshes.append(mesh.transformed(softgl._T(x, y + yoff, z)))
            labels.append(((x, y + yoff * 2 + 0.3, z), name, "name"))
            legend.append((name, render3d._rgb255(col), (x, y + yoff, z)))
            bb.add(x, z, y + yoff * 2)


def _render_room_product(w, root, root_id, out_path, opts):
    """Room close-up in product style: greyscale interior + exterior neighbors.

    Never floats in a void — ground continues past the walls and sibling
    buildings from the construct are drawn as dim solid greys outside.
    """
    # The room renderer is intentionally the packaged leaf renderer.  The
    # former optional source-repository renderer is not consulted at runtime.
    payload = root.get("payload") or {}
    W = int(opts.get("width", 960))
    H = int(opts.get("height", 600))
    local_opts = dict(opts)
    local_opts.update({"width": W, "height": H})
    return render3d.render_capture(
        payload.get("env") or {},
        payload.get("entities") or [],
        payload.get("camera") or {"mode": "global", "facing": "above"},
        out_path,
        opts=local_opts,
    )


def _room_exterior_context(w, root, root_id):
    """Sibling buildings + fillers around a room, in room-local metres.

    Always returns a positive ``ground_extend`` so the white grid continues
    past the walls — rooms never sit in a black void.
    """
    ro = root.get("_world_uu") or {"x": 0, "y": 0, "z": 0}
    nodes = w.get("nodes") or {}
    # Parent map of every node so we can skip the room's own building.
    parent_of: dict[str, str] = {}
    for nid, n in nodes.items():
        for c in list(n.get("children") or []) + list(n.get("features") or []):
            parent_of[str(c)] = str(nid)

    def _asset_ancestor(nid: str) -> str:
        cur = str(nid)
        seen: set[str] = set()
        while cur in parent_of and cur not in seen:
            seen.add(cur)
            p = parent_of[cur]
            if str((nodes.get(p) or {}).get("scale")) == "provenance":
                return cur  # cur is a floorplan under the block
            if str((nodes.get(p) or {}).get("scale")) == "floorplan":
                return p
            cur = p
        return cur

    own_asset = _asset_ancestor(root_id)
    neighbors: list[dict[str, Any]] = []
    for nid, n in nodes.items():
        if nid == root_id or nid == own_asset:
            continue
        scale = str(n.get("scale") or "")
        is_building = scale == "floorplan" or bool(n.get("pcg"))
        if not is_building:
            continue
        # skip rooms / levels nested under other buildings — mass the floorplan
        so = n.get("_world_uu") or {}
        dx = (float(so.get("x", 0)) - float(ro.get("x", 0))) * M_PER_UU
        dz = (float(so.get("z", 0)) - float(ro.get("z", 0))) * M_PER_UU
        dist = math.hypot(dx, dz)
        if dist < 0.5 or dist > 90.0:
            continue
        fp = n.get("footprint") or {}
        hw = float(fp.get("w") or 8)
        hd = float(fp.get("d") or 8)
        floors = int((n.get("meta") or {}).get("floors") or n.get("floors") or 1)
        h = float(n.get("height_m") or max(1, floors) * FLOOR_HEIGHT_M)
        # Keep masses readable at room zoom (not skyscraper silhouettes).
        h = min(h, 14.0)
        neighbors.append({
            "dx": round(dx, 2), "dz": round(dz, 2),
            "w": hw, "d": hd, "h": h,
            "label": (str(n.get("label") or "") if not n.get("pcg") else ""),
            "shape": "box",
        })
    neighbors.sort(key=lambda n: n["dx"] ** 2 + n["dz"] ** 2)
    neighbors = neighbors[:10]
    # Always extend ground past walls so the room never floats.
    ground_extend = 10.0
    if neighbors:
        near = math.hypot(neighbors[0]["dx"], neighbors[0]["dz"])
        ground_extend = max(10.0, min(45.0, near + 12.0))
    exterior = str((root.get("meta") or {}).get("setting") or "street")
    return neighbors, ground_extend, exterior


def _add_block(meshes, labels, legend, root, children, w, nodes, bb,
               rux, ruy, ruz, floor_specs, built=True, product=False):
    """Municipal view: buildings whose interiors EXIST render as real
    dollhouses in place (their floors + rooms, from the same graph frame);
    buildings without interiors stay extruded massing. Streets as ribbons,
    features as markers — one constructed map, not floating boxes."""
    centers: dict[str, tuple[float, float]] = {root["id"]: (0.0, 0.0)}
    palette_i = 0
    road_c = PRODUCT_ROAD if product else ROADC
    mass_pcg = PRODUCT_MASS_DIM if product else PCG_MASS
    mass_palette = (
        [PRODUCT_MASS, (0.38, 0.40, 0.44), (0.48, 0.50, 0.54),
         (0.35, 0.37, 0.41), (0.45, 0.46, 0.50)]
        if product else BUILDING_PALETTE
    )

    # PCG street grid: ground ribbons along the city's street centerlines,
    # clipped to the viewed footprint — the "roads around the area".
    st = root.get("streets") or {}
    if st:
        fhw, fhd = _foot_m(root)
        sw = float(st.get("width") or 8)
        for xc in (st.get("xs") or []):
            if abs(float(xc)) <= fhw + sw:
                meshes.append(softgl.box(sw, 0.04, 2 * fhd, road_c)
                              .transformed(softgl._T(float(xc), 0.03, 0.0)))
        for zc in (st.get("zs") or []):
            if abs(float(zc)) <= fhd + sw:
                meshes.append(softgl.box(2 * fhw, 0.04, sw, road_c)
                              .transformed(softgl._T(0.0, 0.03, float(zc))))

    for c in children:
        cx = (c["_world_uu"]["x"] - rux) * M_PER_UU
        cz = (c["_world_uu"]["z"] - ruz) * M_PER_UU
        centers[c["id"]] = (cx, cz)
        kind = str(c.get("kind"))
        label = str(c.get("label") or c["id"])
        if c.get("pcg"):
            # procedural filler: dimmed, unlabeled massing (density, not focus)
            hw, hd = _foot_m(c)
            if not (hw and hd):
                hw = hd = 3.0
            height = float(c.get("height_m")
                           or max(1, int(c.get("floors") or 1)) * FLOOR_HEIGHT_M)
            meshes.append(softgl.box(hw * 2, height, hd * 2, mass_pcg)
                          .transformed(softgl._T(cx, height / 2, cz)))
            bb.add(cx - hw, cz - hd); bb.add(cx + hw, cz + hd, height)
            continue
        if kind == "feature":
            col = (PRODUCT_MASS if product
                   else _vocab_color(c.get("kind_id"), WELLC))
            meshes.append(softgl.cylinder(0.8, 1.6, col).transformed(softgl._T(cx, 0.8, cz)))
            labels.append(((cx, 0.8, cz), label, "name"))
            legend.append((label, render3d._rgb255(col), (cx, 2.0, cz)))
            bb.add(cx, cz, 1.6)
            continue
        floors = [nodes[k] for k in (c.get("children") or [])
                  if k in nodes and str(nodes[k].get("scale")) == "building_level"]
        direct_rooms = _rooms_of(c, nodes)
        floor_list = [(fl, _rooms_of(fl, nodes),
                       (fl["_world_uu"]["y"] - ruy) * M_PER_UU)
                      for fl in floors]
        if direct_rooms and not floors:
            floor_list = [(c, direct_rooms,
                           (c["_world_uu"]["y"] - ruy) * M_PER_UU)]
        has_interior = any(rooms for _, rooms, _ in floor_list)
        if built and has_interior:
            # full built dollhouse at its true position in the parent map
            raw_floors = sorted(floor_list, key=lambda t: t[2])
            multi = len(raw_floors) > 1
            for i, (fl, rooms, fy_real) in enumerate(raw_floors):
                fy = i * DOLLHOUSE_EXPLODE_M if multi else fy_real
                fhw, fhd = _foot_m(fl)
                if not (fhw and fhd):
                    fhw, fhd = _foot_m(c)
                if fhw and fhd:
                    floor_specs.append((cx - fhw, cx + fhw,
                                        cz - fhd, cz + fhd, fy))
                    bb.add(cx - fhw, cz - fhd)
                    bb.add(cx + fhw, cz + fhd, fy + 2.2)
                for room in rooms:
                    # at map zoom the BUILDING is the labeled target; skip
                    # static cast so act overlays stay unambiguous
                    _place_room(meshes, labels, legend, room, rux, ruz, fy,
                                bb, with_name=False, with_cast=False,
                                with_struct_legend=False, product=product)
            # building tag centered in the built volume
            top = (max((i * DOLLHOUSE_EXPLODE_M if multi else fy)
                       for i, (_, _, fy) in enumerate(raw_floors))
                   + DOLLHOUSE_WALL_H if raw_floors else 3.0)
            labels.append(((cx, top / 2 + 0.6, cz), label, "name"))
            continue
        hw, hd = _foot_m(c)
        if not (hw and hd):
            hw = hd = 3.0
        nfloors = len(floors)
        meta_floors = int((c.get("meta") or {}).get("floors") or c.get("floors") or 0)
        if nfloors:
            height = max(1, nfloors) * FLOOR_HEIGHT_M
        elif meta_floors:
            height = max(1, meta_floors) * FLOOR_HEIGHT_M
        else:
            # Single-storey massing when interior levels aren't enumerated
            height = float(c.get("height_m") or 6.0)
        # Product: keep masses chunky enough to read at municipal zoom
        if product:
            height = max(height, 5.0)
        col = (mass_palette[palette_i % len(mass_palette)] if product
               else _vocab_color(c.get("kind_id"),
                                 BUILDING_PALETTE[palette_i % len(BUILDING_PALETTE)]))
        palette_i += 1
        meshes.append(softgl.box(hw * 2, height, hd * 2, col).transformed(softgl._T(cx, height / 2, cz)))
        labels.append(((cx, height / 2, cz), label, "name"))   # centered in the mass
        if not product:
            legend.append((label, render3d._rgb255(col), (cx, height / 2, cz)))
        bb.add(cx - hw, cz - hd); bb.add(cx + hw, cz + hd, height)
    for e in (w.get("edges") or []):
        if str(e.get("rel")) not in ("road", "portal"):
            continue
        a = worldgraph._ref_node_id(e.get("from"), nodes)
        b = worldgraph._ref_node_id(e.get("to"), nodes)
        if a in centers and b in centers:
            ax, az = centers[a]; bx, bz = centers[b]
            dx, dz = bx - ax, bz - az
            length = math.hypot(dx, dz)
            if length < 1e-6:
                continue
            mid = softgl._T((ax + bx) / 2, 0.06, (az + bz) / 2)
            meshes.append(softgl.box(length, 0.08, 1.6, road_c)
                          .transformed(mid @ softgl._Ry(math.atan2(-dz, dx))))


def _title(img, text, *, product: bool = False):
    d = ImageDraw.Draw(img)
    if product:
        d.text((10, 8), text, font=render3d._font(16), fill=(40, 44, 50),
               stroke_width=2, stroke_fill=(255, 255, 255))
    else:
        d.text((10, 8), text, font=render3d._font(16), fill=(245, 248, 252),
               stroke_width=2, stroke_fill=(10, 13, 18))


__all__ = ["render_world3d"]
