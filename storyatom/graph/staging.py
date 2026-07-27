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


def staging_preview(
    *,
    staging: dict[str, Any] | None,
    event_id: str,
    event_order: list[str],
    focal_length: Any = None,
    cast_ids: list[str] | None = None,
) -> dict[str, Any] | None:
    """Resolve this event's staging against every possible camera facing.

    Camera facing is the frame model's own decision, so screen position cannot be
    derived before the call. Precomputing all six outcomes lets the model read off
    the row for whichever facing it picks instead of doing the arithmetic in prose
    — which is where frame descriptions contradict the graph.
    """
    if not isinstance(staging, dict):
        return None
    options: dict[str, Any] = {}
    for direction in DIRECTION_ENUM:
        resolved = resolve_frame_staging(
            staging=staging,
            event_id=event_id,
            event_order=event_order,
            camera_facing=direction,
            focal_length=focal_length,
            cast_ids=cast_ids,
        )
        if not resolved:
            continue
        options[direction] = [
            {
                "cast_id": p.get("cast_id"),
                "screen_position": p.get("screen_position"),
                "facing_to_lens": p.get("facing_to_lens"),
                "in_shot": p.get("in_shot"),
            }
            for p in resolved.get("placements") or []
        ]
    if not options:
        return None
    return {
        "sub_location_id": staging.get("sub_location_id"),
        "note": (
            "Cast position is fixed by the beat. Pick camera.facing_direction, then describe "
            "the row below for that facing — do not restate or contradict these placements."
        ),
        "in_shot_assumes_focal_length": f"{parse_focal_length(focal_length) or 50}mm",
        "in_shot_caveat": "a wider lens keeps more of the room in shot than these rows show",
        "if_camera_faces": options,
    }


# Beat staging speaks in rings from the sub_location centre; frame prose speaks in
# distance from the lens. Map one to the other so downstream prose stays familiar.
_DEPTH_PROSE = {"near": "foreground", "mid": "mid-ground", "far": "background"}


def apply_staging_to_visible(
    frame: dict[str, Any],
    resolved: dict[str, Any] | None,
) -> dict[str, Any]:
    """Overwrite authored cast position with the beat staging placement.

    Staging wins wherever it has an answer; anything it cannot resolve keeps the
    authored value, so a beat with no staging degrades to the previous behaviour
    instead of losing position entirely.

    in_shot is annotated rather than used to delete entries: camera facing falls
    back to a default when a model omits it, and a wrong default must not silently
    empty a frame's cast list.
    """
    out = dict(frame or {})
    if not isinstance(resolved, dict):
        return out
    by_cast = {
        p.get("cast_id"): p for p in (resolved.get("placements") or []) if p.get("cast_id")
    }
    if not by_cast:
        return out

    def merge(entry: dict[str, Any]) -> dict[str, Any]:
        placement = by_cast.get(entry.get("cast_id"))
        if not placement:
            return entry
        merged = dict(entry)
        position = dict(merged.get("position") or {})
        if placement.get("depth_ring"):
            prose = _DEPTH_PROSE.get(placement["depth_ring"], placement["depth_ring"])
            position["depth"] = prose
            position["ground_depth"] = prose
            position["depth_ring"] = placement["depth_ring"]
        if placement.get("facing"):
            position["facing"] = placement["facing"]
        if placement.get("pose"):
            position["pose"] = placement["pose"]
        if placement.get("sector"):
            position["sector"] = placement["sector"]
        for key in ("screen_position", "facing_to_lens", "offset_degrees"):
            if placement.get(key) is not None:
                position[key] = placement[key]
        position["inherited_from_beat_staging"] = True
        merged["position"] = position
        merged["in_shot"] = placement.get("in_shot", True)
        return merged

    visible = out.get("visible")
    if isinstance(visible, dict) and isinstance(visible.get("cast_age_state"), list):
        visible = dict(visible)
        visible["cast_age_state"] = [
            merge(e) if isinstance(e, dict) else e for e in visible["cast_age_state"]
        ]
        out["visible"] = visible
        out["entities_visible"] = visible["cast_age_state"]
    elif isinstance(out.get("entities_visible"), list):
        out["entities_visible"] = [
            merge(e) if isinstance(e, dict) else e for e in out["entities_visible"]
        ]
    return out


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
