"""Pretuned compound geometry for MapCog light-poly rendering.

Each prefab returns a single softgl.Mesh whose local Y bottom sits near 0 so
callers can place with ``y_offset = height/2`` or use :func:`shape_mesh` which
returns ``(mesh, y_center)`` matching :func:`render3d._shape_geom`.

Shapes are modular: legs + top, pole + head, body + roof — so labels match
visible form (lamp = tall thin shaft, chair = seat + back, building = mass +
roof + door, tree = trunk + canopy).
"""

from __future__ import annotations

from typing import Any, Optional

import numpy as np

from . import softgl


def combine(parts: list[softgl.Mesh]) -> softgl.Mesh:
    """Merge meshes into one flat-shaded mesh.

    ``softgl.Mesh`` is single-color; the first part's color wins. Prefer
    shading accent geometry from the body color (or call site multi-mesh)
    rather than distinct RGB constants that will be discarded here.

    Semantic annotation metadata is preserved when parts share a semantic_id
    (or when only one part carries metadata); transforms/combines never drop
    annotation tags silently.
    """
    if not parts:
        return softgl.box(0.1, 0.1, 0.1, (0.5, 0.5, 0.5))
    if len(parts) == 1:
        return parts[0]
    verts = []
    faces = []
    offset = 0
    color = parts[0].color
    for mesh in parts:
        verts.append(mesh.verts)
        faces.append(mesh.faces + offset)
        offset += len(mesh.verts)
    # Prefer first annotated part; if all share one semantic_id, keep it.
    meta_src = next((m for m in parts if m.semantic_id), parts[0])
    sids = {m.semantic_id for m in parts if m.semantic_id}
    if len(sids) == 1:
        meta_src = next(m for m in parts if m.semantic_id)
    return softgl.Mesh(
        np.vstack(verts),
        np.vstack(faces),
        color,
        semantic_id=meta_src.semantic_id,
        label=meta_src.label,
        description=meta_src.description,
        role=meta_src.role,
        annotation_required=meta_src.annotation_required,
    )


def _finish(parts: list[softgl.Mesh], height: float) -> tuple[softgl.Mesh, float]:
    """Combine bottom-built parts and recenter so y_offset = height/2 works."""
    mesh = combine(parts)
    # Shift so local origin is mid-height (matches softgl.box / cylinder convention).
    return mesh.transformed(softgl._T(0, -height / 2, 0)), height / 2


def _shade(color, factor: float) -> tuple[float, float, float]:
    r, g, b = color
    f = max(0.15, min(1.4, factor))
    return (min(1.0, r * f), min(1.0, g * f), min(1.0, b * f))


def _place(mesh: softgl.Mesh, x: float, y: float, z: float) -> softgl.Mesh:
    return mesh.transformed(softgl._T(x, y, z))


# ---------------------------------------------------------------------------
# Furniture / props
# ---------------------------------------------------------------------------
def prefab_lamp(w: float, h: float, d: float, color) -> tuple[softgl.Mesh, float]:
    """Tall thin pole + lantern head (reads as a standing lamp)."""
    h = max(h, 1.2)
    r_pole = max(0.03, min(w, d) * 0.12)
    head_r = max(0.08, min(w, d) * 0.35)
    head_h = max(0.12, h * 0.12)
    pole_h = h - head_h
    pole = softgl.cylinder(r_pole, pole_h, _shade(color, 0.85))
    head = softgl.cylinder(head_r, head_h, _shade(color, 1.25))
    # also a small sphere glow
    glow = softgl.sphere(head_r * 0.75, _shade(color, 1.4))
    return _finish([
        _place(pole, 0, pole_h / 2, 0),
        _place(head, 0, pole_h + head_h / 2, 0),
        _place(glow, 0, pole_h + head_h * 0.55, 0),
    ], h)


def prefab_pillar(w: float, h: float, d: float, color) -> tuple[softgl.Mesh, float]:
    h = max(h, 1.5)
    r = max(0.08, min(w, d) / 2)
    base = softgl.cylinder(r * 1.25, h * 0.08, _shade(color, 0.9))
    shaft = softgl.cylinder(r, h * 0.84, color)
    cap = softgl.cylinder(r * 1.2, h * 0.08, _shade(color, 1.1))
    return _finish([
        _place(base, 0, h * 0.04, 0),
        _place(shaft, 0, h * 0.08 + h * 0.42, 0),
        _place(cap, 0, h * 0.92, 0),
    ], h)


def prefab_chair(w: float, h: float, d: float, color) -> tuple[softgl.Mesh, float]:
    w, d = max(w, 0.4), max(d, 0.4)
    h = max(h, 0.85)
    seat_h = min(0.45, h * 0.5)
    back_h = max(0.35, h - seat_h)
    seat = softgl.box(w, 0.08, d, color)
    back = softgl.box(w, back_h, max(0.06, d * 0.12), _shade(color, 0.9))
    leg_r = 0.03
    legs = []
    for sx, sz in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
        leg = softgl.cylinder(leg_r, seat_h - 0.04, _shade(color, 0.7))
        legs.append(_place(leg, sx * (w * 0.35), (seat_h - 0.04) / 2, sz * (d * 0.35)))
    return _finish([
        _place(seat, 0, seat_h, 0),
        _place(back, 0, seat_h + back_h / 2, -d * 0.4),
        *legs,
    ], h)


def prefab_stool(w: float, h: float, d: float, color) -> tuple[softgl.Mesh, float]:
    h = max(0.35, min(h, 0.55))
    r = max(0.12, min(w, d) / 2)
    seat = softgl.cylinder(r, 0.06, color)
    leg = softgl.cylinder(r * 0.35, h - 0.06, _shade(color, 0.75))
    return _finish([
        _place(leg, 0, (h - 0.06) / 2, 0),
        _place(seat, 0, h - 0.03, 0),
    ], h)


def prefab_table(w: float, h: float, d: float, color) -> tuple[softgl.Mesh, float]:
    """Tabletop + four legs (true furniture height)."""
    h = max(0.35, min(h, 0.95))
    top_t = 0.06
    top = softgl.box(w, top_t, d, color)
    leg_r = 0.035
    leg_h = h - top_t
    legs = []
    for sx, sz in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
        leg = softgl.cylinder(leg_r, leg_h, _shade(color, 0.7))
        legs.append(_place(leg, sx * (w * 0.4), leg_h / 2, sz * (d * 0.4)))
    return _finish([*legs, _place(top, 0, h - top_t / 2, 0)], h)


def prefab_desk(w: float, h: float, d: float, color) -> tuple[softgl.Mesh, float]:
    h = max(0.7, min(h, 0.85))
    return prefab_table(w, h, d, color)


def prefab_bench(w: float, h: float, d: float, color) -> tuple[softgl.Mesh, float]:
    h = max(0.4, min(h, 0.55))
    seat = softgl.box(w, 0.08, d, color)
    support = softgl.box(w * 0.9, h - 0.08, max(0.08, d * 0.25), _shade(color, 0.8))
    return _finish([
        _place(support, 0, (h - 0.08) / 2, 0),
        _place(seat, 0, h - 0.04, 0),
    ], h)


def prefab_bed(w: float, h: float, d: float, color) -> tuple[softgl.Mesh, float]:
    mattress_h = max(0.35, min(h, 0.55))
    base = softgl.box(w, mattress_h * 0.55, d, _shade(color, 0.75))
    mattress = softgl.box(w * 0.96, mattress_h * 0.45, d * 0.96, _shade(color, 1.15))
    head = softgl.box(w, mattress_h * 1.1, max(0.08, d * 0.08), _shade(color, 0.85))
    total_h = mattress_h + 0.15
    return _finish([
        _place(base, 0, mattress_h * 0.275, 0),
        _place(mattress, 0, mattress_h * 0.55 + mattress_h * 0.225, 0),
        _place(head, 0, mattress_h * 0.55, -d * 0.45),
    ], total_h)


def prefab_cabinet(w: float, h: float, d: float, color) -> tuple[softgl.Mesh, float]:
    h = max(h, 1.2)
    body = softgl.box(w, h * 0.92, d, color)
    base = softgl.box(w * 1.02, h * 0.06, d * 1.02, _shade(color, 0.7))
    top = softgl.box(w * 1.04, h * 0.04, d * 1.04, _shade(color, 1.1))
    return _finish([
        _place(base, 0, h * 0.03, 0),
        _place(body, 0, h * 0.06 + h * 0.46, 0),
        _place(top, 0, h * 0.98, 0),
    ], h)


def prefab_shelf(w: float, h: float, d: float, color) -> tuple[softgl.Mesh, float]:
    h = max(h, 1.2)
    d = min(d, 0.4)
    t = 0.04
    left = softgl.box(t, h, d, color)
    right = softgl.box(t, h, d, color)
    shelves = []
    for i in range(4):
        y = 0.08 + i * (h - 0.16) / 3
        shelves.append(_place(softgl.box(w - 2 * t, t, d * 0.95, _shade(color, 1.05)), 0, y, 0))
    return _finish([
        _place(left, -w / 2 + t / 2, h / 2, 0),
        _place(right, w / 2 - t / 2, h / 2, 0),
        *shelves,
    ], h)


def prefab_counter(w: float, h: float, d: float, color) -> tuple[softgl.Mesh, float]:
    h = max(0.85, min(h, 1.05))
    d = min(d, 0.75)
    body = softgl.box(w, h * 0.88, d, color)
    top = softgl.box(w * 1.02, h * 0.08, d * 1.05, _shade(color, 1.15))
    return _finish([
        _place(body, 0, h * 0.44, 0),
        _place(top, 0, h * 0.92, 0),
    ], h)


def prefab_sofa(w: float, h: float, d: float, color) -> tuple[softgl.Mesh, float]:
    h = max(h, 0.7)
    seat = softgl.box(w, 0.35, d * 0.85, color)
    back = softgl.box(w, h * 0.55, max(0.12, d * 0.18), _shade(color, 0.9))
    arm_l = softgl.box(max(0.12, w * 0.08), 0.4, d * 0.85, _shade(color, 0.95))
    arm_r = softgl.box(max(0.12, w * 0.08), 0.4, d * 0.85, _shade(color, 0.95))
    return _finish([
        _place(seat, 0, 0.28, 0.05),
        _place(back, 0, 0.35 + h * 0.25, -d * 0.32),
        _place(arm_l, -w * 0.45, 0.35, 0.05),
        _place(arm_r, w * 0.45, 0.35, 0.05),
    ], h)


def prefab_crate(w: float, h: float, d: float, color) -> tuple[softgl.Mesh, float]:
    body = softgl.box(w, h * 0.9, d, color)
    rim = softgl.box(w * 1.02, h * 0.08, d * 1.02, _shade(color, 1.15))
    return _finish([
        _place(body, 0, h * 0.45, 0),
        _place(rim, 0, h * 0.94, 0),
    ], h)


def prefab_tree(w: float, h: float, d: float, color) -> tuple[softgl.Mesh, float]:
    h = max(h, 2.5)
    trunk_h = h * 0.35
    canopy_h = h * 0.65
    r = max(0.15, min(w, d) * 0.12)
    trunk = softgl.cylinder(r, trunk_h, (0.35, 0.25, 0.15))
    canopy = softgl.cone(min(w, d) / 2, canopy_h, color)
    return _finish([
        _place(trunk, 0, trunk_h / 2, 0),
        _place(canopy, 0, trunk_h + canopy_h / 2, 0),
    ], h)


def prefab_plant(w: float, h: float, d: float, color) -> tuple[softgl.Mesh, float]:
    h = max(h, 0.6)
    pot_h = h * 0.25
    pot = softgl.cylinder(min(w, d) * 0.35, pot_h, (0.45, 0.32, 0.22))
    foliage = softgl.cone(min(w, d) * 0.45, h * 0.75, color)
    return _finish([
        _place(pot, 0, pot_h / 2, 0),
        _place(foliage, 0, pot_h + h * 0.35, 0),
    ], h)


def prefab_sign(w: float, h: float, d: float, color) -> tuple[softgl.Mesh, float]:
    h = max(h, 1.2)
    post = softgl.cylinder(0.04, h * 0.85, _shade(color, 0.7))
    board = softgl.box(max(w, 0.5), max(0.25, h * 0.2), max(0.06, d), color)
    return _finish([
        _place(post, 0, h * 0.425, 0),
        _place(board, 0, h * 0.85, 0),
    ], h)


def prefab_stall(w: float, h: float, d: float, color) -> tuple[softgl.Mesh, float]:
    h = max(h, 1.0)
    counter = softgl.box(w, 0.9, d * 0.7, color)
    post_l = softgl.cylinder(0.05, h, _shade(color, 0.75))
    post_r = softgl.cylinder(0.05, h, _shade(color, 0.75))
    canopy = softgl.box(w * 1.1, 0.08, d * 1.1, _shade(color, 1.2))
    return _finish([
        _place(counter, 0, 0.45, 0.1),
        _place(post_l, -w * 0.45, h / 2, -d * 0.35),
        _place(post_r, w * 0.45, h / 2, -d * 0.35),
        _place(canopy, 0, h - 0.04, 0),
    ], h)


def prefab_fridge(w: float, h: float, d: float, color) -> tuple[softgl.Mesh, float]:
    h = max(h, 1.5)
    body = softgl.box(w, h, d, color)
    door_line = softgl.box(0.02, h * 0.9, d * 0.02, _shade(color, 0.5))
    handle = softgl.box(0.04, 0.25, 0.04, _shade(color, 0.4))
    return _finish([
        _place(body, 0, h / 2, 0),
        _place(door_line, 0, h / 2, d / 2 + 0.01),
        _place(handle, w * 0.3, h * 0.55, d / 2 + 0.03),
    ], h)


def prefab_stove(w: float, h: float, d: float, color) -> tuple[softgl.Mesh, float]:
    h = max(h, 0.85)
    body = softgl.box(w, h * 0.85, d, color)
    top = softgl.box(w * 1.02, h * 0.08, d * 1.02, _shade(color, 0.5))
    burners = []
    for sx, sz in ((-0.25, -0.2), (0.25, -0.2), (-0.25, 0.2), (0.25, 0.2)):
        b = softgl.cylinder(0.08, 0.04, (0.2, 0.2, 0.22))
        burners.append(_place(b, sx * w, h * 0.9, sz * d))
    return _finish([
        _place(body, 0, h * 0.425, 0),
        _place(top, 0, h * 0.88, 0),
        *burners,
    ], h)


def prefab_sink(w: float, h: float, d: float, color) -> tuple[softgl.Mesh, float]:
    return prefab_counter(w, h, d, color)


def prefab_toilet(w: float, h: float, d: float, color) -> tuple[softgl.Mesh, float]:
    bowl = softgl.cylinder(min(w, d) * 0.35, h * 0.45, color)
    tank = softgl.box(w * 0.7, h * 0.5, d * 0.35, _shade(color, 0.95))
    return _finish([
        _place(bowl, 0, h * 0.25, d * 0.1),
        _place(tank, 0, h * 0.55, -d * 0.25),
    ], h)


def prefab_tub(w: float, h: float, d: float, color) -> tuple[softgl.Mesh, float]:
    outer = softgl.box(w, h, d, color)
    inner = softgl.box(w * 0.85, h * 0.15, d * 0.75, _shade(color, 0.85))
    return _finish([
        _place(outer, 0, h / 2, 0),
        _place(inner, 0, h * 0.85, 0),
    ], h)


def prefab_well(w: float, h: float, d: float, color) -> tuple[softgl.Mesh, float]:
    h = max(h, 0.9)
    r = max(0.4, min(w, d) / 2)
    ring = softgl.cylinder(r, h * 0.55, color)
    post_l = softgl.cylinder(0.05, h, _shade(color, 0.8))
    post_r = softgl.cylinder(0.05, h, _shade(color, 0.8))
    beam = softgl.box(r * 2.2, 0.08, 0.08, _shade(color, 0.7))
    return _finish([
        _place(ring, 0, h * 0.275, 0),
        _place(post_l, -r * 0.7, h / 2, 0),
        _place(post_r, r * 0.7, h / 2, 0),
        _place(beam, 0, h - 0.04, 0),
    ], h)


def prefab_mat(w: float, h: float, d: float, color) -> tuple[softgl.Mesh, float]:
    hh = max(0.02, min(float(h or 0.03), 0.06))
    return softgl.box(w, hh, d, color), hh / 2 + 0.01


def prefab_road(w: float, h: float, d: float, color) -> tuple[softgl.Mesh, float]:
    hh = max(0.03, min(float(h or 0.05), 0.1))
    return softgl.box(w, hh, d, color), hh / 2 + 0.02


# ---------------------------------------------------------------------------
# Modular building shell (PCG-style prefab pieces)
# ---------------------------------------------------------------------------
def building_shell(
    w: float,
    d: float,
    h: float,
    color,
    *,
    floors: int = 1,
    with_door: bool = True,
    with_windows: bool = True,
) -> tuple[softgl.Mesh, float]:
    """Body + plinth + roof + door/window facade modules.

    Coordinates: footprint on XZ, height along Y, bottom at y=0.
    """
    w, d, h = max(w, 2.0), max(d, 2.0), max(h, 3.0)
    floors = max(1, int(floors))
    body_h = h * 0.78
    roof_h = h * 0.18
    plinth_h = h * 0.04
    body_c = color
    roof_c = _shade(color, 0.55)
    plinth_c = _shade(color, 0.75)
    trim_c = _shade(color, 1.15)
    # combine() is monochrome (first color wins) — keep body first so facade
    # relief (door/window extrusions) still reads under flat/height shading.
    # Accent shades are relative to body for future multi-mesh support.
    door_c = _shade(body_c, 0.35)
    win_c = _shade(body_c, 1.25)

    parts = [
        _place(softgl.box(w, body_h, d, body_c), 0, plinth_h + body_h / 2, 0),
        _place(softgl.box(w * 1.04, plinth_h, d * 1.04, plinth_c), 0, plinth_h / 2, 0),
        # simple hip-ish roof: larger flat slab + ridge
        _place(softgl.box(w * 1.12, roof_h * 0.55, d * 1.12, roof_c),
               0, plinth_h + body_h + roof_h * 0.3, 0),
        _place(softgl.box(w * 0.55, roof_h * 0.5, d * 0.55, _shade(roof_c, 0.9)),
               0, plinth_h + body_h + roof_h * 0.75, 0),
    ]
    # storey banding
    for i in range(1, floors):
        y = plinth_h + body_h * (i / floors)
        parts.append(_place(softgl.box(w * 1.01, 0.08, d * 1.01, trim_c), 0, y, 0))

    if with_door:
        dh, dw = min(2.2, body_h * 0.55), min(1.2, w * 0.22)
        parts.append(_place(
            softgl.box(dw, dh, 0.12, door_c),
            0, plinth_h + dh / 2, d / 2 - 0.02,
        ))
    if with_windows:
        wh, ww = min(1.1, body_h * 0.28), min(1.0, w * 0.16)
        for floor_i in range(floors):
            y0 = plinth_h + body_h * ((floor_i + 0.45) / floors)
            for sx in (-0.28, 0.28):
                parts.append(_place(
                    softgl.box(ww, wh, 0.08, win_c),
                    sx * w, y0, d / 2 - 0.01,
                ))
                parts.append(_place(
                    softgl.box(ww, wh, 0.08, win_c),
                    sx * w, y0, -d / 2 + 0.01,
                ))
    return _finish(parts, h)


# ---------------------------------------------------------------------------
# v2 unique meshes (doors, vehicles, civil, stages, …)
# ---------------------------------------------------------------------------
def prefab_door(w: float, h: float, d: float, color) -> tuple[softgl.Mesh, float]:
    """Door leaf + frame (reads as an entry panel)."""
    h = max(h, 1.8)
    w = max(w, 0.7)
    d = max(0.06, min(d, 0.18))
    leaf = softgl.box(w * 0.88, h * 0.92, d * 0.55, color)
    frame = softgl.box(w, h, d * 0.35, _shade(color, 0.7))
    knob = softgl.sphere(max(0.03, min(w, d) * 0.12), _shade(color, 1.3))
    return _finish([
        _place(frame, 0, h / 2, 0),
        _place(leaf, 0, h * 0.48, d * 0.15),
        _place(knob, w * 0.32, h * 0.48, d * 0.45),
    ], h)


def prefab_stairs(w: float, h: float, d: float, color) -> tuple[softgl.Mesh, float]:
    """Stepped run (stringer + treads)."""
    w, h, d = max(w, 0.9), max(h, 1.2), max(d, 1.6)
    steps = max(3, min(12, int(round(h / 0.18))))
    tread_d = d / steps
    tread_h = h / steps
    parts = []
    for i in range(steps):
        y = tread_h * (i + 0.5)
        z = -d / 2 + tread_d * (i + 0.5)
        parts.append(_place(
            softgl.box(w, max(0.05, tread_h * 0.55), tread_d * 0.92, color),
            0, y, z,
        ))
    # side rails
    parts.append(_place(softgl.box(0.06, h, d, _shade(color, 0.75)), -w / 2, h / 2, 0))
    parts.append(_place(softgl.box(0.06, h, d, _shade(color, 0.75)), w / 2, h / 2, 0))
    return _finish(parts, h)


def prefab_fence(w: float, h: float, d: float, color) -> tuple[softgl.Mesh, float]:
    """Post-and-rail fence segment."""
    w, h, d = max(w, 1.2), max(h, 0.8), max(0.06, min(d, 0.25))
    posts = max(2, int(round(w / 1.2)) + 1)
    parts = []
    for i in range(posts):
        x = -w / 2 + (w * i / max(1, posts - 1))
        parts.append(_place(softgl.box(0.08, h, d, color), x, h / 2, 0))
    for yf in (0.35, 0.7):
        parts.append(_place(
            softgl.box(w, 0.05, d * 0.7, _shade(color, 0.9)),
            0, h * yf, 0,
        ))
    return _finish(parts, h)


def prefab_railing(w: float, h: float, d: float, color) -> tuple[softgl.Mesh, float]:
    """Balcony / stair railing bar."""
    w, h, d = max(w, 0.8), max(h, 0.9), max(0.04, min(d, 0.15))
    parts = [
        _place(softgl.box(w, 0.05, d, color), 0, h * 0.95, 0),
        _place(softgl.box(w, 0.04, d * 0.8, _shade(color, 0.85)), 0, h * 0.55, 0),
    ]
    n = max(2, int(round(w / 0.35)))
    for i in range(n):
        x = -w / 2 + (w * i / max(1, n - 1))
        parts.append(_place(softgl.box(0.03, h, d * 0.6, _shade(color, 0.8)), x, h / 2, 0))
    return _finish(parts, h)


def prefab_bush(w: float, h: float, d: float, color) -> tuple[softgl.Mesh, float]:
    """Low vegetation mass (sphere clusters)."""
    w, h, d = max(w, 0.6), max(h, 0.5), max(d, 0.6)
    r = min(w, d) * 0.35
    parts = [
        _place(softgl.sphere(r, color), 0, r * 0.9, 0),
        _place(softgl.sphere(r * 0.75, _shade(color, 1.1)), -r * 0.55, r * 0.7, r * 0.2),
        _place(softgl.sphere(r * 0.7, _shade(color, 0.9)), r * 0.5, r * 0.65, -r * 0.15),
    ]
    return _finish(parts, max(h, r * 1.8))


def prefab_car(w: float, h: float, d: float, color) -> tuple[softgl.Mesh, float]:
    """Simple passenger vehicle (body + cabin + wheels)."""
    w, h, d = max(w, 1.6), max(h, 1.2), max(d, 3.2)
    body_h = h * 0.45
    cabin_h = h * 0.4
    parts = [
        _place(softgl.box(w, body_h, d * 0.92, color), 0, body_h / 2 + 0.12, 0),
        _place(softgl.box(w * 0.85, cabin_h, d * 0.45, _shade(color, 1.15)),
               0, body_h + cabin_h / 2 + 0.12, -d * 0.05),
    ]
    wr = min(0.28, h * 0.22)
    for xz in ((-w * 0.35, -d * 0.28), (w * 0.35, -d * 0.28),
               (-w * 0.35, d * 0.28), (w * 0.35, d * 0.28)):
        parts.append(_place(softgl.cylinder(wr, wr * 0.5, _shade(color, 0.35)),
                            xz[0], wr, xz[1]))
    return _finish(parts, h)


def prefab_truck(w: float, h: float, d: float, color) -> tuple[softgl.Mesh, float]:
    """Cab + cargo box vehicle."""
    w, h, d = max(w, 2.0), max(h, 2.0), max(d, 5.0)
    cab_d = d * 0.28
    box_d = d * 0.62
    parts = [
        _place(softgl.box(w * 0.9, h * 0.55, cab_d, color), 0, h * 0.35, -d * 0.32),
        _place(softgl.box(w, h * 0.7, box_d, _shade(color, 0.85)), 0, h * 0.4, d * 0.12),
    ]
    wr = min(0.35, h * 0.18)
    for z in (-d * 0.35, 0.0, d * 0.3):
        for x in (-w * 0.38, w * 0.38):
            parts.append(_place(softgl.cylinder(wr, wr * 0.55, _shade(color, 0.35)),
                                x, wr, z))
    return _finish(parts, h)


def prefab_stage(w: float, h: float, d: float, color) -> tuple[softgl.Mesh, float]:
    """Raised performance stage with deck and apron."""
    w, h, d = max(w, 3.0), max(h, 0.6), max(d, 2.0)
    deck = softgl.box(w, h * 0.55, d, color)
    apron = softgl.box(w * 1.05, h * 0.2, d * 0.15, _shade(color, 0.75))
    return _finish([
        _place(deck, 0, h * 0.35, 0),
        _place(apron, 0, h * 0.12, d / 2 - d * 0.05),
    ], h)


def prefab_skyscraper(w: float, h: float, d: float, color) -> tuple[softgl.Mesh, float]:
    """Tall tower mass with storey banding."""
    w, d, h = max(w, 8.0), max(d, 8.0), max(h, 24.0)
    parts = [_place(softgl.box(w, h * 0.92, d, color), 0, h * 0.46, 0)]
    floors = max(4, int(h / 3.5))
    for i in range(1, floors):
        y = h * (i / floors)
        parts.append(_place(softgl.box(w * 1.02, 0.12, d * 1.02, _shade(color, 1.1)), 0, y, 0))
    parts.append(_place(softgl.box(w * 0.45, h * 0.08, d * 0.45, _shade(color, 0.7)),
                        0, h * 0.96, 0))
    return _finish(parts, h)


def prefab_house(w: float, h: float, d: float, color) -> tuple[softgl.Mesh, float]:
    """Small residential mass with pitched roof proxy."""
    w, d, h = max(w, 6.0), max(d, 5.0), max(h, 4.0)
    body_h = h * 0.62
    roof_h = h * 0.3
    parts = [
        _place(softgl.box(w, body_h, d, color), 0, body_h / 2, 0),
        _place(softgl.box(w * 1.08, roof_h * 0.55, d * 1.08, _shade(color, 0.55)),
               0, body_h + roof_h * 0.3, 0),
        _place(softgl.box(w * 0.5, roof_h * 0.45, d * 0.5, _shade(color, 0.5)),
               0, body_h + roof_h * 0.7, 0),
        _place(softgl.box(min(1.1, w * 0.2), min(2.1, body_h * 0.55), 0.12, _shade(color, 0.35)),
               0, min(2.1, body_h * 0.55) / 2, d / 2 - 0.02),
    ]
    return _finish(parts, h)


def prefab_strip(w: float, h: float, d: float, color) -> tuple[softgl.Mesh, float]:
    """Long rectangular strip plane (road ribbon / trim)."""
    w, d = max(w, 2.0), max(d, 0.4)
    hh = max(0.02, min(float(h or 0.05), 0.12))
    return softgl.box(w, hh, d, color), hh / 2 + 0.01


def prefab_plane(w: float, h: float, d: float, color) -> tuple[softgl.Mesh, float]:
    """Simple aircraft proxy (fuselage + wing + tail)."""
    w, h, d = max(w, 4.0), max(h, 1.2), max(d, 8.0)
    fus = softgl.cylinder(min(w, h) * 0.22, d * 0.85, color)
    wing = softgl.box(w, h * 0.12, d * 0.35, _shade(color, 0.9))
    tail = softgl.box(w * 0.25, h * 0.45, d * 0.12, _shade(color, 0.85))
    return _finish([
        _place(fus, 0, h * 0.35, 0),
        _place(wing, 0, h * 0.35, 0),
        _place(tail, 0, h * 0.55, -d * 0.35),
    ], h)


def prefab_outer_wall(
    w: float,
    h: float,
    d: float,
    color,
    *,
    punched: bool = False,
    door_w: float = 1.0,
    door_h: float = 2.1,
) -> tuple[softgl.Mesh, float]:
    """Extruded outer wall panel; optional centered door punch (two jambs + lintel).

    Plan axes: ``w`` (X) × ``d`` (Z); height along Y. The thin plan dimension is
    wall thickness. Door punch only applies when the long axis is long enough.
    """
    w, h, d = max(float(w), 0.08), max(float(h), 1.5), max(float(d), 0.08)
    long_x = w >= d
    length = w if long_x else d
    thick = d if long_x else w
    thick = max(0.08, min(thick, 0.6))
    if not punched or length < door_w + 0.4 or h < door_h + 0.2:
        if long_x:
            return softgl.box(w, h, thick, color), h / 2
        return softgl.box(thick, h, d, color), h / 2

    door_w = min(door_w, length * 0.45)
    door_h = min(door_h, h * 0.85)
    side = max(0.15, (length - door_w) / 2)
    lintel_h = max(0.15, h - door_h)
    parts: list[softgl.Mesh] = []
    if long_x:
        # left / right jambs + lintel
        parts.append(_place(softgl.box(side, h, thick, color), -length / 2 + side / 2, h / 2, 0))
        parts.append(_place(softgl.box(side, h, thick, color), length / 2 - side / 2, h / 2, 0))
        parts.append(_place(
            softgl.box(door_w, lintel_h, thick, _shade(color, 0.95)),
            0, door_h + lintel_h / 2, 0,
        ))
    else:
        parts.append(_place(softgl.box(thick, h, side, color), 0, h / 2, -length / 2 + side / 2))
        parts.append(_place(softgl.box(thick, h, side, color), 0, h / 2, length / 2 - side / 2))
        parts.append(_place(
            softgl.box(thick, lintel_h, door_w, _shade(color, 0.95)),
            0, door_h + lintel_h / 2, 0,
        ))
    return _finish(parts, h)


# ---------------------------------------------------------------------------
# Dispatch
# ---------------------------------------------------------------------------
_PREFAB: dict[str, Any] = {
    "lamp": prefab_lamp,
    "pillar": prefab_pillar,
    "chair": prefab_chair,
    "stool": prefab_stool,
    "table": prefab_table,
    "desk": prefab_desk,
    "bench": prefab_bench,
    "bed": prefab_bed,
    "cabinet": prefab_cabinet,
    "shelf": prefab_shelf,
    "counter": prefab_counter,
    "sofa": prefab_sofa,
    "crate": prefab_crate,
    "tree": prefab_tree,
    "plant": prefab_plant,
    "sign": prefab_sign,
    "stall": prefab_stall,
    "fridge": prefab_fridge,
    "stove": prefab_stove,
    "sink": prefab_sink,
    "toilet": prefab_toilet,
    "tub": prefab_tub,
    "well": prefab_well,
    "mat": prefab_mat,
    "road": prefab_road,
    "path": prefab_road,
    "slab": prefab_road,
    "building": building_shell,
    "building_shell": building_shell,
    "door": prefab_door,
    "stairs": prefab_stairs,
    "fence": prefab_fence,
    "railing": prefab_railing,
    "bush": prefab_bush,
    "car": prefab_car,
    "truck": prefab_truck,
    "stage": prefab_stage,
    "skyscraper": prefab_skyscraper,
    "house": prefab_house,
    "strip": prefab_strip,
    "plane": prefab_plane,
}


def shape_mesh(
    shape: str,
    w: float,
    h: float,
    d: float,
    color,
    **kwargs: Any,
) -> Optional[tuple[softgl.Mesh, float]]:
    """Return compound mesh if ``shape`` is a known prefab, else None."""
    fn = _PREFAB.get(str(shape or "").lower())
    if fn is None:
        return None
    if fn is building_shell:
        return building_shell(w, d, h, color, **{
            k: kwargs[k] for k in ("floors", "with_door", "with_windows") if k in kwargs
        })
    return fn(w, h, d, color)


PREFAB_SHAPES: tuple[str, ...] = tuple(sorted(_PREFAB))
