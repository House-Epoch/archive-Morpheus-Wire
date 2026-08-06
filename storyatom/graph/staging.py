"""Deterministic frame geometry derived from beat staging + camera facing.

No LLM. Given where a cast member stands (beat staging placement) and where the
camera stands and points (frame camera_facing_direction), every relational fact
between the two is plane geometry.

DIRECTION_ENUM is in clockwise angular order — northwest(300), north(0),
northeast(60), southeast(120), south(180), southwest(240) — so a direction maps
to a bearing directly. Placements carry (sector, depth_ring), which is a coarse
polar coordinate; converting both subject and lens to x/y and taking atan2 gives
true bearings. Sector subtraction alone is not enough: it implicitly puts the
camera at the sub_location centre, where two subjects in opposite sectors can
never share a frame — the ordinary shot-reverse-shot setup.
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


# Ring index → radius from the sub_location centre. Coarse on purpose: staging is
# authored in buckets, so precision here would be false.
_RING_RADIUS = {"near": 1.0, "mid": 2.0, "far": 3.0}
DEFAULT_RING = "mid"
# Where an unpositioned camera stands: opposite its facing, just outside the far
# ring, looking back across the space. This is the ordinary coverage setup — a
# camera at the centre can never frame two subjects standing on opposite sides.
DEFAULT_CAMERA_RADIUS = 3.5


def direction_degrees(direction: Any) -> float | None:
    """Compass bearing of a direction, north = 0, clockwise."""
    index = direction_index(direction)
    if index is None:
        return None
    # DIRECTION_ENUM starts at northwest, so north sits at index 1.
    return ((index - 1) * DEGREES_PER_SECTOR) % 360


def polar_to_xy(direction: Any, ring: Any = None) -> tuple[float, float] | None:
    """(sector, depth_ring) → x/y with north as +y, east as +x."""
    import math

    degrees = direction_degrees(direction)
    if degrees is None:
        return None
    radius = _RING_RADIUS.get(str(ring or DEFAULT_RING), _RING_RADIUS[DEFAULT_RING])
    theta = math.radians(degrees)
    return (radius * math.sin(theta), radius * math.cos(theta))


def camera_xy(
    facing: Any,
    position_sector: Any = None,
    position_ring: Any = None,
) -> tuple[float, float] | None:
    """Where the lens stands. Defaults to opposite its facing, outside the far ring."""
    import math

    if position_sector is not None:
        placed = polar_to_xy(position_sector, position_ring or "far")
        if placed is not None:
            return placed
    degrees = direction_degrees(facing)
    if degrees is None:
        return None
    theta = math.radians((degrees + 180) % 360)
    return (
        DEFAULT_CAMERA_RADIUS * math.sin(theta),
        DEFAULT_CAMERA_RADIUS * math.cos(theta),
    )


def bearing_between(origin: tuple[float, float], target: tuple[float, float]) -> float:
    """Compass bearing from one point to another, north = 0, clockwise."""
    import math

    dx = target[0] - origin[0]
    dy = target[1] - origin[1]
    return math.degrees(math.atan2(dx, dy)) % 360


def signed_delta(a: float, b: float) -> float:
    """Smallest signed angle from a to b, -180..180."""
    return ((b - a + 180) % 360) - 180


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


def _screen_band(relative_degrees: float, half_fov: float) -> str:
    """Where inside (or outside) the frame a bearing lands."""
    centre_band = half_fov / 3
    if abs(relative_degrees) <= centre_band:
        return "centre"
    side = "right" if relative_degrees > 0 else "left"
    if abs(relative_degrees) <= half_fov:
        return f"screen {side}"
    if abs(relative_degrees) <= 90:
        return f"off frame {side}"
    return "behind camera"


def resolve_placement_in_frame(
    placement: dict[str, Any],
    camera_facing: Any,
    *,
    focal_length: Any = None,
    camera_position_sector: Any = None,
    camera_position_ring: Any = None,
) -> dict[str, Any]:
    """Screen position, facing-to-lens and in_shot for one placement.

    Bearings are taken from where the camera actually stands, not from the
    sub_location centre. A centre-placed camera can never frame two subjects in
    opposite sectors, which is the ordinary shot-reverse-shot setup.
    """
    out: dict[str, Any] = {
        "cast_id": placement.get("cast_id"),
        "sector": placement.get("sector"),
        "depth_ring": placement.get("depth_ring"),
        "facing": placement.get("facing"),
    }
    if placement.get("pose"):
        out["pose"] = placement.get("pose")

    subject = polar_to_xy(placement.get("sector"), placement.get("depth_ring"))
    lens = camera_xy(camera_facing, camera_position_sector, camera_position_ring)
    facing_degrees = direction_degrees(camera_facing)
    if subject is None or lens is None or facing_degrees is None:
        out["in_shot"] = False
        out["undetermined"] = "camera facing or placement sector unresolved"
        return out

    bearing = bearing_between(lens, subject)
    relative = signed_delta(facing_degrees, bearing)
    distance = ((subject[0] - lens[0]) ** 2 + (subject[1] - lens[1]) ** 2) ** 0.5

    half_fov = field_of_view(focal_length) / 2
    out["screen_position"] = _screen_band(relative, half_fov)
    out["offset_degrees"] = round(relative, 1)
    out["distance_from_lens"] = round(distance, 2)
    out["in_shot"] = bool(abs(relative) <= half_fov and placement.get("in_room", True))

    # Face-to-lens compares where they look against the line back to the camera.
    cast_facing = direction_degrees(placement.get("facing"))
    if cast_facing is not None:
        to_lens = (bearing + 180) % 360
        away = abs(signed_delta(cast_facing, to_lens))
        if away <= 30:
            out["facing_to_lens"] = "front to lens"
        elif away <= 75:
            out["facing_to_lens"] = "three-quarter front"
        elif away <= 105:
            out["facing_to_lens"] = "profile"
        elif away <= 150:
            out["facing_to_lens"] = "three-quarter back"
        else:
            out["facing_to_lens"] = "back to lens"
        out["facing_off_lens_degrees"] = round(signed_delta(to_lens, cast_facing), 1)
    return out


def resolve_frame_staging(
    *,
    staging: dict[str, Any] | None,
    event_id: str,
    event_order: list[str],
    camera_facing: Any,
    focal_length: Any = None,
    cast_ids: list[str] | None = None,
    camera_position_sector: Any = None,
    camera_position_ring: Any = None,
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
                placement,
                camera_facing,
                focal_length=focal_length,
                camera_position_sector=camera_position_sector,
                camera_position_ring=camera_position_ring,
            )
        )
    if not resolved:
        return None
    return {
        "sub_location_id": staging.get("sub_location_id"),
        "camera_facing": normalize_facing_direction(camera_facing),
        "camera_position_sector": normalize_facing_direction(camera_position_sector),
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
    camera_position_sector: Any = None,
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
            camera_position_sector=camera_position_sector,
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


def axis_pair(staging: dict[str, Any] | None) -> tuple[dict[str, Any], dict[str, Any]] | None:
    """The two placements whose line the camera must stay one side of.

    The 180-degree line runs between the two subjects who matter. With no way to
    ask which two those are, the most separated pair is the defensible answer:
    it is the widest eyeline in the room, so it is the relation an audience reads
    first and the one a crossing damages most. Ties break on cast_id so the same
    beat always yields the same line.
    """
    if not isinstance(staging, dict):
        return None
    placed = [
        p
        for p in (staging.get("placements") or [])
        if isinstance(p, dict) and p.get("cast_id") and polar_to_xy(p.get("sector"), p.get("depth_ring"))
    ]
    if len(placed) < 2:
        return None
    best: tuple[float, str, str] | None = None
    best_pair: tuple[dict[str, Any], dict[str, Any]] | None = None
    for i, a in enumerate(placed):
        for b in placed[i + 1 :]:
            pa = polar_to_xy(a.get("sector"), a.get("depth_ring"))
            pb = polar_to_xy(b.get("sector"), b.get("depth_ring"))
            distance = ((pb[0] - pa[0]) ** 2 + (pb[1] - pa[1]) ** 2) ** 0.5
            key = (-distance, str(a.get("cast_id")), str(b.get("cast_id")))
            if best is None or key < best:
                best, best_pair = key, (a, b)
    return best_pair


def camera_side_of_axis(
    pair: tuple[dict[str, Any], dict[str, Any]],
    facing: Any,
    *,
    camera_position_sector: Any = None,
) -> str | None:
    """Which side of the subject line the lens stands on, for one facing.

    Sign of the cross product of the axis vector with the vector to the lens. The
    labels are arbitrary but stable, which is all a consistency rule needs: two
    facings agreeing means the camera did not cross.
    """
    a, b = pair
    pa = polar_to_xy(a.get("sector"), a.get("depth_ring"))
    pb = polar_to_xy(b.get("sector"), b.get("depth_ring"))
    lens = camera_xy(facing, camera_position_sector)
    if pa is None or pb is None or lens is None:
        return None
    cross = (pb[0] - pa[0]) * (lens[1] - pa[1]) - (pb[1] - pa[1]) * (lens[0] - pa[0])
    if abs(cross) < 1e-9:
        return "on the line"
    return "A" if cross > 0 else "B"


# The job a shot does, not its size. Same seven terms the cut agent uses, so one
# vocabulary spans the graph exactly as the six directions do.
SHOT_ROLES = (
    "establishment",
    "motion",
    "action",
    "dialogue",
    "reaction",
    "weight",
    "transition",
)

# Role → 35mm-equivalent focal length. A role is a reason for a shot to exist and
# a focal length is how much of the room it admits, so pairing them turns "vary
# the coverage" into two concrete numbers a frame can act on.
_ROLE_FOCAL = {
    "establishment": 24,
    "transition": 24,
    "motion": 35,
    "action": 35,
    "dialogue": 50,
    "reaction": 85,
    "weight": 85,
}
# Walked in order when a neighbour already took the suggested length.
_FOCAL_LADDER = (24, 35, 50, 85, 135)


def _moved_at(staging: dict[str, Any] | None, event_id: str) -> bool:
    """Whether a staging transition lands on this event."""
    if not isinstance(staging, dict):
        return False
    for transition in staging.get("transitions") or []:
        if not isinstance(transition, dict):
            continue
        if transition.get("during_event_id") == event_id or transition.get("after_event_id") == event_id:
            return True
    return False


def coverage_plan(
    *,
    events: list[dict[str, Any]],
    staging: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """A shot role and focal length per event, assigned before any frame runs.

    Variance across a beat is the thing a single dispatch wave cannot negotiate:
    every frame is written at the same time, so left to themselves they converge
    — same facing, same length, the beat drawn once at five sizes. Nothing about
    the assignment needs a model, though. What a shot is *for* is readable from
    the event: a line spoken makes it a dialogue shot, a line spoken next door
    makes this one a reaction, a placement moving makes it motion.

    So the shape is decided here and handed down with the beat, and adjacent
    entries are forced apart on focal length. A frame may depart from its row —
    it can see the moment and this cannot — but it starts from a plan that
    already differs from its neighbours' instead of from nothing.
    """
    plan: list[dict[str, Any]] = []
    total = len(events)
    previous_spoke = False
    for index, event in enumerate(events, start=1):
        eid = str(event.get("id") or "")
        spoke = bool(event.get("dialogue_block"))
        moved = _moved_at(staging, eid)

        if index == 1 and not spoke:
            role, why = "establishment", "opens the beat — show where this is"
        elif spoke:
            role, why = "dialogue", "this event speaks"
        elif previous_spoke:
            role, why = "reaction", "follows a spoken line"
        elif moved:
            role, why = "motion", "a placement moves on this event"
        elif index == total and total > 1:
            role, why = "weight", "closes the beat — let it land"
        else:
            role, why = "action", "carries the moment"

        focal = _ROLE_FOCAL.get(role, 35)
        # Two shots at one length read as one setup, so neighbours are pushed
        # apart. Step to an adjacent rung rather than the first on the ladder,
        # so the role's own reading survives the change: two dialogue events in
        # a row become 50mm then 85mm, not 50mm then the 24mm establishment
        # lens, which would read as a different kind of shot entirely.
        if plan and plan[-1]["suggested_focal_mm"] == focal:
            rung = _FOCAL_LADDER.index(focal) if focal in _FOCAL_LADDER else 0
            focal = _FOCAL_LADDER[rung + 1 if rung + 1 < len(_FOCAL_LADDER) else rung - 1]

        plan.append(
            {
                "event_id": eid,
                "order": index,
                "shot_role": role,
                "suggested_focal_mm": focal,
                "field_of_view_degrees": field_of_view(f"{focal}mm"),
                "why": why,
            }
        )
        previous_spoke = spoke
    return plan


def beat_coverage_brief(
    *,
    staging: dict[str, Any] | None,
    event_order: list[str],
    focal_length: Any = None,
    events: list[dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """What every frame of one beat needs to know about its siblings.

    A frame is dispatched in the same wave as the rest of its beat, so it can
    never see what they chose. It does not have to: the line they must all
    respect is a property of the *staging*, which exists before any of them runs.
    Resolving it once per beat gives every sibling the same reference frame, and
    agreement on a shared reference is what sequential agreement was for.

    So this is not feedback. It travels down the graph with the beat, it is
    identical for every event under it — which puts it in the cacheable half —
    and it costs no wall-clock, because nothing waits for anything.
    """
    if not event_order:
        return None

    brief: dict[str, Any] = {}
    notes: list[str] = []

    # The variance half. Independent of the axis: a beat with one person placed
    # has no line to respect and still has shots that must not repeat, so the
    # plan is emitted whether or not a pair can be found.
    if events:
        brief["coverage_plan"] = coverage_plan(events=events, staging=staging)
        notes.append(
            "coverage_plan gives each event of this beat a shot role and a focal length, "
            "assigned before any of you ran and chosen so adjacent shots differ. Find your "
            "own row. Depart from it when the moment says otherwise — you can see the moment "
            "and the plan cannot — but do not land on your neighbour's facing AND focal "
            "length with nothing moved between you, which is the same shot printed twice."
        )

    pair = axis_pair(staging)
    sides = (
        {direction: camera_side_of_axis(pair, direction) for direction in DIRECTION_ENUM}
        if pair
        else {}
    )
    sides = {d: s for d, s in sides.items() if s}
    if pair is None or not sides:
        # No line to hold, but the plan above may still be worth sending.
        if not brief:
            return None
        brief["note"] = " ".join(notes)
        return brief
    a, b = pair

    # A lens sitting exactly on the axis is shooting *down* the line, not across
    # it. That is the neutral setup — it establishes no side, and a cut from it
    # to either side is legal — so it can be neither the established side nor a
    # crossing. Two people facing each other across a space is the commonest
    # staging there is, and it puts the default lens for two of the six facings
    # exactly on the line, so this is the ordinary case rather than a corner.
    definite = {d: s for d, s in sides.items() if s in ("A", "B")}
    if not definite:
        if not brief:
            return None
        brief["note"] = " ".join(notes)
        return brief

    # The established side is the one the first event's coverage would naturally
    # take: the earliest facing in enum order that keeps both subjects in shot,
    # falling back to the earliest facing that lands on a side at all.
    # Deterministic, so every sibling computes the same answer from the block.
    established = None
    for direction in DIRECTION_ENUM:
        if direction not in definite:
            continue
        resolved = resolve_frame_staging(
            staging=staging,
            event_id=event_order[0],
            event_order=event_order,
            camera_facing=direction,
            focal_length=focal_length,
            cast_ids=[a.get("cast_id"), b.get("cast_id")],
        )
        rows = (resolved or {}).get("placements") or []
        if len(rows) == 2 and all(r.get("in_shot") for r in rows):
            established = definite[direction]
            break
    if established is None:
        established = next(definite[d] for d in DIRECTION_ENUM if d in definite)

    placements_by_event: list[dict[str, Any]] = []
    for index, eid in enumerate(event_order, start=1):
        placed = []
        for placement in staging.get("placements") or []:
            cast_id = placement.get("cast_id")
            if not cast_id:
                continue
            at = placement_at_event(staging, cast_id, eid, event_order=event_order)
            if at:
                placed.append(
                    {
                        "cast_id": cast_id,
                        "sector": at.get("sector"),
                        "depth_ring": at.get("depth_ring"),
                        "facing": at.get("facing"),
                    }
                )
        placements_by_event.append({"event_id": eid, "order": index, "placed": placed})

    crossing = sorted(d for d, s in definite.items() if s != established)
    on_line = sorted(d for d, s in sides.items() if s == "on the line")
    notes.insert(
        0,
        (
            "Every frame of this beat sees this identical block, and none of them can see what "
            "the others chose — so the line is agreed here rather than negotiated between you. "
            f"Facings {crossing} put the lens on the far side of the axis: choosing one is a "
            "crossing, which is allowed but must be declared with cross_axis: true. Facings "
            f"{on_line} shoot along the line rather than across it — neutral, and never a "
            "crossing. Your own event is in events_in_this_beat; the entries around it are your "
            "neighbours."
        ),
    )
    brief.update(
        {
            "axis_between": [a.get("cast_id"), b.get("cast_id")],
            "axis_sectors": [a.get("sector"), b.get("sector")],
            "established_side": established,
            "camera_side_by_facing": sides,
            "facings_that_cross": crossing,
            "facings_on_the_line": on_line,
            "events_in_this_beat": placements_by_event,
        }
    )
    brief["note"] = " ".join(notes)
    return brief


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
        # A model may emit position as prose; keep it under a note rather than crash.
        raw_position = merged.get("position")
        if isinstance(raw_position, dict):
            position = dict(raw_position)
        else:
            position = {}
            if raw_position:
                position["authored_note"] = str(raw_position)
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
