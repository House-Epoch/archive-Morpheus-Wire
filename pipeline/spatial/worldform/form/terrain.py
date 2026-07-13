"""Deterministic fixed-point terrain expansion for regional WorldForm recipes.

The authoritative result contains integers, strings, lists, and dictionaries
only.  Elevation is sampled in integer millimetres.  Coordinate noise and every
domain sub-seed are derived from SHA-256, so generation is independent of
Python's random module, hash randomization, floating-point behavior, clocks,
and process-local state.

Tiles cover the same fixed region bounds at every LOD.  A lower-detail tile is
an exact decimation of its LOD-0 tile, and adjacent tiles duplicate the same
boundary samples.  Consumers may therefore stitch tiles without cracks.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Iterable, Mapping, Sequence


SCHEMA = "mapcog.terrain-region/1"
ALGORITHM = "mapcog.terrain.sha256-fixed-q16/1"
Q16 = 1 << 16
MAX_SEED = (1 << 64) - 1
MAX_I64 = (1 << 63) - 1


class TerrainRegionError(ValueError):
    """A terrain recipe violates the deterministic fixed-grid contract."""

    def __init__(self, code: str, message: str):
        self.code = code
        self.message = message
        super().__init__(f"{code}: {message}")


def _require_int(name: str, value: Any, *, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TerrainRegionError("MCG-E-TERRAIN-001", f"{name} must be an integer")
    if value < minimum:
        raise TerrainRegionError(
            "MCG-E-TERRAIN-001", f"{name} must be at least {minimum}"
        )
    if value > MAX_I64:
        raise TerrainRegionError(
            "MCG-E-TERRAIN-001", f"{name} exceeds the signed 64-bit range"
        )
    return value


def _stable_json(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _digest(value: Any) -> str:
    return hashlib.sha256(_stable_json(value).encode("utf-8")).hexdigest()


def _sha_u64(seed: int, domain: str, *coordinates: int) -> int:
    """Derive a stable unsigned value from a seed/domain/coordinate tuple."""
    digest = hashlib.sha256()
    digest.update(b"mapcog-terrain-coordinate-v1\0")
    digest.update(int(seed).to_bytes(8, "big", signed=False))
    encoded_domain = domain.encode("utf-8")
    digest.update(len(encoded_domain).to_bytes(2, "big"))
    digest.update(encoded_domain)
    for coordinate in coordinates:
        encoded = str(int(coordinate)).encode("ascii")
        digest.update(len(encoded).to_bytes(2, "big"))
        digest.update(encoded)
    return int.from_bytes(digest.digest()[:8], "big", signed=False)


def _signed_q16(seed: int, domain: str, x_cell: int, z_cell: int) -> int:
    return int(_sha_u64(seed, domain, x_cell, z_cell) % (2 * Q16 + 1)) - Q16


def _smooth_q16(t_q16: int) -> int:
    # 3t^2 - 2t^3, evaluated entirely in Q16 fixed point.
    squared = (t_q16 * t_q16) // Q16
    return (squared * (3 * Q16 - 2 * t_q16)) // Q16


def _lerp_q16(a: int, b: int, t_q16: int) -> int:
    return a + ((b - a) * t_q16) // Q16


def _coordinate_noise_q16(
    seed: int,
    domain: str,
    x_mm: int,
    z_mm: int,
    lattice_mm: int,
) -> int:
    """SHA-256 value noise with integer smooth interpolation."""
    x_cell = x_mm // lattice_mm
    z_cell = z_mm // lattice_mm
    x0_mm = x_cell * lattice_mm
    z0_mm = z_cell * lattice_mm
    tx = ((x_mm - x0_mm) * Q16) // lattice_mm
    tz = ((z_mm - z0_mm) * Q16) // lattice_mm
    sx = _smooth_q16(tx)
    sz = _smooth_q16(tz)

    north_west = _signed_q16(seed, domain, x_cell, z_cell)
    north_east = _signed_q16(seed, domain, x_cell + 1, z_cell)
    south_west = _signed_q16(seed, domain, x_cell, z_cell + 1)
    south_east = _signed_q16(seed, domain, x_cell + 1, z_cell + 1)
    north = _lerp_q16(north_west, north_east, sx)
    south = _lerp_q16(south_west, south_east, sx)
    return _lerp_q16(north, south, sz)


def river_center_x_mm(points: Sequence[Mapping[str, int]], z_mm: int) -> int:
    """Interpolate the monotonic river centerline at ``z_mm`` using integers."""
    if len(points) < 2:
        raise TerrainRegionError(
            "MCG-E-TERRAIN-006", "river centerline requires at least two points"
        )
    z_value = int(z_mm)
    if z_value <= int(points[0]["z_mm"]):
        return int(points[0]["x_mm"])
    if z_value >= int(points[-1]["z_mm"]):
        return int(points[-1]["x_mm"])
    for left, right in zip(points, points[1:]):
        z0 = int(left["z_mm"])
        z1 = int(right["z_mm"])
        if z0 <= z_value <= z1:
            span = z1 - z0
            if span <= 0:
                raise TerrainRegionError(
                    "MCG-E-TERRAIN-006", "river centerline z values must increase"
                )
            x0 = int(left["x_mm"])
            x1 = int(right["x_mm"])
            return x0 + ((x1 - x0) * (z_value - z0)) // span
    raise TerrainRegionError("MCG-E-TERRAIN-006", "river interpolation failed")


def _river_centerline(
    river_seed: int,
    *,
    min_z_mm: int,
    depth_mm: int,
    half_width_mm: int,
    segments: int,
) -> list[dict[str, int]]:
    max_meander_mm = half_width_mm // 4
    points: list[dict[str, int]] = []
    for index in range(segments + 1):
        # A three-sample integer moving average gives a coherent valley while
        # retaining one fixed point per segment for every seed.
        samples = [
            _signed_q16(river_seed, "river-meander", index + delta, 0)
            for delta in (-1, 0, 1)
        ]
        meander_q16 = sum(samples) // len(samples)
        x_mm = (meander_q16 * max_meander_mm) // Q16
        z_mm = min_z_mm + (depth_mm * index) // segments
        points.append({"x_mm": x_mm, "z_mm": z_mm})
    return points


def _flood_polygon(
    centerline: Sequence[Mapping[str, int]], half_width_mm: int
) -> list[dict[str, int]]:
    left = [
        {"x_mm": int(point["x_mm"]) - half_width_mm, "z_mm": int(point["z_mm"])}
        for point in centerline
    ]
    right = [
        {"x_mm": int(point["x_mm"]) + half_width_mm, "z_mm": int(point["z_mm"])}
        for point in reversed(centerline)
    ]
    return [*left, *right]


def _tile_topology(
    *,
    min_x_mm: int,
    min_z_mm: int,
    tile_span_mm: int,
    base_step_mm: int,
    tiles_x: int,
    tiles_z: int,
    lod_levels: int,
) -> Iterable[dict[str, int | str | dict[str, int]]]:
    base_cells = tile_span_mm // base_step_mm
    for lod in range(lod_levels):
        factor = 1 << lod
        sample_step_mm = base_step_mm * factor
        cells = base_cells // factor
        for tile_z in range(tiles_z):
            z0 = min_z_mm + tile_z * tile_span_mm
            z1 = z0 + tile_span_mm
            for tile_x in range(tiles_x):
                x0 = min_x_mm + tile_x * tile_span_mm
                x1 = x0 + tile_span_mm
                yield {
                    "id": f"lod{lod}_x{tile_x:03d}_z{tile_z:03d}",
                    "lod": lod,
                    "tile_x": tile_x,
                    "tile_z": tile_z,
                    "bounds_mm": {
                        "min_x": x0,
                        "min_z": z0,
                        "max_x": x1,
                        "max_z": z1,
                    },
                    "sample_step_mm": sample_step_mm,
                    "sample_columns": cells + 1,
                    "sample_rows": cells + 1,
                }


def generate_region_terrain(
    seed: int,
    *,
    region_id: str = "region",
    width_mm: int = 64_000_000,
    depth_mm: int = 64_000_000,
    tile_span_mm: int = 8_000_000,
    base_step_mm: int = 1_000_000,
    lod_levels: int = 3,
    base_elevation_mm: int = 500_000,
    relief_mm: int = 600_000,
    valley_depth_mm: int = 240_000,
    river_drop_mm: int = 180_000,
    river_segments: int = 16,
    river_bed_width_mm: int = 120_000,
    flood_half_width_mm: int = 800_000,
    settlement_clearance_mm: int = 1_500_000,
) -> dict[str, Any]:
    """Expand a regional terrain recipe into deterministic integer data.

    Region dimensions must be exact multiples of ``tile_span_mm``.  The number
    of base cells per tile must be divisible by the coarsest LOD factor.  These
    constraints make every tile and LOD boundary exact rather than rounded.
    """
    if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed <= MAX_SEED:
        raise TerrainRegionError(
            "MCG-E-TERRAIN-001", f"seed must be an integer from 0 to {MAX_SEED}"
        )
    if not isinstance(region_id, str) or not region_id:
        raise TerrainRegionError("MCG-E-TERRAIN-001", "region_id must be non-empty")

    width_mm = _require_int("width_mm", width_mm, minimum=1)
    depth_mm = _require_int("depth_mm", depth_mm, minimum=1)
    tile_span_mm = _require_int("tile_span_mm", tile_span_mm, minimum=1)
    base_step_mm = _require_int("base_step_mm", base_step_mm, minimum=1)
    lod_levels = _require_int("lod_levels", lod_levels, minimum=1)
    base_elevation_mm = _require_int(
        "base_elevation_mm", base_elevation_mm, minimum=0
    )
    relief_mm = _require_int("relief_mm", relief_mm, minimum=0)
    valley_depth_mm = _require_int("valley_depth_mm", valley_depth_mm, minimum=0)
    river_drop_mm = _require_int("river_drop_mm", river_drop_mm, minimum=0)
    river_segments = _require_int("river_segments", river_segments, minimum=2)
    river_bed_width_mm = _require_int(
        "river_bed_width_mm", river_bed_width_mm, minimum=1
    )
    flood_half_width_mm = _require_int(
        "flood_half_width_mm", flood_half_width_mm, minimum=1
    )
    settlement_clearance_mm = _require_int(
        "settlement_clearance_mm", settlement_clearance_mm, minimum=0
    )

    if width_mm % tile_span_mm or depth_mm % tile_span_mm:
        raise TerrainRegionError(
            "MCG-E-TERRAIN-002",
            "region width and depth must be exact multiples of tile_span_mm",
        )
    if tile_span_mm % base_step_mm:
        raise TerrainRegionError(
            "MCG-E-TERRAIN-003", "tile_span_mm must be divisible by base_step_mm"
        )
    base_cells = tile_span_mm // base_step_mm
    if lod_levels > base_cells.bit_length():
        raise TerrainRegionError(
            "MCG-E-TERRAIN-004",
            "requested LOD count exceeds the exact base-cell decimation depth",
        )
    coarsest_factor = 1 << (lod_levels - 1)
    if base_cells % coarsest_factor:
        raise TerrainRegionError(
            "MCG-E-TERRAIN-004",
            "base cells per tile must divide exactly at every requested LOD",
        )
    if river_segments > depth_mm:
        raise TerrainRegionError(
            "MCG-E-TERRAIN-006",
            "river segments require at least one millimetre of z span each",
        )

    half_width_mm = width_mm // 2
    half_depth_mm = depth_mm // 2
    min_x_mm = -half_width_mm
    min_z_mm = -half_depth_mm
    max_x_mm = min_x_mm + width_mm
    max_z_mm = min_z_mm + depth_mm
    tiles_x = width_mm // tile_span_mm
    tiles_z = depth_mm // tile_span_mm

    settlement_margin_mm = max(base_step_mm, settlement_clearance_mm // 2)
    max_meander_mm = half_width_mm // 4
    guaranteed_edge_distance = (
        half_width_mm - settlement_margin_mm - max_meander_mm
    )
    required_distance = flood_half_width_mm + settlement_clearance_mm
    if (guaranteed_edge_distance < required_distance
            or depth_mm < 2 * settlement_margin_mm):
        raise TerrainRegionError(
            "MCG-E-TERRAIN-005",
            "region cannot guarantee an in-bounds settlement outside flood clearance",
        )

    subseeds = {
        "terrain": _sha_u64(seed, "terrain-subseed"),
        "river": _sha_u64(seed, "river-subseed"),
        "settlement": _sha_u64(seed, "settlement-subseed"),
    }
    centerline_xz = _river_centerline(
        subseeds["river"],
        min_z_mm=min_z_mm,
        depth_mm=depth_mm,
        half_width_mm=half_width_mm,
        segments=river_segments,
    )
    valley_half_width_mm = max(flood_half_width_mm, river_bed_width_mm * 3)

    amplitude_a = (relief_mm * 4) // 7
    amplitude_b = (relief_mm * 2) // 7
    amplitudes = (amplitude_a, amplitude_b, relief_mm - amplitude_a - amplitude_b)
    lattices = (base_step_mm * 8, base_step_mm * 4, base_step_mm * 2)
    elevation_cache: dict[tuple[int, int], int] = {}

    def elevation_at(x_mm: int, z_mm: int) -> int:
        key = (x_mm, z_mm)
        cached = elevation_cache.get(key)
        if cached is not None:
            return cached
        elevation = base_elevation_mm
        elevation += (river_drop_mm * (max_z_mm - z_mm)) // depth_mm
        for octave, (lattice_mm, amplitude_mm) in enumerate(zip(lattices, amplitudes)):
            noise = _coordinate_noise_q16(
                subseeds["terrain"],
                f"elevation-octave-{octave}",
                x_mm,
                z_mm,
                lattice_mm,
            )
            elevation += (noise * amplitude_mm) // Q16
        river_x = river_center_x_mm(centerline_xz, z_mm)
        lateral_distance = abs(x_mm - river_x)
        if lateral_distance < valley_half_width_mm:
            remaining = valley_half_width_mm - lateral_distance
            elevation -= (valley_depth_mm * remaining) // valley_half_width_mm
        elevation_cache[key] = elevation
        return elevation

    river_points: list[dict[str, int]] = []
    previous_bed: int | None = None
    for index, point in enumerate(centerline_xz):
        candidate = elevation_at(point["x_mm"], point["z_mm"]) - river_bed_width_mm // 8
        # A river is a directed descending path.  Preserve a strict one-mm drop
        # even when local coordinate noise would otherwise raise the next point.
        bed = candidate if previous_bed is None else min(candidate, previous_bed - 1)
        previous_bed = bed
        river_points.append({
            "index": index,
            "x_mm": point["x_mm"],
            "z_mm": point["z_mm"],
            "elevation_mm": bed,
        })

    tiles: list[dict[str, Any]] = []
    for topology in _tile_topology(
        min_x_mm=min_x_mm,
        min_z_mm=min_z_mm,
        tile_span_mm=tile_span_mm,
        base_step_mm=base_step_mm,
        tiles_x=tiles_x,
        tiles_z=tiles_z,
        lod_levels=lod_levels,
    ):
        bounds = topology["bounds_mm"]
        assert isinstance(bounds, dict)  # internal typed topology invariant
        step = int(topology["sample_step_mm"])
        columns = int(topology["sample_columns"])
        rows = int(topology["sample_rows"])
        elevation_rows = [
            [
                elevation_at(
                    int(bounds["min_x"]) + column * step,
                    int(bounds["min_z"]) + row * step,
                )
                for column in range(columns)
            ]
            for row in range(rows)
        ]
        flat = [value for row in elevation_rows for value in row]
        tiles.append({
            **topology,
            "elevation_mm": elevation_rows,
            "min_elevation_mm": min(flat),
            "max_elevation_mm": max(flat),
            "elevation_sha256": _digest(elevation_rows),
        })

    # Hash one unique LOD-0 region grid rather than duplicated tile borders.
    region_columns = width_mm // base_step_mm + 1
    region_rows = depth_mm // base_step_mm + 1
    region_elevations = [
        [
            elevation_at(min_x_mm + column * base_step_mm, min_z_mm + row * base_step_mm)
            for column in range(region_columns)
        ]
        for row in range(region_rows)
    ]
    flat_region = [value for row in region_elevations for value in row]

    settlement_seed = subseeds["settlement"]
    z_slots = max(1, depth_mm // base_step_mm - 1)
    z_slot = int(_sha_u64(settlement_seed, "settlement-z") % z_slots) + 1
    settlement_z = min_z_mm + min(z_slot * base_step_mm, depth_mm - settlement_margin_mm)
    settlement_z = max(min_z_mm + settlement_margin_mm, settlement_z)
    edge_x = half_width_mm - settlement_margin_mm
    preferred_sign = -1 if _sha_u64(settlement_seed, "settlement-side") & 1 else 1
    river_x_at_settlement = river_center_x_mm(centerline_xz, settlement_z)
    candidate_xs = (preferred_sign * edge_x, -preferred_sign * edge_x)
    settlement_x = next(
        candidate_x for candidate_x in candidate_xs
        if abs(candidate_x - river_x_at_settlement) >= required_distance
    )
    actual_clearance = abs(settlement_x - river_x_at_settlement) - flood_half_width_mm
    tile_x = min(tiles_x - 1, max(0, (settlement_x - min_x_mm) // tile_span_mm))
    tile_z = min(tiles_z - 1, max(0, (settlement_z - min_z_mm) // tile_span_mm))
    settlement = {
        "id": "settlement_primary",
        "kind": "settlement_socket",
        "x_mm": settlement_x,
        "z_mm": settlement_z,
        "elevation_mm": elevation_at(settlement_x, settlement_z),
        "river_center_x_mm": river_x_at_settlement,
        "required_flood_clearance_mm": settlement_clearance_mm,
        "actual_flood_clearance_mm": actual_clearance,
        "lod0_tile_id": f"lod0_x{tile_x:03d}_z{tile_z:03d}",
    }

    recipe = {
        "seed": seed,
        "width_mm": width_mm,
        "depth_mm": depth_mm,
        "tile_span_mm": tile_span_mm,
        "base_step_mm": base_step_mm,
        "lod_levels": lod_levels,
        "base_elevation_mm": base_elevation_mm,
        "relief_mm": relief_mm,
        "valley_depth_mm": valley_depth_mm,
        "river_drop_mm": river_drop_mm,
        "river_segments": river_segments,
        "river_bed_width_mm": river_bed_width_mm,
        "flood_half_width_mm": flood_half_width_mm,
        "settlement_clearance_mm": settlement_clearance_mm,
    }
    result: dict[str, Any] = {
        "schema": SCHEMA,
        "algorithm": ALGORITHM,
        "region_id": region_id,
        "units": "integer_millimetres",
        "axis": "+x=east,+y=up,+z=south",
        "recipe": recipe,
        "subseeds_u64": subseeds,
        "grid": {
            "origin_x_mm": min_x_mm,
            "origin_z_mm": min_z_mm,
            "max_x_mm": max_x_mm,
            "max_z_mm": max_z_mm,
            "tiles_x": tiles_x,
            "tiles_z": tiles_z,
            "lod_levels": lod_levels,
            "tile_span_mm": tile_span_mm,
            "base_step_mm": base_step_mm,
        },
        "tiles": tiles,
        "river": {
            "id": "river_primary",
            "kind": "river_polyline",
            "flow": "north_to_south",
            "bed_width_mm": river_bed_width_mm,
            "points": river_points,
        },
        "valley": {
            "id": "valley_primary",
            "kind": "carved_polyline",
            "river_id": "river_primary",
            "half_width_mm": valley_half_width_mm,
            "depth_mm": valley_depth_mm,
            "centerline_xz_mm": centerline_xz,
        },
        "flood_corridor": {
            "id": "flood_primary",
            "kind": "polyline_buffer",
            "river_id": "river_primary",
            "half_width_mm": flood_half_width_mm,
            "settlement_clearance_mm": settlement_clearance_mm,
            "centerline_xz_mm": centerline_xz,
            "polygon_xz_mm": _flood_polygon(centerline_xz, flood_half_width_mm),
        },
        "settlement_sockets": [settlement],
        "summary": {
            "min_elevation_mm": min(flat_region),
            "max_elevation_mm": max(flat_region),
            "elevation_sha256": _digest(region_elevations),
            "lod_tile_count": len(tiles),
            "river_point_count": len(river_points),
        },
    }
    result["summary"]["terrain_digest_sha256"] = _digest(result)
    return result


__all__ = [
    "SCHEMA",
    "ALGORITHM",
    "TerrainRegionError",
    "generate_region_terrain",
    "river_center_x_mm",
]
