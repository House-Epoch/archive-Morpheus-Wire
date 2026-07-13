# Factored from MapCog.ai directional_engine at commit
# 1d0424f530db229c817ce5950206a3a00fe822fe; kept deterministic and in-process.
"""softgl — a tiny software 3D rasterizer (NumPy + Pillow only).

Replaces the original engine's three.js + headless-Chromium capture path with a
dependency-light, fully portable renderer: a perspective camera, primitive mesh
builders (plane / box / cylinder / sphere / cone), a z-buffered triangle
rasterizer, and flat two-sided Lambert shading. No GPU, no OpenGL, no browser —
it runs identically on Windows-ARM, Linux, or CI.

Coordinate convention matches the geometry core and the three.js renderer:
right-handed, Y up, north = -Z, east = +X.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, Optional

import numpy as np

# ---------------------------------------------------------------------------
# Mesh + primitive builders. Vertices are (N,3) float arrays in world space.
# ---------------------------------------------------------------------------
@dataclass
class Mesh:
    verts: np.ndarray              # (N, 3)
    faces: np.ndarray              # (M, 3) int indices
    color: tuple[float, float, float]  # rgb 0..1
    # Optional semantic annotation metadata (camera labels / product policy).
    semantic_id: Optional[str] = None
    label: Optional[str] = None
    description: Optional[str] = None
    role: Optional[str] = None
    annotation_required: bool = False

    def transformed(self, mat: np.ndarray) -> "Mesh":
        v = np.c_[self.verts, np.ones(len(self.verts))] @ mat.T
        return Mesh(
            v[:, :3],
            self.faces,
            self.color,
            semantic_id=self.semantic_id,
            label=self.label,
            description=self.description,
            role=self.role,
            annotation_required=self.annotation_required,
        )


def _T(x: float, y: float, z: float) -> np.ndarray:
    m = np.eye(4)
    m[:3, 3] = (x, y, z)
    return m


def _Ry(theta: float) -> np.ndarray:
    c, s = np.cos(theta), np.sin(theta)
    return np.array([[c, 0, s, 0], [0, 1, 0, 0], [-s, 0, c, 0], [0, 0, 0, 1]], float)


def _Rz(theta: float) -> np.ndarray:
    c, s = np.cos(theta), np.sin(theta)
    return np.array([[c, -s, 0, 0], [s, c, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]], float)


def plane(w: float, d: float, color) -> Mesh:
    """Flat quad on the XZ plane (y=0), centered at origin."""
    hw, hd = w / 2, d / 2
    v = np.array([[-hw, 0, -hd], [hw, 0, -hd], [hw, 0, hd], [-hw, 0, hd]], float)
    f = np.array([[0, 1, 2], [0, 2, 3]])
    return Mesh(v, f, color)


def box(w: float, h: float, d: float, color) -> Mesh:
    hw, hh, hd = w / 2, h / 2, d / 2
    v = np.array([
        [-hw, -hh, -hd], [hw, -hh, -hd], [hw, hh, -hd], [-hw, hh, -hd],
        [-hw, -hh, hd], [hw, -hh, hd], [hw, hh, hd], [-hw, hh, hd],
    ], float)
    f = np.array([
        [0, 1, 2], [0, 2, 3],  # -z
        [4, 6, 5], [4, 7, 6],  # +z
        [0, 4, 5], [0, 5, 1],  # -y
        [3, 2, 6], [3, 6, 7],  # +y
        [1, 5, 6], [1, 6, 2],  # +x
        [0, 3, 7], [0, 7, 4],  # -x
    ])
    return Mesh(v, f, color)


def cylinder(radius: float, height: float, color, segments: int = 16) -> Mesh:
    """Y-axis cylinder centered at origin (y in -h/2..h/2)."""
    hh = height / 2
    ang = np.linspace(0, 2 * np.pi, segments, endpoint=False)
    ring = np.c_[np.cos(ang) * radius, np.sin(ang) * radius]
    top = np.c_[ring[:, 0], np.full(segments, hh), ring[:, 1]]
    bot = np.c_[ring[:, 0], np.full(segments, -hh), ring[:, 1]]
    cap_t = np.array([[0, hh, 0]])
    cap_b = np.array([[0, -hh, 0]])
    verts = np.vstack([top, bot, cap_t, cap_b])
    ct, cb = 2 * segments, 2 * segments + 1
    faces = []
    for i in range(segments):
        j = (i + 1) % segments
        faces += [[i, j, segments + j], [i, segments + j, segments + i]]  # side
        faces.append([ct, j, i])                                          # top cap
        faces.append([cb, segments + i, segments + j])                    # bottom cap
    return Mesh(verts, np.array(faces), color)


def sphere(radius: float, color, lat: int = 10, lon: int = 16) -> Mesh:
    verts = []
    for i in range(lat + 1):
        theta = np.pi * i / lat
        for j in range(lon):
            phi = 2 * np.pi * j / lon
            verts.append([
                radius * np.sin(theta) * np.cos(phi),
                radius * np.cos(theta),
                radius * np.sin(theta) * np.sin(phi),
            ])
    verts = np.array(verts, float)
    faces = []
    for i in range(lat):
        for j in range(lon):
            a = i * lon + j
            b = i * lon + (j + 1) % lon
            c = (i + 1) * lon + j
            d = (i + 1) * lon + (j + 1) % lon
            faces += [[a, c, d], [a, d, b]]
    return Mesh(verts, np.array(faces), color)


def cone(radius: float, height: float, color, segments: int = 16) -> Mesh:
    """Y-axis cone: base at y=-h/2, tip at y=+h/2."""
    hh = height / 2
    ang = np.linspace(0, 2 * np.pi, segments, endpoint=False)
    ring = np.c_[np.cos(ang) * radius, np.full(segments, -hh), np.sin(ang) * radius]
    tip = np.array([[0, hh, 0]])
    base = np.array([[0, -hh, 0]])
    verts = np.vstack([ring, tip, base])
    ti, bi = segments, segments + 1
    faces = []
    for i in range(segments):
        j = (i + 1) % segments
        faces.append([i, j, ti])     # side
        faces.append([bi, j, i])     # base
    return Mesh(verts, np.array(faces), color)


# ---------------------------------------------------------------------------
# Camera matrices.
# ---------------------------------------------------------------------------
def look_at(eye, target, up=(0, 1, 0)) -> np.ndarray:
    eye = np.asarray(eye, float)
    target = np.asarray(target, float)
    up = np.asarray(up, float)
    f = target - eye
    fn = np.linalg.norm(f)
    f = f / fn if fn > 1e-9 else np.array([0, 0, -1.0])
    s = np.cross(f, up)
    sn = np.linalg.norm(s)
    s = s / sn if sn > 1e-9 else np.array([1.0, 0, 0])
    u = np.cross(s, f)
    m = np.eye(4)
    m[0, :3] = s
    m[1, :3] = u
    m[2, :3] = -f
    m[0, 3] = -s @ eye
    m[1, 3] = -u @ eye
    m[2, 3] = f @ eye
    return m


def perspective(fov_y_deg: float, aspect: float, near: float, far: float) -> np.ndarray:
    fy = np.deg2rad(fov_y_deg)
    t = 1.0 / np.tan(fy / 2)
    m = np.zeros((4, 4))
    m[0, 0] = t / aspect
    m[1, 1] = t
    m[2, 2] = (far + near) / (near - far)
    m[2, 3] = (2 * far * near) / (near - far)
    m[3, 2] = -1.0
    return m


# ---------------------------------------------------------------------------
# Lights (approximating the three.js renderer's rig).
# ---------------------------------------------------------------------------
@dataclass
class Lights:
    ambient: float = 0.65
    directional: list = field(default_factory=lambda: [
        # (direction-toward-light, color rgb 0..1, intensity)
        ((3, 8, 4), (1.0, 1.0, 1.0), 0.8),
        ((-4, 5, -4), (0.75, 0.82, 0.91), 0.5),
        ((0, 3, -6), (1.0, 1.0, 1.0), 0.3),
    ])
    hemi_sky: tuple = (0.87, 0.91, 1.0)
    hemi_ground: tuple = (0.13, 0.16, 0.20)
    hemi_intensity: float = 0.55


# ---------------------------------------------------------------------------
# Renderer.
# ---------------------------------------------------------------------------
@dataclass
class RenderResult:
    rgb: np.ndarray          # (H, W, 3) uint8
    project: Callable        # world (x,y,z) -> (sx, sy, depth, visible)


def render(meshes: list[Mesh], eye, target, *, width: int, height: int,
           fov_y: float = 60.0, near: float = 0.1, far: float = 100.0,
           lights: Optional[Lights] = None,
           bg: tuple[int, int, int] = (14, 17, 22)) -> RenderResult:
    lights = lights or Lights()
    eye = np.asarray(eye, float)
    view = look_at(eye, np.asarray(target, float))
    proj = perspective(fov_y, width / height, near, far)
    vp = proj @ view

    color_buf = np.empty((height, width, 3), np.float32)
    color_buf[:] = np.array(bg, np.float32) / 255.0
    z_buf = np.full((height, width), np.inf, np.float32)

    # Precompute normalized light directions.
    dir_lights = []
    for d, col, inten in lights.directional:
        d = np.asarray(d, float)
        n = np.linalg.norm(d)
        dir_lights.append((d / n if n > 1e-9 else d, np.asarray(col, float), inten))

    def shade(normal: np.ndarray, base: np.ndarray, centroid: np.ndarray) -> np.ndarray:
        # Two-sided: flip the normal to face the camera so inner wall faces light.
        view_dir = eye - centroid
        if normal @ view_dir < 0:
            normal = -normal
        lit = np.full(3, lights.ambient)
        for ld, col, inten in dir_lights:
            lit += col * inten * max(0.0, float(normal @ ld))
        # Hemisphere term blended by the up-component of the normal.
        t = normal[1] * 0.5 + 0.5
        hemi = (np.asarray(lights.hemi_ground) * (1 - t)
                + np.asarray(lights.hemi_sky) * t) * lights.hemi_intensity
        lit += hemi
        return np.clip(base * lit, 0.0, 1.0)

    for mesh in meshes:
        if len(mesh.faces) == 0:
            continue
        base = np.asarray(mesh.color, float)
        clip = np.c_[mesh.verts, np.ones(len(mesh.verts))] @ vp.T  # (N,4)
        w = clip[:, 3]
        ndc = clip[:, :3] / w[:, None]
        sx = (ndc[:, 0] * 0.5 + 0.5) * width
        sy = (1.0 - (ndc[:, 1] * 0.5 + 0.5)) * height
        sz = ndc[:, 2]
        for tri in mesh.faces:
            i0, i1, i2 = tri
            if w[i0] <= near or w[i1] <= near or w[i2] <= near:
                continue  # crosses / behind the near plane — cull
            x0, y0 = sx[i0], sy[i0]
            x1, y1 = sx[i1], sy[i1]
            x2, y2 = sx[i2], sy[i2]
            min_x = int(max(0, np.floor(min(x0, x1, x2))))
            max_x = int(min(width - 1, np.ceil(max(x0, x1, x2))))
            min_y = int(max(0, np.floor(min(y0, y1, y2))))
            max_y = int(min(height - 1, np.ceil(max(y0, y1, y2))))
            if min_x > max_x or min_y > max_y:
                continue
            area = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
            if abs(area) < 1e-7:
                continue
            xs = np.arange(min_x, max_x + 1)
            ys = np.arange(min_y, max_y + 1)
            gx, gy = np.meshgrid(xs + 0.5, ys + 0.5)
            w0 = ((x1 - gx) * (y2 - gy) - (x2 - gx) * (y1 - gy)) / area
            w1 = ((x2 - gx) * (y0 - gy) - (x0 - gx) * (y2 - gy)) / area
            w2 = 1.0 - w0 - w1
            inside = (w0 >= 0) & (w1 >= 0) & (w2 >= 0)
            if not inside.any():
                continue
            depth = w0 * sz[i0] + w1 * sz[i1] + w2 * sz[i2]
            sub_z = z_buf[min_y:max_y + 1, min_x:max_x + 1]
            paint = inside & (depth < sub_z)
            if not paint.any():
                continue
            v0, v1, v2 = mesh.verts[i0], mesh.verts[i1], mesh.verts[i2]
            normal = np.cross(v1 - v0, v2 - v0)
            nn = np.linalg.norm(normal)
            normal = normal / nn if nn > 1e-9 else np.array([0, 1.0, 0])
            centroid = (v0 + v1 + v2) / 3
            col = shade(normal, base, centroid)
            sub_c = color_buf[min_y:max_y + 1, min_x:max_x + 1]
            sub_c[paint] = col
            sub_z[paint] = depth[paint]

    rgb = (np.clip(color_buf, 0, 1) * 255).astype(np.uint8)

    def project(pt):
        clip = np.array([pt[0], pt[1], pt[2], 1.0]) @ vp.T
        if clip[3] <= near:
            return (0.0, 0.0, np.inf, False)
        nx, ny, nz = clip[:3] / clip[3]
        px = (nx * 0.5 + 0.5) * width
        py = (1.0 - (ny * 0.5 + 0.5)) * height
        visible = (-1.0 <= nx <= 1.0) and (-1.0 <= ny <= 1.0)
        return (float(px), float(py), float(nz), bool(visible))

    return RenderResult(rgb=rgb, project=project)


__all__ = [
    "Mesh", "plane", "box", "cylinder", "sphere", "cone",
    "look_at", "perspective", "Lights", "render", "RenderResult",
    "_T", "_Ry", "_Rz",
]
