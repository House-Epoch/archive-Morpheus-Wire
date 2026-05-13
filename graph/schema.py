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
    # prompt-instruction strings in run_pipeline.py mirror this list.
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

    FrameNode.prop_visible handles normal movement, holding, and visibility.
    These variants are for operator or Stage 1 declarations where the prop
    has a distinct renderable state such as open, broken, powered, bloodied,
    or transformed.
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


# ─── Location ───────────────────────────────────────────────────────────────


class LocationNode(BaseModel):
    """A root location in the story. Child areas live in SubLocationNode.
    This is the BASE description as first established. Per-frame location
    mutations live on FrameNode background/location fields."""

    location_id: str
    name: str
    entity_type: EntityType = EntityType.LOCATION

    # Description (base state)
    description: str = ""
    size: str = ""
    structures: str = ""
    appearance: str = ""
    northfacing: str = ""
    southfacing: str = ""
    eastfacing: str = ""
    westfacing: str = ""
    exterior_view: str = ""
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
    northfacing: str = ""
    southfacing: str = ""
    eastfacing: str = ""
    westfacing: str = ""
    exterior_view: str = ""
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
    Per-frame prop placement and active variant references live on FrameNode."""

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
    staging_plan: dict[str, dict[str, Any]] = Field(default_factory=dict, exclude=True)
    provenance: Provenance = Field(default_factory=Provenance)
    field_provenance: dict[str, FieldProvenance] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def _migrate_scene_payload(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        migrated = dict(data)
        if not migrated.get("beat_id") and migrated.get("scene_id"):
            migrated["beat_id"] = migrated.get("scene_id")
        if not migrated.get("primary_location") and migrated.get("location_id"):
            migrated["primary_location"] = migrated.get("location_id")
        time_value = (
            migrated.get("time_of_day")
            or migrated.get("explicit_time")
            or ""
        )
        if hasattr(time_value, "value"):
            time_value = time_value.value
        migrated["time_of_day"] = str(time_value or "")
        return migrated

    @property
    def scene_id(self) -> str:
        return self.beat_id

    @scene_id.setter
    def scene_id(self, value: str) -> None:
        self.beat_id = value

    @property
    def location_id(self) -> str:
        return self.primary_location

    @location_id.setter
    def location_id(self, value: str) -> None:
        self.primary_location = value or ""

    @property
    def explicit_time(self) -> str:
        return self.time_of_day

    @explicit_time.setter
    def explicit_time(self, value: str) -> None:
        self.time_of_day = value or ""

    @property
    def scene_number(self) -> int:
        import re
        match = re.search(r"(?:scene|beat)_0*(\d+)", self.beat_id)
        return int(match.group(1)) if match else 0

    @property
    def frame_count(self) -> int:
        return len(self.frame_ids)

    @frame_count.setter
    def frame_count(self, _value: int) -> None:
        return None

    @property
    def title(self) -> str:
        return ""

    @property
    def int_ext(self) -> str:
        return ""

    @property
    def scene_heading(self) -> str:
        return ""

    @scene_heading.setter
    def scene_heading(self, _value: str) -> None:
        return None

    @property
    def mood_keywords(self) -> list[str]:
        return []

    @property
    def pacing(self) -> None:
        return None

    @property
    def emotional_arc(self) -> None:
        return None

    @property
    def entry_conditions(self) -> None:
        return None

    @property
    def exit_conditions(self) -> None:
        return None

    @property
    def continuity_notes(self) -> list[str]:
        return []

    @property
    def tension_score(self) -> None:
        return None

    @property
    def tension_signals(self) -> None:
        return None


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
    frame_id: str = ""
    position: str = ""
    depth: str = ""
    head_facing: str = ""
    body_facing: str = ""
    state: str = "base"
    interaction_document: str = ""
    media_path: Optional[str] = None

    # Per-frame cast facts live on the frame-owned visible record. These
    # fields replace the former per-entity sidecar snapshot.
    frame_role: CastFrameRole = CastFrameRole.BACKGROUND
    action: str = ""
    movement: str = ""
    acting_cue: str = ""
    voice_quality: str = ""
    posture: Optional[Posture] = None
    facing_direction: str = ""
    spatial_position: str = ""
    eye_direction: str = ""
    screen_position: str = ""
    looking_at: str = ""
    emotion: str = ""
    emotion_intensity: Optional[float] = None
    clothing_state: str = "base"
    clothing_current: list[str] = Field(default_factory=list)
    injury: str = ""
    hair_state: str = ""
    active_state_tag: str = "base"
    props_held: list[str] = Field(default_factory=list)
    props_interacted: list[str] = Field(default_factory=list)
    prop_relations: dict[str, str] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _sync_frame_cast_aliases(self) -> "FrameCastVisible":
        if not self.active_state_tag:
            self.active_state_tag = self.state or "base"
        if not self.state:
            self.state = self.active_state_tag or "base"
        if not self.screen_position:
            self.screen_position = self.position
        if not self.spatial_position:
            self.spatial_position = self.depth or self.position
        if not self.position:
            self.position = self.screen_position or self.spatial_position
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
        return migrated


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

    @model_validator(mode="before")
    @classmethod
    def _migrate_beat_payload(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        migrated = dict(data)
        beat_id = migrated.get("beat_id") or migrated.get("parent_beat_id") or ""
        scene_id = migrated.get("scene_id") or ""
        if beat_id and not migrated.get("parent_beat_id"):
            migrated["parent_beat_id"] = beat_id
        if not scene_id and ("beat_id" in migrated or migrated.get("parent_beat_id")):
            migrated["scene_id"] = migrated.get("parent_beat_id") or beat_id
        return migrated

    @model_validator(mode="after")
    def _sync_parent_beat_id(self) -> "FrameNode":
        if not self.parent_beat_id:
            self.parent_beat_id = self.scene_id
        if not self.scene_id:
            self.scene_id = self.parent_beat_id
        return self

    @property
    def beat_id(self) -> str:
        return self.parent_beat_id or self.scene_id

    @beat_id.setter
    def beat_id(self, value: str) -> None:
        self.parent_beat_id = value or ""
        self.scene_id = self.parent_beat_id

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
    dialogue_environment: FrameDialogueEnvironment = Field(default_factory=FrameDialogueEnvironment)
    background_visual_description: str = ""
    sfx_description: str = ""
    atmospheric_sound_description: str = ""
    shot_description: str = ""
    lighting: str = ""
    emotion: str = ""
    location_condition_modifiers: list[str] = Field(default_factory=list)
    location_atmosphere_override: str = ""
    location_lighting_override: str = ""
    location_damage_level: str = "none"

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
    estimated_dialogue_duration_sec: Optional[float] = None
    primary_clip_duration_sec: Optional[float] = None
    video_extension_required: bool = False
    video_extension_count: int = 0
    video_extension_total_duration_sec: float = 0.0
    video_extension_paths: list[str] = Field(default_factory=list)
    video_extension_prompts: list[str] = Field(default_factory=list)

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

    @model_validator(mode="before")
    @classmethod
    def _migrate_beat_payload(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        migrated = dict(data)
        if not migrated.get("scene_id") and "beat_id" in migrated:
            migrated["scene_id"] = migrated.get("beat_id")
        return migrated

    @property
    def beat_id(self) -> str:
        return self.scene_id

    @beat_id.setter
    def beat_id(self, value: str) -> None:
        self.scene_id = value or ""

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

    @model_validator(mode="before")
    @classmethod
    def _migrate_beat_payload(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        migrated = dict(data)
        if not migrated.get("scene_id") and "beat_id" in migrated:
            migrated["scene_id"] = migrated.get("beat_id")
        return migrated

    @property
    def beat_id(self) -> Optional[str]:
        return self.scene_id

    @beat_id.setter
    def beat_id(self, value: Optional[str]) -> None:
        self.scene_id = value or None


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

    @model_validator(mode="before")
    @classmethod
    def _migrate_beat_payload(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        migrated = dict(data)
        if not migrated.get("scene_id") and "beat_id" in migrated:
            migrated["scene_id"] = migrated.get("beat_id")
        return migrated

    @property
    def beat_id(self) -> str:
        return self.scene_id

    @beat_id.setter
    def beat_id(self, value: str) -> None:
        self.scene_id = value or ""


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

    # Compatibility context: stores beat IDs until StoryboardGrid is removed.
    scene_ids: list[str] = Field(default_factory=list)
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


def _legacy_model_dict(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return dict(value)
    if hasattr(value, "model_dump"):
        return value.model_dump(mode="json")
    try:
        return dict(value)
    except Exception:
        return {}


def _legacy_state_items(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, dict):
        raw_items = value.values()
    elif isinstance(value, list):
        raw_items = value
    else:
        raw_items = []
    return [_legacy_model_dict(item) for item in raw_items]


def _ensure_frame_payload(frames: dict[str, Any], frame_id: str) -> dict[str, Any] | None:
    frame = frames.get(frame_id)
    if frame is None:
        return None
    if isinstance(frame, dict):
        return frame
    if hasattr(frame, "model_dump"):
        payload = frame.model_dump(mode="json")
        frames[frame_id] = payload
        return payload
    return None


def _upsert_frame_cast_payload(frame: dict[str, Any], state: dict[str, Any]) -> None:
    cast_id = str(state.get("cast_id") or "").strip()
    if not cast_id:
        return
    records = frame.setdefault("cast_visible", [])
    if not isinstance(records, list):
        records = []
        frame["cast_visible"] = records
    existing = next(
        (item for item in records if isinstance(item, dict) and item.get("cast_id") == cast_id),
        None,
    )
    if existing is None:
        existing = {"cast_id": cast_id}
        records.append(existing)
    existing["frame_id"] = str(state.get("frame_id") or "")
    field_map = {
        "frame_role": "frame_role",
        "action": "action",
        "movement": "movement",
        "acting_cue": "acting_cue",
        "voice_quality": "voice_quality",
        "posture": "posture",
        "facing_direction": "facing_direction",
        "spatial_position": "spatial_position",
        "eye_direction": "eye_direction",
        "screen_position": "screen_position",
        "looking_at": "looking_at",
        "emotion": "emotion",
        "emotion_intensity": "emotion_intensity",
        "clothing_state": "clothing_state",
        "clothing_current": "clothing_current",
        "injury": "injury",
        "hair_state": "hair_state",
        "active_state_tag": "active_state_tag",
        "props_held": "props_held",
        "props_interacted": "props_interacted",
        "prop_relations": "prop_relations",
    }
    for source_key, target_key in field_map.items():
        value = state.get(source_key)
        if value not in (None, "", []):
            existing[target_key] = value
    active_state = str(existing.get("active_state_tag") or existing.get("state") or "base")
    existing["state"] = active_state
    existing["active_state_tag"] = active_state
    if state.get("screen_position") and not existing.get("position"):
        existing["position"] = state["screen_position"]
    if state.get("spatial_position") and not existing.get("depth"):
        existing["depth"] = state["spatial_position"]
    if state.get("eye_direction") and not existing.get("head_facing"):
        existing["head_facing"] = state["eye_direction"]
    if state.get("facing_direction") and not existing.get("body_facing"):
        existing["body_facing"] = state["facing_direction"]
    interaction_parts = [
        state.get("action"),
        state.get("movement"),
        state.get("acting_cue"),
    ]
    if not existing.get("interaction_document"):
        existing["interaction_document"] = "; ".join(
            str(part).strip() for part in interaction_parts if str(part or "").strip()
        )
    cast_ids = frame.setdefault("cast_ids", [])
    if isinstance(cast_ids, list) and cast_id not in cast_ids:
        cast_ids.append(cast_id)
    if state.get("emotion") and not frame.get("emotion"):
        frame["emotion"] = state["emotion"]


def _upsert_frame_prop_payload(frame: dict[str, Any], state: dict[str, Any]) -> None:
    prop_id = str(state.get("prop_id") or "").strip()
    if not prop_id:
        return
    records = frame.setdefault("prop_visible", [])
    if not isinstance(records, list):
        records = []
        frame["prop_visible"] = records
    existing = next(
        (item for item in records if isinstance(item, dict) and item.get("prop_id") == prop_id),
        None,
    )
    if existing is None:
        existing = {"prop_id": prop_id}
        records.append(existing)
    existing["frame_id"] = str(state.get("frame_id") or "")
    for key in (
        "holder_cast_id",
        "condition",
        "condition_detail",
        "spatial_position",
        "screen_position",
        "visibility",
        "size_hint",
        "frame_role",
        "interacting_cast",
    ):
        value = state.get(key)
        if value not in (None, "", []):
            existing[key] = value
    if not existing.get("condition_or_action"):
        existing["condition_or_action"] = " ".join(
            str(part).strip()
            for part in (
                state.get("condition_detail"),
                state.get("condition"),
                state.get("spatial_position"),
            )
            if str(part or "").strip()
        )
    prop_ids = frame.setdefault("prop_ids", [])
    if isinstance(prop_ids, list) and prop_id not in prop_ids:
        prop_ids.append(prop_id)


def _apply_frame_location_payload(frame: dict[str, Any], state: dict[str, Any]) -> None:
    if state.get("condition_modifiers"):
        frame["location_condition_modifiers"] = list(state.get("condition_modifiers") or [])
    if state.get("atmosphere_override"):
        frame["location_atmosphere_override"] = state["atmosphere_override"]
    if state.get("lighting_override"):
        frame["location_lighting_override"] = state["lighting_override"]
    if state.get("damage_level"):
        frame["location_damage_level"] = state["damage_level"]
    background_parts = [
        frame.get("background_visual_description"),
        "; ".join(frame.get("location_condition_modifiers") or []),
        frame.get("location_atmosphere_override"),
        frame.get("location_lighting_override"),
        "" if frame.get("location_damage_level") in (None, "", "none") else f"damage={frame.get('location_damage_level')}",
    ]
    frame["background_visual_description"] = "; ".join(
        str(part).strip() for part in background_parts if str(part or "").strip()
    )


def _coerce_beat_registry(value: Any) -> dict[str, BeatNode]:
    if isinstance(value, dict):
        raw_items = value.items()
    elif isinstance(value, list):
        raw_items = ((None, item) for item in value)
    else:
        raw_items = []

    beats: dict[str, BeatNode] = {}
    for raw_id, payload in raw_items:
        data = _legacy_model_dict(payload)
        if raw_id and not data.get("beat_id") and not data.get("scene_id"):
            data["beat_id"] = str(raw_id)
        beat = BeatNode.model_validate(data)
        beats[beat.beat_id] = beat
    return beats


# ═══════════════════════════════════════════════════════════════════════════════
# THE GRAPH — Top-level container
# ═══════════════════════════════════════════════════════════════════════════════


class NarrativeGraph(BaseModel):
    """The complete narrative graph for a project.
    Morpheus builds this incrementally. Downstream agents query it."""

    schema_version: int = GRAPH_SCHEMA_VERSION

    @model_validator(mode="before")
    @classmethod
    def _migrate_dialogue_registry_to_frames(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        migrated = dict(data)
        frames = migrated.get("frames")
        dialogue = migrated.get("dialogue")
        if not isinstance(frames, dict) or not isinstance(dialogue, dict):
            return migrated

        def _as_dict(value: Any) -> dict[str, Any]:
            if isinstance(value, dict):
                return dict(value)
            if hasattr(value, "model_dump"):
                return value.model_dump(mode="json")
            return {}

        for dialogue_id, raw_node in dialogue.items():
            node = _as_dict(raw_node)
            if not node:
                continue
            target_frame_id = str(
                node.get("primary_visual_frame")
                or node.get("start_frame")
                or node.get("frame_id")
                or ""
            ).strip()
            frame = frames.get(target_frame_id)
            if not isinstance(frame, dict):
                continue

            turn = {
                "speaker_tag": node.get("speaker") or node.get("speaker_tag") or "",
                "cast_id": node.get("cast_id") or "",
                "tone_delivery": node.get("performance_direction") or node.get("tone_delivery") or "",
                "text": node.get("raw_line") or node.get("line") or node.get("text") or "",
                "text_coordinate": node.get("dialogue_id") or str(dialogue_id),
            }
            existing_turns = frame.get("dialogue")
            if not isinstance(existing_turns, list):
                existing_turns = []
            existing_coordinates = {
                str(_as_dict(item).get("text_coordinate") or _as_dict(item).get("dialogue_id") or "")
                for item in existing_turns
            }
            if turn["text"] and turn["text_coordinate"] not in existing_coordinates:
                frame["dialogue"] = [*existing_turns, turn]

            dialogue_ids = frame.get("dialogue_ids")
            if not isinstance(dialogue_ids, list):
                dialogue_ids = []
            if str(dialogue_id) not in dialogue_ids:
                frame["dialogue_ids"] = [*dialogue_ids, str(dialogue_id)]

            frame["is_dialogue"] = True
            if not frame.get("text_coordinate"):
                frame["text_coordinate"] = turn["text_coordinate"]
            if not frame.get("speaker_tag"):
                frame["speaker_tag"] = turn["speaker_tag"]
            if not frame.get("tone_delivery"):
                frame["tone_delivery"] = turn["tone_delivery"]

            dialogue_environment = frame.get("dialogue_environment")
            if not isinstance(dialogue_environment, dict):
                dialogue_environment = {}
            if not dialogue_environment.get("medium") and node.get("env_medium"):
                dialogue_environment["medium"] = node.get("env_medium")
            if not dialogue_environment.get("intensity") and node.get("env_intensity"):
                dialogue_environment["intensity"] = node.get("env_intensity")
            if not dialogue_environment.get("atmosphere") and node.get("env_atmosphere"):
                dialogue_environment["atmosphere"] = node.get("env_atmosphere")
            if dialogue_environment:
                frame["dialogue_environment"] = dialogue_environment

            if node.get("estimated_duration_sec") is not None and frame.get("estimated_dialogue_duration_sec") is None:
                frame["estimated_dialogue_duration_sec"] = node.get("estimated_duration_sec")
            if node.get("primary_clip_duration_sec") is not None and frame.get("primary_clip_duration_sec") is None:
                frame["primary_clip_duration_sec"] = node.get("primary_clip_duration_sec")
            for source_key, frame_key in (
                ("video_extension_required", "video_extension_required"),
                ("video_extension_count", "video_extension_count"),
                ("video_extension_total_duration_sec", "video_extension_total_duration_sec"),
            ):
                if node.get(source_key) not in (None, "", []) and frame.get(frame_key) in (None, "", [], 0, False):
                    frame[frame_key] = node.get(source_key)
            if node.get("video_extension_paths") and not frame.get("video_extension_paths"):
                frame["video_extension_paths"] = node.get("video_extension_paths")
            if node.get("video_extension_prompts") and not frame.get("video_extension_prompts"):
                frame["video_extension_prompts"] = node.get("video_extension_prompts")
            elif node.get("video_extension_prompt") and not frame.get("video_extension_prompts"):
                frame["video_extension_prompts"] = [node.get("video_extension_prompt")]

        migrated["frames"] = frames
        return migrated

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

    # Relationships
    edges: list[GraphEdge] = Field(default_factory=list)

    # Ordered sequences (for linear traversal)
    frame_order: list[str] = Field(default_factory=list)       # frame_ids in sequence
    beat_order: list[str] = Field(default_factory=list)        # beat_ids in sequence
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

    @property
    def scenes(self) -> dict[str, BeatNode]:
        return self.beats

    @scenes.setter
    def scenes(self, value: Any) -> None:
        self.beats = _coerce_beat_registry(value)

    @property
    def scene_order(self) -> list[str]:
        return self.beat_order

    @scene_order.setter
    def scene_order(self, value: Any) -> None:
        self.beat_order = list(value or [])

    @model_validator(mode="before")
    @classmethod
    def _migrate_legacy_scenes_to_beats(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        migrated = dict(data)
        scenes = migrated.pop("scenes", None)
        if scenes and not migrated.get("beats"):
            migrated["beats"] = {
                beat_id: beat.model_dump(mode="json")
                for beat_id, beat in _coerce_beat_registry(scenes).items()
            }
        scene_order = migrated.pop("scene_order", None)
        if scene_order and not migrated.get("beat_order"):
            migrated["beat_order"] = list(scene_order)
        seeded = migrated.get("seeded_domains")
        if isinstance(seeded, dict) and "scenes" in seeded and "beats" not in seeded:
            seeded["beats"] = seeded["scenes"]
        return migrated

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

    @model_validator(mode="before")
    @classmethod
    def _migrate_legacy_frame_sidecars(cls, data: Any) -> Any:
        """Fold legacy per-entity frame state payloads into FrameNode records."""
        if not isinstance(data, dict):
            return data
        frames = data.get("frames")
        if not isinstance(frames, dict):
            return data

        for state in _legacy_state_items(data.get("cast_frame_states")):
            frame_id = str(state.get("frame_id") or "").strip()
            frame = _ensure_frame_payload(frames, frame_id)
            if frame is not None:
                _upsert_frame_cast_payload(frame, state)
        for state in _legacy_state_items(data.get("prop_frame_states")):
            frame_id = str(state.get("frame_id") or "").strip()
            frame = _ensure_frame_payload(frames, frame_id)
            if frame is not None:
                _upsert_frame_prop_payload(frame, state)
        for state in _legacy_state_items(data.get("location_frame_states")):
            frame_id = str(state.get("frame_id") or "").strip()
            frame = _ensure_frame_payload(frames, frame_id)
            if frame is not None:
                _apply_frame_location_payload(frame, state)

        data.pop("cast_frame_states", None)
        data.pop("prop_frame_states", None)
        data.pop("location_frame_states", None)
        seeded = data.get("seeded_domains")
        if isinstance(seeded, dict):
            seeded.pop("cast_frame_states", None)
            seeded.pop("prop_frame_states", None)
            seeded.pop("location_frame_states", None)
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
        ]
        for registry_name, registry in node_registries:
            for node_id, node in registry.items():
                provenance = getattr(node, "provenance", None)
                source_prose_chunk = getattr(provenance, "source_prose_chunk", "")
                if not source_prose_chunk or not source_prose_chunk.strip():
                    errors.append(f"{registry_name}:{node_id} missing provenance.source_prose_chunk")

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
