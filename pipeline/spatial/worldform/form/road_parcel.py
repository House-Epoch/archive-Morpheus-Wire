"""Path/road network → corridor keep-outs → rectangular parcels for PCG.

Pure functions. Coordinates in metres, origin at plate center.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class PathSeg:
    id: str
    kind: str
    x0: float
    z0: float
    x1: float
    z1: float
    width_m: float = 8.0


@dataclass
class PathNetwork:
    paths: list[PathSeg] = field(default_factory=list)

    def corridors(self) -> list[tuple[float, float, float, float]]:
        """Axis-aligned corridor AABBs (buffered polylines)."""
        boxes: list[tuple[float, float, float, float]] = []
        for p in self.paths:
            half = p.width_m / 2 + 0.5
            xmin = min(p.x0, p.x1) - half
            xmax = max(p.x0, p.x1) + half
            zmin = min(p.z0, p.z1) - half
            zmax = max(p.z0, p.z1) + half
            # thicken orthogonal thickness for diagonal-ish segments
            if abs(p.x1 - p.x0) < 1e-6:  # vertical
                xmin = p.x0 - half
                xmax = p.x0 + half
            if abs(p.z1 - p.z0) < 1e-6:  # horizontal
                zmin = p.z0 - half
                zmax = p.z0 + half
            boxes.append((xmin, zmin, xmax, zmax))
        return boxes


def paths_from_features(features: list[dict[str, Any]]) -> PathNetwork:
    """Derive axis-aligned path segments from feature footprints at plate origin."""
    segs: list[PathSeg] = []
    for feat in features:
        kid = str(feat.get("kind_id") or "")
        lab = str(feat.get("label") or "").lower()
        if not any(k in kid or k in lab for k in (
            "path", "road", "street", "lane", "highway", "trail", "avenue", "drive",
        )):
            continue
        pos = feat.get("pos_mm") or [0, 0]
        size = feat.get("size_mm") or [10000, 4000]
        cx, cz = pos[0] / 1000.0, pos[1] / 1000.0
        w, d = size[0] / 1000.0, size[1] / 1000.0
        # long axis is the path direction
        if w >= d:
            segs.append(PathSeg(
                id=str(feat.get("id")),
                kind=kid or "path.street",
                x0=cx - w / 2, z0=cz, x1=cx + w / 2, z1=cz,
                width_m=max(4.0, d),
            ))
        else:
            segs.append(PathSeg(
                id=str(feat.get("id")),
                kind=kid or "path.street",
                x0=cx, z0=cz - d / 2, x1=cx, z1=cz + d / 2,
                width_m=max(4.0, w),
            ))
    return PathNetwork(paths=segs)


def _intersects(a, b, pad: float = 0.0) -> bool:
    return (a[0] - pad < b[2] and a[2] + pad > b[0]
            and a[1] - pad < b[3] and a[3] + pad > b[1])


def _point_in(box, x, z) -> bool:
    return box[0] <= x <= box[2] and box[1] <= z <= box[3]


def parcelize(
    *,
    width_m: float,
    depth_m: float,
    network: PathNetwork,
    occupied: list[tuple[float, float, float, float]],
    seed: int = 7,
    lot_w: float = 28.0,
    lot_d: float = 22.0,
    density: float = 0.75,
    clear_m: float = 4.0,
) -> dict[str, Any]:
    """Subdivide free land into lots; place PCG footprints inside free lots.

    Returns {corridors, lots, fillers, streets}.
    """
    corridors = network.corridors()
    rng = random.Random(int(seed))
    half_w, half_d = width_m / 2, depth_m / 2

    # street centerlines for render
    xs: set[float] = set()
    zs: set[float] = set()
    street_w = 8.0
    for p in network.paths:
        street_w = max(street_w, p.width_m)
        if abs(p.z1 - p.z0) < 1e-6:
            zs.add(round(p.z0, 3))
        if abs(p.x1 - p.x0) < 1e-6:
            xs.add(round(p.x0, 3))

    lots: list[dict[str, Any]] = []
    nx = max(1, int(width_m // lot_w))
    nz = max(1, int(depth_m // lot_d))
    for i in range(nx):
        for j in range(nz):
            x0 = -half_w + i * (width_m / nx)
            x1 = -half_w + (i + 1) * (width_m / nx)
            z0 = -half_d + j * (depth_m / nz)
            z1 = -half_d + (j + 1) * (depth_m / nz)
            lot = (x0, z0, x1, z1)
            cx, cz = (x0 + x1) / 2, (z0 + z1) / 2
            # reject lots whose center sits in a corridor
            if any(_point_in(c, cx, cz) for c in corridors):
                continue
            # reject lots fully swallowed by occupied declared sites
            if any(_intersects(lot, o, 0) and
                   o[0] <= x0 and o[2] >= x1 and o[1] <= z0 and o[3] >= z1
                   for o in occupied):
                continue
            lots.append({
                "id": f"lot_{i}_{j}",
                "box": lot,
                "cx": round(cx, 2),
                "cz": round(cz, 2),
                "w": round(x1 - x0, 2),
                "d": round(z1 - z0, 2),
            })

    fillers: list[dict[str, Any]] = []
    for lot in lots:
        if rng.random() > density:
            continue
        box = lot["box"]
        # keep out of corridors and declared occupied
        lw = lot["w"] * rng.uniform(0.45, 0.72)
        ld = lot["d"] * rng.uniform(0.45, 0.72)
        cx = lot["cx"] + rng.uniform(-0.1, 0.1) * lot["w"]
        cz = lot["cz"] + rng.uniform(-0.1, 0.1) * lot["d"]
        foot = (cx - lw / 2, cz - ld / 2, cx + lw / 2, cz + ld / 2)
        if any(_intersects(foot, c, 0.5) for c in corridors):
            continue
        if any(_intersects(foot, o, clear_m) for o in occupied):
            continue
        cent = 1.0 - min(
            1.0,
            math.hypot(cx / max(1.0, half_w), cz / max(1.0, half_d)),
        )
        floors = 1 + int(rng.random() * (1 + 4 * cent))
        fillers.append({
            "id": f"pcg_{len(fillers):04d}",
            "x_m": round(cx, 2),
            "z_m": round(cz, 2),
            "w_m": round(lw, 2),
            "d_m": round(ld, 2),
            "floors": floors,
            "h_m": round(floors * 3.5, 2),
            "lot_id": lot["id"],
        })

    return {
        "corridors": corridors,
        "lots": lots,
        "fillers": fillers,
        "streets": {
            "xs": sorted(xs),
            "zs": sorted(zs),
            "width": street_w,
            "block_w": lot_w,
            "block_d": lot_d,
        },
    }
