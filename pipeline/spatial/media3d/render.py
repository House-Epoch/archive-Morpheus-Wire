"""Low-poly labeled 3D camera stills — solid raster + lighting + spatial grounding.

MapCog-inspired (greenfield reimplementation, no imports):
- solid lit geometry, floor grid, wall openings, facing cues
- articulated-ish mannequins with facing + attention
- labels on surface contact points for everything visible to camera

Label law:
- cast: NAME + pose + expression + looking/attention (multi-line plate)
- set/props: DESCRIPTION text on the object surface contact
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Optional

import numpy as np
from PIL import Image, ImageDraw, ImageFont


# ---------------------------------------------------------------------------
# scene build
# ---------------------------------------------------------------------------


def build_scene3d_from_location(location: dict[str, Any]) -> dict[str, Any]:
    env = location.get("env_seed") or {}
    grid = env.get("grid") or {"width": 6.0, "depth": 5.0}
    walls = env.get("walls") or [
        {"side": "north", "desc": "north wall"},
        {"side": "south", "desc": "south wall"},
        {"side": "east", "desc": "east wall"},
        {"side": "west", "desc": "west wall"},
    ]
    structures = env.get("structures") or []
    buildings = env.get("buildings") or []
    paths = env.get("paths") or []
    return {
        "location_id": location.get("location_id") or "loc_unknown",
        "units": "m",
        "env": {
            "grid": grid,
            "walls": walls,
            "structures": structures,
            "buildings": buildings,
            "paths": paths,
        },
    }


# ---------------------------------------------------------------------------
# camera
# ---------------------------------------------------------------------------


@dataclass
class CameraFrame:
    eye: np.ndarray
    look: np.ndarray
    fov_deg: float
    width: int
    height: int
    forward: np.ndarray
    right: np.ndarray
    up: np.ndarray
    f: float

    @classmethod
    def from_dict(cls, camera: dict[str, Any], width: int, height: int) -> "CameraFrame":
        eye = camera.get("eye") or {"x": 0.0, "y": 1.5, "z": 1.7}
        look = camera.get("look") or {"x": 0.0, "y": 1.0, "z": 0.0}
        fov = float(camera.get("fov_deg") or 55)
        eye_v = np.array(
            [float(eye["x"]), float(eye["y"]), float(eye["z"])], dtype=np.float64
        )
        look_v = np.array(
            [float(look["x"]), float(look["y"]), float(look["z"])], dtype=np.float64
        )
        forward = look_v - eye_v
        fl = np.linalg.norm(forward)
        forward = (
            forward / fl if fl > 1e-8 else np.array([0.0, 0.0, -1.0], dtype=np.float64)
        )
        world_up = np.array([0.0, 1.0, 0.0], dtype=np.float64)
        right = np.cross(forward, world_up)
        rl = np.linalg.norm(right)
        right = (
            right / rl if rl > 1e-8 else np.array([1.0, 0.0, 0.0], dtype=np.float64)
        )
        up = np.cross(right, forward)
        f = 0.5 * height / math.tan(math.radians(fov) * 0.5)
        return cls(eye_v, look_v, fov, width, height, forward, right, up, f)

    def project(self, p: np.ndarray) -> Optional[tuple[float, float, float]]:
        rel = p - self.eye
        x = float(np.dot(rel, self.right))
        y = float(np.dot(rel, self.up))
        z = float(np.dot(rel, self.forward))
        if z <= 0.08:
            return None
        sx = self.width * 0.5 + (x * self.f) / z
        sy = self.height * 0.5 - (y * self.f) / z
        return sx, sy, z

    def visible(self, p: np.ndarray, margin: float = 8.0) -> bool:
        pr = self.project(p)
        if not pr:
            return False
        sx, sy, _ = pr
        return -margin <= sx < self.width + margin and -margin <= sy < self.height + margin


# ---------------------------------------------------------------------------
# lighting
# ---------------------------------------------------------------------------


_LIGHTS: list[tuple[np.ndarray, float]] = [
    (np.array([0.45, 0.88, 0.30], dtype=np.float64), 0.58),
    (np.array([-0.55, 0.55, 0.25], dtype=np.float64), 0.30),
    (np.array([0.15, 0.40, -0.75], dtype=np.float64), 0.20),
]
_AMBIENT = 0.34


def _norm(v: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-9 else v


def _shade(base: tuple[float, float, float], normal: np.ndarray) -> tuple[int, int, int]:
    n = _norm(normal.astype(np.float64))
    i = _AMBIENT
    for L, strength in _LIGHTS:
        i += strength * max(0.0, float(np.dot(n, _norm(L))))
    i = max(0.1, min(1.4, i))
    return (
        int(max(0, min(255, round(base[0] * 255 * i)))),
        int(max(0, min(255, round(base[1] * 255 * i)))),
        int(max(0, min(255, round(base[2] * 255 * i)))),
    )


# ---------------------------------------------------------------------------
# mesh primitives
# ---------------------------------------------------------------------------


@dataclass
class Tri:
    v0: np.ndarray
    v1: np.ndarray
    v2: np.ndarray
    color: tuple[float, float, float]
    normal: np.ndarray


@dataclass
class Label3D:
    """Screen-anchored label from a 3D surface contact point."""

    contact: np.ndarray  # world point on/near surface
    lines: list[str]
    kind: str  # "name" | "desc"
    # offset along surface normal (world) so plate sits just outside mesh
    normal: np.ndarray = field(default_factory=lambda: np.array([0.0, 1.0, 0.0]))


def _tri(v0, v1, v2, color: tuple[float, float, float]) -> Tri:
    n = np.cross(v1 - v0, v2 - v0)
    if np.linalg.norm(n) < 1e-9:
        n = np.array([0.0, 1.0, 0.0])
    return Tri(v0, v1, v2, color, n)


def add_box(
    tris: list[Tri],
    cx: float,
    y0: float,
    cz: float,
    sx: float,
    sy: float,
    sz: float,
    color: tuple[float, float, float],
    yaw: float = 0.0,
) -> np.ndarray:
    """Axis-aligned (or yawed) solid box. Returns top-center contact point."""
    hx, hz = sx * 0.5, sz * 0.5
    y1 = y0 + sy
    # local corners before yaw (around Y through center)
    locals_ = [
        np.array([dx, y, dz], dtype=np.float64)
        for dx in (-hx, hx)
        for y in (y0, y1)
        for dz in (-hz, hz)
    ]
    # map index: dx,y,dz order matches bit layout poorly — build named
    c = math.cos(yaw)
    s = math.sin(yaw)

    def xf(lx: float, ly: float, lz: float) -> np.ndarray:
        # rotate XZ around Y, then translate
        rx = c * lx + s * lz
        rz = -s * lx + c * lz
        return np.array([cx + rx, ly, cz + rz], dtype=np.float64)

    p = {
        "000": xf(-hx, y0, -hz),
        "100": xf(hx, y0, -hz),
        "010": xf(-hx, y1, -hz),
        "110": xf(hx, y1, -hz),
        "001": xf(-hx, y0, hz),
        "101": xf(hx, y0, hz),
        "011": xf(-hx, y1, hz),
        "111": xf(hx, y1, hz),
    }
    faces = [
        ("010", "011", "111", "110"),  # +Y
        ("000", "100", "101", "001"),  # -Y
        ("001", "101", "111", "011"),  # +Z
        ("000", "010", "110", "100"),  # -Z
        ("100", "110", "111", "101"),  # +X
        ("000", "001", "011", "010"),  # -X
    ]
    for a, b, c_, d in faces:
        tris.append(_tri(p[a], p[b], p[c_], color))
        tris.append(_tri(p[a], p[c_], p[d], color))
    return np.array([cx, y1, cz], dtype=np.float64)


def add_floor(tris: list[Tri], w_m: float, d_m: float) -> None:
    color = (0.86, 0.87, 0.89)
    v0 = np.array([-w_m / 2, 0.0, -d_m / 2])
    v1 = np.array([-w_m / 2, 0.0, d_m / 2])
    v2 = np.array([w_m / 2, 0.0, d_m / 2])
    v3 = np.array([w_m / 2, 0.0, -d_m / 2])
    tris.append(_tri(v0, v1, v2, color))
    tris.append(_tri(v0, v2, v3, color))


def add_floor_grid(tris: list[Tri], w_m: float, d_m: float, step: float = 1.0) -> None:
    """Subtle raised grid lines for spatial scale (MapCog-style grounding)."""
    line_c = (0.72, 0.73, 0.75)
    t = 0.03
    h = 0.012
    x = -w_m / 2
    while x <= w_m / 2 + 1e-6:
        add_box(tris, x, 0.001, 0.0, t, h, d_m, line_c)
        x += step
    z = -d_m / 2
    while z <= d_m / 2 + 1e-6:
        add_box(tris, 0.0, 0.001, z, w_m, h, t, line_c)
        z += step


def add_compass(tris: list[Tri], r: float = 0.35) -> list[Label3D]:
    """Small floor compass at origin."""
    labels: list[Label3D] = []
    # disc as low cylinder-ish stack of boxes
    add_box(tris, 0.0, 0.01, 0.0, r * 2, 0.02, r * 2, (0.55, 0.58, 0.62))
    # N wedge
    add_box(tris, 0.0, 0.03, -r * 0.55, 0.08, 0.04, r * 0.7, (0.95, 0.95, 0.98))
    labels.append(
        Label3D(np.array([0.0, 0.12, -r * 0.9]), ["N"], "desc", np.array([0, 1, 0.0]))
    )
    labels.append(
        Label3D(np.array([0.0, 0.12, r * 0.9]), ["S"], "desc", np.array([0, 1, 0.0]))
    )
    labels.append(
        Label3D(np.array([r * 0.9, 0.12, 0.0]), ["E"], "desc", np.array([0, 1, 0.0]))
    )
    labels.append(
        Label3D(np.array([-r * 0.9, 0.12, 0.0]), ["W"], "desc", np.array([0, 1, 0.0]))
    )
    return labels


def _facing_yaw(facing: Optional[str], look_at: Optional[str], actors: list[dict]) -> float:
    """Body yaw radians: 0 = +Z (south in our room convention... we use +Z as south).

    Map: north=-Z, south=+Z, east=+X, west=-X. Facing north looks toward -Z → yaw=pi.
    """
    card = {
        "north": math.pi,
        "n": math.pi,
        "south": 0.0,
        "s": 0.0,
        "east": -math.pi / 2,
        "e": -math.pi / 2,
        "west": math.pi / 2,
        "w": math.pi / 2,
    }
    if facing:
        f = str(facing).strip().lower()
        if f in card:
            return card[f]
        # entity id target for body facing
        for a in actors:
            if a.get("cast_id") == facing or a.get("name") == facing:
                # will compute after positions known — caller may pass vector
                pass
    if look_at and str(look_at).lower() not in ("camera", "scene"):
        for a in actors:
            if a.get("cast_id") == look_at or a.get("name") == look_at:
                return 0.0  # refined by vector below
    return 0.0


def _yaw_toward(from_xz: tuple[float, float], to_xz: tuple[float, float]) -> float:
    dx = to_xz[0] - from_xz[0]
    dz = to_xz[1] - from_xz[1]
    # yaw 0 faces +Z; atan2(dx, dz)
    return math.atan2(dx, dz)


def add_mannequin(
    tris: list[Tri],
    cx: float,
    cz: float,
    posture: Optional[str],
    color: tuple[float, float, float],
    yaw: float = 0.0,
    look_yaw: Optional[float] = None,
    *,
    limb_identity: bool = True,
    base_y: float = 0.0,
) -> tuple[np.ndarray, np.ndarray]:
    """MapCog-inspired solid mannequin with L/R limbs + face plate + facing wedge.

    Returns (head_contact, chest_contact) world points for labels.
    """
    sitting = (posture or "").lower() in ("sitting", "seated", "sit", "crouching", "kneeling")
    # limb identity colors (orientation reading) — off in conditioning greyscale mode
    if limb_identity:
        l_col = (0.82, 0.32, 0.32)
        r_col = (0.32, 0.45, 0.82)
        face = (0.95, 0.96, 0.98)
        wedge = (1.0, 1.0, 1.0)
    else:
        l_col = r_col = color
        face = (0.88, 0.88, 0.90)
        wedge = (0.85, 0.85, 0.87)

    def place_box(lx, ly, lz, sx, sy, sz, col, local_yaw=0.0):
        # local offset then body yaw
        c, s = math.cos(yaw), math.sin(yaw)
        wx = cx + c * lx + s * lz
        wz = cz + -s * lx + c * lz
        add_box(tris, wx, base_y + ly, wz, sx, sy, sz, col, yaw=yaw + local_yaw)

    if sitting:
        place_box(0, 0.0, 0.0, 0.42, 0.42, 0.40, color)  # seat
        place_box(0, 0.42, 0.0, 0.40, 0.52, 0.28, color)  # torso
        place_box(-0.18, 0.72, 0.05, 0.10, 0.28, 0.10, l_col)  # L arm
        place_box(0.18, 0.72, 0.05, 0.10, 0.28, 0.10, r_col)  # R arm
        place_box(0, 0.94, 0.0, 0.22, 0.22, 0.22, tuple(min(1.0, c + 0.05) for c in color))
        # face plate slightly forward in body frame (+Z after yaw)
        hy = 1.05
        c, s = math.cos(yaw), math.sin(yaw)
        # head yaw may differ for look-at
        hyaw = look_yaw if look_yaw is not None else yaw
        hc, hs = math.cos(hyaw), math.sin(hyaw)
        face_x = cx + hc * 0.0 + hs * 0.12
        face_z = cz + -hs * 0.0 + hc * 0.12
        add_box(tris, face_x, base_y + hy, face_z, 0.14, 0.12, 0.04, face, yaw=hyaw)
        # floor facing wedge
        place_box(0, 0.02, 0.28, 0.12, 0.03, 0.22, wedge)
        head = np.array([cx, base_y + 1.20, cz])
        chest = np.array([cx, base_y + 0.78, cz])
        return head, chest

    # standing
    place_box(-0.10, 0.0, 0.0, 0.13, 0.78, 0.13, l_col)
    place_box(0.10, 0.0, 0.0, 0.13, 0.78, 0.13, r_col)
    place_box(0, 0.78, 0.0, 0.40, 0.58, 0.26, color)
    place_box(-0.20, 1.15, 0.05, 0.10, 0.36, 0.10, l_col)
    place_box(0.20, 1.15, 0.05, 0.10, 0.36, 0.10, r_col)
    place_box(0, 1.36, 0.0, 0.24, 0.24, 0.24, tuple(min(1.0, c + 0.05) for c in color))
    hyaw = look_yaw if look_yaw is not None else yaw
    hc, hs = math.cos(hyaw), math.sin(hyaw)
    face_x = cx + hs * 0.13
    face_z = cz + hc * 0.13
    add_box(tris, face_x, base_y + 1.48, face_z, 0.15, 0.13, 0.04, face, yaw=hyaw)
    place_box(0, 0.02, 0.32, 0.14, 0.03, 0.28, wedge)
    head = np.array([cx, base_y + 1.68, cz])
    chest = np.array([cx, base_y + 1.15, cz])
    return head, chest


# ---------------------------------------------------------------------------
# raster
# ---------------------------------------------------------------------------


def _rasterize_triangle(
    color_buf: np.ndarray,
    z_buf: np.ndarray,
    p0: tuple[float, float, float],
    p1: tuple[float, float, float],
    p2: tuple[float, float, float],
    rgb: tuple[int, int, int],
) -> None:
    h, w = z_buf.shape
    xs = [p0[0], p1[0], p2[0]]
    ys = [p0[1], p1[1], p2[1]]
    min_x = max(0, int(math.floor(min(xs))))
    max_x = min(w - 1, int(math.ceil(max(xs))))
    min_y = max(0, int(math.floor(min(ys))))
    max_y = min(h - 1, int(math.ceil(max(ys))))
    if min_x > max_x or min_y > max_y:
        return
    x0, y0, z0 = p0
    x1, y1, z1 = p1
    x2, y2, z2 = p2
    denom = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
    if abs(denom) < 1e-9:
        return
    xs_arr = np.arange(min_x, max_x + 1, dtype=np.float64) + 0.5
    ys_arr = np.arange(min_y, max_y + 1, dtype=np.float64) + 0.5
    XX, YY = np.meshgrid(xs_arr, ys_arr)
    w0 = ((y1 - y2) * (XX - x2) + (x2 - x1) * (YY - y2)) / denom
    w1 = ((y2 - y0) * (XX - x2) + (x0 - x2) * (YY - y2)) / denom
    w2 = 1.0 - w0 - w1
    mask = (w0 >= -1e-5) & (w1 >= -1e-5) & (w2 >= -1e-5)
    if not np.any(mask):
        return
    zz = w0 * z0 + w1 * z1 + w2 * z2
    region_z = z_buf[min_y : max_y + 1, min_x : max_x + 1]
    closer = mask & (zz < region_z)
    if not np.any(closer):
        return
    region_z[closer] = zz[closer]
    region = color_buf[min_y : max_y + 1, min_x : max_x + 1]
    region[closer, 0] = rgb[0]
    region[closer, 1] = rgb[1]
    region[closer, 2] = rgb[2]


def render_tris(
    tris: list[Tri], cam: CameraFrame, *, bg: tuple[int, int, int] = (228, 230, 233)
) -> Image.Image:
    w, h = cam.width, cam.height
    color_buf = np.zeros((h, w, 3), dtype=np.uint8)
    color_buf[:, :] = np.array(bg, dtype=np.uint8)
    z_buf = np.full((h, w), np.inf, dtype=np.float64)
    for t in tris:
        center = (t.v0 + t.v1 + t.v2) / 3.0
        view = cam.eye - center
        n = t.normal
        if np.linalg.norm(n) > 1e-9 and float(np.dot(n, view)) <= 0:
            continue
        p0 = cam.project(t.v0)
        p1 = cam.project(t.v1)
        p2 = cam.project(t.v2)
        if p0 is None or p1 is None or p2 is None:
            continue
        rgb = _shade(t.color, n)
        _rasterize_triangle(color_buf, z_buf, p0, p1, p2, rgb)
    return Image.fromarray(color_buf)


# ---------------------------------------------------------------------------
# labels on surface contact points
# ---------------------------------------------------------------------------


def _wrap_lines(text: str, width: int = 36) -> list[str]:
    words = (text or "").split()
    if not words:
        return []
    lines: list[str] = []
    cur: list[str] = []
    for w in words:
        trial = (" ".join(cur + [w])).strip()
        if len(trial) > width and cur:
            lines.append(" ".join(cur))
            cur = [w]
        else:
            cur.append(w)
    if cur:
        lines.append(" ".join(cur))
    return lines


def _draw_label_plate(
    draw: ImageDraw.ImageDraw,
    cam: CameraFrame,
    lab: Label3D,
    font,
    *,
    footer_h: int = 26,
) -> None:
    """Draw multi-line label fully on-screen, anchored to surface contact.

    Contact is projected; plate is offset slightly toward screen-up along the
    projected surface normal, then clamped so every line stays visible.
    """
    # lift contact slightly along normal so it sits on outer surface
    n = lab.normal.astype(np.float64)
    if np.linalg.norm(n) < 1e-9:
        n = np.array([0.0, 1.0, 0.0])
    else:
        n = n / np.linalg.norm(n)
    contact = lab.contact + n * 0.06
    pr = cam.project(contact)
    if not pr:
        return
    sx, sy, _z = pr
    # only label if contact roughly in view (with margin)
    if sx < -40 or sx > cam.width + 40 or sy < -40 or sy > cam.height + 40:
        return

    lines = [ln for ln in lab.lines if ln]
    if not lines:
        return

    # approximate char size for default font
    char_w, line_h = 6, 12
    pad_x, pad_y = 4, 3
    max_line = max(len(ln) for ln in lines)
    box_w = max_line * char_w + pad_x * 2
    box_h = len(lines) * line_h + pad_y * 2

    # prefer plate just above contact in screen space
    x0 = int(sx - box_w / 2)
    y0 = int(sy - box_h - 4)

    # clamp fully visible (above footer)
    max_x = cam.width - box_w - 2
    max_y = cam.height - footer_h - box_h - 2
    x0 = max(2, min(max_x, x0))
    y0 = max(2, min(max_y, y0))

    if lab.kind == "name":
        bg = (255, 255, 255)
        fg = (18, 18, 22)
        border = (30, 30, 34)
    else:
        bg = (36, 38, 44)
        fg = (255, 214, 70)
        border = (20, 20, 24)

    draw.rectangle([x0 - 1, y0 - 1, x0 + box_w + 1, y0 + box_h + 1], outline=border, fill=bg)
    # leader: short line from contact to plate bottom-center if contact still in frame
    if 0 <= sx < cam.width and 0 <= sy < cam.height - footer_h:
        bx, by = x0 + box_w // 2, y0 + box_h
        if abs(by - sy) > 6 or abs(bx - sx) > 6:
            draw.line([(sx, sy), (bx, by)], fill=border, width=1)

    for i, ln in enumerate(lines):
        draw.text((x0 + pad_x, y0 + pad_y + i * line_h), ln, fill=fg, font=font)


# ---------------------------------------------------------------------------
# public API
# ---------------------------------------------------------------------------


_WALL = (0.58, 0.60, 0.64)
_WALL_N = (0.42, 0.52, 0.62)
_WALL_S = (0.55, 0.42, 0.38)
_WALL_E = (0.40, 0.55, 0.48)
_WALL_W = (0.55, 0.50, 0.38)
_STRUCT = (0.50, 0.48, 0.44)
_OPENING = (0.75, 0.82, 0.90)

_CAST_COLORS = [
    (0.22, 0.55, 0.85),
    (0.85, 0.35, 0.28),
    (0.25, 0.70, 0.45),
    (0.85, 0.65, 0.20),
    (0.60, 0.35, 0.80),
]


def _clamp_camera_inside(camera: dict[str, Any], w_m: float, d_m: float) -> dict[str, Any]:
    cam = dict(camera or {})
    eye = dict(cam.get("eye") or {})
    look = dict(cam.get("look") or {"x": 0.0, "y": 1.0, "z": 0.0})
    margin = 0.55
    x = float(eye.get("x", 0.0))
    y = float(eye.get("y", 1.45))
    z = float(eye.get("z", d_m * 0.25))
    x = max(-w_m / 2 + margin, min(w_m / 2 - margin, x))
    z = max(-d_m / 2 + margin, min(d_m / 2 - margin, z))
    y = max(1.1, min(2.2, y))
    cam["eye"] = {"x": x, "y": y, "z": z}
    lx = max(-w_m / 2 + 0.2, min(w_m / 2 - 0.2, float(look.get("x", 0.0))))
    lz = max(-d_m / 2 + 0.2, min(d_m / 2 - 0.2, float(look.get("z", 0.0))))
    cam["look"] = {"x": lx, "y": float(look.get("y", 1.0)), "z": lz}
    cam.setdefault("fov_deg", 55)
    return cam


def _struct_dims(st: dict[str, Any]) -> tuple[float, float, float, str]:
    size = st.get("size") or {}
    shape = str(st.get("shape") or "box").lower()
    w = float(size.get("w", 0.6))
    d = float(size.get("d", 0.6))
    h = float(size.get("h", 0.8))
    if shape in ("counter",):
        h = max(0.85, min(h, 1.15))
        d = min(d, 0.7)
    elif shape in ("shelf", "hanging"):
        d = min(d if d else 0.3, 0.4)
        h = max(h, 0.25)
    elif shape in ("low_box", "table"):
        h = max(0.35, min(h, 0.85))
    elif shape in ("slab", "mat", "flat"):
        h = max(0.03, min(h, 0.08))
    elif shape in ("pillar", "cylinder"):
        w = d = min(w, d)
    return w, d, h, shape


def _wall_frame(side: str, w_m: float, d_m: float, wall_t: float = 0.12) -> dict[str, Any]:
    """World frame for a wall: origin left (u=0), along +u, inward normal."""
    if side == "north":
        # wall at z = -d/2; face room looking +Z; u left→right = -X → +X
        return {
            "origin": np.array([-w_m / 2, 0.0, -d_m / 2], dtype=np.float64),
            "along": np.array([w_m, 0.0, 0.0], dtype=np.float64),
            "inward": np.array([0.0, 0.0, 1.0], dtype=np.float64),
            "length": w_m,
            "slab_center": (0.0, -d_m / 2),
            "slab_size": (w_m + wall_t, wall_t),
        }
    if side == "south":
        # wall at z = +d/2; inward -Z; u left→right when facing wall from center = +X → -X
        return {
            "origin": np.array([w_m / 2, 0.0, d_m / 2], dtype=np.float64),
            "along": np.array([-w_m, 0.0, 0.0], dtype=np.float64),
            "inward": np.array([0.0, 0.0, -1.0], dtype=np.float64),
            "length": w_m,
            "slab_center": (0.0, d_m / 2),
            "slab_size": (w_m + wall_t, wall_t),
        }
    if side == "east":
        # wall at x = +w/2; inward -X; u south→north = +Z → -Z when facing wall
        return {
            "origin": np.array([w_m / 2, 0.0, d_m / 2], dtype=np.float64),
            "along": np.array([0.0, 0.0, -d_m], dtype=np.float64),
            "inward": np.array([-1.0, 0.0, 0.0], dtype=np.float64),
            "length": d_m,
            "slab_center": (w_m / 2, 0.0),
            "slab_size": (wall_t, d_m + wall_t),
        }
    # west
    return {
        "origin": np.array([-w_m / 2, 0.0, -d_m / 2], dtype=np.float64),
        "along": np.array([0.0, 0.0, d_m], dtype=np.float64),
        "inward": np.array([1.0, 0.0, 0.0], dtype=np.float64),
        "length": d_m,
        "slab_center": (-w_m / 2, 0.0),
        "slab_size": (wall_t, d_m + wall_t),
    }


def place_wall_object(
    tris: list[Tri],
    labels: list[Label3D],
    side: str,
    obj: dict[str, Any],
    w_m: float,
    d_m: float,
    color: tuple[float, float, float],
    wall_t: float = 0.12,
) -> None:
    """Place one wall object by u/v/depth and label at surface contact."""
    frame = _wall_frame(side, w_m, d_m, wall_t)
    u = float(obj.get("u", 0.5))
    u = max(0.02, min(0.98, u))
    v = float(obj.get("v", 0.0))
    depth = float(obj.get("depth", 0.35))
    size = obj.get("size") or {}
    shape = str(obj.get("shape") or "box").lower()
    # w along wall, h vertical, d into room
    along_w = float(size.get("w", 0.5))
    h = float(size.get("h", 0.5))
    into = float(size.get("d", depth))
    if shape in ("shelf", "hanging"):
        into = min(into, 0.38)
        h = max(h, 0.2)
    elif shape == "counter":
        h = max(0.85, min(h, 1.15))
        into = min(into, 0.7)
    elif shape == "low_box":
        h = max(0.15, min(h, 0.7))

    # center of object in wall plane
    along = frame["along"]
    origin = frame["origin"]
    inward = frame["inward"]
    length = float(frame["length"])
    # position along wall at object center
    p_wall = origin + along * u
    # pull into room: half depth from wall face + small gap from slab
    face_offset = wall_t * 0.5 + into * 0.5 + 0.02
    cx = float(p_wall[0] + inward[0] * face_offset)
    cz = float(p_wall[2] + inward[2] * face_offset)
    y0 = v
    if str(obj.get("mount") or "wall") == "hanging":
        y0 = max(v, 1.2)

    # orient box: for N/S walls, w is along X; for E/W, w along Z
    if side in ("north", "south"):
        sx, sz = along_w, into
    else:
        sx, sz = into, along_w

    top = add_box(tris, cx, y0, cz, sx, h, sz, color)
    # contact on face toward room center (inward-facing surface)
    contact = np.array(
        [cx + inward[0] * (into * 0.5 + 0.02), y0 + h * 0.55, cz + inward[2] * (into * 0.5 + 0.02)],
        dtype=np.float64,
    )
    # prefer top for shelves hanging high labels readability
    if shape in ("shelf", "hanging", "counter"):
        contact = top + inward * 0.05
    desc = str(obj.get("desc") or obj.get("name") or obj.get("id") or "wall object")
    labels.append(Label3D(contact, _wrap_lines(desc, 30), "desc", inward.copy()))


def render_labeled_frame(
    scene3d: dict[str, Any],
    actors: list[dict[str, Any]],
    camera: dict[str, Any],
    *,
    width: int = 960,
    height: int = 540,
    conditioning: bool = False,
    show_labels: bool = True,
    clamp_camera: bool = True,
) -> Image.Image:
    """Render scene.

    ``conditioning=True`` selects neutral massing. ``show_labels=False`` is the
    clean image-model conditioning plate; labels remain available on a separate
    review render and never need to be painted into the final frame.
    """
    env = scene3d.get("env") or {}
    grid = env.get("grid") or {"width": 6.0, "depth": 5.0}
    w_m = float(grid.get("width", 6.0))
    d_m = float(grid.get("depth", 5.0))
    if clamp_camera:
        camera = _clamp_camera_inside(camera, w_m, d_m)
    cam = CameraFrame.from_dict(camera, width, height)

    tris: list[Tri] = []
    labels: list[Label3D] = []

    # greyscale massing for conditioning; tinted walls for human previs
    floor_c = (0.72, 0.73, 0.75) if conditioning else None
    if conditioning:
        add_floor(tris, w_m, d_m)
        # lighter floor for photo-mode massing
        # overwrite last floor tris color by re-adding
        tris.clear()
        add_floor(tris, w_m, d_m)
        # force floor color greyer
        for t in tris:
            t.color = (0.78, 0.79, 0.81)
        add_floor_grid(tris, w_m, d_m, step=max(0.75, min(w_m, d_m) / 5))
        # NO compass in conditioning — N/S glyphs leak into Nano Banana
    else:
        add_floor(tris, w_m, d_m)
        add_floor_grid(tris, w_m, d_m, step=max(0.5, min(w_m, d_m) / 6))
        labels.extend(add_compass(tris, r=0.28))

    wall_h = 2.6 if conditioning else 2.5
    wall_t = 0.12
    if conditioning:
        # uniform greyscale walls — materials come from yellow labels + prompt
        wall_colors = {k: (0.55, 0.56, 0.58) for k in ("north", "south", "east", "west")}
        struct_c = (0.48, 0.49, 0.51)
        # pure greyscale mannequins (no L/R color bleed into Nano Banana)
        cast_palette = [(0.40, 0.41, 0.43), (0.48, 0.48, 0.50), (0.36, 0.37, 0.39)]
        limb_identity = False
    else:
        wall_colors = {
            "north": _WALL_N,
            "south": _WALL_S,
            "east": _WALL_E,
            "west": _WALL_W,
        }
        struct_c = _STRUCT
        cast_palette = _CAST_COLORS
        limb_identity = True
    # Floor / ceiling design labels (spatial design language)
    if env.get("floor_design"):
        labels.append(
            Label3D(
                np.array([0.0, 0.05, d_m * 0.15]),
                _wrap_lines(f"floor: {env['floor_design']}", 34),
                "desc",
                np.array([0.0, 1.0, 0.0]),
            )
        )
    if env.get("ceiling_design") and not conditioning:
        labels.append(
            Label3D(
                np.array([0.0, wall_h - 0.15, 0.0]),
                _wrap_lines(f"ceiling: {env['ceiling_design']}", 34),
                "desc",
                np.array([0.0, -1.0, 0.0]),
            )
        )

    for wall in env.get("walls") or []:
        side = wall.get("side") or "north"
        desc = wall.get("desc") or f"{side} wall"
        design = wall.get("design") or wall.get("finish") or desc
        finish = wall.get("finish") or ""
        col = wall_colors.get(side, _WALL)
        wh = float(wall.get("height") or wall_h)
        frame = _wall_frame(side, w_m, d_m, wall_t)
        sc = frame["slab_center"]
        ss = frame["slab_size"]
        nrm = frame["inward"]
        add_box(tris, sc[0], 0.0, sc[1], ss[0], wh, ss[1], col)

        # openings as lighter panels on wall face
        for op in wall.get("openings") or []:
            off = float(op.get("offset") or 0.0)  # -1..1
            u = (off + 1.0) * 0.5
            otype = str(op.get("type") or "door")
            oh = float(op.get("height") or (2.05 if otype == "door" else 1.05))
            oy = float(op.get("sill") or (0.0 if otype == "door" else 0.95))
            ow = float(op.get("width") or (0.95 if otype == "door" else 1.15))
            fake = {
                "id": f"opening_{side}_{otype}",
                "u": u,
                "v": oy,
                "depth": 0.1,
                "size": {"w": ow, "h": oh, "d": 0.1},
                "shape": "box",
                "desc": op.get("desc") or otype,
                "mount": "wall",
            }
            place_wall_object(
                tris, labels, side, fake, w_m, d_m, _OPENING, wall_t
            )

        # full wall object/mesh layout
        for obj in wall.get("objects") or []:
            if not isinstance(obj, dict):
                continue
            place_wall_object(
                tris, labels, side, obj, w_m, d_m, struct_c, wall_t
            )

        # wall design label at mid face (finish + design)
        contact = np.array(
            [sc[0] + nrm[0] * 0.1, wh * 0.72, sc[1] + nrm[2] * 0.1],
            dtype=np.float64,
        )
        wall_lines = [f"{side.upper()} wall"]
        if finish:
            wall_lines.extend(_wrap_lines(f"finish: {finish}", 32))
        wall_lines.extend(_wrap_lines(str(design), 32))
        labels.append(Label3D(contact, wall_lines, "desc", nrm.copy()))

    # freestanding floor structures (room center set dressing) — static meshes
    for st in env.get("structures") or []:
        pos = st.get("pos") or {"x": 0, "z": 0}
        cx = float(pos.get("x", 0))
        cz = float(pos.get("z", 0))
        base_y = float(pos.get("y", st.get("base_y", st.get("elevation", 0.0))) or 0.0)
        sw, sd, sh, shape = _struct_dims(st)
        top = add_box(tris, cx, base_y, cz, sw, sh, sd, struct_c)
        desc = str(st.get("desc") or st.get("name") or st.get("id") or "object")
        labels.append(
            Label3D(top, _wrap_lines(desc, 34), "desc", np.array([0.0, 1.0, 0.0]))
        )

    # Building masses (exterior symbolic geometry + box mesh) from floorplan/worldform
    _BUILDING = np.array([0.42, 0.44, 0.50], dtype=np.float64)
    _ROOF = np.array([0.32, 0.34, 0.40], dtype=np.float64)
    for bd in env.get("buildings") or []:
        if not isinstance(bd, dict):
            continue
        pos = bd.get("pos") or {"x": 0, "z": 0}
        if not isinstance(pos, dict):
            continue
        cx = float(pos.get("x", 0.0) or 0.0)
        cz = float(pos.get("z", 0.0) or 0.0)
        base_y = float(bd.get("elev") or pos.get("y") or 0.0)
        bw = max(0.8, float(bd.get("w") or bd.get("w_m") or 6.0))
        bd_d = max(0.8, float(bd.get("d") or bd.get("d_m") or 5.0))
        bh = max(1.5, float(bd.get("h") or bd.get("h_m") or 4.0))
        top = add_box(tris, cx, base_y, cz, bw, bh, bd_d, _BUILDING)
        # thin roof slab for silhouette
        add_box(tris, cx, base_y + bh, cz, bw * 1.04, 0.18, bd_d * 1.04, _ROOF)
        label = str(bd.get("label") or bd.get("name") or bd.get("id") or "building")
        labels.append(
            Label3D(
                top + np.array([0.0, 0.2, 0.0]),
                _wrap_lines(label, 28),
                "desc",
                np.array([0.0, 1.0, 0.0]),
            )
        )

    # Paths / roads as ground strips (geometry guide for exterior orbit previs)
    _PATH = np.array([0.35, 0.36, 0.40], dtype=np.float64)
    for pth in env.get("paths") or []:
        if not isinstance(pth, dict):
            continue
        pts = pth.get("points") or []
        if len(pts) < 2:
            continue
        width_m = max(0.4, float(pth.get("width") or pth.get("width_m") or 2.0))
        elev = float(pth.get("elev") or 0.0)
        for i in range(len(pts) - 1):
            a, b = pts[i], pts[i + 1]
            if not isinstance(a, dict) or not isinstance(b, dict):
                continue
            ax, az = float(a.get("x", 0)), float(a.get("z", 0))
            bx, bz = float(b.get("x", 0)), float(b.get("z", 0))
            mx, mz = (ax + bx) * 0.5, (az + bz) * 0.5
            dx, dz = bx - ax, bz - az
            length = math.hypot(dx, dz)
            if length < 1e-4:
                continue
            # slab along segment (approx axis-aligned box for solid previs)
            sx = max(width_m, abs(dx) + width_m * 0.25)
            sz = max(width_m, abs(dz) + width_m * 0.25)
            add_box(tris, mx, elev, mz, sx, 0.06, sz, _PATH)

    # resolve actor positions for look-at
    actor_pos: dict[str, tuple[float, float]] = {}
    for act in actors:
        pos = act.get("pos") or {}
        if isinstance(pos, dict):
            actor_pos[act.get("cast_id") or ""] = (
                float(pos.get("x", 0)),
                float(pos.get("z", 0)),
            )
            if act.get("name"):
                actor_pos[str(act["name"])] = (
                    float(pos.get("x", 0)),
                    float(pos.get("z", 0)),
                )

    for i, act in enumerate(actors):
        pos = act.get("pos") or {"x": 0, "z": 0}
        if isinstance(pos, str):
            continue
        cx = float(pos.get("x", 0))
        cz = float(pos.get("z", 0))
        col = cast_palette[i % len(cast_palette)]
        facing = act.get("facing")
        look_at = act.get("look_at")
        yaw = _facing_yaw(facing, look_at, actors)
        # refine yaw toward entity if facing is entity id
        if facing and facing in actor_pos:
            yaw = _yaw_toward((cx, cz), actor_pos[facing])
        look_yaw = None
        if look_at:
            la = str(look_at).lower()
            if la == "camera":
                # face camera eye
                look_yaw = _yaw_toward((cx, cz), (float(cam.eye[0]), float(cam.eye[2])))
            elif look_at in actor_pos:
                look_yaw = _yaw_toward((cx, cz), actor_pos[look_at])
            elif la in ("north", "south", "east", "west", "n", "s", "e", "w"):
                look_yaw = _facing_yaw(la, None, actors)
        if look_yaw is None and facing and str(facing).lower() not in (
            "north",
            "south",
            "east",
            "west",
            "n",
            "s",
            "e",
            "w",
        ):
            if facing in actor_pos:
                look_yaw = yaw

        head, chest = add_mannequin(
            tris,
            cx,
            cz,
            act.get("posture"),
            col,
            yaw=yaw,
            look_yaw=look_yaw if look_yaw is not None else yaw,
            limb_identity=limb_identity,
            base_y=float(pos.get("y", 0.0) or 0.0),
        )

        name = str(act.get("name") or act.get("cast_id") or "actor")
        pose = act.get("pose_description") or act.get("posture") or "standing"
        expr = act.get("expression") or "neutral"
        # attention text
        if look_at:
            if str(look_at).lower() == "camera":
                attn = "looking at camera"
            else:
                # resolve friendly name
                attn_name = look_at
                for a in actors:
                    if a.get("cast_id") == look_at:
                        attn_name = a.get("name") or look_at
                        break
                attn = f"looking at {attn_name}"
        elif facing:
            attn = f"facing {facing}"
        else:
            attn = "attention unclear"

        lines = [
            name,
            f"pose: {pose}",
            f"expression: {expr}",
            attn,
        ]
        # multi-line plate on head surface contact (fully visible clamped)
        labels.append(
            Label3D(head, lines, "name", np.array([0.0, 1.0, 0.0]))
        )

    bg = (235, 236, 238) if conditioning else (228, 230, 233)
    img = render_tris(tris, cam, bg=bg)
    draw = ImageDraw.Draw(img)
    try:
        # try a slightly larger default-ish font; fall back
        font = ImageFont.load_default()
    except Exception:
        font = None

    # force yellow-on-dark for all labels in conditioning (MapCog recipe)
    footer_h = 0 if conditioning else 26
    if show_labels:
        for lab in labels:
            if cam.project(lab.contact) is None:
                continue
            if conditioning:
                lab.kind = "desc"  # yellow metadata style for all
            _draw_label_plate(draw, cam, lab, font, footer_h=footer_h)

    if not conditioning:
        draw.rectangle([0, height - 26, width, height], fill=(36, 38, 42))
        draw.text(
            (8, height - 20),
            "solid lit previs · floor grid · cast pose/expression/look · labels on surface contact",
            fill=(200, 200, 200),
            font=font,
        )
    return img


def actors_from_beat(
    beat: dict[str, Any], cast_list: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    name_by_id = {c.get("cast_id"): c.get("name") for c in cast_list}
    out = []
    for cp in beat.get("cast_present") or []:
        placement = cp.get("placement") or {}
        out.append(
            {
                "cast_id": cp.get("cast_id"),
                "name": name_by_id.get(cp.get("cast_id"), cp.get("cast_id")),
                "pos": placement.get("pos"),
                "posture": placement.get("posture"),
                "facing": placement.get("facing"),
                "look_at": placement.get("look_at"),
                "pose_description": placement.get("pose_description"),
                "expression": placement.get("expression"),
                "surface": placement.get("surface"),
                "age_tag": cp.get("age_tag"),
                "state_tag": cp.get("state_tag"),
            }
        )
    return out
