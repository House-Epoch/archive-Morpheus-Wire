"""
Morpheus Wire Narrative Graph — Schema Definition
=================================================

The active Stage 1 contract is the simplified manifest graph plus PromptNodes.
PromptNodes are the handoff surface for image, storyboard, and video prompts.
Older classes remain import-compatible while the pipeline migrates, but removed
legacy fields are marked excluded so fresh graph JSON is driven by the
canonical manifest fields.

Organized by node domain. Each model is a graph node type.
Edges are defined separately with typed source/target constraints.

This schema is the union of:
  - Manifest Agent language (/// nodes, //: embedded nodes, /: fields, :: tags)
  - PromptNode packets for cast, location, prop, beat, and frame prompting

Design decisions:
  - Stage 1 writes every schema-bearing field directly into one manifest.
  - //: embedded nodes belong to the last full /// node.
  - Frame dialogue is stored directly on FrameNode.dialogue.
  - PromptNodes copy only the canonical fields needed by downstream prompts.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal, Optional
from pydantic import BaseModel, Field, field_validator, model_validator

# Per-field provenance — sidecar map keyed by dotted field path. See
# graph/field_provenance.py for the writer-side helper. Imported here
# so node classes below can declare a `field_provenance` slot of the
# right type without paying the helper-module import cost up-front.
from graph.field_provenance import FieldProvenance


GRAPH_SCHEMA_VERSION = 3


# ═══════════════════════════════════════════════════════════════════════════════
# ENUMS — Controlled vocabularies
# ═══════════════════════════════════════════════════════════════════════════════


class EntityType(str, Enum):
    CAST = "cast"
    LOCATION = "location"
    PROP = "prop"


class NarrativeRole(str, Enum):
    PROTAGONIST = "protagonist"
    ANTAGONIST = "antagonist"
    MENTOR = "mentor"
    ALLY = "ally"
    CATALYST = "catalyst"
    SUPPORTING = "supporting"
    BACKGROUND = "background"


class CastFrameRole(str, Enum):
    """How a cast member participates in a specific frame."""
    SUBJECT = "subject"          # Camera's focus, grammatical agent
    OBJECT = "object"            # Action directed at them
    BACKGROUND = "background"    # Visible but not focal
    PARTIAL = "partial"          # Partially visible (OTS back of head, hand)
    REFERENCED = "referenced"    # Mentioned in dialogue but not physically present


class PropFrameRole(str, Enum):
    """How a prop participates in a specific frame."""
    ACTIVE_HELD = "active_held"      # Character gripping/using it
    ACTIVE_FOCAL = "active_focal"    # F11 — the frame is about this object
    PASSIVE_PRESENT = "passive_present"  # Visible but not interacted with
    TRANSFERRED = "transferred"      # Changes hands in this frame
    INTRODUCED = "introduced"        # First appearance in the story


class PropRelation(str, Enum):
    """Controlled vocabulary for cast↔prop interactions rendered into the
    prompt as a verb phrase (e.g. "Lyra holding needle", "Kael leaning
    against workbench"). Keep values lowercase snake_case so the prompt
    builder can drop them into sentences directly. Lets the B-author and
    prompt_assembler agree on what the image model should draw instead of
    free-wheeling text like "interacts with".
    """

    # Manual / hand contact
    HOLDING = "holding"              # Single- or two-handed grip, active use
    GRASPING = "grasping"            # Gripping firmly, tension implied
    CARRYING = "carrying"            # Holding while in motion
    LIFTING = "lifting"              # Picking up from below
    PLACING = "placing"              # Setting down onto a surface
    DROPPING = "dropping"            # Releasing intentionally
    REACHING_FOR = "reaching_for"    # Hand extended, not yet touching
    TOUCHING = "touching"            # Finger/hand contact, no grip
    POINTING_AT = "pointing_at"      # Directing attention toward it
    PASSING = "passing"              # Handing to another character
    RECEIVING = "receiving"          # Accepting from another character

    # Body contact (non-hand)
    SITTING_ON = "sitting_on"        # Seated on a surface/chair/ground feature
    STANDING_ON = "standing_on"      # Feet planted on prop/surface
    STEPPING_ON = "stepping_on"      # Foot contact in transit
    KNEELING_BESIDE = "kneeling_beside"  # Knee-level contact or proximity
    LEANING_ON = "leaning_on"        # Body weight on top of the prop
    LEANING_AGAINST = "leaning_against"  # Body weight against side of prop
    WEARING = "wearing"              # On body: coat, glasses, hat

    # Purely visual / implied
    LOOKING_AT = "looking_at"        # Eyes directed at prop, no contact
    EXAMINING = "examining"          # Focused inspection, close proximity
    USING = "using"                  # Operating it (writing, cutting, etc.)
    AIMING_AT = "aiming_at"          # Directing a weapon/tool toward it
    BEHIND = "behind"                # Prop between cast and camera (occluding)
    IN_FRONT_OF = "in_front_of"      # Cast between prop and camera
    NEAR = "near"                    # Proximity only
    ADJACENT_TO = "adjacent_to"      # Immediately beside


class EdgeType(str, Enum):
    # Frame linkage
    APPEARS_IN = "appears_in"            # entity → frame
    AT_LOCATION = "at_location"          # frame → location variant
    USES_PROP = "uses_prop"              # frame → prop (with role)
    DIALOGUE_SPANS = "dialogue_spans"    # dialogue → frame (temporal span)
    SPOKEN_BY = "spoken_by"              # dialogue → cast
    FOLLOWS = "follows"                  # frame → frame (sequence)
    CONTINUITY_CHAIN = "continuity_chain"  # frame → frame (same scene+loc)

    # Entity relationships
    CO_OCCURRENCE = "co_occurrence"
    DIALOGUE_EXCHANGE = "dialogue_exchange"
    POSSESSION = "possession"            # temporal: cast → prop
    CONTAINMENT = "containment"          # location → entity
    AUTHORITY = "authority"
    CONFLICT = "conflict"
    KINSHIP = "kinship"
    ALLIANCE = "alliance"
    AVERSION = "aversion"

    # Hierarchy
    CHILD_OF = "child_of"                # location variant → parent
    BELONGS_TO_SCENE = "belongs_to_scene"  # frame → scene
    SCENE_IN_ACT = "scene_in_act"        # scene → act


class LightingDirection(str, Enum):
    TOP = "top"
    SIDE_LEFT = "side_left"
    SIDE_RIGHT = "side_right"
    SIDE_RAKING = "side_raking"
    BACK = "back"
    RIM = "rim"
    UNDER = "under"
    AMBIENT = "ambient"
    SPLIT = "split"


class LightingQuality(str, Enum):
    HARSH = "harsh"
    SOFT = "soft"
    DIFFUSED = "diffused"
    DAPPLED = "dappled"
    VOLUMETRIC = "volumetric"
    FLICKERING = "flickering"


class TimeOfDay(str, Enum):
    DAWN = "dawn"
    MORNING = "morning"
    MIDDAY = "midday"
    AFTERNOON = "afternoon"
    DUSK = "dusk"
    NIGHT = "night"


class FramingTier(str, Enum):
    BEGINNING = "beginning"
    MID = "mid"
    END = "end"


class Posture(str, Enum):
    STANDING = "standing"
    SITTING = "sitting"
    CROUCHING = "crouching"
    KNEELING = "kneeling"
    LYING = "lying"
    WALKING = "walking"
    RUNNING = "running"
    LEANING = "leaning"
    HUNCHED = "hunched"
    # Action-oriented postures added 2026-05-03 — Phase 2 prose REP
    # consistently emitted these for combat / stunt scenes (Power
    # Rangers audit, scene 6: Marvin Crane "falling" through a
    # warehouse skylight) and the validator's narrower set caused
    # rep_did_not_converge fails. The reference vocab in
    # `graph/prose_schema_counterwave.py:POSTURE_VALUES` and the
    # prompt-instruction strings in run_pipeline.py + frame_enricher
    # mirror this list — keep the four locations in sync.
    FALLING = "falling"
    STRIKING = "striking"
    LUNGING = "lunging"


class EmotionalArc(str, Enum):
    """Direction of tension/emotion relative to previous frame."""
    RISING = "rising"
    FALLING = "falling"
    STATIC = "static"
    PEAK = "peak"
    RELEASE = "release"


class CastStateTag(str, Enum):
    """Canonical state tags for character appearance variants.
    Each tag maps to a reference image variant generated via sw_edit_image."""
    BASE = "base"
    WET = "wet"
    SWEATING = "sweating"
    WOUNDED = "wounded"
    BLOODIED = "bloodied"
    DIRTY = "dirty"
    TORN_CLOTHING = "torn_clothing"
    FORMAL = "formal"
    CASUAL = "casual"
    DISGUISED = "disguised"
    NIGHT = "night"
    EXHAUSTED = "exhausted"


# ═══════════════════════════════════════════════════════════════════════════════
# PROVENANCE — Attached to every node and edge for error tracing
# ═══════════════════════════════════════════════════════════════════════════════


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


class CastStateVariant(BaseModel):
    """A named visual state variant for a cast member."""
    parent_node_id: str = ""
    state_tag: str = ""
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


class PropStateVariant(BaseModel):
    """A named static visual state for a prop.

    Frame-level PropFrameState still handles normal movement, holding, and
    visibility. These variants are for operator or Stage 1 declarations where
    the prop has a distinct renderable state such as open, broken, powered,
    bloodied, or transformed.
    """

    parent_node_id: str = ""
    state_tag: str = ""
    name: str = ""
    description: str = ""
    appearance: str = ""
    operation: str = ""
    use: str = ""
    states: list[str] = Field(default_factory=list)
    derived_from: str = "base"
    image_path: Optional[str] = Field(default=None, exclude=True)
    media_path: Optional[str] = None

    field_provenance: dict[str, FieldProvenance] = Field(default_factory=dict)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _default_pose_state() -> "PoseState":
    return PoseState(pose="standing_neutral")


def _coerce_optional_text(value: Any) -> Any:
    """Collapse list-like textual values into a single optional string."""
    if value is None:
        return None
    if isinstance(value, str):
        cleaned = value.strip()
        return cleaned or None
    if isinstance(value, (list, tuple, set)):
        parts: list[str] = []
        for item in value:
            normalized = _coerce_optional_text(item)
            if isinstance(normalized, str) and normalized:
                parts.append(normalized)
        if not parts:
            return None
        return ", ".join(dict.fromkeys(parts))
    if isinstance(value, (int, float, bool)):
        return str(value)
    return value


class PoseState(BaseModel):
    """Canonical pose lock for a character at a specific frame boundary."""

    pose: str = Field(
        ...,
        description=(
            "Canonical pose name, e.g. 'sitting_straight_chair', "
            "'lying_supine_ground', 'crouching_ready', 'standing_profile_left'"
        ),
    )
    modifiers: list[str] = Field(
        default_factory=list,
        description="Pose-specific modifiers such as hands, eyeline, or screen position locks.",
    )
    frame_id: Optional[str] = None
    last_seen_frame: Optional[int] = None
    confidence: float = Field(
        default=1.0,
        description="0.0-1.0 how confidently the validator resolved this pose.",
    )


class CharacterSheet(BaseModel):
    """Versioned cast-bible sheet for one character."""

    character_id: str
    name: str
    description: str = ""
    current_pose: PoseState = Field(default_factory=_default_pose_state)
    pose_history: list[PoseState] = Field(default_factory=list)
    frame_poses: dict[str, PoseState] = Field(default_factory=dict)
    appearance_notes: dict[str, str] = Field(default_factory=dict)

    @staticmethod
    def _frame_sequence(frame_id: str | None) -> int:
        try:
            return int(str(frame_id or "").split("_")[-1])
        except (TypeError, ValueError):
            return -1

    def pose_for_frame(self, frame_id: str) -> Optional[PoseState]:
        exact = self.frame_poses.get(frame_id)
        if exact is not None:
            return exact

        target_seq = self._frame_sequence(frame_id)
        if target_seq < 0:
            return self.current_pose

        candidates: list[PoseState] = []
        for pose in self.frame_poses.values():
            if self._frame_sequence(pose.frame_id) <= target_seq:
                candidates.append(pose)
        for pose in self.pose_history:
            if self._frame_sequence(pose.frame_id) <= target_seq:
                candidates.append(pose)
        current_seq = self._frame_sequence(self.current_pose.frame_id)
        if current_seq >= 0 and current_seq <= target_seq:
            candidates.append(self.current_pose)

        if not candidates:
            return None
        return max(candidates, key=lambda pose: self._frame_sequence(pose.frame_id))


class CastBible(BaseModel):
    """Versioned sidecar store for cast pose locks and reusable appearance anchors."""

    characters: dict[str, CharacterSheet] = Field(default_factory=dict)
    locations: dict[str, dict[str, Any]] = Field(default_factory=dict)
    version: str = Field(default_factory=_utc_now_iso)
    run_id: Optional[str] = None
    sequence_id: Optional[str] = None

    def to_json(self) -> str:
        return self.model_dump_json(indent=2)

    @classmethod
    def from_json(cls, data: str) -> "CastBible":
        return cls.model_validate_json(data)


# ═══════════════════════════════════════════════════════════════════════════════
# NODE TYPES — Graph node models
# ═══════════════════════════════════════════════════════════════════════════════


# ─── Project / World ─────────────────────────────────────────────────────────

class WorldContext(BaseModel):
    """Global world parameters. One per project.
    Sourced from Lucid Lines 25-field world synthesis."""

    # Calendar / Era
    era: Optional[str] = None
    current_period: Optional[str] = Field(default=None, exclude=True)
    calendar_system: Optional[str] = Field(default=None, exclude=True)

    # Culture / Customs
    culture: Optional[str] = None
    clothing_norms: Optional[str] = Field(default=None, exclude=True)
    traditions: Optional[str] = Field(default=None, exclude=True)
    social_norms: Optional[str] = Field(default=None, exclude=True)

    # Civics
    governance: Optional[str] = Field(default=None, exclude=True)
    laws: Optional[str] = Field(default=None, exclude=True)
    social_structure: Optional[str] = Field(default=None, exclude=True)

    # Geography
    biome: Optional[str] = Field(default=None, exclude=True)
    regions: Optional[str] = Field(default=None, exclude=True)
    climate: Optional[str] = Field(default=None, exclude=True)

    # Technology
    technology_level: Optional[str] = None
    technology_items: Optional[str] = Field(default=None, exclude=True)
    infrastructure: Optional[str] = Field(default=None, exclude=True)

    # Conflict
    central_conflict: Optional[str] = Field(default=None, exclude=True)
    conflict_factions: Optional[str] = Field(default=None, exclude=True)
    conflict_stakes: Optional[str] = Field(default=None, exclude=True)

    # Tone
    world_description: Optional[str] = None
    genre: Optional[str] = Field(default=None, exclude=True)
    mood: Optional[str] = Field(default=None, exclude=True)
    themes: Optional[str] = Field(default=None, exclude=True)

    # Physiology
    species: Optional[str] = Field(default=None, exclude=True)
    species_traits: Optional[str] = Field(default=None, exclude=True)

    # Architecture / Visual
    architecture_style: Optional[str] = None
    color_palette: Optional[str] = Field(default=None, exclude=True)
    lighting_style: Optional[str] = Field(default=None, exclude=True)
    flora_desc: Optional[str] = Field(default=None, exclude=True)

    # Principles
    principles: Optional[str] = None

    provenance: Provenance = Field(default_factory=Provenance)

    # Per-field provenance — sidecar map keyed by dotted field path
    # (e.g. "identity.era", "voice.accent", "associated_cast"). Empty
    # by default; writers stamp via graph.field_provenance.record_field_write
    # / stamp_field_provenance. Reads bypass this and go straight to the
    # field; provenance is metadata for forensics + targeted re-runs.
    field_provenance: dict[str, FieldProvenance] = Field(default_factory=dict)


class VisualDirection(BaseModel):
    """Project-level visual direction.
    Sourced from ScreenWire scene_coordinator visual_analysis."""

    media_style: str = "live_clear"
    style_direction: list[str] = Field(default_factory=list, exclude=True)
    genre_influence: list[str] = Field(default_factory=list, exclude=True)
    mood_palette: list[str] = Field(default_factory=list, exclude=True)
    visual_tone_per_act: dict[str, str] = Field(default_factory=dict, exclude=True)
    style_prefix: str = ""  # Resolved media style prompt prefix

    provenance: Provenance = Field(default_factory=Provenance)

    # Per-field provenance — sidecar map keyed by dotted field path
    # (e.g. "identity.era", "voice.accent", "associated_cast"). Empty
    # by default; writers stamp via graph.field_provenance.record_field_write
    # / stamp_field_provenance. Reads bypass this and go straight to the
    # field; provenance is metadata for forensics + targeted re-runs.
    field_provenance: dict[str, FieldProvenance] = Field(default_factory=dict)


class ProjectNode(BaseModel):
    """Root node of the graph. One per project.
    Contains ONLY onboarding-supplied details. World context and visual
    direction live as separate top-level graph nodes."""

    project_id: str
    title: str = ""
    pipeline: str = "story_upload"  # story_upload | pitch_idea | music_video
    creative_freedom: str = "balanced"
    creative_freedom_permission: str = ""
    creative_freedom_failure_modes: str = ""
    dialogue_policy: str = ""
    frame_budget: Optional[int] = None
    output_size: str = "auto"
    output_size_label: str = "Auto"
    frame_range: list[int] = Field(default_factory=list)
    scene_range: list[int] = Field(default_factory=list)
    media_style: str = "live_clear"
    media_style_prefix: str = ""
    aspect_ratio: str = "16:9"
    style: list[str] = Field(default_factory=list, exclude=True)
    genre: list[str] = Field(default_factory=list, exclude=True)
    mood: list[str] = Field(default_factory=list, exclude=True)
    extra_details: str = ""
    source_files: list[str] = Field(default_factory=list)
    provenance: Provenance = Field(default_factory=Provenance)

    # Per-field provenance — sidecar map keyed by dotted field path
    # (e.g. "identity.era", "voice.accent", "associated_cast"). Empty
    # by default; writers stamp via graph.field_provenance.record_field_write
    # / stamp_field_provenance. Reads bypass this and go straight to the
    # field; provenance is metadata for forensics + targeted re-runs.
    field_provenance: dict[str, FieldProvenance] = Field(default_factory=dict)


# ─── Cast ────────────────────────────────────────────────────────────────────

class CastIdentity(BaseModel):
    """Static identity fields — physical appearance, baseline wardrobe.
    Sourced from Lucid Lines EntityFields + ScreenWire cast profiles."""

    # Physical (from Lucid Lines EntityFields)
    age_descriptor: Optional[str] = None    # "30s", "early 20s", "50-year-old"
    gender: Optional[str] = None
    ethnicity: Optional[str] = None
    head: str = ""
    eyes: str = ""
    hair: str = ""
    face: str = ""
    build: Optional[str] = None             # tall, slender, athletic, heavy, petite
    stature: str = ""
    upperbody: str = ""
    lowerbody: str = ""
    skin: Optional[str] = None              # pale, light, medium, dark, weathered
    hair_length: Optional[str] = None
    hair_style: Optional[str] = None
    hair_color: Optional[str] = None

    # Wardrobe baseline
    clothing: list[str] = Field(default_factory=list, exclude=True)
    clothing_style: Optional[str] = Field(default=None, exclude=True)
    clothing_fabric: Optional[str] = Field(default=None, exclude=True)
    clothing_fit: Optional[str] = Field(default=None, exclude=True)
    footwear: Optional[str] = Field(default=None, exclude=True)
    accessories: list[str] = Field(default_factory=list, exclude=True)

    # Full text description (for image generation prompts)
    physical_description: str = Field(default="", exclude=True)
    wardrobe_description: str = Field(default="", exclude=True)

    # World-lock fields (AUDIT-2 from 2026-05-02 audit) — Phase 2
    # entity_enrichment writes the era + cultural_grounding into the
    # outline_skeleton.md ///CAST tag and now ALSO lifts them onto the
    # structured CastIdentity so downstream consumers (prompt_assembler,
    # reference_collector, validators) can read them without re-parsing
    # the skeleton text. Empty-string sentinel = "not enriched yet".
    era: str = Field(default="", exclude=True)
    cultural_grounding: str = Field(default="", exclude=True)


class CastVoice(BaseModel):
    """Voice and delivery profile for generated dialogue.
    Used as a performance hint for native-audio video generation."""

    voice_description: str = ""
    quality_prefix: str = ""
    tone: Optional[str] = None
    pitch: Optional[str] = None
    accent: Optional[str] = None
    delivery_style: Optional[str] = None
    tempo: Optional[str] = None
    emotional_range: Optional[str] = None
    vocal_style: Optional[str] = None       # from Lucid Lines EntityFields


class CastNode(BaseModel):
    """A character in the story."""

    cast_id: str
    name: str
    display_name: str = ""
    source_name: str = ""
    entity_type: EntityType = EntityType.CAST

    identity: CastIdentity = Field(default_factory=CastIdentity)
    voice: CastVoice = Field(default_factory=CastVoice, exclude=True)

    # Narrative
    personality: str = ""
    role: str = "supporting"
    arc_summary: str = Field(default="", exclude=True)
    story_summary: str = ""
    voice_notes: str = Field(default="", exclude=True)
    relationships: list[dict] = Field(default_factory=list, exclude=True)

    # Legacy/derived graph metrics. Kept readable on old graph instances but
    # excluded from the forward operational schema.
    importance_score: float = Field(default=0.0, exclude=True)
    dialogue_line_count: int = Field(default=0, exclude=True)
    scene_count: int = Field(default=0, exclude=True)
    first_appearance: Optional[str] = Field(default=None, exclude=True)
    scenes_present: list[str] = Field(default_factory=list, exclude=True)

    # Generation tracking
    composite_path: Optional[str] = None
    composite_status: Optional[str] = None

    # Storage (populated by supabase_persistence after unlink-after-sync)
    storage_object_path: Optional[str] = None  # e.g. "proj-abc/cast/composites/char_ref.png"
    storage_bucket: Optional[str] = None        # e.g. "project-assets"

    # State variant tracking
    state_variants: dict[str, CastStateVariant] = Field(default_factory=dict)

    provenance: Provenance = Field(default_factory=Provenance)

    # Per-field provenance — sidecar map keyed by dotted field path
    # (e.g. "identity.era", "voice.accent", "associated_cast"). Empty
    # by default; writers stamp via graph.field_provenance.record_field_write
    # / stamp_field_provenance. Reads bypass this and go straight to the
    # field; provenance is metadata for forensics + targeted re-runs.
    field_provenance: dict[str, FieldProvenance] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _sync_names(self) -> "CastNode":
        if not self.display_name:
            self.display_name = self.name or self.source_name
        if not self.source_name:
            self.source_name = self.name or self.display_name
        if not self.name:
            self.name = self.display_name or self.source_name
        return self


# ─── Cast State (per-frame ABSOLUTE SNAPSHOT) ────────────────────────────────

class CastFrameState(BaseModel):
    """ABSOLUTE SNAPSHOT of a cast member at a specific frame.

    NOT a delta. Morpheus copies the previous frame's state for this
    cast member, mutates only the fields that changed in the new prose
    chunk, and saves the complete snapshot. This means querying the
    state at any frame is a single read — no backward traversal.

    Storage cost: ~200 bytes per cast member per frame. For a 300-frame
    project with 5 cast members = ~300KB. Trivial."""

    cast_id: str
    frame_id: str

    # Role in this frame
    frame_role: CastFrameRole = CastFrameRole.BACKGROUND

    # Physical state at this moment
    action: Optional[str] = None            # "crosses_to_window", "grips_door_frame"
    movement: Optional[str] = None          # "steps closer", "holds still", "turns toward window"
    acting_cue: Optional[str] = None        # "hide the fear until the last beat"
    voice_quality: Optional[str] = None     # "silent", "low and controlled", "breathless"
    posture: Optional[Posture] = None
    facing_direction: Optional[str] = None  # "toward_camera", "away", "profile_left"
    spatial_position: Optional[str] = None  # "center_frame", "foreground_left", "background"
    eye_direction: Optional[str] = None     # "forward", "glancing_left", "glancing_right", "downward", "upward", "closed"
    screen_position: Optional[str] = None       # "frame_left", "frame_center", "frame_right", "frame_left_third", "frame_right_third"
    looking_at: Optional[str] = None            # cast_id, prop_id, location feature, "camera", or "distance"
    position_block_token: str = ""

    # Emotional state at this moment
    emotion: Optional[str] = None           # "contemplative", "fearful", "controlled_fury"
    emotion_intensity: Optional[float] = None  # 0.0 - 1.0

    # Clothing/wardrobe state (absolute — what they're wearing NOW)
    clothing_state: str = "base"            # "base", "damaged", "wet", "changed", "removed"
    clothing_current: list[str] = Field(default_factory=list)  # What they're actually wearing
    # If "base", clothing_current can be empty (inherit from CastIdentity).
    # If anything else, clothing_current is the authoritative wardrobe.
    injury: Optional[str] = None            # "wounded_left_arm", "bruised_face", None = uninjured
    hair_state: Optional[str] = None        # "disheveled", "wet", "tied_back" — if changed from identity

    # Active state tag — determines which reference image variant to use
    active_state_tag: str = "base"

    # Props (absolute — what they hold RIGHT NOW)
    props_held: list[str] = Field(default_factory=list)         # prop_ids currently in hand
    props_interacted: list[str] = Field(default_factory=list)   # prop_ids touched/used this frame

    # Structured cast↔prop relations for this frame.
    # Keyed prop_id -> PropRelation value (see enum). Example:
    #   {"prop_needle": "holding", "prop_workbench": "leaning_on"}
    # This is the authoritative per-frame blocking field. props_held /
    # props_interacted remain as flat convenience lists; the prompt
    # assembler prefers prop_relations when present and falls back to
    # the lists when older graphs lack the structured data.
    # Kept in sync with the reciprocal PropFrameState.interacting_cast
    # so reads from either side give the same answer.
    prop_relations: dict[str, str] = Field(default_factory=dict)

    # What changed from previous frame (for Morpheus's diff log — NOT for querying state)
    delta_fields: list[str] = Field(default_factory=list)
    # e.g. ["emotion", "props_held"] — which fields Morpheus mutated from previous snapshot

    provenance: Provenance = Field(default_factory=Provenance)

    # Per-field provenance — sidecar map keyed by dotted field path
    # (e.g. "identity.era", "voice.accent", "associated_cast"). Empty
    # by default; writers stamp via graph.field_provenance.record_field_write
    # / stamp_field_provenance. Reads bypass this and go straight to the
    # field; provenance is metadata for forensics + targeted re-runs.
    field_provenance: dict[str, FieldProvenance] = Field(default_factory=dict)


# ─── Prop State (per-frame ABSOLUTE SNAPSHOT) ────────────────────────────────

class PropFrameState(BaseModel):
    """ABSOLUTE SNAPSHOT of a prop at a specific frame.

    Tracks prop mutations: a sword that shatters in F_020 shows
    condition='shattered' from F_020 onward. The prompt builder for
    F_021 pulls 'shattered sword', not 'sword'.

    Only created for frames where the prop is present or referenced.
    If a prop doesn't appear in a frame, no PropFrameState exists
    for it at that frame — query the most recent one."""

    prop_id: str
    frame_id: str

    # Current physical state
    condition: str = "intact"               # "intact", "damaged", "broken", "shattered",
                                            # "burning", "bloodied", "wet", "opened", "empty"
    condition_detail: Optional[str] = None  # Freeform: "blade snapped at hilt, only handle remains"

    # Spatial
    holder_cast_id: Optional[str] = None    # Who's holding it (None = on surface/ground)
    spatial_position: Optional[str] = None  # "on_table", "in_hand", "on_ground", "mounted_on_wall"
    screen_position: Optional[str] = None   # 16:9 frame slot — shared vocab with CastFrameState.screen_position
                                            # ("frame_left", "frame_center_left", "frame_center",
                                            # "frame_center_right", "frame_right", "frame_left_third",
                                            # "frame_right_third", "foreground", "midground", "background")
                                            # Without this, the image model has no positional
                                            # anchor for the prop and can place it anywhere on
                                            # re-draw, breaking continuity.
    position_block_token: str = ""
    visibility: str = "visible"             # "visible", "partially_hidden", "concealed", "off_frame"
    size_hint: Optional[str] = None         # "small" / "medium" / "large" — rough screen footprint

    # Role in this frame
    frame_role: PropFrameRole = PropFrameRole.PASSIVE_PRESENT

    # Structured prop↔cast relations active in this frame.
    # Keyed cast_id -> PropRelation value (see enum). Example:
    #   {"cast_001_lyra": "holding", "cast_002_kael": "looking_at"}
    # Multiple characters can share a relation to one prop (e.g., two
    # cast leaning on the same railing). This is the mirror of
    # CastFrameState.prop_relations — Morpheus keeps both in sync so a
    # prompt builder reading from either direction gets the same truth.
    interacting_cast: dict[str, str] = Field(default_factory=dict)

    # What changed
    delta_fields: list[str] = Field(default_factory=list)

    provenance: Provenance = Field(default_factory=Provenance)

    # Per-field provenance — sidecar map keyed by dotted field path
    # (e.g. "identity.era", "voice.accent", "associated_cast"). Empty
    # by default; writers stamp via graph.field_provenance.record_field_write
    # / stamp_field_provenance. Reads bypass this and go straight to the
    # field; provenance is metadata for forensics + targeted re-runs.
    field_provenance: dict[str, FieldProvenance] = Field(default_factory=dict)


# ─── Location State (per-frame ABSOLUTE SNAPSHOT) ────────────────────────────

class LocationFrameState(BaseModel):
    """ABSOLUTE SNAPSHOT of a location at a specific frame.

    Tracks location mutations: a room that catches fire in F_030,
    a window that shatters in F_015, blood on the floor from F_022.
    The prompt builder pulls the current state, not the pristine
    description from LocationNode.

    Only created when the location state diverges from its base
    description. If no LocationFrameState exists for a frame,
    the location is in its default state per LocationNode."""

    location_id: str
    frame_id: str

    # Condition overrides (layered on top of LocationNode.description)
    condition_modifiers: list[str] = Field(default_factory=list)
    # e.g. ["fire_spreading_east_wall", "broken_window_north", "blood_on_floor"]
    # These are ADDITIVE — the base description still applies, plus these modifiers.

    # Atmosphere overrides (replaces LocationNode atmosphere for this frame onward)
    atmosphere_override: Optional[str] = None  # "smoke-filled, visibility dropping, orange glow"

    # Lighting shift (if the location's lighting changed — fire, power outage, dawn breaking)
    lighting_override: Optional[str] = None

    # Destruction/damage level
    damage_level: str = "none"              # "none", "minor", "moderate", "severe", "destroyed"
    position_block_token: str = ""

    # What changed
    delta_fields: list[str] = Field(default_factory=list)

    provenance: Provenance = Field(default_factory=Provenance)

    # Per-field provenance — sidecar map keyed by dotted field path
    # (e.g. "identity.era", "voice.accent", "associated_cast"). Empty
    # by default; writers stamp via graph.field_provenance.record_field_write
    # / stamp_field_provenance. Reads bypass this and go straight to the
    # field; provenance is metadata for forensics + targeted re-runs.
    field_provenance: dict[str, FieldProvenance] = Field(default_factory=dict)


# ─── Location ───────────────────────────────────────────────────────────────

class LocationDirectionView(BaseModel):
    """A single cardinal direction view from within a location."""
    description: str = ""           # What is visible facing this direction
    key_features: list[str] = Field(default_factory=list)  # Doors, windows, furniture, etc.
    depth_description: str = ""     # Foreground → midground → background layers


class LocationDirections(BaseModel):
    """Cardinal direction views from within a location.
    Each direction is a textual spatial anchor used by downstream frame prompts."""
    north: Optional[LocationDirectionView] = None
    south: Optional[LocationDirectionView] = None
    east: Optional[LocationDirectionView] = None
    west: Optional[LocationDirectionView] = None
    exterior: Optional[LocationDirectionView] = None

    @model_validator(mode="before")
    @classmethod
    def _upgrade_string_directions(cls, data: Any) -> Any:
        """Backward compat: auto-upgrade plain string directions to LocationDirectionView."""
        if isinstance(data, dict):
            for key in ("north", "south", "east", "west", "exterior"):
                val = data.get(key)
                if isinstance(val, str):
                    data[key] = {"description": val} if val else None
        return data


class LocationNode(BaseModel):
    """A location in the story. May have child variants (INT/EXT, sub-areas).
    This is the BASE description — pristine, as first established.
    Per-frame mutations are tracked in LocationFrameState."""

    location_id: str
    name: str
    entity_type: EntityType = EntityType.LOCATION
    parent_location_id: Optional[str] = None  # For variants: child → parent

    # Description (base state)
    description: str = ""
    size: str = ""
    structures: str = ""
    appearance: str = ""
    views: str = ""
    northfacing: str = ""
    southfacing: str = ""
    eastfacing: str = ""
    westfacing: str = ""
    atmosphere: str = Field(default="", exclude=True)
    narrative_purpose: str = Field(default="", exclude=True)
    story_summary: str = ""

    # Visual
    material_palette: list[str] = Field(default_factory=list, exclude=True)  # Legacy texture anchors.
    architecture_keywords: list[str] = Field(default_factory=list, exclude=True)
    flora: Optional[str] = Field(default=None, exclude=True)
    location_type: Optional[str] = Field(default="exterior", exclude=True)

    # World fields inherited from the single ///World node. Stage 1 writes
    # these once at the top level; graph construction copies them here so
    # location prompts and UI data stay era/culture/technology aware without
    # asking the manifest agent to repeat per-entity world fields.
    era: str = ""
    culture: str = ""
    technology_level: str = ""
    world_description: str = ""
    architecture_style: str = ""
    principles: str = ""

    # Cardinal direction views
    directions: LocationDirections = Field(default_factory=LocationDirections, exclude=True)

    # Per-scene mood
    mood_per_scene: dict[str, str] = Field(default_factory=dict, exclude=True)
    time_of_day_variants: list[str] = Field(default_factory=list, exclude=True)

    # Usage tracking
    scenes_used: list[str] = Field(default_factory=list)

    # Generation tracking
    primary_image_path: Optional[str] = None
    image_status: Optional[str] = None

    # Storage (populated by supabase_persistence after unlink-after-sync)
    storage_object_path: Optional[str] = None  # e.g. "proj-abc/locations/primary/loc_id.png"
    storage_bucket: Optional[str] = None        # e.g. "project-assets"

    provenance: Provenance = Field(default_factory=Provenance)

    # Per-field provenance — sidecar map keyed by dotted field path
    # (e.g. "identity.era", "voice.accent", "associated_cast"). Empty
    # by default; writers stamp via graph.field_provenance.record_field_write
    # / stamp_field_provenance. Reads bypass this and go straight to the
    # field; provenance is metadata for forensics + targeted re-runs.
    field_provenance: dict[str, FieldProvenance] = Field(default_factory=dict)


class SubLocationNode(BaseModel):
    """A concrete child area inside a root location in the simplified graph."""

    location_id: str
    name: str = ""
    parent_location_id: str = ""
    description: str = ""
    size: str = ""
    structures: str = ""
    appearance: str = ""
    views: str = ""
    northfacing: str = ""
    southfacing: str = ""
    eastfacing: str = ""
    westfacing: str = ""
    era: str = ""
    culture: str = ""
    technology_level: str = ""
    world_description: str = ""
    architecture_style: str = ""
    principles: str = ""
    scenes_used: list[str] = Field(default_factory=list)
    primary_image_path: Optional[str] = None
    media_path: Optional[str] = None
    storage_object_path: Optional[str] = None
    storage_bucket: Optional[str] = None
    provenance: Provenance = Field(default_factory=Provenance)
    field_provenance: dict[str, FieldProvenance] = Field(default_factory=dict)


# ─── Prop ────────────────────────────────────────────────────────────────────

class PropNode(BaseModel):
    """A narratively significant object. BASE description — pristine state.
    Per-frame mutations tracked in PropFrameState."""

    prop_id: str
    name: str
    entity_type: EntityType = EntityType.PROP

    description: str = ""                   # Base physical description (intact state)
    appearance: str = ""
    use: str = ""
    states: list[str] = Field(default_factory=list)
    narrative_significance: str = Field(default="", exclude=True)
    story_summary: str = ""
    material_context: list[str] = Field(default_factory=list, exclude=True)
    state_variants: dict[str, PropStateVariant] = Field(default_factory=dict)

    # World fields inherited from the single ///World node. Stage 1 writes
    # these once at the top level; graph construction copies them here so
    # prop prompts and UI data stay era/culture/technology aware without
    # asking the manifest agent to repeat per-entity world fields.
    era: str = ""
    culture: str = ""
    technology_level: str = ""
    world_description: str = ""
    architecture_style: str = ""
    principles: str = ""

    # Ownership tracking (temporal)
    associated_cast: list[str] = Field(default_factory=list, exclude=True)   # cast_ids
    scenes_used: list[str] = Field(default_factory=list)
    introduction_frame: Optional[str] = Field(default=None, exclude=True)

    # Generation tracking
    image_path: Optional[str] = None
    image_status: Optional[str] = None          # "generated" once mark_prop_asset runs (parity with LocationNode.image_status)

    # Storage (populated by supabase_persistence after unlink-after-sync)
    storage_object_path: Optional[str] = None  # e.g. "proj-abc/props/generated/prop_id.png"
    storage_bucket: Optional[str] = None        # e.g. "project-assets"

    provenance: Provenance = Field(default_factory=Provenance)

    # Per-field provenance — sidecar map keyed by dotted field path
    # (e.g. "identity.era", "voice.accent", "associated_cast"). Empty
    # by default; writers stamp via graph.field_provenance.record_field_write
    # / stamp_field_provenance. Reads bypass this and go straight to the
    # field; provenance is metadata for forensics + targeted re-runs.
    field_provenance: dict[str, FieldProvenance] = Field(default_factory=dict)


# ─── Scene Staging ───────────────────────────────────────────────────────────

class StagingBeat(BaseModel):
    """Spatial staging plan for a single beat (start/mid/end) within a scene.
    Populated by the CC parser from ///SCENE_STAGING tags.
    Haiku workers interpolate between beats based on frame position."""

    cast_positions: dict[str, str] = {}     # cast_id -> screen_position
    cast_looking_at: dict[str, str] = {}    # cast_id -> looking_at target
    cast_facing: dict[str, str] = {}        # cast_id -> facing_direction
    cast_eye_direction: dict[str, str] = {}  # cast_id -> eye_direction

    # Prop staging — parallel to cast_positions/looking_at/facing but for
    # the objects in the scene. Lets the CC author pin a needle at
    # frame_center_right in the opening beat and a spool at frame_left,
    # then shift them over the scene. Missing entries inherit from the
    # previous beat. Downstream enrichers use these as seed hints when
    # populating PropFrameState.screen_position.
    prop_positions: dict[str, str] = {}     # prop_id -> screen_position
    # Cast↔prop relations, keyed by prop_id → {cast_id → relation verb}.
    # The parser writes this out of any ///PROP_RELATION directives so
    # the graph enforces consistency from the B-author pass forward.
    prop_cast_relations: dict[str, dict[str, str]] = Field(default_factory=dict)


class BeatNode(BaseModel):
    """Simplified story beat authored by Manifest Agent.

    A beat is the natural event/action point. Frames are the camera-level
    breakdowns inside this beat.
    """

    beat_id: str
    time_of_day: str = ""
    cast_present: list[str] = Field(default_factory=list)
    primary_location: str = ""
    props_present: list[str] = Field(default_factory=list)
    frame_ids: list[str] = Field(default_factory=list)
    provenance: Provenance = Field(default_factory=Provenance)
    field_provenance: dict[str, FieldProvenance] = Field(default_factory=dict)


# ─── Scene ───────────────────────────────────────────────────────────────────

class SceneNode(BaseModel):
    """A scene — a contiguous sequence of frames at one location/time."""

    scene_id: str
    scene_number: int
    title: str = ""
    location_id: Optional[str] = None
    time_of_day: Optional[TimeOfDay] = None
    explicit_time: Optional[str] = None     # "3:42 AM"
    int_ext: str = ""                       # "INT", "EXT", "INT/EXT"

    # Narrative
    scene_heading: str = ""
    mood_keywords: list[str] = Field(default_factory=list)
    pacing: Optional[str] = None            # "slow-burn", "tense", "frenetic", "measured"
    emotional_arc: Optional[str] = None     # Overall arc of the scene

    # Cast / entity presence
    cast_present: list[str] = Field(default_factory=list)      # cast_ids
    props_present: list[str] = Field(default_factory=list)     # prop_ids

    # Continuity
    entry_conditions: Optional[str] = None  # From CC skeleton — character states entering
    exit_conditions: Optional[str] = None   # Character states exiting
    continuity_notes: list[str] = Field(default_factory=list)

    # Tension (from Lucid Lines tension scoring)
    tension_score: Optional[float] = None
    tension_signals: Optional[dict] = None

    # Frame range
    frame_ids: list[str] = Field(default_factory=list)
    frame_count: int = 0

    # Scene staging (from CC ///SCENE_STAGING tags)
    staging_plan: dict[str, StagingBeat] = Field(default_factory=dict)  # 'start' | 'mid' | 'end' -> StagingBeat

    provenance: Provenance = Field(default_factory=Provenance)

    # Per-field provenance — sidecar map keyed by dotted field path
    # (e.g. "identity.era", "voice.accent", "associated_cast"). Empty
    # by default; writers stamp via graph.field_provenance.record_field_write
    # / stamp_field_provenance. Reads bypass this and go straight to the
    # field; provenance is metadata for forensics + targeted re-runs.
    field_provenance: dict[str, FieldProvenance] = Field(default_factory=dict)


# ─── Frame (Beat) ───────────────────────────────────────────────────────────

class FrameLighting(BaseModel):
    """Lighting state for a specific frame."""

    direction: Optional[LightingDirection] = None
    quality: Optional[LightingQuality] = None
    color_temp: Optional[str] = None        # "warm_golden", "cool_blue", "neutral"
    motivated_source: Optional[str] = None  # "window_lattice", "candle", "overhead_fluorescent"
    shadow_behavior: Optional[str] = None   # "striped_parallel", "deep_pools", "soft_diffused"


class FrameAtmosphere(BaseModel):
    """Atmospheric state for a specific frame."""

    particles: Optional[str] = None         # "dust_motes", "pollen", "smoke", "rain"
    weather: Optional[str] = None           # "rain", "snow", "fog", "clear"
    ambient_motion: Optional[str] = None    # "curtain_sway", "candle_flicker", "leaves_rustling"
    temperature_feel: Optional[str] = None  # "humid", "cold", "stifling"

    @field_validator("particles", "weather", "ambient_motion", "temperature_feel", mode="before")
    @classmethod
    def _normalize_text_fields(cls, value: Any) -> Any:
        return _coerce_optional_text(value)


class FrameEnvironment(BaseModel):
    """Complete environmental state for a frame."""

    lighting: FrameLighting = Field(default_factory=FrameLighting)
    atmosphere: FrameAtmosphere = Field(default_factory=FrameAtmosphere)
    materials_present: list[str] = Field(default_factory=list)  # Texture detail source
    foreground_objects: list[str] = Field(default_factory=list)
    midground_detail: Optional[str] = None
    background_depth: Optional[str] = None  # "courtyard_through_window", "jungle_canopy"


class FrameBackground(BaseModel):
    """Structured background information for a frame."""
    visible_description: str = ""
    camera_facing: Optional[str] = None         # "north", "south", "east", "west"
    background_action: Optional[str] = None     # "Servants clearing dishes in the distance"
    background_sound: Optional[str] = None      # "Distant market chatter"
    background_music: Optional[str] = None      # "Faint erhu melody" (diegetic only)
    depth_layers: list[str] = Field(default_factory=list)


class FrameDirecting(BaseModel):
    """Narrative and directorial intent for a frame.

    These fields explain why the shot exists, whose experience it aligns
    with, and how camera language should support the beat.
    """

    dramatic_purpose: Optional[str] = None      # reveal, reaction, intimidation, intimacy, concealment
    beat_turn: Optional[str] = None             # What changes by the end of the frame
    pov_owner: Optional[str] = None             # cast_id, prop_id, location feature, or "audience"
    viewer_knowledge_delta: Optional[str] = None  # New information the viewer learns here
    power_dynamic: Optional[str] = None         # Who holds advantage and how
    tension_source: Optional[str] = None        # What is creating pressure in the moment
    camera_motivation: Optional[str] = None     # Why this framing or movement is being used
    movement_motivation: Optional[str] = None   # Why the subject/background/camera should feel active
    movement_path: Optional[str] = None         # Start-to-end movement or blocking path
    reaction_target: Optional[str] = None       # The line/action this frame answers
    background_life: Optional[str] = None       # Supporting environmental life behind the subject


class FrameComposition(BaseModel):
    """Camera and composition data for a frame.
    Sourced from Lucid Lines CompositionEngine + ScreenWire formula-to-lens mapping."""

    shot: Optional[str] = None              # "medium_shot", "close_up", "wide"
    angle: Optional[str] = None             # "eye_level", "high", "low", "dutch"
    placement: Optional[str] = None         # Rule of thirds position
    grouping: Optional[str] = None          # How multiple characters are arranged
    blocking: Optional[str] = None          # Stage direction
    movement: Optional[str] = None          # "static", "slow_push", "tracking"
    focus: Optional[str] = None             # "character", "environment", "prop"
    transition: Optional[str] = None        # Transition from previous frame
    rule: Optional[str] = None              # Composition rule applied


class FrameCastVisible(BaseModel):
    """One visible cast member as authored on a `/:cast_visible` line."""

    cast_id: str
    position: str = ""
    depth: str = ""
    head_facing: str = ""
    body_facing: str = ""
    state: str = "base"
    interaction_document: str = ""
    media_path: Optional[str] = None


class FramePropVisible(BaseModel):
    """One prop reference as authored on a `/:props` line."""

    prop_id: str
    holder_cast_id: Optional[str] = None
    condition_or_action: str = ""
    media_path: Optional[str] = None


class FrameDialogueTurn(BaseModel):
    """Dialogue authored directly on a frame."""

    speaker_tag: str = ""
    cast_id: str = ""
    tone_delivery: str = ""
    text: str = ""
    text_coordinate: str = ""


class CinematicTag(BaseModel):
    """Cinematic frame tag from the Grok tagging pass.
    Assigned post-graph from the Cinematic Frame Tag Taxonomy (D/E/R/A/C/T/S/M families)."""

    tag: str = ''                   # e.g. 'D01.a'
    modifier: str = ''              # e.g. '+push'
    full_tag: str = ''              # e.g. 'D01.a +push'
    definition: str = ''            # Textual composition definition from taxonomy
    family: str = ''                # D, E, R, A, C, T, S, M
    editorial_function: str = ''
    ai_prompt_language: str = ''
    lens_guidance: str = ''
    dof_guidance: str = ''


class FrameNode(BaseModel):
    """A single visual beat — one shot, one composition, one image.
    The atomic unit of the visual pipeline."""

    frame_id: str
    scene_id: str
    sequence_index: int                     # Global ordering across all scenes
    parent_beat_id: str = ""
    remake: bool = False
    cinematic_tag: CinematicTag = Field(default_factory=CinematicTag)

    # Simplified Manifest Agent graph fields. These are the direct parse
    # target for Stage 1; legacy nested fields below are compatibility shims
    # until validators, UI, and prompt assembly are fully migrated.
    cast_visible: list[FrameCastVisible] = Field(default_factory=list)
    cast_ids: list[str] = Field(default_factory=list)
    prop_visible: list[FramePropVisible] = Field(default_factory=list)
    prop_ids: list[str] = Field(default_factory=list)
    dialogue: list[FrameDialogueTurn] = Field(default_factory=list)
    text_coordinate: str = ""
    speaker_tag: str = ""
    tone_delivery: str = ""
    background_visual_description: str = ""
    sfx_description: str = ""
    atmospheric_sound_description: str = ""
    shot_description: str = ""
    lighting: str = ""
    emotion: str = ""

    # Prose origin (preserved from decomposition)
    narrative_beat: str = ""                 # Environment-first visual description
    source_text: str = ""                   # Original prose excerpt this frame comes from

    # Entity wiring — keyed registries on NarrativeGraph are canonical
    location_id: Optional[str] = None       # Specific location variant for this frame

    # Time of day — explicit per frame for consistency
    # Inherited from scene by default, but overridable for time-passage sequences
    time_of_day: Optional[TimeOfDay] = None
    framing_tier: Optional[FramingTier] = None

    # Dialogue — which dialogue nodes are AUDIBLE during this frame
    # (not 1:1 — a dialogue line may span multiple frames via J/L cuts)
    is_dialogue: bool = False
    dialogue_ids: list[str] = Field(default_factory=list)

    # Environment at this frame
    environment: FrameEnvironment = Field(default_factory=FrameEnvironment)

    # Composition
    composition: FrameComposition = Field(default_factory=FrameComposition)

    # Background data (structured, beyond FrameEnvironment)
    background: FrameBackground = Field(default_factory=FrameBackground)

    # Directorial intent
    directing: FrameDirecting = Field(default_factory=FrameDirecting)

    # Narrative flow
    emotional_arc: Optional[EmotionalArc] = None
    tension_delta: Optional[float] = None
    visual_flow_element: Optional[str] = None

    # Video direction — Morpheus sets these for downstream video generation
    suggested_duration: Optional[int] = None
    action_summary: str = ""
    video_optimized_prompt_block: str = ""
    rep_video_prompt: str = ""

    # Continuity
    continuity_chain: bool = False
    previous_frame_id: Optional[str] = None
    next_frame_id: Optional[str] = None

    # Generation tracking
    composed_image_path: Optional[str] = None
    video_path: Optional[str] = None
    status: str = "pending"
    refs_used: Optional[list[str]] = None  # Ref paths sent during frame generation (storyboard first)

    # Supabase Storage pointers — written by sync_project_tree after the local
    # file is unlinked. The web pod (scaffold_only hydration) uses these to
    # build signed-URL redirects when the local file no longer exists.
    storage_object_path: Optional[str] = None    # e.g. "proj-abc/frames/composed/f_001_gen.png"
    storage_bucket: Optional[str] = None          # e.g. "project-assets"
    video_storage_object_path: Optional[str] = None
    video_storage_bucket: Optional[str] = None

    provenance: Provenance = Field(default_factory=Provenance)

    # Per-field provenance — sidecar map keyed by dotted field path
    # (e.g. "identity.era", "voice.accent", "associated_cast"). Empty
    # by default; writers stamp via graph.field_provenance.record_field_write
    # / stamp_field_provenance. Reads bypass this and go straight to the
    # field; provenance is metadata for forensics + targeted re-runs.
    field_provenance: dict[str, FieldProvenance] = Field(default_factory=dict)


# ─── Dialogue ────────────────────────────────────────────────────────────────

class DialogueFrameSegment(BaseModel):
    """Legacy per-frame caption chunk for older multi-frame dialogue spans."""

    frame_id: str
    text: str
    order: int = 0  # Position in the split (0 = first chunk of the line)


class DialogueNode(BaseModel):
    """A single dialogue line with full performance metadata.

    TEMPORAL MODEL: A spoken turn belongs to one primary on-camera sync
    frame. If the spoken line needs more time than the initial video clip can
    cover, Phase 5 extends that primary clip with Grok video extension rather
    than spreading the line across reaction/listener frames.

    - start_frame/end_frame: primary frame for current dialogue ownership
      (legacy graphs may still use wider spans)
    - primary_visual_frame: the frame where the speaker is the camera's
      subject (the 'sync' frame for lip movement)
    - reaction_frame_ids/frame_segments: legacy span data retained for
      backwards compatibility"""

    dialogue_id: str
    scene_id: str
    order: int                              # Global sequential order

    # Speaker
    speaker: str                            # Character name
    cast_id: str

    # Temporal span (which visual frames this audio plays over)
    start_frame: str                        # Frame where audio begins
    end_frame: str                          # Frame where audio ends
    primary_visual_frame: str               # Frame where speaker is on-camera (lip sync target)
    reaction_frame_ids: list[str] = Field(default_factory=list)  # Frames showing listener reactions

    # Content
    line: str = ""                          # Full line WITH bracket directions
    raw_line: str = ""                      # Clean text, no brackets
    performance_direction: str = ""         # Extracted from brackets (before |)
    env_tags: str = ""                      # Extracted from brackets (after ENV:)

    # Legacy line-splitting. New dialogue turns stay on primary_visual_frame
    # and use video extension metadata below when extra runtime is needed.
    frame_segments: list["DialogueFrameSegment"] = Field(default_factory=list)

    # Video-extension planning. The initial primary clip is generated from
    # the frame image; overflow is handled by extending that clip with short
    # continuation prompts instead of consuming additional frame budget.
    estimated_duration_sec: Optional[float] = None
    primary_clip_duration_sec: Optional[float] = None
    video_extension_required: bool = False
    video_extension_count: int = 0
    video_extension_total_duration_sec: float = 0.0
    video_extension_segment_duration_sec: int = 0
    video_extension_prompt: str = ""
    video_extension_paths: list[str] = Field(default_factory=list)

    # ENV tag breakdown (parsed from env_tags for direct graph queries)
    env_location: Optional[str] = None      # outdoor, indoor, jungle, etc.
    env_distance: Optional[str] = None      # intimate, close, medium, far
    env_medium: Optional[str] = None        # radio, comms, phone, muffled
    env_intensity: Optional[str] = None     # whisper, quiet, normal, loud, shouting
    env_atmosphere: list[str] = Field(default_factory=list)  # wind, rain, static

    provenance: Provenance = Field(default_factory=Provenance)

    # Per-field provenance — sidecar map keyed by dotted field path
    # (e.g. "identity.era", "voice.accent", "associated_cast"). Empty
    # by default; writers stamp via graph.field_provenance.record_field_write
    # / stamp_field_provenance. Reads bypass this and go straight to the
    # field; provenance is metadata for forensics + targeted re-runs.
    field_provenance: dict[str, FieldProvenance] = Field(default_factory=dict)


# ─── Shot Packet ────────────────────────────────────────────────────────────

class ShotNeighborBeat(BaseModel):
    """Previous/next frame snapshot used when assembling continuity-aware prompts."""

    frame_id: Optional[str] = None
    narrative_beat: str = ""
    action_summary: str = ""
    formula_tag: Optional[str] = None
    scene_id: Optional[str] = None
    is_dialogue: bool = False


class ShotAudioTurn(BaseModel):
    """A single audible dialogue turn during the frame."""

    dialogue_id: str = ""
    cast_id: str = ""
    speaker: str = ""
    line: str = ""
    performance_direction: str = ""
    env_intensity: Optional[str] = None
    env_distance: Optional[str] = None
    env_medium: Optional[str] = None
    env_atmosphere: list[str] = Field(default_factory=list)


class ShotAudioBeat(BaseModel):
    """Audio payload for prompt assembly.

    This does not imply external TTS or lip-sync assets; it is the native-audio
    context passed into the video prompt.
    """

    dialogue_present: bool = False
    turns: list[ShotAudioTurn] = Field(default_factory=list)
    ambient_layers: list[str] = Field(default_factory=list)
    background_music: Optional[str] = None


class ShotIntent(BaseModel):
    """The directorial intent the downstream generators should preserve."""

    formula_tag: Optional[str] = None
    shot: Optional[str] = None
    angle: Optional[str] = None
    movement: Optional[str] = None
    focus: Optional[str] = None
    # Composition detail fields — authored by the enricher or the user via
    # the DetailPanel. Previously these lived only on FrameComposition and
    # never reached the prompt because ShotIntent didn't carry them.
    placement: Optional[str] = None         # Rule-of-thirds position
    grouping: Optional[str] = None          # How multiple subjects are arranged
    transition: Optional[str] = None        # Transition from previous frame
    rule: Optional[str] = None              # Composition rule applied
    dramatic_purpose: Optional[str] = None
    beat_turn: Optional[str] = None
    pov_owner: Optional[str] = None
    viewer_knowledge_delta: Optional[str] = None
    power_dynamic: Optional[str] = None
    tension_source: Optional[str] = None
    camera_motivation: Optional[str] = None
    movement_motivation: Optional[str] = None
    movement_path: Optional[str] = None
    reaction_target: Optional[str] = None


class ShotPacket(BaseModel):
    """Canonical deterministic prompt packet for a frame.

    Downstream prompt assembly reads this packet instead of re-deriving intent
    ad hoc from scattered graph fields.
    """

    frame_id: str
    scene_id: str
    sequence_index: int
    location_id: Optional[str] = None
    subject_count: int = 0
    visible_cast_ids: list[str] = Field(default_factory=list)
    visible_prop_ids: list[str] = Field(default_factory=list)
    previous_beat: Optional[ShotNeighborBeat] = None
    current_beat: str = ""
    video_optimized_prompt_block: str = ""
    next_beat: Optional[ShotNeighborBeat] = None
    continuity_deltas: list[str] = Field(default_factory=list)
    cast_invariants: list[str] = Field(default_factory=list)
    prop_invariants: list[str] = Field(default_factory=list)
    location_invariants: list[str] = Field(default_factory=list)
    blocking: list[str] = Field(default_factory=list)
    background: list[str] = Field(default_factory=list)
    shot_intent: ShotIntent = Field(default_factory=ShotIntent)
    audio: ShotAudioBeat = Field(default_factory=ShotAudioBeat)


class CastPromptNode(BaseModel):
    """Prompt-facing cast packet built from CastNode plus state variants."""

    cast_id: str
    reference_preset: str = "single_subject_full_body"
    world_prompt: str = ""
    world_fields: dict[str, str] = Field(default_factory=dict)
    identity_prompt: str = ""
    base_state_prompt: str = ""
    prompt_text: str = ""
    media_paths: list[str] = Field(default_factory=list)
    state_prompts: dict[str, str] = Field(default_factory=dict)
    state_media_paths: dict[str, str] = Field(default_factory=dict)


class LocationPromptNode(BaseModel):
    """Prompt-facing location packet built from a location or sublocation."""

    location_id: str
    reference_preset: str = "single_environment_reference"
    world_prompt: str = ""
    world_fields: dict[str, str] = Field(default_factory=dict)
    prompt_text: str = ""
    media_paths: list[str] = Field(default_factory=list)
    sublocation_prompts: dict[str, str] = Field(default_factory=dict)
    sublocation_media_paths: dict[str, str] = Field(default_factory=dict)


class PropPromptNode(BaseModel):
    """Prompt-facing prop packet built from PropNode plus state variants."""

    prop_id: str
    reference_preset: str = "single_object_reference"
    world_prompt: str = ""
    world_fields: dict[str, str] = Field(default_factory=dict)
    prompt_text: str = ""
    media_paths: list[str] = Field(default_factory=list)
    state_prompts: dict[str, str] = Field(default_factory=dict)
    state_media_paths: dict[str, str] = Field(default_factory=dict)


class FramePromptNode(BaseModel):
    """Prompt-facing frame packet with resolved visible entity ids/media."""

    frame_id: str
    parent_beat_id: str = ""
    world_prompt: str = ""
    world_fields: dict[str, str] = Field(default_factory=dict)
    prompt_text: str = ""
    visible_cast_ids: list[str] = Field(default_factory=list)
    visible_prop_ids: list[str] = Field(default_factory=list)
    location_id: str = ""
    cast_media_paths: dict[str, str] = Field(default_factory=dict)
    prop_media_paths: dict[str, str] = Field(default_factory=dict)
    location_media_paths: dict[str, str] = Field(default_factory=dict)
    cast_state_prompts: dict[str, str] = Field(default_factory=dict)
    prop_state_prompts: dict[str, str] = Field(default_factory=dict)
    location_prompt_text: str = ""
    frame: Optional[FrameNode] = None


class VideoPromptDialogueTurn(BaseModel):
    """Ordered dialogue/performance item for a video prompt packet."""

    frame_id: str = ""
    cast_id: str = ""
    speaker_id: str = ""
    speaker_tag: str = ""
    tone_delivery: str = ""
    text: str = ""
    text_coordinate: str = ""


class VideoPromptNode(BaseModel):
    """Prompt-facing video packet built directly from FrameNode fields.

    The composition order intentionally mirrors the Phase 6 handoff:
    dialogue/tone/speaker first, then the REP-authored bundle prompt, then
    frame-authored visual/audio/camera fields.
    """

    video_prompt_id: str
    frame_id: str = ""
    frame_ids: list[str] = Field(default_factory=list)
    bundle_id: str = ""
    bundle_type: str = ""
    dialogue_turns: list[VideoPromptDialogueTurn] = Field(default_factory=list)
    dialogue_text: str = ""
    dialogue_performance_prompt: str = ""
    video_bundle_prompt: str = ""
    background_visual_description: str = ""
    sfx_description: str = ""
    atmospheric_sound_description: str = ""
    shot_description: str = ""
    lighting: str = ""
    emotion: str = ""
    source_order: list[str] = Field(default_factory=lambda: [
        "dialogue",
        "tone_delivery",
        "speaker_id",
        "video_bundle_prompt",
        "background_visual_description",
        "sfx_description",
        "atmospheric_sound_description",
        "shot_description",
        "lighting",
        "emotion",
    ])
    motion_prompt: str = ""
    prompt_text: str = ""


class BeatPromptNode(BaseModel):
    """Prompt-facing beat packet containing its frame prompt ids."""

    beat_id: str
    world_prompt: str = ""
    world_fields: dict[str, str] = Field(default_factory=dict)
    prompt_text: str = ""
    frame_prompt_ids: list[str] = Field(default_factory=list)
    beat: Optional[BeatNode] = None


# ─── Storyboard Grid ─────────────────────────────────────────────────────

class ShotMatchGroup(BaseModel):
    """Frames within a storyboard grid sharing the same shot setup.
    Populated post-generation for visual consistency enforcement."""
    group_id: str                            # "smg_grid_01_00"
    frame_ids: list[str] = Field(default_factory=list)
    match_basis: str = ""                    # e.g. "F01_medium_eye_level"
    confidence: float = 0.0


class StoryboardGrid(BaseModel):
    """Sequential guidance batch of up to 6 frames.

    Used for continuity planning only. Final frames are rendered separately.
    """
    grid_id: str                             # "grid_01"
    frame_ids: list[str] = Field(default_factory=list)  # ordered, max 6
    frame_count: int = 0
    rows: int = 3
    cols: int = 3

    # Context (informational, not grouping keys)
    scene_ids: list[str] = Field(default_factory=list)  # scenes touched by this grid
    break_reason: Optional[str] = None       # "full" | "scene_break" | "large_shift" | "end"

    # Entity presence
    cast_present: list[str] = Field(default_factory=list)
    props_present: list[str] = Field(default_factory=list)

    # Cascading chain
    previous_grid_id: Optional[str] = None
    next_grid_id: Optional[str] = None

    # Storyboard generation
    storyboard_prompt_path: Optional[str] = None
    composite_image_path: Optional[str] = None    # full grid composite
    cell_image_dir: Optional[str] = None          # dir with {frame_id}.png cells
    storyboard_status: str = "pending"             # pending | generated | archived
    storyboard_history: list[str] = Field(default_factory=list)

    # Cell-to-frame mapping (cell index -> frame_id)
    cell_map: dict[int, str] = Field(default_factory=dict)  # {0: "f_001", 1: "f_002", ...}

    # Shot matching (post-generation)
    shot_match_groups: list[ShotMatchGroup] = Field(default_factory=list)
    shot_matching_status: str = "pending"    # pending | matched

    provenance: Provenance = Field(default_factory=Provenance)

    # Per-field provenance — sidecar map keyed by dotted field path
    # (e.g. "identity.era", "voice.accent", "associated_cast"). Empty
    # by default; writers stamp via graph.field_provenance.record_field_write
    # / stamp_field_provenance. Reads bypass this and go straight to the
    # field; provenance is metadata for forensics + targeted re-runs.
    field_provenance: dict[str, FieldProvenance] = Field(default_factory=dict)


# ═══════════════════════════════════════════════════════════════════════════════
# EDGES — Typed relationships between nodes
# ═══════════════════════════════════════════════════════════════════════════════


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


# ═══════════════════════════════════════════════════════════════════════════════
# THE GRAPH — Top-level container
# ═══════════════════════════════════════════════════════════════════════════════


class NarrativeGraph(BaseModel):
    """The complete narrative graph for a project.
    Morpheus builds this incrementally. Downstream agents query it."""

    schema_version: int = GRAPH_SCHEMA_VERSION

    # Root — onboarding details only
    project: ProjectNode

    # World & Visual — standalone top-level nodes (seeded before cast)
    world: WorldContext = Field(default_factory=WorldContext)
    visual: VisualDirection = Field(default_factory=VisualDirection)

    # Entity registries (base identity — static or slowly evolving)
    cast: dict[str, CastNode] = Field(default_factory=dict)
    locations: dict[str, LocationNode] = Field(default_factory=dict)
    sublocations: dict[str, SubLocationNode] = Field(default_factory=dict)
    props: dict[str, PropNode] = Field(default_factory=dict)

    # Story structure
    beats: dict[str, BeatNode] = Field(default_factory=dict)
    scenes: dict[str, SceneNode] = Field(default_factory=dict)
    frames: dict[str, FrameNode] = Field(default_factory=dict)
    dialogue: dict[str, DialogueNode] = Field(default_factory=dict)

    # Prompt-facing packets derived from canonical graph nodes.
    cast_prompt_nodes: dict[str, CastPromptNode] = Field(default_factory=dict)
    location_prompt_nodes: dict[str, LocationPromptNode] = Field(default_factory=dict)
    prop_prompt_nodes: dict[str, PropPromptNode] = Field(default_factory=dict)
    beat_prompt_nodes: dict[str, BeatPromptNode] = Field(default_factory=dict)
    frame_prompt_nodes: dict[str, FramePromptNode] = Field(default_factory=dict)
    video_prompt_nodes: dict[str, VideoPromptNode] = Field(default_factory=dict)

    # Storyboard grids (guidance-only sequential batches of up to 6 frames)
    storyboard_grids: dict[str, StoryboardGrid] = Field(default_factory=dict)

    # Per-frame state snapshots (keyed by "{entity_id}@{frame_id}")
    cast_frame_states: dict[str, CastFrameState] = Field(default_factory=dict)
    prop_frame_states: dict[str, PropFrameState] = Field(default_factory=dict)
    location_frame_states: dict[str, LocationFrameState] = Field(default_factory=dict)

    # Relationships
    edges: list[GraphEdge] = Field(default_factory=list)

    # Ordered sequences (for linear traversal)
    frame_order: list[str] = Field(default_factory=list)       # frame_ids in sequence
    beat_order: list[str] = Field(default_factory=list)        # beat_ids in sequence
    scene_order: list[str] = Field(default_factory=list)       # scene_ids in sequence
    dialogue_order: list[str] = Field(default_factory=list)    # dialogue_ids in sequence

    # ─── Graph metadata ──────────────────────────────────────────────────

    # Completeness tracking — Morpheus uses this to know what's seeded
    seeded_domains: dict[str, bool] = Field(default_factory=lambda: {
        "world_context": False,
        "visual_direction": False,
        "cast_identity": False,
        "cast_voice": False,
        "locations": False,
        "props": False,
        "scenes": False,
        "frames": False,
        "dialogue": False,
        "storyboard_grids": False,
        "cast_frame_states": False,
        "prop_frame_states": False,
        "location_frame_states": False,
        "frame_environments": False,
        "frame_compositions": False,
        "edges_relationships": False,
        "edges_continuity": False,
    })

    # Per-frame completeness (Morpheus tracks which frames are fully wired)
    frame_completeness: dict[str, dict[str, bool]] = Field(default_factory=dict)
    # Example: {"f_014": {"cast_wired": True, "location_resolved": True,
    #           "props_tracked": True, "environment": True, "composition": True,
    #           "dialogue_spans": True}}

    # Build stats
    total_tokens_used: int = 0
    build_log: list[str] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _migrate_chained_frame_groups(cls, data: Any) -> Any:
        """Migrate legacy chained_frame_groups data to storyboard_grids."""
        if not isinstance(data, dict):
            return data
        cfg = data.get("chained_frame_groups")
        if cfg and "storyboard_grids" not in data:
            grids: dict[str, dict] = {}
            for chain_id, chain_data in cfg.items():
                if isinstance(chain_data, dict):
                    cd = chain_data
                else:
                    cd = chain_data.model_dump() if hasattr(chain_data, "model_dump") else dict(chain_data)
                frame_ids = cd.get("frame_ids", [])
                n = len(frame_ids)
                if n <= 1:
                    rows, cols = 1, 1
                elif n <= 2:
                    rows, cols = 1, 2
                elif n <= 4:
                    rows, cols = 2, 2
                elif n <= 6:
                    rows, cols = 2, 3
                else:
                    rows, cols = 2, 3
                grid_id = chain_id.replace("chain_", "grid_")
                grids[grid_id] = {
                    "grid_id": grid_id,
                    "frame_ids": frame_ids,
                    "frame_count": cd.get("frame_count", n),
                    "rows": rows,
                    "cols": cols,
                    "scene_ids": [cd["scene_id"]] if cd.get("scene_id") else [],
                    "cast_present": cd.get("cast_present", []),
                    "props_present": cd.get("props_present", []),
                    "storyboard_prompt_path": cd.get("storyboard_prompt_path"),
                    "composite_image_path": cd.get("storyboard_image_path"),
                    "storyboard_status": cd.get("storyboard_status", "pending"),
                    "storyboard_history": cd.get("storyboard_history", []),
                    "cell_map": {i: fid for i, fid in enumerate(frame_ids)},
                    "provenance": cd.get("provenance", {}),
                }
            data["storyboard_grids"] = grids
            del data["chained_frame_groups"]
            # Migrate seeded_domains key
            sd = data.get("seeded_domains", {})
            if "chained_frame_groups" in sd:
                sd["storyboard_grids"] = sd.pop("chained_frame_groups")
        return data

    @model_validator(mode="after")
    def _validate_contracts(self) -> "NarrativeGraph":
        """Enforce canonical graph contracts on persisted data."""
        errors: list[str] = []

        node_registries = [
            ("cast", self.cast),
            ("location", self.locations),
            ("prop", self.props),
            ("scene", self.scenes),
            ("frame", self.frames),
            ("dialogue", self.dialogue),
            ("storyboard_grid", self.storyboard_grids),
            ("cast_frame_state", self.cast_frame_states),
            ("prop_frame_state", self.prop_frame_states),
            ("location_frame_state", self.location_frame_states),
        ]
        for registry_name, registry in node_registries:
            for node_id, node in registry.items():
                provenance = getattr(node, "provenance", None)
                source_prose_chunk = getattr(provenance, "source_prose_chunk", "")
                if not source_prose_chunk or not source_prose_chunk.strip():
                    errors.append(f"{registry_name}:{node_id} missing provenance.source_prose_chunk")

        for key, state in self.cast_frame_states.items():
            expected_key = f"{state.cast_id}@{state.frame_id}"
            if key != expected_key:
                errors.append(f"cast_frame_state key mismatch: expected {expected_key}, found {key}")
        for key, state in self.prop_frame_states.items():
            expected_key = f"{state.prop_id}@{state.frame_id}"
            if key != expected_key:
                errors.append(f"prop_frame_state key mismatch: expected {expected_key}, found {key}")
        for key, state in self.location_frame_states.items():
            expected_key = f"{state.location_id}@{state.frame_id}"
            if key != expected_key:
                errors.append(f"location_frame_state key mismatch: expected {expected_key}, found {key}")

        seen_edge_ids: set[str] = set()
        for edge in self.edges:
            expected_edge_id = canonical_edge_id(edge.source_id, edge.edge_type, edge.target_id)
            if not edge.edge_id or not edge.edge_id.strip():
                errors.append(
                    f"edge missing edge_id: {edge.source_id} --{edge.edge_type.value}--> {edge.target_id}"
                )
                continue
            if edge.edge_id != expected_edge_id:
                errors.append(
                    f"edge_id mismatch: expected {expected_edge_id}, found {edge.edge_id}"
                )
            if edge.edge_id in seen_edge_ids:
                errors.append(f"duplicate edge_id: {edge.edge_id}")
            seen_edge_ids.add(edge.edge_id)

        if errors:
            preview = "; ".join(errors[:20])
            remaining = len(errors) - min(len(errors), 20)
            if remaining > 0:
                preview += f"; ... {remaining} more"
            raise ValueError(f"Graph contract validation failed: {preview}")

        return self
