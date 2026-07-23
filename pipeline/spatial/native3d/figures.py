# Factored from MapCog.ai directional_engine at commit
# 1d0424f530db229c817ce5950206a3a00fe822fe; kept deterministic and in-process.
"""Articulated humanoid figures for the 3D blocking render.

Replaces the simple cylinder+sphere capsule with a jointed mannequin — head,
neck, torso, pelvis, two arms (shoulder -> upper arm -> forearm -> hand) and two
legs (hip -> thigh -> shin -> foot) — posed by ``posture`` and oriented by the
engine-solved ``world_facing`` vector. Limbs are L/R color-coded and feet carry
a facing wedge so the figure's orientation is unambiguous in any camera angle.

A figure is built in a local frame (facing +Z, up +Y, feet at y=0), then placed
into the world by ``T(world) @ Ry(yaw) @ lift(base_y)``. Everything is plain
geometry on top of :mod:`softgl`.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from . import softgl

# L/R limb identity colors (orientation reading); torso/head keep entity color.
L_ARM = (0.82, 0.31, 0.31)   # red
R_ARM = (0.31, 0.44, 0.82)   # blue
L_LEG = (0.31, 0.69, 0.75)   # cyan
R_LEG = (0.78, 0.64, 0.31)   # amber
EXTREMITY = (0.90, 0.90, 0.92)
WEDGE = (1.0, 1.0, 1.0)

ARM_R = 0.055
LEG_R = 0.075


def _align_y_to(d: np.ndarray) -> np.ndarray:
    """4x4 rotation aligning local +Y to unit direction ``d`` (Rodrigues)."""
    n = np.linalg.norm(d)
    if n < 1e-9:
        return np.eye(4)
    d = d / n
    c = float(d[1])
    if c > 1 - 1e-8:
        return np.eye(4)
    if c < -1 + 1e-8:
        return softgl._Rz(math.pi)  # flip
    v = np.array([d[2], 0.0, -d[0]])      # cross(+Y, d)
    s = math.hypot(v[0], v[2])            # sin
    axis = v / s
    K = np.array([[0, -axis[2], axis[1]],
                  [axis[2], 0, -axis[0]],
                  [-axis[1], axis[0], 0]])
    R3 = np.eye(3) + s * K + (1 - c) * (K @ K)
    M = np.eye(4)
    M[:3, :3] = R3
    return M


def _bone(p0, p1, r: float, color, segments: int = 10):
    """A capsule-ish cylinder spanning two local points."""
    p0 = np.asarray(p0, float)
    p1 = np.asarray(p1, float)
    d = p1 - p0
    length = float(np.linalg.norm(d))
    if length < 1e-6:
        return None
    mid = (p0 + p1) / 2
    cyl = softgl.cylinder(r, length, color, segments=segments)
    return cyl.transformed(softgl._T(*mid) @ _align_y_to(d))


def _joint(p, r: float, color):
    return softgl.sphere(r, color, lat=8, lon=10).transformed(softgl._T(*p))


# Joint sets per posture, in the local facing-+Z frame, feet at y=0.
# Arms reach forward+down (an active "interacting with what's in front" pose).
def _skeleton(posture: str, gait_phase: float = 0.0) -> dict[str, Any]:
    if posture in ("sitting", "crouching", "kneeling"):
        return {
            "hip": {"L": (-0.10, 0.48, 0.0), "R": (0.10, 0.48, 0.0)},
            "knee": {"L": (-0.13, 0.30, 0.36), "R": (0.13, 0.30, 0.36)},
            "ankle": {"L": (-0.13, 0.08, 0.30), "R": (0.13, 0.08, 0.30)},
            "toe": {"L": (-0.13, 0.03, 0.46), "R": (0.13, 0.03, 0.46)},
            "pelvis_c": (0.0, 0.50, 0.0), "pelvis_top": (0.0, 0.58, 0.0),
            "shoulder": {"L": (-0.17, 0.95, 0.0), "R": (0.17, 0.95, 0.0)},
            "elbow": {"L": (-0.21, 0.74, 0.22), "R": (0.21, 0.74, 0.22)},
            "wrist": {"L": (-0.17, 0.56, 0.44), "R": (0.17, 0.56, 0.44)},
            "hand": {"L": (-0.16, 0.51, 0.54), "R": (0.16, 0.51, 0.54)},
            "neck": (0.0, 0.98, 0.0), "head": (0.0, 1.12, 0.0),
            "torso_h": 0.40, "head_top": 1.26,
        }
    # standing (also default for leaning/etc.); walking/running apply a small
    # deterministic limb cycle over this base pose.
    sk = {
        "hip": {"L": (-0.10, 0.92, 0.0), "R": (0.10, 0.92, 0.0)},
        "knee": {"L": (-0.10, 0.48, 0.02), "R": (0.10, 0.48, 0.02)},
        "ankle": {"L": (-0.10, 0.08, 0.03), "R": (0.10, 0.08, 0.03)},
        "toe": {"L": (-0.10, 0.03, 0.22), "R": (0.10, 0.03, 0.22)},
        "pelvis_c": (0.0, 0.98, 0.0), "pelvis_top": (0.0, 1.06, 0.0),
        "shoulder": {"L": (-0.17, 1.42, 0.0), "R": (0.17, 1.42, 0.0)},
        "elbow": {"L": (-0.21, 1.16, 0.18), "R": (0.21, 1.16, 0.18)},
        "wrist": {"L": (-0.17, 0.99, 0.40), "R": (0.17, 0.99, 0.40)},
        "hand": {"L": (-0.16, 0.93, 0.50), "R": (0.16, 0.93, 0.50)},
        "neck": (0.0, 1.45, 0.0), "head": (0.0, 1.60, 0.0),
        "torso_h": 0.36, "head_top": 1.74,
    }
    if posture in ("walking", "running"):
        amp = 0.18 if posture == "walking" else 0.28
        phase = 2.0 * math.pi * float(gait_phase or 0.0)
        swing_l = math.sin(phase)
        swing_r = -swing_l
        for side, swing in (("L", swing_l), ("R", swing_r)):
            hx, hy, hz = sk["hip"][side]
            kx, ky, kz = sk["knee"][side]
            ax, ay, az = sk["ankle"][side]
            tx, ty, tz = sk["toe"][side]
            sk["knee"][side] = (kx, ky, kz + amp * swing * 0.55)
            sk["ankle"][side] = (ax, ay, az + amp * swing)
            sk["toe"][side] = (tx, ty, tz + amp * swing)
            sx, sy, sz = sk["shoulder"][side]
            ex, ey, ez = sk["elbow"][side]
            wx, wy, wz = sk["wrist"][side]
            arm_swing = -swing
            sk["elbow"][side] = (ex, ey, ez + amp * arm_swing * 0.9)
            sk["wrist"][side] = (wx, wy, wz + amp * arm_swing)
    return sk


def build_cast_figure(solved_entity: dict[str, Any], identity_rgb) -> tuple[list, float]:
    """Return (world-space meshes, head_top_world_y) for one solved cast entity."""
    p = solved_entity.get("world_pos") or {"x": 0, "z": 0}
    px, pz = p["x"], p["z"]
    base_y = solved_entity.get("base_y", 0)
    base_y = base_y if isinstance(base_y, (int, float)) else 0
    posture = str(solved_entity.get("posture") or "standing").lower()
    horizontal = posture in ("lying", "falling")

    wf = solved_entity.get("world_facing")
    yaw = math.atan2(wf["x"], wf["z"]) if wf and (abs(wf.get("x", 0)) > 1e-6 or abs(wf.get("z", 0)) > 1e-6) else 0.0

    try:
        gait_phase = float(solved_entity.get("gait_phase") or 0.0)
    except (TypeError, ValueError):
        gait_phase = 0.0
    sk = _skeleton(
        "sitting" if posture in ("sitting", "crouching", "kneeling")
        else "walking" if posture in ("walking", "running") else "standing",
        gait_phase=gait_phase)
    meshes: list = []

    # Torso (box) from pelvis_top to shoulders; pelvis block; head + neck.
    sh_y = sk["shoulder"]["L"][1]
    torso_top, torso_bot = sh_y, sk["pelvis_top"][1]
    meshes.append(softgl.box(0.34, max(0.05, torso_top - torso_bot), 0.20, identity_rgb)
                  .transformed(softgl._T(0, (torso_top + torso_bot) / 2, 0)))
    meshes.append(softgl.box(0.30, 0.16, 0.18, identity_rgb).transformed(softgl._T(*sk["pelvis_c"])))
    meshes.append(_bone(sk["neck"], (0, sk["neck"][1] + 0.06, 0), 0.05, identity_rgb))
    meshes.append(softgl.sphere(0.12, identity_rgb, lat=10, lon=12).transformed(softgl._T(*sk["head"])))

    # Limbs.
    for side, arm_c, leg_c in (("L", L_ARM, L_LEG), ("R", R_ARM, R_LEG)):
        # arm: shoulder joint -> upper arm -> elbow -> forearm -> wrist -> hand
        meshes.append(_joint(sk["shoulder"][side], 0.07, identity_rgb))
        meshes.append(_bone(sk["shoulder"][side], sk["elbow"][side], ARM_R, arm_c))
        meshes.append(_bone(sk["elbow"][side], sk["wrist"][side], ARM_R, arm_c))
        meshes.append(_joint(sk["hand"][side], 0.07, EXTREMITY))
        # leg: hip joint -> thigh -> knee -> shin -> ankle -> foot
        meshes.append(_joint(sk["hip"][side], 0.08, identity_rgb))
        meshes.append(_bone(sk["hip"][side], sk["knee"][side], LEG_R, leg_c))
        meshes.append(_bone(sk["knee"][side], sk["ankle"][side], LEG_R, leg_c))
        # foot: a small box from ankle forward to the toe.
        ax, ay, az = sk["ankle"][side]
        tx, ty, tz = sk["toe"][side]
        meshes.append(softgl.box(0.12, 0.07, abs(tz - az) + 0.12, EXTREMITY)
                      .transformed(softgl._T((ax + tx) / 2, 0.05, (az + tz) / 2)))
        # white facing wedge just ahead of the toe (points +Z = facing).
        wedge = softgl.cone(0.07, 0.18, WEDGE).transformed(_align_y_to(np.array([0, 0, 1.0])))
        meshes.append(wedge.transformed(softgl._T(tx, 0.04, tz + 0.12)))

    # Head facing cues: nose cone + face plate on the front of the head.
    hx, hy, hz = sk["head"]
    nose = softgl.cone(0.05, 0.16, WEDGE).transformed(_align_y_to(np.array([0, 0, 1.0])))
    meshes.append(nose.transformed(softgl._T(0, hy, 0.14)))

    # Optional uniform size from the entity's `size.h` (the "size manipulation
    # enum"): scale the whole mannequin about its feet. Absent size -> factor 1.0,
    # so existing scenes render byte-identically.
    factor = 1.0
    sz = solved_entity.get("size")
    if isinstance(sz, dict) and sz.get("h"):
        try:
            h = float(sz["h"])
            if h > 0:
                factor = h / 1.74  # 1.74 == nominal standing head-top height (m)
        except (TypeError, ValueError):
            factor = 1.0

    # World placement: rotate by facing yaw, lift by base_y, move to (px,pz).
    world = softgl._T(px, base_y, pz) @ softgl._Ry(yaw)
    if horizontal:
        # Lying/falling: tip the whole figure onto its back along +Z.
        world = world @ softgl._T(0, 0.15, 0) @ _align_y_to(np.array([0, 0, 1.0]))
    if factor != 1.0:
        world = world @ np.diag([factor, factor, factor, 1.0])  # scale about feet

    placed = [m.transformed(world) for m in meshes if m is not None]
    head_top_world = base_y + (0.4 if horizontal else sk["head_top"]) * factor
    return placed, head_top_world


__all__ = ["build_cast_figure"]
