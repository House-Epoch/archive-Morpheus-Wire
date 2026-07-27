"""Deterministic frame geometry derived from beat staging + camera facing.

No LLM. Given where a cast member stands (beat staging placement) and where the
camera points (frame camera_facing_direction), every relational fact between the
two is arithmetic on the six-direction enum.

DIRECTION_ENUM is already in clockwise angular order — northwest(300), north(0),
northeast(60), southeast(120), south(180), southwest(240) — so consecutive
indices are exactly 60 degrees apart and index subtraction is the whole model.
"""

from __future__ import annotations

from typing import Any

from storyatom.graph.normalize import (
    DIRECTION_ENUM,
    normalize_facing_direction,
    placement_at_event,
)

SECTORS = len(DIRECTION_ENUM)
DEGREES_PER_SECTOR = 360 // SECTORS

# Sector offset (camera → subject) mapped to where the subject sits in frame.
# 0 is dead ahead; 3 is directly behind the lens.
_SCREEN_BY_OFFSET = {
    0: "centre",
    1: "screen right",
    2: "hard screen right",
    3: "behind camera",
    4: "hard screen left",
    5: "screen left",
}

# Sector offset (camera facing → subject facing) mapped to how much face we see.
# Offset 0 means they look the same way the lens does: we see their back.
_FACING_BY_OFFSET = {
    0: "back to lens",
    1: "three-quarter back",
    2: "three-quarter front",
    3: "front to lens",
    4: "three-quarter front",
    5: "three-quarter back",
}

# Focal length (35mm equivalent) → horizontal field of view in degrees.
_FOV_BY_FOCAL = (
    (18, 90),
    (24, 74),
    (28, 65),
    (35, 54),
    (50, 40),
    (85, 24),
    (135, 15),
    (200, 10),
)
DEFAULT_FOV_DEGREES = 40


def direction_index(direction: Any) -> int | None:
    canon = normalize_facing_direction(direction)
    if canon is None:
        return None
    try:
        return DIRECTION_ENUM.index(canon)
    except ValueError:
        return None


def sector_offset(from_direction: Any, to_direction: Any) -> int | None:
    """Clockwise sector steps from one direction to another, 0..5."""
    a = direction_index(from_direction)
    b = direction_index(to_direction)
    if a is None or b is None:
        return None
    return (b - a) % SECTORS


def offset_degrees(offset: int) -> int:
    """Signed angle in degrees for a sector offset, -180..180."""
    deg = (offset % SECTORS) * DEGREES_PER_SECTOR
    return deg - 360 if deg > 180 else deg


def parse_focal_length(raw: Any) -> int | None:
    """Pull a millimetre figure out of prose like '50mm equivalent'."""
    if isinstance(raw, (int, float)):
        return int(raw) or None
    if not isinstance(raw, str):
        return None
    digits = ""
    for ch in raw:
        if ch.isdigit():
            digits += ch
        elif digits:
            break
    return int(digits) if digits else None


def field_of_view(focal_length: Any) -> int:
    mm = parse_focal_length(focal_length)
    if mm is None:
        return DEFAULT_FOV_DEGREES
    for limit, fov in _FOV_BY_FOCAL:
        if mm <= limit:
            return fov
    return _FOV_BY_FOCAL[-1][1]


def resolve_placement_in_frame(
    placement: dict[str, Any],
    camera_facing: Any,
    *,
    focal_length: Any = None,
) -> dict[str, Any]:
    """Screen position, facing-to-lens and in_shot for one placement."""
    out: dict[str, Any] = {
        "cast_id": placement.get("cast_id"),
        "sector": placement.get("sector"),
        "depth_ring": placement.get("depth_ring"),
        "facing": placement.get("facing"),
    }
    if placement.get("pose"):
        out["pose"] = placement.get("pose")

    pos_offset = sector_offset(camera_facing, placement.get("sector"))
    if pos_offset is None:
        out["in_shot"] = False
        out["undetermined"] = "camera facing or placement sector unresolved"
        return out

    out["screen_position"] = _SCREEN_BY_OFFSET[pos_offset]
    out["sector_offset"] = pos_offset
    out["offset_degrees"] = offset_degrees(pos_offset)

    # A sector is a 60-degree bucket, so the true bearing is offset_degrees plus or
    # minus half a sector. in_shot therefore means "can be in frame", not "is centred":
    # true only when some part of the sector falls inside the lens angle.
    half_fov = field_of_view(focal_length) / 2
    in_view = abs(out["offset_degrees"]) <= half_fov + (DEGREES_PER_SECTOR / 2)
    out["in_shot"] = bool(in_view and placement.get("in_room", True))

    face_offset = sector_offset(camera_facing, placement.get("facing"))
    if face_offset is not None:
        out["facing_to_lens"] = _FACING_BY_OFFSET[face_offset]
        if face_offset in (1, 2, 4, 5):
            # True profile is 90 degrees, which 60-degree sectors cannot express.
            out["facing_note"] = "nearest resolution at 60 degree sectors; true profile not representable"
    return out


def resolve_frame_staging(
    *,
    staging: dict[str, Any] | None,
    event_id: str,
    event_order: list[str],
    camera_facing: Any,
    focal_length: Any = None,
    cast_ids: list[str] | None = None,
) -> dict[str, Any] | None:
    """Derive every visible relation for one frame from its beat staging."""
    if not isinstance(staging, dict):
        return None
    wanted = cast_ids if cast_ids is not None else [
        p.get("cast_id") for p in (staging.get("placements") or [])
    ]
    resolved: list[dict[str, Any]] = []
    for cast_id in wanted:
        if not isinstance(cast_id, str):
            continue
        placement = placement_at_event(
            staging, cast_id, event_id, event_order=event_order
        )
        if placement is None:
            continue
        resolved.append(
            resolve_placement_in_frame(
                placement, camera_facing, focal_length=focal_length
            )
        )
    if not resolved:
        return None
    return {
        "sub_location_id": staging.get("sub_location_id"),
        "camera_facing": normalize_facing_direction(camera_facing),
        "field_of_view_degrees": field_of_view(focal_length),
        "placements": resolved,
    }


def eyeline_flags(resolved: dict[str, Any] | None) -> list[dict[str, Any]]:
    """Two cast facing each other must land on opposing screen sides."""
    flags: list[dict[str, Any]] = []
    if not isinstance(resolved, dict):
        return flags
    rows = [r for r in (resolved.get("placements") or []) if r.get("in_shot")]
    for i, a in enumerate(rows):
        for b in rows[i + 1 :]:
            facing_each_other = (
                sector_offset(a.get("facing"), b.get("facing")) == 3
                and sector_offset(a.get("sector"), b.get("sector")) == 3
            )
            if not facing_each_other:
                continue
            side_a = str(a.get("screen_position") or "")
            side_b = str(b.get("screen_position") or "")
            if "left" in side_a and "left" in side_b:
                same = True
            elif "right" in side_a and "right" in side_b:
                same = True
            else:
                same = False
            if same:
                flags.append(
                    {
                        "code": "eyeline_same_side",
                        "message": (
                            f"{a.get('cast_id')} and {b.get('cast_id')} face each other "
                            f"but both resolve to {side_a}"
                        ),
                        "severity": "warning",
                    }
                )
    return flags


def axis_flags(frames: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """180-degree rule: consecutive frames should not jump across the subject axis.

    Flags a cut where the camera crosses to the opposite side (offset of 3) between
    two consecutive frames without the frame declaring cross_axis.
    """
    flags: list[dict[str, Any]] = []
    previous: dict[str, Any] | None = None
    for frame in frames:
        facing = (frame.get("camera") or {}).get("facing_direction")
        if previous is not None:
            offset = sector_offset(previous.get("facing"), facing)
            if offset == 3 and not frame.get("cross_axis"):
                flags.append(
                    {
                        "code": "axis_crossed",
                        "path": str(frame.get("event_id") or frame.get("id") or ""),
                        "message": (
                            f"Camera jumps from {previous.get('facing')} to {facing} "
                            "between consecutive frames without cross_axis"
                        ),
                        "severity": "warning",
                    }
                )
        if facing:
            previous = {"facing": facing}
    return flags
