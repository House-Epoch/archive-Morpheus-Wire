"""Strict direct graph contracts for the transactional Studio pipeline."""

from __future__ import annotations

import hashlib
import json
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


GRAPH_SCHEMA_VERSION_V5 = 5
CameraRole = Literal[
    "establishing",
    "wide_action",
    "medium_primary",
    "medium_secondary",
    "close_emotion",
    "detail_insert",
]
GateName = Literal["outline", "entity", "references", "script", "timeline", "video"]
GateStatus = Literal["pending", "approved", "revoked"]
DirtyKind = Literal[
    "world",
    "story",
    "entity",
    "scene",
    "beat",
    "act",
    "frame",
    "clip",
    "page",
]


class _Strict(BaseModel):
    # Live Story Atom graphs evolve with fields the worker may not know yet
    # (age_ids, space_kind, authored_camera extras, transient storage pointers).
    # Forbid-mode aborted video_generation after frames completed; ignore keeps
    # pipeline resume tolerant while known fields stay validated.
    model_config = ConfigDict(extra="ignore")


class SourcePoint(_Strict):
    line: int = Field(ge=1)
    column: int = Field(ge=1)
    offset: int = Field(ge=0)


class SourceSpan(_Strict):
    """Half-open span into one normalized source document."""

    document_id: str = Field(min_length=1)
    normalized_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    start: SourcePoint
    end: SourcePoint
    excerpt: str = ""

    @model_validator(mode="after")
    def _ordered(self) -> "SourceSpan":
        if self.end.offset < self.start.offset:
            raise ValueError("source span end must not precede start")
        return self


class SourceDocumentRef(_Strict):
    document_id: str = Field(min_length=1)
    name: str = ""
    original_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    normalized_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    normalized_path: str = ""


class ApprovalGate(_Strict):
    name: GateName
    status: GateStatus = "pending"
    revision: int = Field(default=1, ge=1)
    approved_by: str = ""
    approved_at: str = ""
    evidence_hash: str = ""


def _default_gates() -> list[ApprovalGate]:
    return [
        ApprovalGate(name=name)
        for name in ("outline", "entity", "references", "script", "timeline", "video")
    ]


class ProjectNode(_Strict):
    project_id: str = Field(min_length=1)
    title: str = ""
    pipeline_engine: str = ""
    pipeline_spec_version: str = ""
    scope: Literal["film", "short_story", "comic", "trailer", "music_video"] = "film"
    creativity: Literal["strict", "balanced", "creative"] = "balanced"
    media_style: str = ""
    media_style_prefix: str = ""
    frame_budget: int | Literal["auto"] = "auto"
    aspect_ratio: str = "16:9"
    output_size: str = "landscape_16_9"
    derived_from: str = ""
    trailer_mode: str = ""
    trailer_narrator_voice: str = ""
    audio_track: str = ""
    current_gate: GateName = "outline"
    spatial_registry_hash: str = ""
    prompt_stack_hash: str = ""
    gates: list[ApprovalGate] = Field(default_factory=_default_gates)


class StoryNode(_Strict):
    story_id: str = "story"
    synopsis: str = ""
    key_events: list[str] = Field(default_factory=list)
    possible_narratives: list[str] = Field(default_factory=list)
    narratives: list["NarrativeNode"] = Field(default_factory=list)
    source_spans: list[SourceSpan] = Field(default_factory=list)


class EventNode(_Strict):
    """Story-authored event; scenes reference this node and never re-author it."""

    event_id: str = Field(pattern=r"^evt_[a-z0-9_]+$")
    ordinal: int = Field(ge=1)
    summary: str = ""
    source_spans: list[SourceSpan] = Field(default_factory=list)


class NarrativeNode(_Strict):
    narrative_id: str = Field(pattern=r"^nar_[a-z0-9_]+$")
    # Human title/name for Studio outline cards. Older graphs may only have
    # description (sometimes historically "Title: synopsis"); outline projection
    # still recovers a header when title is empty.
    title: str = ""
    description: str = ""
    event_ids: list[str] = Field(default_factory=list)


class WorldPrinciple(_Strict):
    principle_id: str = Field(min_length=1)
    description: str = ""


class WorldNode(_Strict):
    world_id: str = "world"
    era: str = ""
    advancements: str = ""
    description: str = ""
    principles: list[WorldPrinciple] = Field(default_factory=list)
    species_records: list[dict[str, Any]] = Field(default_factory=list)
    source_spans: list[SourceSpan] = Field(default_factory=list)


class EntityState(_Strict):
    state_id: str = Field(min_length=1)
    # When nested under CastAgeNode, age_id is the parent age's source_age_id
    # (Story Atom ages[].id). Empty for props / legacy flat states.
    age_id: str = ""
    label: str = ""
    description: str = ""
    trigger: str = ""
    wardrobe: dict[str, str] = Field(default_factory=dict)
    appearance_delta: str = ""
    reference_artifact_ids: list[str] = Field(default_factory=list)
    # User-supplied state media is an identity lock and must not be replaced
    # by a forced generated render.
    user_uploaded_reference: bool = False


class CastAgeNode(_Strict):
    """First-class cast age: edged from cast, owns wardrobe/physiology states.

    Graph identity: ``age_id`` is globally unique (``age_<cast>_<source>``).
    Story Atom / frame bindings use ``source_age_id`` (e.g. ``age_1``).
    """

    age_id: str = Field(min_length=1)
    cast_id: str = Field(min_length=1)
    source_age_id: str = ""
    label: str = ""
    years: str = ""
    physiological: dict[str, str] = Field(default_factory=dict)
    states: list[EntityState] = Field(default_factory=list)
    reference_artifact_ids: list[str] = Field(default_factory=list)
    source_spans: list[SourceSpan] = Field(default_factory=list)


class CastNode(_Strict):
    """Cast identity only: name, role, tier, species, genotype/phenotype.

    Ages are first-class ``CastAgeNode`` rows edged via ``cast_id``. For
    compatibility, ``states`` may still mirror a flat denormalized list
    (age_id + state_id) so older render/UI paths keep working.

    Tier:
    * ``key`` — named principals (default)
    * ``extra`` — named walk-ons; same reference path as key cast
    * ``crowd`` — group plate only (single 1:1 image of the group, no per-member ages)
    """

    cast_id: str = Field(min_length=1)
    name: str = ""
    # Story function (protagonist, extra, crowd plate, …) — Studio cast cards.
    role: str = ""
    # Cast-level identity prose (not a wardrobe state). Separate from phenotype.
    description: str = ""
    tier: Literal["key", "extra", "crowd"] = "key"
    species: str = ""
    # Human summary of primary age (display only); not a node id.
    age: str = ""
    genotype: dict[str, str] = Field(default_factory=dict)
    phenotype: dict[str, str] = Field(default_factory=dict)
    # Denormalized mirror of ages[].states (optional). Prefer graph.ages.
    states: list[EntityState] = Field(default_factory=list)
    age_ids: list[str] = Field(default_factory=list)
    uploaded_base_identity: str = ""
    # Where the rendered base plate is recorded, for every tier. The stamp used
    # to live only in ``states[0].reference_artifact_ids``, which a crowd does
    # not have -- translate strips states and ages from crowds by contract -- so
    # a crowd's plate was written to disk, recorded nowhere, and lost at
    # unlink-after-sync: the card stayed blank and the next reference pass paid
    # to render it again. This field is deliberately render-INERT (nothing
    # synthesizes an age shell or a variant from it, the way a mirror state
    # would through _ages_for_cast), so it can hold the plate without billing
    # anything downstream.
    base_reference_artifact_id: str = ""
    source_spans: list[SourceSpan] = Field(default_factory=list)


class LocationSpatialSpec(_Strict):
    size: str = ""
    structures: list[dict[str, Any]] = Field(default_factory=list)
    navigable_areas: list[str] = Field(default_factory=list)
    grid_artifact_ids: list[str] = Field(default_factory=list)
    build_source: str = ""


class SpatialConstructRef(_Strict):
    construct_id: str = ""
    construct_hash: str = Field(default="", pattern=r"^$|^[a-f0-9]{64}$")
    revision: int = Field(default=1, ge=1)
    canonical_path: str = ""
    status: Literal["pending", "built", "failed", "stale"] = "pending"


class CameraPose(_Strict):
    eye: tuple[float, float, float]
    target: tuple[float, float, float]
    fov_degrees: float = Field(default=50.0, gt=0, lt=180)
    basis: tuple[float, float, float] | None = None


class CameraFrustum(_Strict):
    near: float = Field(default=0.1, gt=0)
    far: float = Field(default=1000.0, gt=0)
    horizontal_fov_degrees: float = Field(default=60.0, gt=0, lt=180)
    vertical_fov_degrees: float = Field(default=40.0, gt=0, lt=180)

    @model_validator(mode="after")
    def _ordered(self) -> "CameraFrustum":
        if self.far <= self.near:
            raise ValueError("camera frustum far plane must exceed near plane")
        return self


class LocationCameraView(_Strict):
    view_id: str = Field(min_length=1)
    location_id: str = Field(min_length=1)
    view_class: Literal["interior", "exterior", "environment"]
    role: str = ""
    camera: CameraPose
    frustum: CameraFrustum = Field(default_factory=CameraFrustum)
    visible_surface_ids: list[str] = Field(default_factory=list)
    asset_path: str = ""
    untagged_asset_path: str = ""
    construct_hash: str = Field(default="", pattern=r"^$|^[a-f0-9]{64}$")
    label: str = ""


class LocationNode(_Strict):
    location_id: str = Field(min_length=1)
    name: str = ""
    description: str = ""
    classification: Literal["named", "implied", "cast_contacted"] = "named"
    implied: bool = False
    spatial: LocationSpatialSpec = Field(default_factory=LocationSpatialSpec)
    spatial_construct: SpatialConstructRef = Field(default_factory=SpatialConstructRef)
    camera_views: list[LocationCameraView] = Field(default_factory=list)
    critical_prop_ids: list[str] = Field(default_factory=list)
    states: list[EntityState] = Field(default_factory=list)
    uploaded_base_identity: str = ""
    source_spans: list[SourceSpan] = Field(default_factory=list)


_SPACE_KIND_SYNONYMS: dict[str, str] = {
    "interior": "interior",
    "indoor": "interior",
    "indoors": "interior",
    "inside": "interior",
    "exterior": "exterior",
    "outdoor": "exterior",
    "outdoors": "exterior",
    "outside": "exterior",
}


def _normalize_space_kind(value: Any) -> str:
    """Coerce an authored/legacy space_kind into the canonical tri-state.

    Story Atom emits interior/exterior, but resume-loaded checkpoints and
    agent-authored enrichment can carry casing, synonyms (indoor/outdoor), or a
    kind the schema does not know. A single off sublocation must never hard-fail
    the whole graph load; unknown kinds fall back to "" and frame mapping
    (media_runtime) treats "" as interior.
    """
    if not isinstance(value, str):
        return ""
    return _SPACE_KIND_SYNONYMS.get(value.strip().lower(), "")


class SubLocationNode(_Strict):
    location_id: str = Field(min_length=1)
    parent_location_id: str = Field(min_length=1)
    name: str = ""
    description: str = ""
    # Story Atom's location enrichment distinguishes interior and exterior
    # sub-location tours. Keep that source distinction on the graph instead
    # of recovering it from prose at render time.
    space_kind: Literal["", "interior", "exterior"] = ""
    anchor: tuple[float, float, float] = (0.0, 0.0, 0.0)
    spatial: LocationSpatialSpec = Field(default_factory=LocationSpatialSpec)
    spatial_construct: SpatialConstructRef = Field(default_factory=SpatialConstructRef)
    landmarks: list[str] = Field(default_factory=list)
    camera_views: list[LocationCameraView] = Field(default_factory=list)
    source_spans: list[SourceSpan] = Field(default_factory=list)

    @field_validator("space_kind", mode="before")
    @classmethod
    def _coerce_space_kind(cls, value: Any) -> str:
        return _normalize_space_kind(value)


class PropNode(_Strict):
    prop_id: str = Field(min_length=1)
    name: str = ""
    appearance: str = ""
    function: str = ""
    states: list[EntityState] = Field(default_factory=list)
    uploaded_base_identity: str = ""
    source_spans: list[SourceSpan] = Field(default_factory=list)


class DialogueLine(_Strict):
    dialogue_id: str = Field(min_length=1)
    speaker_id: str = ""
    # Who the vendor said is speaking, whether or not that resolved to a cast
    # node. Not every speaker is one — a harbour guard, a radio, a voice in the
    # crowd — and with only `speaker_id` to read, every surface downstream had
    # to invent something for those lines: the comic page prompt labelled them
    # "voice", the script tab "UNKNOWN". The name is what the author wrote.
    speaker_name: str = ""
    text: str = ""
    delivery: str = ""
    source_span: SourceSpan | None = None


class SceneEvent(_Strict):
    event_id: str = Field(min_length=1)
    summary: str = ""
    source_spans: list[SourceSpan] = Field(default_factory=list)


class SceneNode(_Strict):
    scene_id: str = Field(min_length=1)
    ordinal: int = Field(ge=1)
    number: int | None = Field(default=None, ge=1)
    title: str = ""
    summary: str = ""
    start: str = ""
    event_ids: list[str] = Field(default_factory=list)
    events: list[SceneEvent] = Field(default_factory=list)
    end: str = ""
    end_fulfillment: str = ""
    cast_ids: list[str] = Field(default_factory=list)
    location_ids: list[str] = Field(default_factory=list)
    sublocation_ids: list[str] = Field(default_factory=list)
    prop_ids: list[str] = Field(default_factory=list)
    dialogue_ids: list[str] = Field(default_factory=list)
    narrative_id: str = ""
    sound: dict[str, Any] = Field(default_factory=dict)
    source_spans: list[SourceSpan] = Field(default_factory=list)


class SpatialPosition(_Strict):
    entity_id: str = Field(min_length=1)
    x: float = 0
    y: float = 0
    z: float = 0
    facing_degrees: float = Field(default=0, ge=0, lt=360)


class PerformanceNote(_Strict):
    cast_id: str = Field(min_length=1)
    note: str = Field(min_length=1)


class EntityStateBinding(_Strict):
    entity_id: str = Field(min_length=1)
    state_id: str = Field(min_length=1)
    # Optional age pin for cast_age_state pointers (Story Atom northstar).
    age_id: str = ""
    base_reset: bool = False


class BeatSensitivity(_Strict):
    field_path: str = Field(min_length=1)
    note: str = Field(min_length=1)
    severity: Literal["low", "medium", "high"] = "medium"


class ActRef(_Strict):
    timestamp: float = Field(default=0.0, ge=0)
    lines: list[str] = Field(default_factory=list)
    source: str = ""
    source_hash: str = Field(default="", pattern=r"^$|^[a-f0-9]{64}$")
    act_hash: str = Field(default="", pattern=r"^$|^[a-f0-9]{64}$")
    construct_hash: str = Field(default="", pattern=r"^$|^[a-f0-9]{64}$")
    world_hash: str = Field(default="", pattern=r"^$|^[a-f0-9]{64}$")
    world_version: int = Field(default=1, ge=1)
    status: Literal["pending", "compiled", "failed", "stale"] = "pending"


class TimelineFrameSelection(_Strict):
    frame_id: str = Field(min_length=1)
    duration_seconds: float = Field(default=5.0, ge=1.0, le=15.0)
    trim_start_seconds: float = Field(default=0.0, ge=0)
    trim_end_seconds: float = Field(default=0.0, ge=0)


class ClipExtensionState(_Strict):
    required: bool = False
    count: int = Field(default=0, ge=0, le=6)
    total_seconds: float = Field(default=0.0, ge=0, le=31)
    paths: list[str] = Field(default_factory=list)
    prompts: list[str] = Field(default_factory=list)


class BeatClip(_Strict):
    asset_ref: str = ""
    status: Literal["pending", "rendering", "complete", "failed", "stale"] = "pending"
    whisper_report: dict[str, Any] = Field(default_factory=dict)
    extension: ClipExtensionState = Field(default_factory=ClipExtensionState)
    transition_refs: list[str] = Field(default_factory=list)


class TimelineSlot(_Strict):
    frames: list[TimelineFrameSelection] = Field(default_factory=list)
    frame_ids: list[str] = Field(default_factory=list)
    gap_after_seconds: float = Field(default=0.0, ge=0)
    transition: str = "hard_cut"
    clip_id: str = ""


class BeatNode(_Strict):
    beat_id: str = Field(min_length=1)
    scene_id: str = Field(min_length=1)
    ordinal: int = Field(ge=1)
    location_id: str = ""
    sublocation_id: str = ""
    time_of_day: Literal["dawn", "day", "dusk", "night"] = "day"
    # The beat's register, rendered to prose by
    # pipeline.storyatom.translate._atmosphere_text. Story Atom authors this as
    # an overlay of named channels (life, mood, light, weather, sound) on the
    # scene register; `life` is the living-world detail this field used to hold
    # on its own. Frames inherit it when they carry no resolved register.
    atmosphere: str = ""
    initial_action: str = ""
    resolving_action: str = ""
    performance: list[PerformanceNote] = Field(default_factory=list)
    duration_target: float = Field(default=5.0, gt=0)
    narration: str = ""
    dialogue_ids: list[str] = Field(default_factory=list)
    entity_positions: list[SpatialPosition] = Field(default_factory=list)
    cast_states: list[EntityStateBinding] = Field(default_factory=list)
    prop_states: list[EntityStateBinding] = Field(default_factory=list)
    sensitivities: list[BeatSensitivity] = Field(default_factory=list)
    sensitivity_ledger: list[dict[str, Any]] = Field(default_factory=list)
    act: ActRef = Field(default_factory=ActRef)
    timeline_slot: TimelineSlot = Field(default_factory=TimelineSlot)
    clip: BeatClip = Field(default_factory=BeatClip)
    source_spans: list[SourceSpan] = Field(default_factory=list)


class CameraIntent(_Strict):
    role: CameraRole
    shot_scale: str = ""
    elevation: str = "eye"
    azimuth_degrees: float = Field(default=0, ge=0, lt=360)
    target_entity_ids: list[str] = Field(default_factory=list)
    framing_notes: str = ""


class ActFrameRef(_Strict):
    world_version: int = Field(default=1, ge=1)
    construct_hash: str = Field(default="", pattern=r"^$|^[a-f0-9]{64}$")
    intent_hash: str = Field(default="", pattern=r"^$|^[a-f0-9]{64}$")
    solve_hash: str = Field(default="", pattern=r"^$|^[a-f0-9]{64}$")
    act_hash: str = Field(default="", pattern=r"^$|^[a-f0-9]{64}$")
    artifact_id: str = ""
    content_hash: str = Field(default="", pattern=r"^$|^[a-f0-9]{64}$")
    clean_pov_artifact_id: str = ""
    clean_pov_hash: str = Field(default="", pattern=r"^$|^[a-f0-9]{64}$")
    review_pov_artifact_id: str = ""
    review_pov_hash: str = Field(default="", pattern=r"^$|^[a-f0-9]{64}$")
    plan_artifact_id: str = ""
    plan_hash: str = Field(default="", pattern=r"^$|^[a-f0-9]{64}$")
    camera: CameraPose | None = None
    frustum: CameraFrustum = Field(default_factory=CameraFrustum)
    validation: dict[str, Any] = Field(default_factory=dict)
    status: Literal["pending", "validated", "failed", "stale"] = "pending"


class FrameAnnotation(_Strict):
    entity_id: str = Field(min_length=1)
    text: str = Field(min_length=1)
    screen_x: float = Field(ge=0, le=1)
    screen_y: float = Field(ge=0, le=1)
    leader_line: bool = False


class FrameAuthoredCamera(_Strict):
    """Story Atom free-text camera (not the six-role mechanical ensemble)."""

    angle: str = ""
    focus: str = ""
    focal_length: str = ""
    # First-class SA edge: camera_facing_direction → one of six sublocation views.
    facing_direction: str = ""  # northwest|north|northeast|southeast|south|southwest
    facing_view: str = ""  # north_view | ...
    facing_description: str = ""


class FrameCastBlocking(_Strict):
    """Per-cast blocking from Story Atom visible.cast_age_state / entities_visible."""

    cast_id: str = Field(min_length=1)
    age_id: str = ""
    state_id: str = ""
    action: str = ""
    ground_depth: str = ""
    facing: str = ""
    pose: str = ""
    appearance_note: str = ""
    interaction_with: dict[str, Any] = Field(default_factory=dict)


class FramePropBlocking(_Strict):
    """Per-prop visibility from Story Atom visible.prop_state / props_visible."""

    prop_id: str = Field(min_length=1)
    state_id: str = ""
    note: str = ""


class MediaRevision(_Strict):
    revision: int = Field(ge=1)
    asset_path: str = Field(min_length=1)
    content_hash: str = Field(pattern=r"^[a-f0-9]{64}$")


class FrameNode(_Strict):
    frame_id: str = Field(min_length=1)
    beat_id: str = Field(min_length=1)
    scene_id: str = Field(min_length=1)
    # Story Atom owns frame cardinality and authored order. These fields remain
    # optional compatibility metadata for older native graphs; the creation
    # pipeline must not synthesize camera slots from them when Story Atom
    # authored the frame (use authored_camera + one image per SA event).
    camera_ordinal: Annotated[int | None, Field(default=None, ge=1)] = None
    camera: CameraIntent | None = None
    source_frame_id: str = ""
    source_event_id: str = ""
    source_ordinal: Annotated[int | None, Field(default=None, ge=1)] = None
    previous_frame_id: str = ""
    location_id: str = ""
    sublocation_id: str = ""
    visible_entity_ids: list[str] = Field(default_factory=list)
    bound_states: list[EntityStateBinding] = Field(default_factory=list)
    # The lines this frame speaks. Story Atom places every spoken line on the
    # moment that speaks it — a comic panel, a cut's shot — and builds the beat
    # rollup from those. A beat says what was said; only the frame says which
    # picture says it, and without that the renderer guesses the first one.
    dialogue_ids: list[str] = Field(default_factory=list)
    # Story Atom phase-6 structured shot detail (single frame per event).
    authored_camera: FrameAuthoredCamera = Field(default_factory=FrameAuthoredCamera)
    cast_blocking: list[FrameCastBlocking] = Field(default_factory=list)
    prop_blocking: list[FramePropBlocking] = Field(default_factory=list)
    time_of_day_note: str = ""
    # The shot's register, rendered to prose by
    # pipeline.storyatom.translate._atmosphere_text. Story Atom resolves the
    # world -> scene -> beat cascade onto the frame, so this is the full
    # register rather than an overlay. Included in the Replicate frame prompt
    # slice next to time of day.
    atmosphere: str = ""
    annotations: list[FrameAnnotation] = Field(default_factory=list)
    selected_location_view_ids: list[str] = Field(default_factory=list, max_length=4)
    act_frame: ActFrameRef = Field(default_factory=ActFrameRef)
    act_frame_hash: str = Field(default="", pattern=r"^$|^[a-f0-9]{64}$")
    reference_artifact_ids: list[str] = Field(default_factory=list)
    image_prompt: str = ""
    # Story Atom blocking ``position.reuse``: piggyback the last known moment
    # when ≥75% of the visible picture still holds. Empty means a fresh shot.
    reuse_of_frame_id: str = ""
    reuse_same: int = 0
    reuse_difference: str = ""
    # Wave-8 package leaves for this picture, carried verbatim.
    #
    # `image_` already lands on image_prompt above. These two are the other
    # halves of the same package and had nowhere to live, so the sound bed
    # Story Atom wrote per picture -- ambience, effects, who speaks -- and the
    # per-picture motion block were dropped at translate.
    #
    # sound_prompt is not yet spent by any handler (MW has no sound lane); it
    # is mapped so the lane reads the package rather than re-authoring when it
    # arrives. motion_prompt is SA machine grammar and is NOT the as-sent clip
    # prompt -- the clip path assembles timed prose from the wave-9 brief (see
    # VideoClipNode.video_prompt) -- it is the per-picture source for it.
    sound_prompt: str = ""
    sound_ambience: str = ""
    motion_prompt: str = ""
    previs_artifact_id: str = ""
    image_artifact_id: str = ""
    revision_history: list[MediaRevision] = Field(default_factory=list, max_length=3)


class VideoClipSegment(_Strict):
    """One timed beat inside a Grok clip (usually one Story Atom frame).

    Wall-clock is relative to the clip start (0.00), not the whole film.
    Dialogue is the spoken line for this window (lip-sync / native audio).
    """

    frame_id: str = Field(min_length=1)
    t_start: float = Field(default=0.0, ge=0)
    t_end: float = Field(default=0.0, ge=0)
    duration_seconds: float = Field(default=0.0, ge=0)
    # Motion / camera / staging prose for this window (no leading time stamp).
    motion_prompt: str = ""
    # Spoken line(s) occurring in this window; empty when silent.
    dialogue_text: str = ""
    dialogue_ids: list[str] = Field(default_factory=list)
    # Frame-level cast_age_state pointers used for this segment's identity.
    cast_states: list[EntityStateBinding] = Field(default_factory=list)
    location_id: str = ""
    sublocation_id: str = ""


class VideoClipNode(_Strict):
    """One Grok Imagine **1.5** generation unit (1–10s).

    This is the MW ship unit — not a scene-long SA brief. Continuous frames
    whose durations sum to ≤ ``MAX`` (10s) pack into one node with ordered
    ``segments``; the render path sends ``video_prompt`` (timed prose) plus
    ``reference_artifact_ids`` (cast states + location tagged by this clip).

    Duration: explicit ``duration_seconds``, or derived as sum(segment.duration)
    / last segment t_end. Grok R2V clamps to 1–10s at the handler.
    """

    clip_id: str = Field(min_length=1)
    beat_id: str = ""
    scene_id: str = ""
    hero_frame_id: str = Field(min_length=1)
    # Multi-frame range (continuous pack); hero is first / primary still.
    frame_ids: list[str] = Field(default_factory=list)
    segments: list[VideoClipSegment] = Field(default_factory=list)
    # Total clip length for the provider (≤ 10 for Grok Imagine 1.5).
    duration_seconds: float = Field(default=0.0, ge=0, le=10)
    # True when more than one frame was continuous-packed into this clip.
    continuous_pack: bool = False
    # Self-tagged pack for this clip only (cast state plates + location/subloc).
    reference_artifact_ids: list[str] = Field(default_factory=list)
    cast_states: list[EntityStateBinding] = Field(default_factory=list)
    location_id: str = ""
    sublocation_id: str = ""
    # As-sent timed prose: ``0.00–2.00s: … Dialogue: "…"`` per segment.
    video_prompt: str = ""
    # Optional raw SA wave-9 brief (machine grammar) for audit — not sent as-is.
    source_sa_video_prompt: str = ""
    video_artifact_id: str = ""
    content_hash: str = Field(default="", pattern=r"^$|^[a-f0-9]{64}$")
    status: Literal["pending", "rendering", "complete", "failed", "stale"] = "pending"


class GridTileArtifact(_Strict):
    index: Annotated[int, Field(ge=0, le=7)]
    role: Literal["authored", "alternate"]
    frame_id: str = ""
    artifact_id: str = Field(min_length=1)
    content_hash: str = Field(pattern=r"^[a-f0-9]{64}$")


class FrameGridArtifact(_Strict):
    beat_id: str = Field(min_length=1)
    grid_artifact_id: str = Field(min_length=1)
    grid_content_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    index_artifact_id: str = Field(min_length=1)
    tiles: list[GridTileArtifact] = Field(default_factory=list, min_length=8, max_length=8)
    provider_request_count: Literal[1] = 1


class ExportNode(_Strict):
    export_id: str = Field(min_length=1)
    # Widening this Literal is hash-safe: old graphs serialized "film"/"trailer"
    # values unchanged, so load -> stamp_content_hash still reproduces their
    # stored content_hash (proven in tests/test_comic_output_forms.py).
    scope: Literal["film", "short_story", "trailer", "comic"]
    ordered_clip_ids: list[str] = Field(default_factory=list)
    artifact_id: str = ""
    content_hash: str = Field(default="", pattern=r"^$|^[a-f0-9]{64}$")
    size_bytes: int = Field(default=0, ge=0)
    duration_seconds: float = Field(default=0.0, ge=0)
    video_codec: str = ""
    audio_codec: str = ""
    resolution: str = ""
    status: Literal["pending", "rendering", "complete", "failed", "stale"] = "pending"
    error: str = ""


class PageNode(_Strict):
    page_id: str = Field(min_length=1)
    scene_id: str = ""
    number: int = Field(default=1, ge=1)
    beat_ids: list[str] = Field(default_factory=list)
    frame_ids: list[str] = Field(default_factory=list)
    media_artifact_id: str = ""
    dialogue_map: list[dict[str, Any]] = Field(default_factory=list)
    onomatopoeia_cues: list[str] = Field(default_factory=list)
    render_status: Literal["pending", "rendering", "complete", "failed", "stale"] = "pending"


class SpatialWorldNode(_Strict):
    world_version: int = Field(default=1, ge=1)
    world_hash: str = Field(default="", pattern=r"^$|^[a-f0-9]{64}$")
    registry_hash: str = Field(default="", pattern=r"^$|^[a-f0-9]{64}$")
    construct_hashes: dict[str, str] = Field(default_factory=dict)
    construct_ref_map: dict[str, SpatialConstructRef] = Field(default_factory=dict)
    canonical_serialization_path: str = ""
    status: Literal["pending", "built", "failed", "stale"] = "pending"


class DirtyRecord(_Strict):
    kind: DirtyKind
    target_id: str = Field(min_length=1)
    reason: str = Field(min_length=1)
    source_id: str = ""


class InjectRecord(_Strict):
    """A Morpheus edit applied over the authored graph, never into it.

    Story Atom is a vendored process and owns the authored nodes. Morpheus
    edits its OUTPUT by injection: the authored value stays, the inject states
    what to use instead, and readers resolve the two. That boundary is why an
    agent edit survives a phase re-run instead of being overwritten by it.

    Stored here rather than in a side file for the same reason ``dirty`` is:
    the project directory is a hydrated cache rebuilt from asset rows, so
    anything outside the graph artifact is not guaranteed to come back. Living
    in the graph makes an inject persist, validate, and travel with the file.

    ``fields`` is validated against the target node's model at creation, so an
    inject can never carry a field the schema has no home for — an unwritable
    edit fails when it is made, not silently on read.
    """

    inject_id: str = Field(min_length=1)
    kind: DirtyKind
    target_id: str = Field(min_length=1)
    fields: dict[str, Any] = Field(default_factory=dict)
    reason: str = ""
    actor: str = ""
    created_at: str = ""
    # withdrawn keeps the record while turning it off, so an edit can be undone
    # without erasing the evidence that it was ever made.
    status: Literal["active", "withdrawn"] = "active"
    # "kind:id" -> media this inject produced, beside the authored media.
    media: dict[str, str] = Field(default_factory=dict)


class NarrativeGraphV5(_Strict):
    """Direct typed graph; authored facts never contain generated media blobs."""

    schema_version: Literal[5] = GRAPH_SCHEMA_VERSION_V5
    revision: int = Field(default=1, ge=1)
    content_hash: str = ""
    authoring_hash: str = Field(default="", pattern=r"^$|^[a-f0-9]{64}$")
    project: ProjectNode
    sources: list[SourceDocumentRef] = Field(default_factory=list)
    story: StoryNode = Field(default_factory=StoryNode)
    events: list[EventNode] = Field(default_factory=list)
    world: WorldNode = Field(default_factory=WorldNode)
    spatial_world: SpatialWorldNode = Field(default_factory=SpatialWorldNode)
    cast: list[CastNode] = Field(default_factory=list)
    # First-class ages edged from cast (cast_id → age_id); each age owns states.
    ages: list[CastAgeNode] = Field(default_factory=list)
    locations: list[LocationNode] = Field(default_factory=list)
    sublocations: list[SubLocationNode] = Field(default_factory=list)
    props: list[PropNode] = Field(default_factory=list)
    dialogue: list[DialogueLine] = Field(default_factory=list)
    scenes: list[SceneNode] = Field(default_factory=list)
    beats: list[BeatNode] = Field(default_factory=list)
    frames: list[FrameNode] = Field(default_factory=list)
    video_clips: list[VideoClipNode] = Field(default_factory=list)
    frame_grids: list[FrameGridArtifact] = Field(default_factory=list)
    exports: list[ExportNode] = Field(default_factory=list)
    pages: list[PageNode] = Field(default_factory=list)
    dirty: list[DirtyRecord] = Field(default_factory=list)
    injects: list[InjectRecord] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_graph(self) -> "NarrativeGraphV5":
        groups = {
            "source": [item.document_id for item in self.sources],
            "event": [item.event_id for item in self.events],
            "cast": [item.cast_id for item in self.cast],
            "age": [item.age_id for item in self.ages],
            "location": [item.location_id for item in self.locations],
            "sublocation": [item.location_id for item in self.sublocations],
            "prop": [item.prop_id for item in self.props],
            "dialogue": [item.dialogue_id for item in self.dialogue],
            "scene": [item.scene_id for item in self.scenes],
            "beat": [item.beat_id for item in self.beats],
            "frame": [item.frame_id for item in self.frames],
            "clip": [item.clip_id for item in self.video_clips],
            "export": [item.export_id for item in self.exports],
            "page": [item.page_id for item in self.pages],
        }
        for label, values in groups.items():
            if len(values) != len(set(values)):
                raise ValueError(f"duplicate {label} id")

        cast_ids = set(groups["cast"])
        age_ids = set(groups["age"])
        location_ids = set(groups["location"])
        sublocation_ids = set(groups["sublocation"])
        prop_ids = set(groups["prop"])
        dialogue_ids = set(groups["dialogue"])
        event_ids = set(groups["event"])
        scene_ids = set(groups["scene"])
        beat_ids = set(groups["beat"])
        frame_ids = set(groups["frame"])
        entity_ids = cast_ids | prop_ids | location_ids | sublocation_ids
        for age in self.ages:
            if age.cast_id not in cast_ids:
                raise ValueError(
                    f"age {age.age_id} references unknown cast {age.cast_id}"
                )
        for cast in self.cast:
            _require_subset(cast.age_ids, age_ids, f"cast {cast.cast_id} ages")
        gate_names = [gate.name for gate in self.project.gates]
        if len(gate_names) != len(set(gate_names)):
            raise ValueError("project approval gates must be unique")
        if set(gate_names) != {
            "outline",
            "entity",
            "references",
            "script",
            "timeline",
            "video",
        }:
            raise ValueError("project must carry the six canonical approval gates")
        for narrative in self.story.narratives:
            _require_subset(narrative.event_ids, event_ids, f"narrative {narrative.narrative_id} events")
        for location in self.locations:
            _require_subset(location.critical_prop_ids, prop_ids, f"location {location.location_id} props")
            if any(view.location_id != location.location_id for view in location.camera_views):
                raise ValueError(f"location {location.location_id} owns a foreign camera view")
        for sublocation in self.sublocations:
            if sublocation.parent_location_id not in location_ids:
                raise ValueError(
                    f"sublocation {sublocation.location_id} references unknown parent "
                    f"{sublocation.parent_location_id}"
                )
        for scene in self.scenes:
            _require_subset(scene.event_ids, event_ids, f"scene {scene.scene_id} events")
            _require_subset(scene.cast_ids, cast_ids, f"scene {scene.scene_id} cast")
            _require_subset(scene.location_ids, location_ids, f"scene {scene.scene_id} locations")
            _require_subset(
                scene.sublocation_ids,
                sublocation_ids,
                f"scene {scene.scene_id} sublocations",
            )
            _require_subset(scene.prop_ids, prop_ids, f"scene {scene.scene_id} props")
            _require_subset(scene.dialogue_ids, dialogue_ids, f"scene {scene.scene_id} dialogue")
        for beat in self.beats:
            if beat.scene_id not in scene_ids:
                raise ValueError(f"beat {beat.beat_id} references unknown scene {beat.scene_id}")
            if beat.location_id and beat.location_id not in location_ids:
                raise ValueError(f"beat {beat.beat_id} references unknown location {beat.location_id}")
            if beat.sublocation_id and beat.sublocation_id not in sublocation_ids:
                raise ValueError(
                    f"beat {beat.beat_id} references unknown sublocation {beat.sublocation_id}"
                )
            _require_subset(beat.dialogue_ids, dialogue_ids, f"beat {beat.beat_id} dialogue")
            _require_subset(
                [item.entity_id for item in beat.cast_states],
                cast_ids,
                f"beat {beat.beat_id} cast states",
            )
            _require_subset(
                [item.entity_id for item in beat.prop_states],
                prop_ids,
                f"beat {beat.beat_id} prop states",
            )
        frames_by_beat: dict[str, list[FrameNode]] = {}
        for frame in self.frames:
            if frame.beat_id not in beat_ids:
                raise ValueError(f"frame {frame.frame_id} references unknown beat {frame.beat_id}")
            if frame.scene_id not in scene_ids:
                raise ValueError(f"frame {frame.frame_id} references unknown scene {frame.scene_id}")
            _require_subset(frame.dialogue_ids, dialogue_ids, f"frame {frame.frame_id} dialogue")
            frames_by_beat.setdefault(frame.beat_id, []).append(frame)
        # Frame cardinality is authored by Story Atom. A beat may have zero
        # frames during script review, or any number after phase 6; neither
        # state implies a camera plan.
        for beat in self.beats:
            selected = [item.frame_id for item in beat.timeline_slot.frames]
            selected.extend(beat.timeline_slot.frame_ids)
            if selected:
                allowed = {frame.frame_id for frame in frames_by_beat.get(beat.beat_id, [])}
                _require_subset(selected, allowed, f"beat {beat.beat_id} timeline frames")
        for clip in self.video_clips:
            if clip.beat_id not in beat_ids or clip.hero_frame_id not in frame_ids:
                raise ValueError(f"clip {clip.clip_id} has an invalid beat or hero frame")
            if not any(
                frame.frame_id == clip.hero_frame_id
                for frame in frames_by_beat.get(clip.beat_id, [])
            ):
                raise ValueError(
                    f"clip {clip.clip_id} hero frame does not belong to beat {clip.beat_id}"
                )
            range_ids = list(clip.frame_ids or [])
            if range_ids:
                _require_subset(
                    range_ids,
                    frame_ids,
                    f"clip {clip.clip_id} frame range",
                )
                if clip.hero_frame_id not in range_ids:
                    raise ValueError(
                        f"clip {clip.clip_id} hero frame must be a member of frame_ids"
                    )
        for page in self.pages:
            if page.scene_id and page.scene_id not in scene_ids:
                raise ValueError(f"page {page.page_id} references unknown scene {page.scene_id}")
            _require_subset(page.beat_ids, beat_ids, f"page {page.page_id} beats")
            _require_subset(page.frame_ids, frame_ids, f"page {page.page_id} frames")
        for grid in self.frame_grids:
            if grid.beat_id not in beat_ids:
                raise ValueError(f"frame grid references unknown beat {grid.beat_id}")
            _require_subset(
                [item.frame_id for item in grid.tiles if item.frame_id],
                frame_ids,
                f"frame grid {grid.beat_id} frames",
            )
        for export in self.exports:
            _require_subset(export.ordered_clip_ids, set(groups["clip"]), f"export {export.export_id} clips")
        _require_subset(self.story.key_events, event_ids, "story events")
        for frame in self.frames:
            _require_subset(frame.visible_entity_ids, entity_ids, f"frame {frame.frame_id} entities")
        known_constructs = set(location_ids) | set(sublocation_ids)
        _require_subset(
            list(self.spatial_world.construct_ref_map),
            known_constructs,
            "spatial world construct refs",
        )
        return self


def _require_subset(values: list[str], allowed: set[str], label: str) -> None:
    missing = sorted(set(values) - allowed)
    if missing:
        raise ValueError(f"{label} references unknown ids: {', '.join(missing)}")


def content_hash_payload(payload: dict[str, Any]) -> str:
    data = dict(payload)
    data.pop("content_hash", None)
    encoded = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def stamp_content_hash(graph: NarrativeGraphV5) -> NarrativeGraphV5:
    payload = graph.model_dump(mode="json")
    authored = json.loads(json.dumps(payload))
    authored.pop("content_hash", None)
    authored.pop("authoring_hash", None)
    authored.pop("frame_grids", None)
    authored.pop("exports", None)
    # Injects are Morpheus's overrides ON the authored output, not part of what
    # Story Atom authored. They must not move the authoring hash: spend.py
    # keys approved spend plans on it, so an agent edit would silently
    # invalidate an authorization the user already gave and the next render
    # would demand re-approval for work they had already paid to approve.
    authored.pop("injects", None)
    # The crowd base plate is a rendered artifact that lands on the cast node
    # because a crowd has no states to hold it. It is generated media, not
    # authored fact, so it must not move the authoring hash -- spend.py keys
    # approved plans on that hash, and `cast` is an input to every paid stage,
    # so leaving it in makes a reference render invalidate the frames and clips
    # authorizations the user already gave.
    for cast_member in authored.get("cast") or []:
        cast_member.pop("base_reference_artifact_id", None)
    for frame in authored.get("frames") or []:
        for key in (
            "act_frame", "act_frame_hash", "reference_artifact_ids",
            "previs_artifact_id", "image_artifact_id", "revision_history",
            # Carried wave-8 package leaves. No handler spends them: MW has no
            # sound lane, and the clip path assembles timed prose from the
            # wave-9 brief rather than sending SA's machine grammar. Folding
            # them into the authoring hash would re-hash every graph already on
            # disk and demand re-approval of spend the user already authorized,
            # for output that cannot change. image_prompt stays IN the hash --
            # it IS what gets rendered.
            "sound_prompt", "sound_ambience", "motion_prompt",
        ):
            frame.pop(key, None)
    for clip in authored.get("video_clips") or []:
        clip.pop("video_artifact_id", None)
        clip.pop("content_hash", None)
        clip.pop("status", None)
    authoring_hash = content_hash_payload(authored)
    stamped = graph.model_copy(update={"authoring_hash": authoring_hash})
    digest = content_hash_payload(stamped.model_dump(mode="json"))
    return stamped.model_copy(update={"content_hash": digest})


__all__ = [
    "GRAPH_SCHEMA_VERSION_V5",
    "BeatNode",
    "BeatSensitivity",
    "BeatClip",
    "ClipExtensionState",
    "ActRef",
    "ActFrameRef",
    "ApprovalGate",
    "CameraIntent",
    "CameraRole",
    "CastNode",
    "DialogueLine",
    "EntityState",
    "EntityStateBinding",
    "EventNode",
    "FrameAnnotation",
    "FrameGridArtifact",
    "FrameNode",
    "GridTileArtifact",
    "LocationNode",
    "LocationCameraView",
    "NarrativeGraphV5",
    "NarrativeNode",
    "PageNode",
    "ExportNode",
    "PerformanceNote",
    "ProjectNode",
    "PropNode",
    "SceneEvent",
    "SceneNode",
    "SourceDocumentRef",
    "SourcePoint",
    "SourceSpan",
    "SpatialPosition",
    "SpatialConstructRef",
    "SpatialWorldNode",
    "StoryNode",
    "SubLocationNode",
    "TimelineFrameSelection",
    "TimelineSlot",
    "VideoClipSegment",
    "VideoClipNode",
    "WorldNode",
    "content_hash_payload",
    "stamp_content_hash",
]

