"""Support models for fields nested inside canonical graph nodes."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, model_validator

from pipeline.graph.field_provenance import FieldProvenance
from pipeline.graph.schema_enums import CastFrameRole, EdgeType, Posture, PropFrameRole


class Provenance(BaseModel):
    """Tracks where a piece of graph data came from.
    Enables targeted re-runs when Morpheus detects errors without
    burning down the graph."""

    source_prose_chunk: str = ""            # Exact text that generated this fact
    chunk_index: Optional[int] = None       # Which processing chunk produced this
    generated_by: str = ""                  # Agent/worker that seeded it ("entity_discovery", "beat_wiring", etc.)
    confidence: float = 1.0                 # 0.0-1.0 — how sure the agent was
    created_at: Optional[str] = None        # ISO-8601 timestamp
    last_modified_at: Optional[str] = None  # Updated on mutation
    last_modified_by: Optional[str] = None  # Which agent last touched this
    supersedes: Optional[str] = None        # ID of the node/edge this replaced (for corrections)
    run_id: Optional[str] = None            # Pipeline run that last touched this datum


class SpatialArtifactRef(BaseModel):
    """Content-addressed pointer to one native spatial artifact."""

    kind: str = ""
    path: str = ""
    sha256: str = ""
    media_type: str = ""
    width: int = 0
    height: int = 0


class LocationConstructRef(BaseModel):
    """Graph pointer to an authoritative persisted location construct."""

    schema_version: str = "morpheus.location_construct/v1"
    location_id: str = ""
    construct_id: str = ""
    construct_path: str = ""
    construct_hash: str = ""
    revision: int = 1
    coordinate_system: str = "morpheus_world_v1"
    status: str = ""  # built | failed | stale
    artifacts: dict[str, SpatialArtifactRef] = Field(default_factory=dict)


class ActFrameRef(BaseModel):
    """Graph pointer to the exact native 3D realization of one frame."""

    schema_version: str = "morpheus.act_frame/v2"
    scene_id: str = ""
    beat_id: str = ""
    frame_id: str = ""
    act_frame_path: str = ""
    storage_key: str = ""
    storage_bucket: str = ""
    act_place_ref: str = ""
    world_version: str = ""
    location_construct_path: str = ""
    location_construct_hash: str = ""
    intent_hash: str = ""
    solve_hash: str = ""
    act_frame_hash: str = ""
    pov_path: str = ""  # compatibility alias: always the clean POV
    clean_pov_path: str = ""
    review_pov_path: str = ""
    plan_path: str = ""
    depth_path: str = ""
    segmentation_path: str = ""
    labels_path: str = ""
    status: str = ""  # draft | stamped | failed | degraded_text_only
    artifacts: dict[str, SpatialArtifactRef] = Field(default_factory=dict)


class SpatialWorldState(BaseModel):
    """Project-level index of content-addressed native location constructs."""

    schema_version: str = "morpheus.spatial_world/v1"
    provider: str = "native3d"
    world_version: str = ""
    world_hash: str = ""
    world_pin_path: str = ""
    construct_ref_map: dict[str, LocationConstructRef] = Field(default_factory=dict)
    unmapped_location_ids: list[str] = Field(default_factory=list)
    status: str = ""  # built | incomplete | failed


# ─── Composite-ID helpers (cast→age→state, location→sub→landmark, prop→state) ──
#
# Canonical identifier convention for every nested-entity reference in the
# pipeline. Each tier is joined with a single underscore, no quoting. The
# helpers strip surrounding whitespace and tolerate already-prefixed inputs
# (e.g. `cast_id="cast_mei"` keeps its `cast_` prefix verbatim — we never
# double-prefix).
#
#   cast_state_composite_id(cast_id, age_tag, state_tag)
#       → "<cast_id>_<age_tag>_<state_tag>"
#       e.g. "cast_mei_default_base", "cast_mei_child_8_travel_robe"
#
#   sublocation_composite_id(location_id, sublocation_tag)
#       → "<location_id>_<sublocation_tag>"
#       e.g. "loc_kitchen_pass_window"
#
#   landmark_composite_id(location_id, sublocation_tag, landmark_tag)
#       → "<location_id>_<sublocation_tag>_<landmark_tag>"
#       e.g. "loc_kitchen_pass_window_warming_lamps"
#
#   prop_state_composite_id(prop_id, state_tag)
#       → "<prop_id>_<state_tag>"
#       e.g. "prop_lantern_lit", "prop_lantern_broken"
#
# The default age for any cast is the synthetic tag "default" — states on
# the legacy `CastNode.state_variants` map belong to that age, so a base
# state's canonical id is `<cast_id>_default_<state_tag>`.

CAST_DEFAULT_AGE_TAG = "default"


def cast_state_composite_id(cast_id: str, age_tag: str, state_tag: str) -> str:
    """Build the canonical `<cast>_<age>_<state>` triple identifier."""
    cast = (cast_id or "").strip()
    age = (age_tag or CAST_DEFAULT_AGE_TAG).strip() or CAST_DEFAULT_AGE_TAG
    state = (state_tag or "").strip()
    if not cast or not state:
        return ""
    return f"{cast}_{age}_{state}"


def resolve_cast_state_tag(active_state_tag: str, state: str) -> str:
    """Pick a cast appearance's authored visual state tag.

    `FrameCastVisible` carries the state twice: `active_state_tag` (set by the
    Stage-2 frame-contract path) and `state` (set by the manifest `/:cast_visible`
    marker path). Both default to the literal "base", so a writer that fills only
    one leaves the other at "base", and the two can disagree. Whichever field
    holds a non-"base" value is the authored one; prefer `active_state_tag` when
    both are meaningful. Returns "base" when neither is set.
    """
    a = (active_state_tag or "").strip()
    s = (state or "").strip()
    if a and a != "base":
        return a
    if s and s != "base":
        return s
    return a or s or "base"


def sublocation_composite_id(location_id: str, sublocation_tag: str) -> str:
    """Build the canonical `<location>_<sublocation>` pair identifier."""
    loc = (location_id or "").strip()
    sub = (sublocation_tag or "").strip()
    if not loc or not sub:
        return ""
    return f"{loc}_{sub}"


def landmark_composite_id(
    location_id: str, sublocation_tag: str, landmark_tag: str
) -> str:
    """Build the canonical `<location>_<sublocation>_<landmark>` triple."""
    base = sublocation_composite_id(location_id, sublocation_tag)
    lm = (landmark_tag or "").strip()
    if not base or not lm:
        return ""
    return f"{base}_{lm}"


def prop_state_composite_id(prop_id: str, state_tag: str) -> str:
    """Build the canonical `<prop>_<state>` pair identifier."""
    prop = (prop_id or "").strip()
    state = (state_tag or "").strip()
    if not prop or not state:
        return ""
    return f"{prop}_{state}"


class SpeciesRecord(BaseModel):
    """A non-human species declared under `WorldContext.species_records`.

    Cast members reference this by tag via `CastNode.species`. The renderer
    reads `anatomy` as the cast's baseline before applying state-specific
    wardrobe. Adopted from PR-86 §3.3 — kept as a structured list instead
    of the deprecated free-text `WorldContext.species` blob.
    """

    tag: str = ""                   # e.g. "twilek", "vulcan", "dragon"
    anatomy: str = ""               # "head tendrils", "pointed ears", "quadruped scaled"


class LandmarkRecord(BaseModel):
    """Architectural / scenic feature pinned to a sub-location — the
    third tier in the location→sublocation→landmark ownership hierarchy.

    **Ownership rules (mirror of cast→age→state):**

      1. The LOCATION owns the SUBLOCATION (`SubLocationNode.parent_location_id`).
      2. The SUBLOCATION owns the LANDMARK (`SubLocationNode.landmarks[]`).
      3. The canonical addressable identifier is the triple
         ``<location_id>_<sublocation_tag>_<landmark_tag>`` — see
         :func:`landmark_composite_id`.

    Adopted from PR-86 §3.3 (`/::LANDMARK_{TAG}`). Gives cinematographers
    concrete answers to "what's on the north wall here" without the model
    having to invent it each frame.
    """

    tag: str = ""
    visual_description: str = ""    # 1 sentence: material + color + scale
    wall_or_floor: str = ""         # north_wall | east_wall | south_wall | west_wall | floor | ceiling | counter
    fixed_or_movable: str = ""      # fixed (architectural) | movable (furniture)


class CastAgeVariant(BaseModel):
    """An age period of a cast member — the second tier in the cast→age→state
    ownership hierarchy.

    **Ownership rules (canonical):**

      1. The CAST owns the AGE. Every age variant lives nested under its
         containing cast — `CastNode.age_variants[tag] = CastAgeVariant`.
      2. The AGE owns the STATE. Every wardrobe / condition state lives
         nested under its containing age — `CastAgeVariant.states[tag] =
         CastStateVariant`.
      3. The canonical addressable identifier for any cast state is the
         triple ``<cast_id>_<age_tag>_<state_tag>``. See
         :func:`cast_state_composite_id` for the helper.

    Default-age states live under ``CastNode.age_variants["default"].states``.
    `CastNode.state_variants` remains only as a legacy fallback for older graph
    payloads.

    `owner` is optional cross-cast metadata. By the ownership rules above
    every variant belongs to its containing cast — leave `owner` empty in
    that (overwhelming) case. The field stays for the narrative edge case
    where another cast in the project authoritatively owns the age
    period (e.g. an adult cast's authored recollection of a child variant
    that ALSO appears under the adult cast's narrative arc).
    """

    tag: str = ""                                   # e.g. "child_8", "elder_70", "default"
    owner: str = ""                                 # cross-cast owner; empty = the containing cast (the default)
    summary: str = ""                               # 1-2 sentences identifying the variant
    height: str = ""                                # short | medium | tall (or specific cm)
    build: str = ""                                 # slim | average | stocky | muscular | gaunt | round
    hair_length: str = ""                           # bald | short | medium | shoulder | long | floor_length
    hair_color: str = ""                            # concrete color word
    image_path: Optional[str] = Field(default=None, exclude=True)
    media_path: Optional[str] = None
    # State variants for this age — the third tier. Every state's canonical
    # ID is `<cast_id>_<this.tag>_<state_tag>`.
    states: dict[str, "CastStateVariant"] = Field(default_factory=dict)


class FrameSensitivityHints(BaseModel):
    """Advisory hints for keeping inter-frame transitions clean.

    Adopted from PR-86 §3.3 (`FrameSensitivityPack`) but reduced to an
    advisory layer — the existing blocking schema on `FrameCastVisible`
    remains authoritative. Frame agents MAY consume these hints to ease
    transitions; they MUST NOT override blocking decisions on their basis.

    A `suggest_to_next_kind == "none"` is the common case and means "no
    continuity nudge needed."
    """

    delta_summary: str = ""                         # how this frame differs from prior frame
    suggest_to_next_frame: str = ""                 # e.g. "ease distance from full to mid"
    suggest_to_next_kind: Literal[
        "angle_change", "distance_change", "focus_shift", "coverage_break",
        "movement_break", "cut", "none"
    ] = "none"
    suggest_to_prev_frame: str = ""                 # only when prior choice breaks physical reachability
    suggest_to_prev_kind: Literal[
        "revise_position", "revise_facing", "add_cut", "none"
    ] = "none"


# ── Room-intent scene model (deterministic directional engine input) ───────────
# The LLM authors the INTENT — a static top-down floorplan (Phase 1) and per-frame
# cast/camera placement (Phase 2) — and the engine solves screen geometry
# (camera_facing, blocking, 2D composition) from it. Additive + optional: when a
# floorplan / scene_intent is absent the legacy LLM screen-space path is used, so
# old graphs and un-modelled scenes still load and render.


# Keyword → opening TYPE inference for bare-string openings (legacy room_intent.json
# authors openings as plain prose strings, e.g. "a paper window"). Ordered: the first
# keyword whose token appears in the lowercased string wins; otherwise "passage".
_OPENING_TYPE_KEYWORDS: tuple[tuple[str, str], ...] = (
    ("window", "window"),
    ("door", "door"),
    ("arch", "arch"),
)


def _infer_opening_type(desc: str) -> str:
    """Infer a FloorplanOpening.type from a bare opening-description string.

    Mirrors the engine's vocabulary (door|window|arch|passage). Matches on
    keyword substrings; falls back to "passage" (the generic gap) when nothing
    matches. Case-insensitive; never raises."""
    text = str(desc or "").lower()
    for keyword, otype in _OPENING_TYPE_KEYWORDS:
        if keyword in text:
            return otype
    return "passage"


class FloorplanOpening(BaseModel):
    """A typed wall opening with a position along the wall (Phase 1 geometry).

    The directional engine reads ``type``/``offset``/``desc`` per opening so each
    door/window/arch/passage carries a shape and a spot along the wall instead of
    stacking at wall-center. ``offset`` runs -1..1 along the wall (0 = center).
    Windows are implicitly lifted off the floor (see directional_bridge)."""

    type: str = "passage"                                # door | window | arch | passage
    desc: str = ""                                       # prose describing the opening
    offset: float = 0.0                                  # -1..1 position along the wall (0 = center)


class FloorplanWall(BaseModel):
    side: str = ""                                       # north | south | east | west
    desc: str = ""                                       # what is on this wall
    # BOUNDARY SEMANTICS: the wall is the OUTERMOST scope of the stage.
    #   "wall"    — a real architectural wall (interior rooms)
    #   "open"    — pure scope edge, nothing built (outdoor scenes: the stage
    #               is large and the boundary is just where coverage ends)
    #   "barrier" — a low boundary at height_m (a perimeter fence/parapet)
    kind: str = "wall"
    # Per-wall height override in meters (0 = the floorplan's wall_height).
    height_m: float = 0.0
    openings: list[FloorplanOpening] = Field(default_factory=list)  # typed windows / doors / passages

    @model_validator(mode="before")
    @classmethod
    def _coerce_openings(cls, data: Any) -> Any:
        """Coerce each opening into a FloorplanOpening (backward-compatible).

        Existing room_intent.json authors ``openings`` as plain STRINGS; new
        authors may pass dicts/FloorplanOpening. A bare string becomes
        ``FloorplanOpening(type=<inferred-from-keywords>, desc=<string>,
        offset=0.0)`` so old graphs keep loading. Additive + fail-safe: a
        non-mapping ``data`` or a malformed entry is passed through untouched so
        pydantic raises its normal validation error rather than this validator."""
        if not isinstance(data, dict):
            return data
        raw = data.get("openings")
        if not isinstance(raw, (list, tuple)):
            return data
        coerced: list[Any] = []
        for op in raw:
            if isinstance(op, str):
                coerced.append(
                    {"type": _infer_opening_type(op), "desc": op, "offset": 0.0}
                )
            else:
                coerced.append(op)
        out = dict(data)
        out["openings"] = coerced
        return out


class FloorplanClaimedProp(BaseModel):
    """A prop PINNED to this scene's stable layer (Phase B, two-stage directional).

    Authored once by the set designer; READ-ONLY after the floorplan settles. The
    prop sits at a fixed home for EVERY shot of the scene so per-frame placement
    never re-invents its position (structural fix for shot-to-shot drift). ``home``
    is resolved (in directional_bridge, before the engine) as:
        ""                  -> inherit the claiming FloorplanObject's x/z (sits ON it)
        "<mark_id>"         -> resolve to that FloorplanMark's x/z
        "<object_id>:<n|s|e|w>" -> a cardinal step off a structure (anchor grammar)
    ``home_x``/``home_z`` are an OPTIONAL explicit literal override (-1..1) that
    WINS over ``home`` when both are set; leave all empty to inherit host coords.
    """

    prop_id: str = ""                                    # prop_* id this claim pins
    home: str = ""                                       # mark id / "<object_id>:<side>" / "" = host object
    home_x: Optional[float] = None                       # explicit literal override -1..1 (wins over home)
    home_z: Optional[float] = None
    shape: str = "low_box"                               # box|low_box|cylinder|pillar|sphere|cone
    size: str = "small"                                  # small | medium | large (rough footprint)


class FloorplanMark(BaseModel):
    """A named, positioned point on the floorplan stable layer (Phase B).

    Independent of any object: its x/z is its own. Used as a claimed-prop home and
    as an anchor base (the engine's anchor registry keys structure ids today; marks
    join them). Authored once; READ-ONLY after the floorplan settles."""

    mark_id: str = ""                                    # stable name, e.g. "fireplace_focus"
    x: float = 0.0                                       # top-down room coords, normalized -1..1
    z: float = 0.0
    desc: str = ""                                       # what this mark is / why it exists


class FloorplanObject(BaseModel):
    object_id: str = ""
    name: str = ""                                       # short nameable label, e.g. "desk", "go board"
    desc: str = ""
    x: float = 0.0                                       # top-down room coords, normalized -1..1
    z: float = 0.0
    landmark: bool = False
    rationale: str = ""                                  # why this object exists, e.g. "desk: supports the authored computer"
    shape: str = "box"                                   # box|low_box|tall_box|slab|wedge|cylinder|pillar|sphere|cone|arch
    size: str = "medium"                                 # small | medium | large (rough footprint)
    height: Optional[float] = None                       # explicit world-unit height; None -> _SIZE_DIMS fallback
    # Explicit REAL-METER dimensions (0 = unset -> size keyword fallback).
    # A counter is 0.9m tall and 2m wide BY DIMENSION, not by keyword.
    w_m: float = 0.0
    d_m: float = 0.0
    h_m: float = 0.0
    # Place this object IN an adjacent zone (x,z then normalize within the
    # zone rect; it stands at the zone's elevation) — shop fronts, stalls and
    # racks DRESS the lane a balcony overlooks.
    zone: str = ""
    # Orientation on the floor (degrees, 0 = long side running east-west,
    # + = counter-clockwise seen from above): diagonal counters, angled desks.
    yaw_deg: float = 0.0
    # Mount height in METERS: base of the object lifted off its floor — a
    # hanging lantern 2.0, a wall scroll 1.2, a shelf 1.5. 0 = on the floor.
    mount_y_m: float = 0.0
    claimed_props: list[FloorplanClaimedProp] = Field(default_factory=list)  # props pinned to this object (stable layer)

    @model_validator(mode="after")
    def _clamp_coords(self):
        """Authors sometimes slip into meters; clamp into the normalized box
        so furniture never lands outside the walls."""
        self.x = max(-1.0, min(1.0, float(self.x or 0.0)))
        self.z = max(-1.0, min(1.0, float(self.z or 0.0)))
        return self


class FloorplanZone(BaseModel):
    """An ADJACENT stage area at a signed elevation (textual 3D interface).

    Models the visible world BEYOND the primary wall shell — the lane 7m below
    a balcony, an upper landing, a courtyard outside the door — so cross-level
    and through-opening shots have real geometry in the previs instead of void.
    Coordinates are METERS, center offsets from the stage center (zones usually
    sit outside the -1..1 normalized in-room space)."""

    zone_id: str = ""
    x_m: float = 0.0
    z_m: float = 0.0
    width_m: float = 6.0
    depth_m: float = 6.0
    elevation_m: float = 0.0     # SIGNED meters vs the stage floor (street below ≈ -7)
    desc: str = ""


class FloorplanBarrier(BaseModel):
    """A LINE element: railing, fence, blockade, parapet, hedge, or overhead
    beam — runs from one point to another at a tiered height. Distinct from
    walls (the scope boundary) and objects (footprint solids)."""

    barrier_id: str = ""
    kind: str = "railing"        # railing|fence|blockade|parapet|hedge|beam
    x1: float = 0.0              # endpoints, normalized -1..1 (of stage or zone)
    z1: float = 0.0
    x2: float = 0.0
    z2: float = 0.0
    # Four standard height tiers: 1=0.35m (curb/step), 2=0.75m (low fence),
    # 3=1.1m (railing/parapet), 4=1.8m (blockade/tall fence).
    height_tier: int = 3
    height_m: float = 0.0        # explicit override; 0 = use the tier
    mount_y_m: float = 0.0       # lift off the floor (a BEAM at 2.2m overhead)
    desc: str = ""
    zone: str = ""               # run inside an adjacent zone


class FloorplanPath(BaseModel):
    """A GROUND strip: road, street, trail, or corridor — a polyline of points
    rendered as flat paving so movement routes and streets read in previs."""

    path_id: str = ""
    kind: str = "street"         # road|street|trail|corridor|bridge
    points: list[FloorplanMark] = Field(default_factory=list)  # ordered polyline (x,z normalized)
    width_m: float = 2.0
    desc: str = ""
    zone: str = ""


class FloorplanFloorPatch(BaseModel):
    """A distinct GROUND region: a raised tatami platform, a stone apron, a
    rug — renders as a thin tinted slab so floor changes read in previs."""

    patch_id: str = ""
    x: float = 0.0               # center, normalized -1..1
    z: float = 0.0
    w_m: float = 2.0
    d_m: float = 2.0
    height_m: float = 0.0        # raised platform height (0 = flush tint only)
    desc: str = ""
    zone: str = ""


class FloorplanBuilding(BaseModel):
    """A BUILDING MASS in scope — exterior scenes model EVERY visible building
    as its own volume (the brothel facade, the flower shop, neighbors), not a
    single room shell. Solid mass + roof; door/window insets on the facade."""

    building_id: str = ""
    name: str = ""
    desc: str = ""
    x: float = 0.0               # center, normalized -1..1 (of stage or zone)
    z: float = 0.0
    w_m: float = 6.0             # footprint meters
    d_m: float = 5.0
    h_m: float = 4.0             # eave height; storeys imply it (3.2m/storey)
    yaw_deg: float = 0.0
    facade: str = ""             # side facing the action: north|south|east|west
    openings: list[FloorplanOpening] = Field(default_factory=list)  # doors/windows on the facade
    zone: str = ""               # stands in an adjacent zone


class FloorplanStair(BaseModel):
    """A STAIR run — straight or curved — connecting levels. Runs from
    (x1,z1) at its base elevation to (x2,z2) rising rise_m (signed; negative
    descends). Curved stairs bow along curve_deg (+ bulges left of travel).
    Stairs are SHOT INFRASTRUCTURE: they create high/low staging and motion
    paths between levels."""

    stair_id: str = ""
    kind: str = "straight"       # straight | curved
    x1: float = 0.0              # base endpoint, normalized -1..1 (stage or zone)
    z1: float = 0.0
    x2: float = 0.0              # top endpoint
    z2: float = 0.0
    width_m: float = 1.2
    rise_m: float = 3.0          # signed total rise from base to top
    curve_deg: float = 0.0       # 0 = straight; ±15..120 = arc bulge
    zone: str = ""
    desc: str = ""


class Floorplan(BaseModel):
    """LLM-authored top-down location model (Phase 1 'block out the location')."""

    grid_width: float = 8.0
    grid_depth: float = 8.0
    wall_height: float = 0.0     # meters; 0/absent -> renderer default (2.4)
    walls: list[FloorplanWall] = Field(default_factory=list)
    objects: list[FloorplanObject] = Field(default_factory=list)
    marks: list[FloorplanMark] = Field(default_factory=list)  # named positioned points (stable layer, Phase B)
    zones: list[FloorplanZone] = Field(default_factory=list)  # adjacent areas at signed elevations
    buildings: list[FloorplanBuilding] = Field(default_factory=list)  # building masses in scope
    stairs: list[FloorplanStair] = Field(default_factory=list)        # level connectors
    barriers: list[FloorplanBarrier] = Field(default_factory=list)  # railings/fences/blockades/beams
    paths: list[FloorplanPath] = Field(default_factory=list)        # roads/streets/trails
    floor_patches: list[FloorplanFloorPatch] = Field(default_factory=list)  # ground regions


class EntityPlacement(BaseModel):
    entity_id: str = ""                                  # cast_* or prop_* id
    x: float = 0.0                                       # top-down room coords -1..1
    z: float = 0.0
    facing: str = ""                                     # target entity id, or cardinal/relative
    looking_at: str = ""                                 # target entity id
    shape: str = ""                                      # prop rough form: box|low_box|cylinder|pillar|sphere|cone ("" -> cast capsule)
    size: str = ""                                       # small | medium | large (rough footprint)
    # Authored body posture (Posture vocab). Drives the engine's render BUCKET:
    #   FULL height   — standing|walking|running|leaning|hunched|striking
    #   HALF height   — sitting|crouching|kneeling
    #   HORIZONTAL    — lying|falling
    # Default "standing" -> the legacy full-height standing capsule.
    posture: str = "standing"
    # Authored support surface for the body's base:
    #   "floor"        — y=0, default (legacy behavior)
    #   <structure id> — snap the base to that structure's TOP (its height)
    #   a wall         — "north"/"south"/"east"/"west" or "<side>_wall" for a
    #                    wall-cling (base on the wall plane, body flat to wall)
    # The engine resolves base_y from this; default "floor" -> base_y=0.
    surface: str = "floor"
    # Story elevation in METERS relative to the location's reference floor —
    # SIGNED: negative for entities visible on a lower level (a street below a
    # balcony location ≈ -7.0), positive for higher (an upper window ≈ +7.0).
    # Folds into the engine's base_y, so solve metrics, prompt text, and the
    # previs render all share one vertical truth. 0.0 = this floor (legacy).
    elevation_m: float = 0.0
    # ZONE placement: when set to a floorplan zone_id, (x,z) normalize within
    # THAT zone's rect (not the stage) and elevation defaults to the zone's —
    # how a cast member stands in the lane below the balcony.
    zone: str = ""
    # ── Mannequin pose detail (textual 3D interface; all optional) ──────────
    # Arms by vocabulary name (mirrors the renderer's ARM_POSES table):
    # down | raised | extended_forward | bent_holding | on_hip | crossed |
    # swing_back | pointing | reaching_up | reaching_down | out_to_side |
    # behind_back | hand_on_chest | hand_to_face | covering_face | waving |
    # carrying_low | offering | clasped_front | saluting | shielding.
    # Empty -> the posture preset's default.
    left_arm: str = ""
    right_arm: str = ""
    # Torso forward lean in degrees (None -> posture preset default).
    torso_lean_deg: Optional[float] = None
    # Head turn in degrees, positive = toward the figure's right (None -> 0).
    head_yaw_deg: Optional[float] = None
    # Head pitch in degrees, positive = looking UP (a balcony watcher looking
    # down at the lane ≈ -25; someone gazing up at a balcony ≈ +35).
    head_pitch_deg: Optional[float] = None
    # Legs by vocabulary name (mirrors the renderer's LEG_POSES table):
    # straight | forward_step | back_step | wide | raised_knee | kick_forward |
    # kneel_down | crossed | heel_raised | bent_relaxed.
    # Empty -> the posture preset's default.
    left_leg: str = ""
    right_leg: str = ""
    # Weight distribution: left | right | both. A single-side weight shifts the
    # hips over the supporting leg with pelvis tilt + shoulder counter-tilt
    # (contrapposto), so the figure reads as carrying its body weight.
    weight_on: str = ""


class CameraIntent(BaseModel):
    mode: str = "global"                                 # global (master) | focus (OTS / insert)
    x: float = 0.0
    z: float = 0.0
    # Cardinal the camera LOOKS TOWARD — in BOTH modes. global: the wall camera's
    # facing. focus: the background contract — the engine orbits the camera to the
    # opposite side of `on` so this wall reads BEHIND the subject (and keys the
    # frame's cardinal location cell). Focus precedence: ots > facing > angle.
    facing: str = ""
    on: str = ""                                         # focal subject (focus mode)
    ots: str = ""                                        # over-the-shoulder subject (focus mode)
    angle: str = ""                                      # focus orbit fallback when no cardinal facing: front|back|left|right (world-absolute)
    dist: float = 0.0                                    # focus camera distance from subject (0 -> engine default)
    # Camera's floor elevation in METERS (the level the camera stands on).
    # Eye height is added by the engine. 0.0 = ground level.
    elevation_m: float = 0.0
    # Other beat principals to KEEP IN FRAME alongside `on` (focus mode). The
    # engine aims at the centroid of {on + present `also`} and widens dist so the
    # lateral spread fits the FOV. Default-empty -> single-subject behavior, so
    # already-persisted sidecars (no `also`) decode unchanged.
    also: list[str] = Field(default_factory=list)
    # ── Camera control (textual 3D interface; all optional) ─────────────────
    # TARGET LOCK for global cameras: an entity id, mark id, or anchor
    # expression the camera aims at EXACTLY (true forward vector + vertical
    # tilt to the target's height), instead of a cardinal snap.
    look_at: str = ""
    # Lens height in METERS above the camera's floor (overrides the default
    # 1.6m human eye height: a 3.5m crane look-down, a 0.4m floor-level rig).
    height_m: Optional[float] = None
    # Free orbit for focus cameras, in degrees: 0 = the subject's front view
    # (camera due south of the subject), 90 = camera due east. Overrides
    # facing/angle when set, enabling arbitrary in-between angles.
    orbit_deg: Optional[float] = None
    # SINGLE-SUBJECT shot: when true the camera frames ONLY `on` (and `ots`);
    # no co-principals are auto-added and off-screen others are intentional.
    solo: bool = False
    # ── RIG mode (mode="rig"): position anchor + targets + AUTO-AIM ─────────
    # The unified camera: stand the camera at `position` and it auto-aims at
    # the 3D chest-centroid of `targets` (1 = single-target lock, 2+ = group
    # framing). position grammar: a mark/structure/entity id, "<base>:n|s|e|w",
    # or "<entity>:behind|front|left|right[:gap]" relative to the entity↔
    # targets[0] axis (the generalized OTS). The engine NEVER moves a rig.
    targets: list[str] = Field(default_factory=list)
    position: str = ""
    pos_dist: Optional[float] = None        # gap meters for entity-relative positions
    # Stand the camera IN a floorplan zone: x,z normalize within the zone rect
    # and elevation_m defaults to the zone's (a lane-level rig below a balcony).
    camera_zone: str = ""


class FrameSceneIntent(BaseModel):
    """LLM-authored per-frame staging: cast/prop room positions + camera.

    The directional engine solves camera_facing + per-entity screen geometry +
    the 2D composition from this. Empty means the engine is not driven for this
    frame and the legacy LLM screen-space path applies.
    """

    placements: list[EntityPlacement] = Field(default_factory=list)
    camera: Optional[CameraIntent] = None


class CastStateVariant(BaseModel):
    """A named visual state variant for a cast member."""
    parent_node_id: str = ""
    state_tag: str = ""
    summary: str = ""
    description: str = ""
    clothing: str = ""
    top: str = ""
    bottom: str = ""
    headwear: str = ""
    footwear: str = ""
    accessory: str = ""
    condition: str = ""
    derived_from: str = "base"
    image_path: Optional[str] = Field(default=None, exclude=True)
    media_path: Optional[str] = None
    trigger_frame: Optional[str] = None
    active_through: Optional[str] = Field(default=None, exclude=True)
    state_phase: Literal["pre", "during", "post"] = Field(default="during", exclude=True)

    # Per-field provenance — sidecar map keyed by dotted field path.
    # See `graph/field_provenance.py` for the writer-side helper.
    field_provenance: dict[str, FieldProvenance] = Field(default_factory=dict)


# Resolve the forward reference on CastAgeVariant.states now that
# CastStateVariant is defined.
CastAgeVariant.model_rebuild()


class LocationViewVariant(BaseModel):
    """Shared artifact fields for one addressable location-reference view.

    This base exists for import compatibility only. Canonical graph fields use
    either :class:`LocationCardinalViewVariant` or
    :class:`LocationCoverageVariant`; direction identity and shot coverage are
    deliberately different concepts.
    """

    parent_node_id: str = ""
    state_tag: str = ""
    description: str = ""
    image_path: Optional[str] = Field(default=None, exclude=True)
    media_path: Optional[str] = None
    field_provenance: dict[str, FieldProvenance] = Field(default_factory=dict)


class LocationCardinalViewVariant(LocationViewVariant):
    """Stable location-identity reference for north/east/south/west."""


class LocationCoverageVariant(LocationViewVariant):
    """Shot-coverage reference selected by scale and camera height.

    ``state_tag`` is a key such as ``wide_high`` or ``mid_eye``. Camera
    direction is intentionally absent: exact per-frame direction belongs to the
    spatial/ActFrame projection, not to this coverage grid.
    """

    shot_scale: str = ""
    camera_height: str = ""
    facing: Optional[str] = None


# Import compatibility for extensions that still use the pre-split class name.
LocationDirectionVariant = LocationCardinalViewVariant


class PropStateVariant(BaseModel):
    """A named static visual state for a prop — the second tier in the
    prop→state ownership hierarchy.

    **Ownership rules (mirror of cast→age→state, simpler):**

      1. The PROP owns the STATE (`PropNode.state_variants[tag] = PropStateVariant`).
      2. The canonical addressable identifier is the pair
         ``<prop_id>_<state_tag>`` — see :func:`prop_state_composite_id`.

    FrameNode.prop_visible handles normal movement, holding, and visibility.
    These variants are for operator or Stage 1 declarations where the prop
    has a distinct renderable state such as open, broken, powered, bloodied,
    or transformed.
    """

    parent_node_id: str = ""
    state_tag: str = ""
    name: str = ""
    summary: str = ""
    description: str = ""
    appearance: str = ""
    operation: str = ""
    use: str = ""
    states: list[str] = Field(default_factory=list)
    derived_from: str = "base"
    image_path: Optional[str] = Field(default=None, exclude=True)
    media_path: Optional[str] = None

    field_provenance: dict[str, FieldProvenance] = Field(default_factory=dict)

class CastVoice(BaseModel):
    """DEPRECATED — Voice and delivery profile.

    Per user directive: cast voice work is no longer performed by Stage 2
    or the production pipeline. Class kept for backward-compat with
    downstream code that still imports it (prompt_assembler/core.py);
    no fields tracked; all fields default-empty.
    """

    voice_description: str = Field(default="", exclude=True)
    quality_prefix: str = Field(default="", exclude=True)
    tone: Optional[str] = Field(default=None, exclude=True)
    pitch: Optional[str] = Field(default=None, exclude=True)
    accent: Optional[str] = Field(default=None, exclude=True)
    delivery_style: Optional[str] = Field(default=None, exclude=True)
    tempo: Optional[str] = Field(default=None, exclude=True)
    emotional_range: Optional[str] = Field(default=None, exclude=True)
    vocal_style: Optional[str] = Field(default=None, exclude=True)

class FrameCastVisible(BaseModel):
    """One visible cast member as authored on a `/:cast_visible` line.

    ACTIVE FIELDS (Stage 2 node-REP consumes):
      cast_id, frame_id, position, depth, head_facing, body_facing, state,
      interaction_document, action, movement, acting_cue, posture,
      eye_direction, clothing_state, clothing_current, injury, hair_state,
      active_state_tag, props_held, props_interacted, prop_relations
    PERSISTED PRESENCE/PERFORMANCE FIELDS (audit G1 — these used to be
    ``exclude=True`` which erased them on every ``model_dump_json`` save, so a
    reload turned every cast member into BACKGROUND and dropped all eyeline /
    emotion state. They are now serialized; downstream validators and prompt
    assembly branch on them):
      frame_role, looking_at, emotion, emotion_intensity
    DEPRECATED (excluded from operational schema, kept aliased for back-compat
    via the validator below):
      voice_quality (→ tone_delivery on FrameNode),
      facing_direction (→ head_facing + body_facing),
      spatial_position (→ depth),
      screen_position (→ position)
    """

    cast_id: str
    frame_id: str = ""
    position: str = ""
    depth: str = ""
    head_facing: str = ""
    body_facing: str = ""
    state: str = "base"
    interaction_document: str = ""
    media_path: Optional[str] = None

    # Presence contract — SUBJECT / BACKGROUND / PARTIAL / REFERENCED. Must be
    # persisted (audit G1): REFERENCED cast are off-screen and must never be
    # rendered or counted as visible subjects after a reload.
    frame_role: CastFrameRole = CastFrameRole.BACKGROUND
    action: str = ""
    movement: str = ""
    acting_cue: str = ""
    # DEPRECATED — voice authoring moved to FrameNode.tone_delivery.
    voice_quality: str = Field(default="", exclude=True)
    posture: Optional[Posture] = None
    # DEPRECATED — covered by head_facing + body_facing.
    facing_direction: str = Field(default="", exclude=True)
    # DEPRECATED — covered by depth + position.
    spatial_position: str = Field(default="", exclude=True)
    eye_direction: str = ""
    # DEPRECATED — covered by position.
    screen_position: str = Field(default="", exclude=True)
    # Eyeline target token (cast_*/prop_*/camera/distance). Persisted (G1):
    # eyeline continuity checks go vacuous without it after a reload.
    looking_at: str = ""
    # Per-cast emotion for this frame. Persisted (G1).
    emotion: str = ""
    # Per-cast emotion intensity scalar (0..1). Persisted (G1).
    emotion_intensity: Optional[float] = None
    clothing_state: str = "base"
    clothing_current: list[str] = Field(default_factory=list)
    injury: str = ""
    hair_state: str = ""
    active_state_tag: str = "base"
    # Optional age-variant pin for this appearance — frame agents set this
    # when the frame is rendered at a non-default age (flashback, time
    # skip). Empty value means "use the cast's default age" — which is
    # the canonical `CAST_DEFAULT_AGE_TAG` when no `CastNode.age` is set.
    # The composite cast-state id rendered downstream is
    # `<cast_id>_<active_age or cast.age or "default">_<active_state_tag>`.
    active_age: str = ""
    props_held: list[str] = Field(default_factory=list)
    props_interacted: list[str] = Field(default_factory=list)
    prop_relations: dict[str, str] = Field(default_factory=dict)
    # Per-appearance spatial-relation prose lines — "<cast>_anchored_to_<feature>",
    # "<cast_a>_facing_<cast_b>_across_<feature>", etc. Strictly additive;
    # the authoritative blocking fields above (position, depth, head_facing,
    # body_facing, posture) remain the source of truth. The context-pack
    # assembler scans these lines for ≥2 cast tags from CAST_PRESENT to
    # carve `NarrativeGraph.cast_to_cast_relations` keyed per frame — see
    # `pipeline.graph.context_packs.build_frame_context_pack`.
    relational_position: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def _sync_frame_cast_aliases(self) -> "FrameCastVisible":
        # Keep the two state carriers mirrored to the authored value. Because
        # both default to "base", filling only one used to leave the other at
        # "base"; resolve_cast_state_tag recovers the non-"base" value from
        # whichever field holds it and writes it back to both.
        canonical_state = resolve_cast_state_tag(self.active_state_tag, self.state)
        self.active_state_tag = canonical_state
        self.state = canonical_state
        if not self.screen_position:
            self.screen_position = self.position
        # depth and spatial_position carry the depth vocabulary
        # (foreground/midground/background). Never backfill either from the
        # horizontal `position` field (audit G9): "depth: frame_left" is a
        # contradictory spatial directive.
        if not self.spatial_position:
            self.spatial_position = self.depth
        if not self.position:
            self.position = self.screen_position
        if not self.depth:
            self.depth = self.spatial_position
        if not self.eye_direction:
            self.eye_direction = self.head_facing
        if not self.facing_direction:
            self.facing_direction = self.body_facing
        if not self.head_facing:
            self.head_facing = self.eye_direction
        if not self.body_facing:
            self.body_facing = self.facing_direction
        return self


class FramePropVisible(BaseModel):
    """One prop reference as authored on a `/:props` line."""

    prop_id: str
    frame_id: str = ""
    holder_cast_id: Optional[str] = None
    state: str = "base"
    active_state_tag: str = "base"
    condition_or_action: str = ""
    media_path: Optional[str] = None

    # Per-frame prop facts live on the frame-owned visible record. These
    # fields replace the former per-entity sidecar snapshot.
    condition: str = "intact"
    condition_detail: str = ""
    spatial_position: str = ""
    screen_position: str = ""
    visibility: str = "visible"
    size_hint: str = ""
    frame_role: PropFrameRole = PropFrameRole.PASSIVE_PRESENT
    interacting_cast: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _sync_frame_prop_aliases(self) -> "FramePropVisible":
        # Mirror the two state carriers to one canonical value, the same way
        # FrameCastVisible does. Using resolve_cast_state_tag (rather than the
        # earlier inline mirroring) also reconciles the case where both fields
        # hold different non-"base" values — the inline version left those
        # diverged, so prop consumers could disagree on the state.
        canonical_state = resolve_cast_state_tag(self.active_state_tag, self.state)
        self.active_state_tag = canonical_state
        self.state = canonical_state
        if not self.condition_or_action:
            self.condition_or_action = " ".join(
                part
                for part in (self.condition_detail, self.condition, self.spatial_position)
                if part
            )
        return self


class FrameDialogueTurn(BaseModel):
    """Dialogue authored directly on a frame."""

    speaker_tag: str = ""
    cast_id: str = ""
    tone_delivery: str = ""
    text: str = ""
    text_coordinate: str = ""

    @model_validator(mode="before")
    @classmethod
    def _migrate_legacy_dialogue_payload(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        migrated = dict(data)
        if not migrated.get("speaker_tag"):
            migrated["speaker_tag"] = migrated.get("speaker") or ""
        if not migrated.get("text"):
            migrated["text"] = migrated.get("raw_line") or migrated.get("line") or ""
        if not migrated.get("tone_delivery"):
            migrated["tone_delivery"] = migrated.get("performance_direction") or ""
        if not migrated.get("text_coordinate"):
            migrated["text_coordinate"] = migrated.get("dialogue_id") or ""
        return migrated

    @property
    def dialogue_id(self) -> str:
        return self.text_coordinate

    @property
    def speaker(self) -> str:
        return self.speaker_tag

    @property
    def raw_line(self) -> str:
        return self.text

    @property
    def line(self) -> str:
        return self.text

    @property
    def performance_direction(self) -> str:
        return self.tone_delivery


class FrameDialogueEnvironment(BaseModel):
    """Speaker-medium context for frame-owned dialogue."""

    medium: Optional[str] = None
    intensity: Optional[str] = None
    atmosphere: list[str] = Field(default_factory=list)
    # Diegetic placement of the spoken sound (audit B2): where the speaker sits
    # in the scene, distance to camera/listener, and free-form sound tags. These
    # had no frame-native home before; legacy graphs carried them as env_*.
    location: Optional[str] = None
    distance: Optional[str] = None
    tags: str = ""

    @model_validator(mode="before")
    @classmethod
    def _migrate_legacy_env_payload(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        migrated = dict(data)
        if not migrated.get("medium") and migrated.get("env_medium"):
            migrated["medium"] = migrated.get("env_medium")
        if not migrated.get("intensity") and migrated.get("env_intensity"):
            migrated["intensity"] = migrated.get("env_intensity")
        if not migrated.get("atmosphere") and migrated.get("env_atmosphere"):
            migrated["atmosphere"] = migrated.get("env_atmosphere")
        if not migrated.get("location") and migrated.get("env_location"):
            migrated["location"] = migrated.get("env_location")
        if not migrated.get("distance") and migrated.get("env_distance"):
            migrated["distance"] = migrated.get("env_distance")
        if not migrated.get("tags") and migrated.get("env_tags"):
            migrated["tags"] = migrated.get("env_tags")
        return migrated

class VideoPromptDialogueTurn(BaseModel):
    """Ordered dialogue/performance item for a video prompt packet."""

    frame_id: str = ""
    cast_id: str = ""
    speaker_id: str = ""
    speaker_tag: str = ""
    tone_delivery: str = ""
    text: str = ""
    text_coordinate: str = ""

def canonical_edge_id(
    source_id: str,
    edge_type: "EdgeType | str",
    target_id: str,
) -> str:
    """Return the single canonical identifier for an edge."""
    edge_type_value = edge_type.value if isinstance(edge_type, EdgeType) else str(edge_type)
    return f"{source_id}__{edge_type_value}__{target_id}"


class GraphEdge(BaseModel):
    """A typed, weighted edge between two nodes."""

    edge_id: Optional[str] = None           # For targeted correction/replacement
    source_id: str
    target_id: str
    edge_type: EdgeType
    weight: float = 1.0
    evidence: list[str] = Field(default_factory=list)

    # Temporal scope (for edges that change over time)
    start_frame: Optional[str] = None       # When this edge becomes active
    end_frame: Optional[str] = None         # When this edge ends (None = still active)

    # Metadata
    metadata: dict = Field(default_factory=dict)

    provenance: Provenance = Field(default_factory=Provenance)

    # Per-field provenance — sidecar map keyed by dotted field path
    # (e.g. "identity.era", "voice.accent", "associated_cast"). Empty
    # by default; writers stamp via graph.field_provenance.record_field_write
    # / stamp_field_provenance. Reads bypass this and go straight to the
    # field; provenance is metadata for forensics + targeted re-runs.
    field_provenance: dict[str, FieldProvenance] = Field(default_factory=dict)
