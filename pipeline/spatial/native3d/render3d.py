# Factored from MapCog.ai directional_engine at commit
# 1d0424f530db229c817ce5950206a3a00fe822fe; kept deterministic and in-process.
"""3D camera-POV renderer.

Ports the semantics of ``directional-renderer.js`` ``renderCapture`` (the
three.js + Puppeteer path) onto the pure-Python :mod:`softgl` software
rasterizer. Builds the room (floor, tinted walls, opening signatures, floor
compass), structures as their logical solids, and cast as posture-posed capsules
with explicit facing cues (nose cone, face plate, floor arrow) driven by the
engine-solved ``world_facing`` vector — then renders it from the solved camera
POV and overlays name / wall / compass labels.

Output is a real perspective 3D render: the spatial conditioning image. No GPU,
no browser, no OpenGL.
"""

from __future__ import annotations

import math
import os
import re
from typing import Any, Optional

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from . import figures
from . import geometry as eng
from . import softgl

# --- palette (hex -> rgb 0..1) ---------------------------------------------
def _hex_rgb(hx: Any, fallback: tuple[float, float, float]) -> tuple[float, float, float]:
    if not isinstance(hx, str):
        if isinstance(hx, int):
            return ((hx >> 16 & 255) / 255, (hx >> 8 & 255) / 255, (hx & 255) / 255)
        return fallback
    s = hx.strip().lstrip("#")
    if len(s) != 6:
        return fallback
    try:
        v = int(s, 16)
    except ValueError:
        return fallback
    return ((v >> 16 & 255) / 255, (v >> 8 & 255) / 255, (v & 255) / 255)


BG = (14, 17, 22)
FLOOR = _hex_rgb("1b2230", (0.1, 0.13, 0.19))
WALL_TINT = {
    "north": _hex_rgb("2c4a72", (0.17, 0.29, 0.45)),
    "south": _hex_rgb("6a3a30", (0.41, 0.23, 0.19)),
    "east": _hex_rgb("2c6048", (0.17, 0.38, 0.28)),
    "west": _hex_rgb("60542c", (0.38, 0.33, 0.17)),
}
DOOR = _hex_rgb("141a24", (0.08, 0.1, 0.14))
WINDOW = _hex_rgb("9fb4d8", (0.62, 0.7, 0.85))
WHITE = (1.0, 1.0, 1.0)
FACE_PLATE = _hex_rgb("f2f5fa", (0.95, 0.96, 0.98))
CAST_DEFAULT = _hex_rgb("e0654f", (0.88, 0.4, 0.31))
PROP_DEFAULT = _hex_rgb("5fbf8f", (0.37, 0.75, 0.56))

WALL_HGT = 2.4


def _Rx(theta: float) -> np.ndarray:
    c, s = math.cos(theta), math.sin(theta)
    return np.array([[1, 0, 0, 0], [0, c, -s, 0], [0, s, c, 0], [0, 0, 0, 1]], float)


def _disk(radius: float, color, segments: int = 20) -> softgl.Mesh:
    """Flat disc in the XY plane (normal +Z), centered at origin."""
    ang = np.linspace(0, 2 * np.pi, segments, endpoint=False)
    ring = np.c_[np.cos(ang) * radius, np.sin(ang) * radius, np.zeros(segments)]
    verts = np.vstack([[[0, 0, 0]], ring])
    faces = [[0, i + 1, (i + 1) % segments + 1] for i in range(segments)]
    return softgl.Mesh(verts, np.array(faces), color)


def _shape_geom(shape: str, w: float, h: float, d: float, color) -> tuple[softgl.Mesh, float]:
    """Return (mesh-centered-at-origin, y_offset) for a logical shape token.

    Extended solids for taxonomy-driven geometry (see :mod:`geom_profile`):
    ``slab`` / ``flat`` / ``mat`` sit almost flush with the floor; ``shelf`` /
    ``counter`` / ``alcove`` are thin architectural masses.
    """
    s = str(shape or "box").lower()
    mind = min(w, d)
    if s in ("cylinder", "pillar"):
        return softgl.cylinder(mind / 2, h, color), h / 2
    if s == "sphere":
        return softgl.sphere(mind / 2, color), mind / 2
    if s == "cone":
        return softgl.cone(mind / 2, h, color), h / 2
    if s == "low_box":
        hh = max(0.12, min(h, 0.55))
        return softgl.box(w, hh, d, color), hh / 2
    if s in ("slab", "flat", "mat", "path", "road"):
        # Barely-seen ground layer (paths, fields, water, rugs)
        hh = max(0.02, min(float(h or 0.04), 0.08))
        return softgl.box(w, hh, d, color), hh / 2 + 0.01
    if s == "shelf":
        # Tall, thin bookcase / wall shelf
        dd = min(d, 0.35)
        hh = max(h, 1.2)
        return softgl.box(w, hh, dd, color), hh / 2
    if s == "counter":
        hh = max(0.85, min(h, 1.1))
        dd = min(d, 0.7)
        return softgl.box(max(w, 1.2), hh, dd, color), hh / 2
    if s == "alcove":
        # Wall niche: shorter depth, room height
        dd = min(d, 0.75)
        hh = max(h, 1.6)
        return softgl.box(max(w, 0.9), hh, dd, color), hh / 2
    return softgl.box(w, h, d, color), h / 2


CEILING = _hex_rgb("3a3f4a", (0.23, 0.25, 0.29))

# A balanced interior light rig: higher ambient + fill from BOTH sides so every
# wall reads (the softgl default grazes the east/-x wall, leaving it near-black).
ROOM_LIGHTS = softgl.Lights(
    ambient=0.72,
    directional=[
        ((3, 8, 4), (1.0, 1.0, 1.0), 0.55),
        ((-4, 7, 3), (0.95, 0.97, 1.0), 0.5),   # fill the east-facing (-x) wall
        ((-3, 6, -4), (0.85, 0.9, 1.0), 0.4),
        ((0, 4, -6), (1.0, 1.0, 1.0), 0.25),
    ],
)


def _wall_panels(length: float, height: float, openings):
    """Split a wall into solid panels that leave real GAPS for openings.

    Returns ``(u_center, u_len, y_center, y_height, is_pane)`` panels along the
    wall's 1D axis (u in -length/2..length/2): doors become full-height gaps you
    can walk through; windows leave a hole with a sill below, a lintel above, and
    a translucent-looking pane (``is_pane``) across the gap.
    """
    half = length / 2
    door_w, win_w = 1.1, 1.0
    sill, head = height * 0.34, height * 0.80
    spans = []
    for op in (openings or []):
        try:
            off = float(op.get("offset") or 0.0)
        except (TypeError, ValueError):
            off = 0.0
        off = max(-1.0, min(1.0, off))
        typ = str(op.get("type") or "").lower()
        is_win = typ == "window" or str(op.get("elevation") or "").lower() == "lifted"
        w = win_w if is_win else door_w
        c = off * half
        spans.append((max(-half, c - w / 2), min(half, c + w / 2), is_win))
    spans.sort()
    if not spans:
        return [(0.0, length, height / 2, height, False)]
    panels = []
    cur = -half
    for (a, b, is_win) in spans:
        if a > cur + 1e-6:
            panels.append(((cur + a) / 2, a - cur, height / 2, height, False))
        if is_win:
            if sill > 1e-6:
                panels.append(((a + b) / 2, b - a, sill / 2, sill, False))
            if head < height - 1e-6:
                panels.append(((a + b) / 2, b - a, (head + height) / 2, height - head, False))
            panels.append(((a + b) / 2, b - a, (sill + head) / 2, head - sill, True))
        cur = max(cur, b)
    if cur < half - 1e-6:
        panels.append(((cur + half) / 2, half - cur, height / 2, height, False))
    return panels


def _nice(x: float) -> float:
    """Round up to the nearest 1/2/5 x 10^k (grid cell sizing)."""
    if x <= 0:
        return 1.0
    k = math.floor(math.log10(x))
    base = 10 ** k
    for mlt in (1, 2, 5, 10):
        if x <= mlt * base:
            return mlt * base
    return 10 * base


GRID_NEAR = (0.46, 0.47, 0.50)   # floor grayscale at the camera (near)
GRID_FAR = (0.13, 0.14, 0.17)    # floor grayscale receding into depth (far)
GRID_LINE = (0.60, 0.63, 0.70)
GRID_LINE_MINOR = (0.40, 0.42, 0.47)   # 1-unit cell hairlines under the majors
MAX_MINOR_LINES = 520            # skip unit tiling past this span (unreadable)


def floor_grid_meshes(x0: float, x1: float, z0: float, z1: float, y: float, eye,
                      *, target_cells: int = 10,
                      unit: float = 1.0) -> list[softgl.Mesh]:
    """A floor as a grayscale-by-depth tiled plane with a visible grid.

    Each tile is shaded from light (near the camera) to dark (receding), giving a
    readable depth gradient. TWO grid levels make scale legible: faint hairlines
    tile every ``unit`` (1 u = 1 m), heavier lines every "nice" cell — so the
    ground itself reads as unit cells tiled, at any zoom.
    """
    span = max(x1 - x0, z1 - z0, 1e-3)
    cell = _nice(span / max(1, target_cells))
    corners = [(x0, z0), (x0, z1), (x1, z0), (x1, z1)]
    maxd = max(math.hypot(cx - eye[0], cz - eye[2]) for cx, cz in corners) or 1.0
    meshes: list[softgl.Mesh] = []
    nx = max(1, int(math.ceil((x1 - x0) / cell)))
    nz = max(1, int(math.ceil((z1 - z0) / cell)))
    for i in range(nx):
        ax = x0 + i * cell
        bx = min(x1, ax + cell)
        cx = (ax + bx) / 2
        for j in range(nz):
            az = z0 + j * cell
            bz = min(z1, az + cell)
            cz = (az + bz) / 2
            t = min(1.0, math.hypot(cx - eye[0], cz - eye[2]) / maxd)
            g = tuple(GRID_NEAR[k] * (1 - t) + GRID_FAR[k] * t for k in range(3))
            meshes.append(softgl.plane(bx - ax, bz - az, g).transformed(softgl._T(cx, y, cz)))
    # minor grid: unit cells tiled (drawn lower so major lines read on top)
    if unit and cell > unit * 1.5 and span / unit <= MAX_MINOR_LINES:
        # width grows with span so minors stay ~a pixel instead of aliasing
        lwm = max(0.012, unit * 0.015, span / 1100)
        i = 1
        while x0 + i * unit < x1 - 1e-6:
            xu = x0 + i * unit
            meshes.append(softgl.box(lwm, 0.014, z1 - z0, GRID_LINE_MINOR)
                          .transformed(softgl._T(xu, y + 0.008,
                                                 (z0 + z1) / 2)))
            i += 1
        j = 1
        while z0 + j * unit < z1 - 1e-6:
            zu = z0 + j * unit
            meshes.append(softgl.box(x1 - x0, 0.014, lwm, GRID_LINE_MINOR)
                          .transformed(softgl._T((x0 + x1) / 2, y + 0.008,
                                                 zu)))
            j += 1
    lw = max(0.02, cell * 0.03)
    i = 0
    while x0 + i * cell <= x1 + 1e-6:
        xb = min(x1, x0 + i * cell)
        meshes.append(softgl.box(lw, 0.02, z1 - z0, GRID_LINE)
                      .transformed(softgl._T(xb, y + 0.012, (z0 + z1) / 2)))
        i += 1
    j = 0
    while z0 + j * cell <= z1 + 1e-6:
        zb = min(z1, z0 + j * cell)
        meshes.append(softgl.box(x1 - x0, 0.02, lw, GRID_LINE)
                      .transformed(softgl._T((x0 + x1) / 2, y + 0.012, zb)))
        j += 1
    return meshes


def _xform_pt(place, wp):
    v = place @ np.array([wp[0], wp[1], wp[2], 1.0])
    return (float(v[0]), float(v[1]), float(v[2]))


def build_room_meshes(env: dict[str, Any], entities: list[dict[str, Any]],
                      solve: dict[str, Any], *, place=None, wall_h: float = WALL_HGT):
    """Build one room's meshes (walls + openings + structures + cast mannequins).

    The single source of truth for a room's 3D geometry, shared by the close-up
    camera-POV (``render_capture``) and the rooms-inside-a-building view
    (``render_world3d``) — so a room reads identically in both. ``place`` (a 4x4
    matrix) positions the room within a larger scene; ``wall_h`` lets the building
    view use lower walls so the mannequins read from above. Floor is NOT built
    here (the scene owns the floor). Returns ``(meshes, labels, cast_meta)``.
    """
    env = env or {}
    ext = eng.grid_extent(env)
    gw, gd = ext["width"], ext["depth"]
    half_w, half_d = ext["halfW"], ext["halfD"]
    meshes: list[softgl.Mesh] = []
    labels: list[tuple] = []
    cast_meta: list[dict] = []
    t = 0.15

    for wl in (env.get("walls") or []):
        side = str(wl.get("side") or "").lower()
        if side not in WALL_TINT:
            continue
        col = WALL_TINT[side]
        length = gw if side in ("north", "south") else gd
        # Real openings: walls are built as panels that LEAVE GAPS for doors
        # (full-height) and holes for windows (sill + lintel + pane).
        for (uc, ul, yc, yh, is_pane) in _wall_panels(length, wall_h, wl.get("openings") or []):
            if ul <= 1e-6 or yh <= 1e-6:
                continue
            pcol = WINDOW if is_pane else col
            if side in ("north", "south"):
                cz = -half_d if side == "north" else half_d
                meshes.append(softgl.box(ul, yh, t, pcol).transformed(softgl._T(uc, yc, cz)))
            else:
                cx = half_w if side == "east" else -half_w
                meshes.append(softgl.box(t, yh, ul, pcol).transformed(softgl._T(cx, yc, uc)))
        inset = t / 2 + 0.02
        ly = wall_h * 0.72
        if side == "north":
            wp = (0, ly, -half_d + inset)
        elif side == "south":
            wp = (0, ly, half_d - inset)
        elif side == "east":
            wp = (half_w - inset, ly, 0)
        else:
            wp = (-half_w + inset, ly, 0)
        # Short wall tag only — long desc overflows the billboard and clips.
        labels.append((wp, f"{side[0].upper()} wall", "wall"))

    for s in (env.get("structures") or []):
        if not s.get("pos"):
            continue
        try:
            from .geom_profile import normalize_structure
            normalize_structure(s)
        except Exception:
            pass
        size = s.get("size") or {}
        sw, sd = float(size.get("w", 1.4)), float(size.get("d", 1.0))
        sh = float(s.get("height") or size.get("h") or 0.5 or 0.5)
        col = _hex_rgb(s.get("color"), (0.23, 0.30, 0.43))
        lbl = str(s["label"]) if s.get("label") is not None and str(s.get("label")) else s["id"]
        lbl_l = str(lbl or "").lower()
        # Structures named as walls: render as thin perimeter slabs, not free
        # furniture boxes floating in the room.
        is_wall_struct = ("wall" in lbl_l) or str(s.get("kind") or "").lower() == "wall"
        if is_wall_struct:
            # Prefer long thin mass along the larger footprint axis.
            if sw >= sd:
                sw, sd, sh = max(sw, 1.2), min(sd, 0.22), max(sh, 1.1)
            else:
                sw, sd, sh = min(sw, 0.22), max(sd, 1.2), max(sh, 1.1)
            col = WALL_TINT.get(
                next((k for k in ("north", "south", "east", "west") if k in lbl_l), ""),
                col,
            ) if any(k in lbl_l for k in ("north", "south", "east", "west")) else col
        shape = str(s.get("shape") or "box")
        mesh, yoff = _shape_geom(shape, sw, sh, sd, col)
        meshes.append(mesh.transformed(softgl._T(s["pos"]["x"], yoff, s["pos"]["z"])))
        # Skip free-floating labels for wall-named / ground-hugging types
        # (paths, mats) — they clutter the floor.
        if lbl and not is_wall_struct and shape not in ("slab", "flat", "mat"):
            labels.append(((s["pos"]["x"], max(sh, 0.3) + 0.45, s["pos"]["z"]),
                           lbl[:22], "name"))

    for e in (solve.get("entities") or []):
        p = e.get("world_pos") or {"x": 0, "z": 0}
        px, pz = p["x"], p["z"]
        color = _hex_rgb(e.get("color"), PROP_DEFAULT if e.get("kind") == "prop" else CAST_DEFAULT)
        label_text = str(e["label"]) if e.get("label") is not None and str(e.get("label")) else e.get("id")
        if e.get("kind") == "prop":
            size = e.get("size") or {}
            pw = size.get("w", 0.9)
            ph = size.get("h", size.get("height", 0.5))
            pd = size.get("d", 0.9)
            mesh, yoff = _shape_geom(e.get("shape", "low_box"), pw, ph, pd, color)
            base_y = e.get("base_y", 0) if isinstance(e.get("base_y"), (int, float)) else 0
            meshes.append(mesh.transformed(softgl._T(px, base_y + yoff, pz)))
            if label_text:
                labels.append(((px, base_y + ph + 0.5, pz), label_text, "name"))
            continue
        figs, head_top = figures.build_cast_figure(e, color)
        meshes.extend(figs)
        if label_text:
            labels.append(((px, head_top + 0.35, pz), label_text, "name"))
        base_y = e.get("base_y", 0) if isinstance(e.get("base_y"), (int, float)) else 0
        cast_meta.append({
            "id": e.get("id"), "label": label_text, "color": color,
            "px": px, "pz": pz, "base_y": base_y, "head_top": head_top,
            "off_screen": bool(e.get("off_screen")),
        })

    if place is not None:
        meshes = [m.transformed(place) for m in meshes]
        labels = [(_xform_pt(place, wp), txt, kind) for wp, txt, kind in labels]
    return meshes, labels, cast_meta


def render_capture(env: dict[str, Any], entities: list[dict[str, Any]], camera: dict[str, Any],
                   out_path: str | os.PathLike, solve: Optional[dict[str, Any]] = None,
                   opts: Optional[dict[str, Any]] = None) -> dict[str, Any]:
    """Render the camera-POV PNG to ``out_path``. Returns {path,width,height}."""
    env = env or {}
    opts = opts or {}
    solve = solve or eng.solve_frame(env, entities, camera)
    W = int(opts.get("width", 768))
    H = int(opts.get("height", 512))

    ext = eng.grid_extent(env)
    half_w, half_d = ext["halfW"], ext["halfD"]

    # --- camera from the engine-solved POV (computed first; the depth-shaded
    #     floor needs the eye position) ------------------------------------
    cam = solve.get("camera") or {"pos": {"x": 0, "z": 6}, "forward": {"x": 0, "z": -1}}
    facing = solve.get("camera_facing")
    cam_height = cam.get("height_m")
    if isinstance(cam_height, (int, float)) and facing not in ("above", "low"):
        eye_y = float(cam_height)
    else:
        eye_y = 6.5 if facing == "above" else 0.5 if facing == "low" else 1.55
    f = cam.get("forward") or {"x": 0, "z": -1}
    cam_x, cam_z = cam["pos"]["x"], cam["pos"]["z"]

    # Readability pull-back: keep the nearest on-screen subject >= MIN_SUBJ away.
    MIN_SUBJ = 3.0
    nearest, nearest_behind = math.inf, math.inf
    for e in (solve.get("entities") or []):
        d = e.get("forward_distance")
        if not isinstance(d, (int, float)):
            continue
        if d > 0 and not e.get("off_screen") and d < nearest:
            nearest = d
        if d < 0 and (-d) < nearest_behind:
            nearest_behind = -d
    if math.isfinite(nearest) and nearest < MIN_SUBJ:
        back = MIN_SUBJ - nearest
        if math.isfinite(nearest_behind):
            back = min(back, max(0, nearest_behind - 0.6))
        cam_x -= f["x"] * back
        cam_z -= f["z"] * back

    # Keep the RENDER camera inside the room. The pull-back can push it past a
    # wall, which then occludes the whole scene (the solve clamps its own camera
    # but the render pull-back happens afterward). Mirror the solver's clamp.
    cmx = max(0.1, half_w - 0.3)
    cmz = max(0.1, half_d - 0.3)
    cam_x = max(-cmx, min(cmx, cam_x))
    cam_z = max(-cmz, min(cmz, cam_z))

    eye = (cam_x, eye_y, cam_z)
    look_y = 0.0 if facing == "above" else 1.6 if facing == "low" else 1.4
    target = (cam_x + f["x"] * 4, look_y, cam_z + f["z"] * 4)

    # Scene meshes: grayscale-depth grid floor + the room (shared builder) + compass.
    meshes: list[softgl.Mesh] = floor_grid_meshes(-half_w, half_w, -half_d, half_d, 0.0, eye)
    room_meshes, labels, cast_meta = build_room_meshes(env, entities, solve, wall_h=WALL_HGT)
    meshes.extend(room_meshes)
    # Ceiling: encloses the interior so an eye-level POV never sees black void past
    # the walls. Oversized (extends well beyond the walls) so wide-FOV corner rays
    # still land on it. Skipped for the top-down "above" shot (looks in through it).
    if facing != "above":
        meshes.append(softgl.box(8 * half_w, 0.12, 8 * half_d, CEILING)
                      .transformed(softgl._T(0, WALL_HGT + 0.06, 0)))
    labels.append(((0, 0.02, -half_d + 0.9), "N", "compass"))
    labels.append(((0, 0.02, half_d - 0.9), "S", "compass"))
    labels.append(((half_w - 0.9, 0.02, 0), "E", "compass"))
    labels.append(((-half_w + 0.9, 0.02, 0), "W", "compass"))

    result = softgl.render(meshes, eye, target, width=W, height=H, fov_y=60.0,
                           lights=ROOM_LIGHTS, bg=BG)

    img = Image.fromarray(result.rgb, "RGB")
    _draw_labels(img, result.project, labels, W, H)
    if opts.get("legend", True):
        _draw_legend(img, _legend_entries(env, solve), W, H)
    # Product frames stay clean: telemetry/debug HUD is opt-in only.
    if opts.get("header", False) or opts.get("debug_header", False):
        _draw_header(img, _header_lines(camera or {}, solve, opts, cast_meta, eye, result.project, H), W, H)
    elif opts.get("caption"):
        # Caption-only strip without camera JSON / distance dumps.
        _draw_header(img, [(str(opts["caption"]), True)], W, H)

    abs_path = os.path.abspath(os.fspath(out_path))
    os.makedirs(os.path.dirname(abs_path) or ".", exist_ok=True)
    img.save(abs_path)
    return {"path": abs_path, "width": W, "height": H}


# ---------------------------------------------------------------------------
# COLOR KEY legend + caption/distance header overlays.
# ---------------------------------------------------------------------------
def _rgb255(c) -> tuple[int, int, int]:
    return (int(c[0] * 255), int(c[1] * 255), int(c[2] * 255))


# Distinct fallback structure colours so greys are not all identical in the key.
_STRUCT_PALETTE = [
    (0.58, 0.44, 0.30), (0.36, 0.48, 0.55), (0.50, 0.42, 0.58),
    (0.42, 0.52, 0.38), (0.55, 0.40, 0.40), (0.40, 0.45, 0.55),
]


def _legend_entries(env: dict, solve: dict) -> list[tuple[str, tuple]]:
    """COLOR KEY rows for ONLY what is visible in frame.

    Entities are included when on-screen; structures and walls when the engine's
    ``visible_features`` reports them in view; the L/R side key only when a cast
    member is visible. So the chart reflects the shot, not the whole world.
    """
    rows: list[tuple[str, tuple]] = []
    vis_ids = {f.get("id") for f in (solve.get("visible_features") or [])}
    has_cast = False
    for e in (solve.get("entities") or []):
        if e.get("off_screen"):
            continue
        col = _hex_rgb(e.get("color"), PROP_DEFAULT if e.get("kind") == "prop" else CAST_DEFAULT)
        rows.append((str(e.get("label") or e.get("id"))[:18], _rgb255(col)))
        if e.get("kind") != "prop":
            has_cast = True
    si = 0
    for s in (env.get("structures") or []):
        if s.get("id") not in vis_ids:
            continue
        lbl = str(s.get("label") or s.get("id") or "")
        if "wall" in lbl.lower():
            continue  # walls have their own tint rows
        col = _hex_rgb(s.get("color"), _STRUCT_PALETTE[si % len(_STRUCT_PALETTE)])
        si += 1
        rows.append((lbl[:18], _rgb255(col)))
    if has_cast:
        rows.append(("LEFT side", _rgb255(figures.L_ARM)))
        rows.append(("RIGHT side", _rgb255(figures.R_ARM)))
    for side in ("north", "south", "east", "west"):
        if f"{side}_wall" in vis_ids:
            rows.append((f"{side[0].upper()} wall", _rgb255(WALL_TINT[side])))
    return rows


def _draw_legend(img: Image.Image, entries: list[tuple[str, tuple]], W: int, H: int) -> None:
    if not entries:
        return
    font = _font(12)
    title_font = _font(13)
    row_h, sw, pad = 16, 11, 8
    panel_w = 150
    panel_h = pad * 2 + 20 + row_h * len(entries)
    x0 = W - panel_w - 8
    y0 = 8
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    d.rectangle([x0, y0, x0 + panel_w, min(H - 4, y0 + panel_h)], fill=(14, 17, 22, 200),
                outline=(90, 105, 130, 220))
    d.text((x0 + pad, y0 + pad), "COLOR KEY", font=title_font, fill=(220, 228, 245, 255))
    cy = y0 + pad + 20
    for label, col in entries:
        d.rectangle([x0 + pad, cy + 2, x0 + pad + sw, cy + 2 + sw], fill=(*col, 255),
                    outline=(200, 200, 200, 180))
        d.text((x0 + pad + sw + 6, cy), label[:18], font=font, fill=(205, 213, 230, 255))
        cy += row_h
    img.paste(Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB"), (0, 0))


def _size_bucket(pct: float) -> str:
    if pct >= 66:
        return "LARGE"
    if pct >= 33:
        return "MEDIUM"
    if pct >= 12:
        return "SMALL"
    return "TINY"


def _header_lines(camera: dict, solve: dict, opts: dict, cast_meta: list,
                  eye, project, H: int) -> list[tuple[str, bool]]:
    """Build (text, is_bold) lines for the top-left caption/telemetry header."""
    import json as _json

    lines: list[tuple[str, bool]] = []
    fid = opts.get("frame_id")
    mode = str((camera or {}).get("mode") or "global")
    corr = opts.get("corr")
    facing = solve.get("camera_facing")
    head = " ".join(x for x in [
        str(fid) if fid else None, f"[{mode}]",
        (f"corr={corr}" if corr is not None else None), f"facing={facing}",
    ] if x)
    lines.append((head, True))
    if opts.get("caption"):
        for ln in _wrap(str(opts["caption"]), 64):
            lines.append((ln, False))
    cam_json = _json.dumps(camera or {}, ensure_ascii=False, separators=(", ", ": "))
    for ln in _wrap("cam: " + cam_json, 64):
        lines.append((ln, False))
    # Per-subject distance + measured size-in-frame (from the actual render).
    for m in cast_meta:
        if m["off_screen"]:
            continue
        cx = m["px"] - eye[0]
        cz = m["pz"] - eye[2]
        midy = (m["base_y"] + m["head_top"]) / 2
        dist = math.sqrt(cx * cx + cz * cz + (midy - eye[1]) ** 2)
        _, y_top, dt, _ = project((m["px"], m["head_top"], m["pz"]))
        _, y_bot, db, _ = project((m["px"], m["base_y"], m["pz"]))
        if math.isfinite(dt) and math.isfinite(db):
            pct = abs(y_bot - y_top) / H * 100
            lines.append((f"{m['label']}: {dist:.3f}m from camera — "
                          f"{_size_bucket(pct)} in frame (~{pct:.0f}% of frame height).", False))
    return lines


def _wrap(text: str, width: int) -> list[str]:
    out, line = [], ""
    for word in text.split(" "):
        if len(line) + len(word) + 1 > width and line:
            out.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    if line:
        out.append(line)
    return out


def _draw_header(img: Image.Image, lines: list[tuple[str, bool]], W: int, H: int) -> None:
    if not lines:
        return
    bold = _font(15)
    body = _font(12)
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    x0, y0 = 8, 6
    cy = y0
    for text, is_bold in lines:
        font = bold if is_bold else body
        box = d.textbbox((0, 0), text, font=font)
        th = box[3] - box[1]
        d.text((x0, cy), text, font=font,
               fill=(245, 248, 252, 255) if is_bold else (200, 210, 226, 255),
               stroke_width=2, stroke_fill=(10, 13, 18, 230))
        cy += th + 5
        if cy > H - 12:
            break
    img.paste(Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB"), (0, 0))


# ---------------------------------------------------------------------------
# Label overlay (billboarded text drawn on top of the 3D render).
# ---------------------------------------------------------------------------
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
        f = ImageFont.load_default(size)  # Pillow >= 10.1
    except TypeError:
        f = ImageFont.load_default()
    _FONT_CACHE[size] = f
    return f


def _draw_labels(img: Image.Image, project, labels, W: int, H: int) -> None:
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    styles = {
        "wall": (_font(15), (232, 238, 252, 255), (10, 14, 20, 130)),
        "compass": (_font(26), (143, 168, 208, 255), (0, 0, 0, 0)),
        "name": (_font(14), (255, 255, 255, 255), (10, 14, 20, 150)),
    }
    # Sort far-to-near so nearer labels draw on top.
    projected = []
    for wp, text, kind in labels:
        px, py, depth, visible = project(wp)
        if not math.isfinite(depth):
            continue
        if px < -40 or px > W + 40 or py < -40 or py > H + 40:
            continue
        # Truncate multi-line overflow; product frames keep one short name line.
        text = str(text or "")
        if "\n" in text:
            text = text.split("\n", 1)[0]
        if len(text) > 28:
            text = text[:27] + "…"
        projected.append((depth, px, py, text, kind))
    projected.sort(key=lambda r: -r[0])
    occupied: list[tuple[float, float, float, float]] = []

    def _hit(box):
        x0, y0, x1, y1 = box
        for a0, b0, a1, b1 in occupied:
            if x0 < a1 and x1 > a0 and y0 < b1 and y1 > b0:
                return True
        return False

    for depth, px, py, text, kind in projected:
        font, fg, bg = styles.get(kind, styles["name"])
        lines = text.split("\n")
        widths, heights = [], []
        for ln in lines:
            box = draw.textbbox((0, 0), ln, font=font)
            widths.append(box[2] - box[0])
            heights.append(box[3] - box[1])
        tw = max(widths) if widths else 0
        th = sum(heights) + 2 * (len(lines) - 1)
        # Nudge colliding labels so names like Nova/Kenji do not mash together.
        dx = dy = 0.0
        for step in range(0, 8):
            cand = (px - tw / 2 + dx - 4, py - th / 2 + dy - 3,
                    px + tw / 2 + dx + 4, py + th / 2 + dy + 3)
            if not _hit(cand):
                break
            dx = (step + 1) * 10 * (1 if step % 2 == 0 else -1)
            dy = -((step + 1) * 8)
        occupied.append((px - tw / 2 + dx - 4, py - th / 2 + dy - 3,
                         px + tw / 2 + dx + 4, py + th / 2 + dy + 3))
        x0, y0 = px - tw / 2 + dx, py - th / 2 + dy
        if bg[3] > 0:
            draw.rectangle([x0 - 4, y0 - 3, x0 + tw + 4, y0 + th + 3], fill=bg)
        cy = y0
        for i, ln in enumerate(lines):
            draw.text((px - widths[i] / 2 + dx, cy), ln, font=font, fill=fg,
                      stroke_width=2, stroke_fill=(14, 17, 22, 220))
            cy += heights[i] + 2
    img.paste(Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB"), (0, 0))


__all__ = ["render_capture"]
