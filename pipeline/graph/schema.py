"""
Morpheus Wire Narrative Graph — Schema Definition
=================================================

The active Stage 1 contract is the simplified manifest graph plus PromptNodes.
PromptNodes are the handoff surface for image and video prompts.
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

from typing import Any, Optional
from pydantic import BaseModel, Field, model_validator

# Per-field provenance — sidecar map keyed by dotted field path. See
# graph/field_provenance.py for the writer-side helper. Imported here
# so node classes below can declare a `field_provenance` slot of the
# right type without paying the helper-module import cost up-front.
from pipeline.graph.field_provenance import FieldProvenance
from pipeline.graph.schema_enums import (
    CastFrameRole,
    CastStateTag,
    EdgeType,
    EmotionalArc,
    EntityType,
    FramingTier,
    LightingDirection,
    LightingQuality,
    NarrativeRole,
    Posture,
    PropFrameRole,
    PropRelation,
    TimeOfDay,
)
from pipeline.graph.schema_migrations import (
    _coerce_beat_registry,
    _migrate_legacy_frame_wrappers,
    migrate_dialogue_registry_to_frames,
    migrate_legacy_frame_sidecars,
    migrate_legacy_scenes_to_beats,
)
from pipeline.graph.schema_support import (
    CastAgeVariant,
    CastStateVariant,
    CastVoice,
    Floorplan,
    FrameCastVisible,
    FrameDialogueEnvironment,
    FrameDialogueTurn,
    FramePropVisible,
    FrameSceneIntent,
    FrameSensitivityHints,
    GraphEdge,
    LandmarkRecord,
    LocationDirectionVariant,
    PropStateVariant,
    Provenance,
    SpeciesRecord,
    VideoPromptDialogueTurn,
    canonical_edge_id,
    resolve_cast_state_tag,
)
from pipeline.graph.sketch_types import (
    ActContainer,
    BeatAttachment,
    CompositionSeed,
    CorrectionOp,
    CulledItem,
    EntityPresenceRecord,
    SketchMeta,
    TemporalStateSlot,
)


# Field-migration version for payload shape (legacy wrappers, dialogue registry, …).
# Distinct from ontology version `NarrativeGraph.graph_schema_version` (Scene→Beat→Frame).
# See docs/REFACTOR_END_STATE_DATA_FLOW_AND_SCHEMA.md §13.
GRAPH_SCHEMA_VERSION = 3

# Ontology versions (graph_schema_version on NarrativeGraph root).
# 1 = live beat-as-scene; 2 = Scene → Beat → Frame(camera).
GRAPH_ONTOLOGY_VERSION_V1 = 1
GRAPH_ONTOLOGY_VERSION_V2 = 2


# ═══════════════════════════════════════════════════════════════════════════════
# ENUMS — Controlled vocabularies
# ═══════════════════════════════════════════════════════════════════════════════


# ═══════════════════════════════════════════════════════════════════════════════
# PROVENANCE — Attached to every node and edge for error tracing
# ═══════════════════════════════════════════════════════════════════════════════


# ═══════════════════════════════════════════════════════════════════════════════
# NODE TYPES — Graph node models
# ═══════════════════════════════════════════════════════════════════════════════


# ─── Project / World ─────────────────────────────────────────────────────────

class WorldContext(BaseModel):
    """Global world parameters. One per project.

    ACTIVE FIELDS (Stage 1 manifest + Stage 2 node-REP consume):
      era, culture, technology_level, world_description, visuals,
      architecture_style, principles
    DEPRECATED (excluded from operational schema; not tracked by Stage 2;
    kept here for backward-compat with downstream code):
      current_period, calendar_system, clothing_norms, traditions, social_norms,
      governance, laws, social_structure, biome, regions, climate,
      technology_items, infrastructure, central_conflict, conflict_factions,
      conflict_stakes, genre, mood, themes, species, species_traits,
      color_palette, lighting_style, flora_desc
    """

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
    visuals: Optional[str] = None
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

    # Structured species declarations. Non-human cast (CastNode.species
    # != "human") reference one of these by tag. Renderer reads anatomy
    # as the cast baseline before applying state-specific wardrobe.
    # Distinct from the deprecated free-text `species`/`species_traits`
    # fields above.
    species_records: list[SpeciesRecord] = Field(default_factory=list)

    provenance: Provenance = Field(default_factory=Provenance)

    # Per-field provenance — sidecar map keyed by dotted field path
    # (e.g. "identity.era", "voice.accent", "associated_cast"). Empty
    # by default; writers stamp via graph.field_provenance.record_field_write
    # / stamp_field_provenance. Reads bypass this and go straight to the
    # field; provenance is metadata for forensics + targeted re-runs.
    field_provenance: dict[str, FieldProvenance] = Field(default_factory=dict)


class VisualDirection(BaseModel):
    """Project-level visual direction.
    Sourced from MorpheusWire scene_coordinator visual_analysis."""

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


class StorySpine(BaseModel):
    """Whole-piece narrative spine (Q1).

    Authored by hermetic Stage 1 skeleton (and later story claim). Lives on
    ``NarrativeGraph.story_spine`` so old snapshots load with empty defaults.
    """

    logline: str = ""
    arc: list[str] = Field(default_factory=list)  # 3–7 movement sentences
    throughline: str = ""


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
    # Optional mirror of graph.story_spine for project-scoped reads; prefer
    # NarrativeGraph.story_spine as the canonical store (Q1).
    story_spine: Optional[StorySpine] = None
    provenance: Provenance = Field(default_factory=Provenance)

    # Per-field provenance — sidecar map keyed by dotted field path
    # (e.g. "identity.era", "voice.accent", "associated_cast"). Empty
    # by default; writers stamp via graph.field_provenance.record_field_write
    # / stamp_field_provenance. Reads bypass this and go straight to the
    # field; provenance is metadata for forensics + targeted re-runs.
    field_provenance: dict[str, FieldProvenance] = Field(default_factory=dict)


# ─── Cast ────────────────────────────────────────────────────────────────────

class CastIdentity(BaseModel):
    """Static identity fields — physical appearance.

    ACTIVE FIELDS (Stage 1 manifest + Stage 2 node-REP consume):
      species, age_descriptor, gender, ethnicity, build, skin, hair_length,
      hair_style, hair_color, physical_description, era, cultural_grounding,
      head, eyes, hair, face, stature, upperbody, lowerbody
    DEPRECATED (excluded from operational schema):
      clothing, clothing_style, clothing_fabric, clothing_fit, footwear,
      accessories, wardrobe_description (wardrobe baseline now lives in
      CastStateVariant per-context; no separate baseline)
    """

    # Physical (from Lucid Lines EntityFields)
    species: str = "human"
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

    # DEPRECATED — Wardrobe baseline moved to CastStateVariant per appearance.
    clothing: list[str] = Field(default_factory=list, exclude=True)
    clothing_style: Optional[str] = Field(default=None, exclude=True)
    clothing_fabric: Optional[str] = Field(default=None, exclude=True)
    clothing_fit: Optional[str] = Field(default=None, exclude=True)
    footwear: Optional[str] = Field(default=None, exclude=True)
    accessories: list[str] = Field(default_factory=list, exclude=True)

    # Full text description (for image generation prompts)
    physical_description: str = Field(default="", exclude=True)
    # DEPRECATED — wardrobe_description moved to CastStateVariant per appearance.
    wardrobe_description: str = Field(default="", exclude=True)

    # World-lock fields (AUDIT-2 from 2026-05-02 audit) — Phase 2
    # entity_enrichment writes the era + cultural_grounding into the
    # outline_skeleton.md ///CAST tag and now ALSO lifts them onto the
    # structured CastIdentity so downstream consumers (prompt_assembler,
    # reference_collector, validators) can read them without re-parsing
    # the skeleton text. Empty-string sentinel = "not enriched yet".
    era: str = Field(default="", exclude=True)
    cultural_grounding: str = Field(default="", exclude=True)


class CastNode(BaseModel):
    """A character in the story.

    ACTIVE FIELDS (Stage 1 manifest + Stage 2 node-REP consume):
      cast_id, name, display_name, source_name, entity_type,
      identity (→ CastIdentity), state_variants (→ CastStateVariant)
    DEPRECATED (excluded from operational schema, kept for back-compat):
      voice (→ CastVoice — cast voice no longer done),
      personality, role, arc_summary, story_summary, voice_notes,
      relationships, importance_score, dialogue_line_count, scene_count,
      first_appearance, scenes_present
    """

    cast_id: str
    name: str
    display_name: str = ""
    source_name: str = ""
    entity_type: EntityType = EntityType.CAST

    # Top-level identity fields promoted from CastIdentity for the new
    # plan schema. Default empty so legacy CastNode payloads without
    # these keys keep deserializing. `identity.*` continues to carry the
    # detailed physical fields (head/eyes/hair/face/etc.).
    species: str = "human"          # "human" default; non-human references a SpeciesRecord by tag
    age: str = ""                   # concrete age or band (e.g. "16", "mid_30s", "elderly")
    summary: str = ""

    identity: CastIdentity = Field(default_factory=CastIdentity)

    # Optional age variants — flashback, time-skip, or parallel-lineage
    # presentations. Keyed by variant tag. Each variant may set `owner`
    # to another cast's tag when the variant is authored from that cast's
    # narrative perspective (e.g. an adult cast's recollection of a child
    # variant); empty owner means the variant belongs to its containing
    # cast (the default).
    age_variants: dict[str, CastAgeVariant] = Field(default_factory=dict)

    # DEPRECATED — CastVoice work no longer performed by Stage 2.
    voice: CastVoice = Field(default_factory=CastVoice, exclude=True)

    # DEPRECATED — Narrative fields not tracked by Stage 2.
    personality: str = Field(default="", exclude=True)
    role: str = Field(default="supporting", exclude=True)
    arc_summary: str = Field(default="", exclude=True)
    story_summary: str = Field(default="", exclude=True)
    voice_notes: str = Field(default="", exclude=True)
    relationships: list[dict] = Field(default_factory=list, exclude=True)

    # DEPRECATED — Legacy/derived graph metrics. Kept readable on old graph
    # instances but excluded from the forward operational schema.
    importance_score: float = Field(default=0.0, exclude=True)
    dialogue_line_count: int = Field(default=0, exclude=True)
    scene_count: int = Field(default=0, exclude=True)
    first_appearance: Optional[str] = Field(default=None, exclude=True)
    scenes_present: list[str] = Field(default_factory=list, exclude=True)

    # Generation tracking
    composite_path: Optional[str] = None
    composite_status: Optional[str] = None

    # Storage (populated by persistence assets after unlink-after-sync)
    storage_object_path: Optional[str] = None  # e.g. "proj-abc/cast/composites/char_ref.png"
    storage_bucket: Optional[str] = None        # e.g. "project-assets"

    # State variant tracking
    state_variants: dict[str, CastStateVariant] = Field(default_factory=dict)

    # ── Sketch layer (Lucid-merge Tier A/B) — additive, empty on legacy ──
    sketch_status: str = "proposed"  # proposed|confirmed|provisional|culled_restored|dropped
    extract_confidence: float = 0.0
    mention_count: int = 0
    significance: str = ""
    aliases: list[str] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)
    merged_from: list[str] = Field(default_factory=list)
    version_hash: str = ""
    breadcrumb: str = ""
    sub_entry_categories: list[str] = Field(default_factory=list)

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
        species = (self.species or "").strip()
        identity_species = (getattr(self.identity, "species", "") or "").strip()
        if species and species.lower() != "human":
            resolved_species = species
        elif identity_species and identity_species.lower() != "human":
            resolved_species = identity_species
        else:
            resolved_species = species or identity_species or "human"
        self.species = resolved_species
        self.identity.species = resolved_species
        return self


# ─── Location ───────────────────────────────────────────────────────────────


class LocationNode(BaseModel):
    """A root location in the story.

    ACTIVE FIELDS (Stage 1 manifest + Stage 2 node-REP consume):
      location_id, name, entity_type, description, size, structures,
      appearance, northfacing, southfacing, eastfacing, westfacing,
      exterior_view, era, culture, technology_level, world_description,
      architecture_style, principles
    DEPRECATED (excluded from operational schema):
      atmosphere, narrative_purpose, story_summary, mood_per_scene,
      material_palette, architecture_keywords, flora, time_of_day_variants,
      location_type
    Per-frame location mutations live on FrameNode location fields and the
    location/sublocation reference images, not here. The location reference
    image is the static background; FrameNode.background_visual_description
    carries the full background visual description text used in prompt
    assembly.
    """

    location_id: str
    name: str
    entity_type: EntityType = EntityType.LOCATION

    # Description (base state)
    summary: str = ""
    description: str = ""
    size: str = ""
    structures: str = ""
    appearance: str = ""
    northfacing: str = ""
    southfacing: str = ""
    eastfacing: str = ""
    westfacing: str = ""
    exterior_view: str = ""
    # Room-intent (REQUIRED, authoritative): the LLM-authored top-down floorplan
    # (Phase 1) IS the location geometry — the engine renders the rough directional
    # grid and solves all screen geometry from it. Replaces the legacy screen-space
    # directional path. Defaulted only so pre-refactor snapshots still load.
    floorplan: Optional[Floorplan] = None
    # DEPRECATED
    atmosphere: str = Field(default="", exclude=True)
    narrative_purpose: str = Field(default="", exclude=True)
    story_summary: str = Field(default="", exclude=True)

    # DEPRECATED — Visual / mood metadata moved to Frame-Atmosphere-REP per frame.
    material_palette: list[str] = Field(default_factory=list, exclude=True)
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
    # DEPRECATED — `principles` removed from LocationNode (kept on world only).
    principles: str = Field(default="", exclude=True)

    # Per-scene mood
    mood_per_scene: dict[str, str] = Field(default_factory=dict, exclude=True)
    time_of_day_variants: list[str] = Field(default_factory=list, exclude=True)

    # Usage tracking
    scenes_used: list[str] = Field(default_factory=list)

    # Generation tracking
    primary_image_path: Optional[str] = None
    image_status: Optional[str] = None

    # Storage (populated by persistence assets after unlink-after-sync)
    storage_object_path: Optional[str] = None  # e.g. "proj-abc/locations/primary/loc_id.png"
    storage_bucket: Optional[str] = None        # e.g. "project-assets"

    # Persisted CANONICAL directional views (cardinal facing → cell), first-class
    # node state mirroring cast/prop state_variants. Populated by
    # mark_location_direction_variant_asset after the directional grid is cut;
    # ReferenceImageCollector._resolve_location prefers these over the ephemeral
    # grid-cut crops. See LocationDirectionVariant. Absent → grid-cut fallback.
    direction_variants: dict[str, LocationDirectionVariant] = Field(default_factory=dict)

    # ── Sketch layer (Lucid-merge Tier A/B) ──
    sketch_status: str = "proposed"
    extract_confidence: float = 0.0
    mention_count: int = 0
    significance: str = ""
    aliases: list[str] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)
    merged_from: list[str] = Field(default_factory=list)
    version_hash: str = ""
    breadcrumb: str = ""
    sub_entry_categories: list[str] = Field(default_factory=list)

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
    summary: str = ""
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

    # LLM-authored normalized position of this sub-location WITHIN its parent root
    # floorplan (-1..1, room-center origin; matches the floorplan coordinate space
    # the cold item-placer uses). Sub-locations are FIRST-CLASS: this anchor
    # positions the directional cardinal cameras for the sub's own 2x2 grid so each
    # sub is its own directional view of the shared room. Default (0,0)=room center
    # keeps legacy / un-authored sub-locations rendering from the room center.
    position_x: float = 0.0
    position_z: float = 0.0

    # Room-intent floorplan for THIS sub-location when it is a distinct room (not a
    # sub-region of the parent). The Phase-2 set-designer authors a floorplan per
    # scene keyed to the scene's (sub)location id; Phase-3 hydrates it here via
    # _attach_location_floorplans. When present, the directional engine solves the
    # sub's OWN room (resolve_floorplan_location returns the sub) and its grid is
    # generated room-centered from it — giving each sub-location a DISTINCT grid.
    # Absent → the sub borrows the parent root's floorplan + its position anchor.
    floorplan: Optional[Floorplan] = None

    # Persisted CANONICAL directional views (cardinal facing → cell), first-class
    # node state mirroring cast/prop state_variants. Populated by
    # mark_location_direction_variant_asset after this sub's directional grid is
    # cut; _resolve_location prefers these over the ephemeral grid-cut crops. See
    # LocationDirectionVariant. Absent → grid-cut fallback (backward compatible).
    direction_variants: dict[str, LocationDirectionVariant] = Field(default_factory=dict)

    # Architectural / scenic features pinned to this sub-location. Adopted
    # from PR-86 `LandmarkRecord` (§3.3) so cinematographers reference
    # concrete elements ("the carved peony lattice door on the east wall")
    # instead of inventing them per frame.
    landmarks: list[LandmarkRecord] = Field(default_factory=list)

    provenance: Provenance = Field(default_factory=Provenance)
    field_provenance: dict[str, FieldProvenance] = Field(default_factory=dict)


# ─── Prop ────────────────────────────────────────────────────────────────────

class PropNode(BaseModel):
    """A narratively significant object. BASE description — pristine state.

    ACTIVE FIELDS (Stage 1 manifest + Stage 2 node-REP consume):
      prop_id, name, entity_type, description, appearance, use, states,
      story_summary, material_context, state_variants, era, culture,
      associated_cast, scenes_used, introduction_frame
    DEPRECATED (excluded from operational schema):
      narrative_significance, technology_level, world_description,
      architecture_style, principles
    Per-frame prop placement lives on FrameNode/FramePropVisible, not here.
    """

    prop_id: str
    name: str
    entity_type: EntityType = EntityType.PROP

    description: str = ""                   # Base physical description (intact state)
    summary: str = ""
    appearance: str = ""
    use: str = ""
    states: list[str] = Field(default_factory=list)
    # DEPRECATED
    narrative_significance: str = Field(default="", exclude=True)
    story_summary: str = ""
    material_context: list[str] = Field(default_factory=list, exclude=True)
    state_variants: dict[str, PropStateVariant] = Field(default_factory=dict)

    # World fields — era + culture lifted from world_lock deterministically.
    era: str = ""
    culture: str = ""
    # DEPRECATED — props no longer carry their own copies of world-level fields.
    technology_level: str = Field(default="", exclude=True)
    world_description: str = Field(default="", exclude=True)
    architecture_style: str = Field(default="", exclude=True)
    principles: str = Field(default="", exclude=True)

    # Ownership tracking (temporal)
    associated_cast: list[str] = Field(default_factory=list, exclude=True)   # cast_ids
    scenes_used: list[str] = Field(default_factory=list)
    introduction_frame: Optional[str] = Field(default=None, exclude=True)

    # Generation tracking
    image_path: Optional[str] = None
    image_status: Optional[str] = None          # "generated" once mark_prop_asset runs (parity with LocationNode.image_status)

    # Storage (populated by persistence assets after unlink-after-sync)
    storage_object_path: Optional[str] = None  # e.g. "proj-abc/props/generated/prop_id.png"
    storage_bucket: Optional[str] = None        # e.g. "project-assets"

    # ── Sketch layer (Lucid-merge Tier A/B) ──
    sketch_status: str = "proposed"
    extract_confidence: float = 0.0
    mention_count: int = 0
    significance: str = ""
    aliases: list[str] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)
    merged_from: list[str] = Field(default_factory=list)
    version_hash: str = ""
    breadcrumb: str = ""
    sub_entry_categories: list[str] = Field(default_factory=list)

    provenance: Provenance = Field(default_factory=Provenance)

    # Per-field provenance — sidecar map keyed by dotted field path
    # (e.g. "identity.era", "voice.accent", "associated_cast"). Empty
    # by default; writers stamp via graph.field_provenance.record_field_write
    # / stamp_field_provenance. Reads bypass this and go straight to the
    # field; provenance is metadata for forensics + targeted re-runs.
    field_provenance: dict[str, FieldProvenance] = Field(default_factory=dict)


class SceneNode(BaseModel):
    """Continuous place/time block (ontology v2).

    In live v1 graphs this role was filled by scene-shaped ``BeatNode`` entries
    (``graph_schema_version`` 1). After v1→v2 migration, those keep their string
    ids under this type; type/kind distinguishes them — no mass ``scene_*`` rename.

    Narrative fields (Q1): ``scene_intent``, ``entry_state``, ``exit_state``,
    ``arc_position`` — same semantics as scene-shaped BeatNode fields under
    dual-read.
    """

    scene_id: str
    title: str = ""
    time_of_day: str = ""
    primary_location: str = ""
    cast_present: list[str] = Field(default_factory=list)
    props_present: list[str] = Field(default_factory=list)
    beat_ids: list[str] = Field(default_factory=list)
    # Scene-level narrative (Q1 — real fields, empty default for old snapshots)
    scene_intent: str = ""
    entry_state: str = ""
    exit_state: str = ""
    arc_position: str = ""
    # ── Sketch layer ──
    boundary_reason: str = ""  # slug|markdown|prose_window|import|user|""
    breadcrumb: str = ""
    int_ext: str = ""
    location_text: str = ""  # unresolved location text before entity match
    presence: list[EntityPresenceRecord] = Field(default_factory=list)
    explicit_time: str = ""  # freeform "Two days later" etc. (time_of_day is enum-ish)
    provenance: Provenance = Field(default_factory=Provenance)
    field_provenance: dict[str, FieldProvenance] = Field(default_factory=dict)

    @model_validator(mode="before")
    @classmethod
    def _migrate_aliases(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        migrated = dict(data)
        if not migrated.get("scene_id"):
            migrated["scene_id"] = (
                migrated.get("beat_id")
                or migrated.get("id")
                or ""
            )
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
        # Legacy beat-as-scene listed frames; v2 scenes list true beats.
        if not migrated.get("beat_ids") and migrated.get("frame_ids"):
            # Leave empty — migrator fills true beat ids; dual-read still works.
            migrated.setdefault("beat_ids", [])
        return migrated

    @property
    def location_id(self) -> str:
        return self.primary_location

    @location_id.setter
    def location_id(self, value: str) -> None:
        self.primary_location = value or ""

    @property
    def beat_count(self) -> int:
        return len(self.beat_ids)


class BeatNode(BaseModel):
    """Story beat — dual-role during ontology dual-read.

    **v1 (graph_schema_version=1):** scene-shaped (location block + frame_ids).
    ``node_kind`` defaults to ``\"scene\"``; ``scene_id`` aliases ``beat_id``.

    **v2 (graph_schema_version=2):** atomic event under a SceneNode.
    ``node_kind=\"beat\"``; ``parent_scene_id`` holds the scene; ``frame_ids``
    are camera FrameNodes of this beat.
    """

    beat_id: str
    # "scene" = legacy beat-as-scene (v1); "beat" = true event under a scene (v2).
    node_kind: str = "scene"
    # Parent scene for true beats. Empty on scene-shaped (v1) nodes.
    parent_scene_id: str = ""
    title: str = ""
    time_of_day: str = ""
    cast_present: list[str] = Field(default_factory=list)
    primary_location: str = ""
    props_present: list[str] = Field(default_factory=list)
    frame_ids: list[str] = Field(default_factory=list)
    staging_plan: dict[str, dict[str, Any]] = Field(default_factory=dict, exclude=True)
    # ── Narrative fields (Q1) ─────────────────────────────────────────────
    # Scene-shaped (v1 / dual-read scene unit) and true-beat (v2) share these
    # names. Hermetic Stage 1 writes them on BeatNode; v1→v2 migrator copies
    # scene-level intent/entry/exit onto SceneNode.
    beat_intent: str = ""
    scene_intent: str = ""  # alias surface for scene-shaped dual-read
    entry_state: str = ""
    exit_state: str = ""
    arc_position: str = ""
    # Story atom fields (O1b + Q1)
    ordinal: int = 0
    beat_type: str = ""  # action|dialogue|setting|relation|state
    what_happens: str = ""
    line: str = ""
    prose_span: str = ""
    kind_hint: str = ""  # establish|character|dialogue|action|reaction|weight|transition
    visual_flow_element: Optional[str] = None
    has_dialogue: bool = False
    dialogue_gist: str = ""
    # G-M1: beat owns dialogue inventory (lines + ids). Frames only list
    # dialogue_ids for audible span — not required for Phase 5 stills.
    # Each entry: {dialogue_id, cast_id?, speaker?, text, tone?}
    dialogue_lines: list[dict[str, Any]] = Field(default_factory=list)
    visual_requirements: dict[str, Any] = Field(default_factory=dict)
    cast_in_frame: list[str] = Field(default_factory=list)
    prop_in_frame: list[str] = Field(default_factory=list)
    # ── Sketch layer: operator triple + attachments (Lucid beat role) ──
    item_entity_id: str = ""
    item_text: str = ""
    verb_canonical: str = ""
    verb_original: str = ""
    object_entity_id: str = ""
    object_text: str = ""
    shorthand_line: str = ""
    is_attempted: bool = False
    extract_confidence: float = 0.0
    confidence_tier: str = ""  # high|low|unknown|""
    beat_origin: str = ""  # import|claim|user|corrector|tagger|outline
    is_confirmed: bool = False
    attachments: list[BeatAttachment] = Field(default_factory=list)
    presence: list[EntityPresenceRecord] = Field(default_factory=list)
    breadcrumb: str = ""
    prose_offset_start: Optional[int] = None
    prose_offset_end: Optional[int] = None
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
        # Lucid beat table aliases
        if not migrated.get("item_entity_id") and migrated.get("itemEntityId"):
            migrated["item_entity_id"] = migrated.get("itemEntityId") or ""
        if not migrated.get("object_entity_id") and migrated.get("objectEntityId"):
            migrated["object_entity_id"] = migrated.get("objectEntityId") or ""
        if not migrated.get("verb_canonical") and migrated.get("verbCanonical"):
            migrated["verb_canonical"] = migrated.get("verbCanonical") or ""
        if not migrated.get("shorthand_line") and migrated.get("shorthandLine"):
            migrated["shorthand_line"] = migrated.get("shorthandLine") or ""
        if not migrated.get("prose_span") and migrated.get("proseSpan"):
            migrated["prose_span"] = migrated.get("proseSpan") or ""
        time_value = (
            migrated.get("time_of_day")
            or migrated.get("explicit_time")
            or ""
        )
        if hasattr(time_value, "value"):
            time_value = time_value.value
        migrated["time_of_day"] = str(time_value or "")
        # Lucid-graph / marriage schema aliases → Q1 names
        if not migrated.get("entry_state") and migrated.get("entry_conditions"):
            migrated["entry_state"] = migrated.get("entry_conditions") or ""
        if not migrated.get("exit_state") and migrated.get("exit_conditions"):
            migrated["exit_state"] = migrated.get("exit_conditions") or ""
        if not migrated.get("beat_intent") and migrated.get("scene_intent"):
            migrated["beat_intent"] = migrated.get("scene_intent") or ""
        if not migrated.get("scene_intent") and migrated.get("beat_intent"):
            migrated["scene_intent"] = migrated.get("beat_intent") or ""
        if not migrated.get("kind_hint") and migrated.get("visual_flow_element"):
            migrated["kind_hint"] = str(migrated.get("visual_flow_element") or "")
        if not migrated.get("line") and migrated.get("what_happens"):
            migrated["line"] = migrated.get("what_happens") or ""
        if not migrated.get("what_happens") and migrated.get("line"):
            migrated["what_happens"] = migrated.get("line") or ""
        # Infer true-beat kind when parent scene is already set.
        kind = str(migrated.get("node_kind") or "").strip().lower()
        parent = str(migrated.get("parent_scene_id") or "").strip()
        if not kind:
            migrated["node_kind"] = "beat" if parent else "scene"
        elif kind in {"true_beat", "event"}:
            migrated["node_kind"] = "beat"
        return migrated

    @property
    def scene_id(self) -> str:
        """Scene id: parent for true beats; self id for legacy scene-shaped nodes."""
        if self.is_true_beat and self.parent_scene_id:
            return self.parent_scene_id
        return self.beat_id

    @scene_id.setter
    def scene_id(self, value: str) -> None:
        if self.is_true_beat:
            self.parent_scene_id = value or ""
        else:
            self.beat_id = value

    @property
    def is_true_beat(self) -> bool:
        kind = (self.node_kind or "").strip().lower()
        if kind == "beat":
            return True
        if kind == "scene":
            return False
        # Heuristic: parent_scene_id set and different from beat_id ⇒ true beat.
        return bool(self.parent_scene_id and self.parent_scene_id != self.beat_id)

    @property
    def is_scene_shaped(self) -> bool:
        return not self.is_true_beat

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
        vr = self.visual_requirements or {}
        keywords = vr.get("environment_keywords") or vr.get("mood_keywords") or []
        if isinstance(keywords, list):
            return [str(k) for k in keywords if str(k).strip()]
        return []

    @property
    def pacing(self) -> Optional[str]:
        vr = self.visual_requirements or {}
        value = vr.get("pacing")
        return str(value) if value else None

    @property
    def emotional_arc(self) -> None:
        return None

    @property
    def entry_conditions(self) -> str:
        """Back-compat alias for ``entry_state`` (lucid-graph name)."""
        return self.entry_state

    @entry_conditions.setter
    def entry_conditions(self, value: str) -> None:
        self.entry_state = value or ""

    @property
    def exit_conditions(self) -> str:
        """Back-compat alias for ``exit_state`` (lucid-graph name)."""
        return self.exit_state

    @exit_conditions.setter
    def exit_conditions(self, value: str) -> None:
        self.exit_state = value or ""

    @property
    def continuity_notes(self) -> list[str]:
        return []

    @property
    def tension_score(self) -> None:
        return None

    @property
    def tension_signals(self) -> None:
        return None


# ─── Frame QC (Phase 5 per-frame correctness gate) ──────────────────────────

# The only defect classes the automated Phase 5 QC pass is allowed to judge.
# Everything else is intentionally left to the user to define and fix.
FRAME_QC_PRIORITY0_KINDS: tuple[str, ...] = (
    "wrong_cast",
    "wrong_location",
    "wrong_outfit",
    "broken_physics",
    "broken_continuity",
)


class FrameQCIssue(BaseModel):
    """One priority-0 defect the QC evaluator flagged on a composed frame."""

    kind: str = ""              # one of FRAME_QC_PRIORITY0_KINDS
    description: str = ""


class FrameQCReport(BaseModel):
    """Outcome of the Phase 5 per-frame QC + single corrective edit pass.

    Recorded on the FrameNode so the workspace can surface frames that were
    auto-corrected or are still flagged for the user. The QC pass never
    fails or blocks a frame — `status` is advisory.
    """

    # pass | corrected | flagged | skipped
    #   pass      — no priority-0 issues found
    #   corrected — issues found, one corrective edit applied
    #   flagged   — issues found but no edit could be applied
    #   skipped   — QC did not run (disabled, no key, or an error)
    status: str = "pass"
    issues: list[FrameQCIssue] = Field(default_factory=list)
    fix_tasks: list[str] = Field(default_factory=list)
    edited: bool = False
    model: str = ""            # vision evaluator model
    edit_model: str = ""       # corrective-edit model (when edited)
    evaluated_at: str = ""     # ISO-8601 UTC
    detail: str = ""           # freeform note (e.g. skip reason)


# ─── Frame (Beat) ───────────────────────────────────────────────────────────

class FrameNode(BaseModel):
    """A single visual beat — one shot, one composition, one image.
    The atomic unit of the visual pipeline."""

    frame_id: str
    scene_id: str
    sequence_index: int                     # Global ordering across all scenes
    parent_beat_id: str = ""
    remake: bool = False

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
        _migrate_legacy_frame_wrappers(migrated)
        return migrated

    @model_validator(mode="after")
    def _sync_parent_beat_id(self) -> "FrameNode":
        if not self.parent_beat_id:
            self.parent_beat_id = self.scene_id
        if not self.scene_id:
            self.scene_id = self.parent_beat_id
        return self

    @model_validator(mode="after")
    def _sync_reciprocal_action(self) -> "FrameNode":
        # action_summary is the back-compat alias of transition_action (the
        # clip's motion). Keep them in sync so older readers/writers that only
        # know action_summary keep working after the reciprocal split.
        if self.transition_action and not self.action_summary:
            self.action_summary = self.transition_action
        elif self.action_summary and not self.transition_action:
            self.transition_action = self.action_summary
        return self

    @property
    def beat_id(self) -> str:
        return self.parent_beat_id or self.scene_id

    @beat_id.setter
    def beat_id(self, value: str) -> None:
        old_parent = self.parent_beat_id
        self.parent_beat_id = value or ""
        # v1: scene_id tracked parent_beat_id. v2: scene_id is the scene and
        # must stay distinct from the true beat id when already set differently.
        if not self.scene_id or self.scene_id == old_parent:
            self.scene_id = self.parent_beat_id

    # Simplified Manifest Agent graph fields. These are the direct parse
    # target for Stage 1; legacy nested frame-wrapper payloads migrate into
    # these flat strings during validation.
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
    # Camera facing relative to scene geography (one of CAM_DIRECTION_VOCAB:
    # north/south/east/west/above/low). Set deterministically from the Scene
    # Stager's cam_direction. Drives location directional-view selection
    # (northfacing/…) and world-space subject anchoring. See
    # pipeline.graph.directional.
    camera_facing: str = ""
    # O3: MapCog / gen-instance pointer (paths or cloud keys). Empty until
    # spatial stamp or FCW shell write. Phase 5 prefers act_frame when present;
    # missing act_frame → FCW-only gen (Q-E), never hard-blocks.
    act_frame: Optional[dict[str, Any]] = None
    sfx_description: str = ""
    atmospheric_sound_description: str = ""
    shot_description: str = ""
    # Typed coverage plan (May-era schema restoration): the contract's
    # shot_variation block is flattened into shot_description prose at
    # parse; these survive as structure so downstream code (coverage
    # validation, the frame director, the FOCAL SUBJECT prompt section)
    # can reason about shot selection without re-parsing prose.
    shot_type: str = ""
    target_focus: str = ""
    # match_cut here suspends the mandatory camera-variation machinery
    # (hidden rule 1 + the continuity EDIT camera line) for this frame.
    prior_frame_relation: str = ""
    # Natural-language projection of the authored camera_intent (rig/focus/
    # global + orbit/height/distance/position). Under scene-construction
    # bypass the numeric intent never reaches the engine — this text is how
    # the cinematographer's setup reaches the image model.
    camera_setup: str = ""
    # composition.movement token (static|slow_push|tracking|pan), kept typed
    # so the video prompt can carry real camera motion.
    camera_movement: str = ""
    lighting: str = ""
    emotion: str = ""
    location_condition_modifiers: list[str] = Field(default_factory=list)
    location_atmosphere_override: str = ""
    location_lighting_override: str = ""
    location_damage_level: str = "none"

    # Prose origin (preserved from decomposition)
    narrative_beat: str = ""                 # Environment-first visual description
    source_text: str = ""                   # Original prose excerpt this frame comes from

    # ── Sketch layer: camera consumes beat attachments (not second story layer) ──
    attachment_ids: list[str] = Field(default_factory=list)  # BeatAttachment.attachment_id refs
    sketch_signals: list[str] = Field(default_factory=list)  # int_ext|loc|time|mood bags
    source_offset_start: Optional[int] = None
    source_offset_end: Optional[int] = None
    breadcrumb: str = ""
    composition_seed: Optional[CompositionSeed] = None
    coverage_rank: int = 1  # alias surface for rank; primary=1

    # Entity wiring — keyed registries on NarrativeGraph are canonical
    location_id: Optional[str] = None       # Specific location variant for this frame

    # Time of day — explicit per frame for consistency
    # Inherited from scene by default, but overridable for time-passage sequences
    time_of_day: Optional[TimeOfDay] = None
    framing_tier: Optional[FramingTier] = None

    # Dialogue — which dialogue ids are AUDIBLE during this frame (G-M1).
    # Text lives on BeatNode.dialogue_lines; Frame must not require dialogue
    # strings for Phase 5 image gen. Phase 6 video resolves ids → beat lines.
    is_dialogue: bool = False
    dialogue_ids: list[str] = Field(default_factory=list)
    # G-M2: multi-camera of a beat — hero (rank=1) is default video source
    rank: int = 1
    is_hero_camera: bool = True
    include_in_video: bool = True

    # Narrative flow. emotional_arc is surfaced (operational): it drives the
    # rise/resolve cadence and per-frame emotional shaping. tension_delta stays
    # deprecated/excluded.
    emotional_arc: Optional[EmotionalArc] = None
    tension_delta: Optional[float] = Field(default=None, exclude=True)
    visual_flow_element: Optional[str] = None

    # Reciprocal Keyframe Model — the frame is a held pose (state); the video
    # clip is the reciprocal motion that discharges a `rise` or settles a
    # `resolve` and lands on the next frame's pose. `action_summary` is kept as
    # a back-compat alias of `transition_action` (synced below).
    frame_state: str = ""              # the held pose the still depicts (no motion verbs)
    transition_action: str = ""        # the motion the clip carries to the next pose
    anchor_role: str = ""              # "rise" | "resolve"
    rationale: str = ""                # agent's reasoning for the reciprocal/physics choices

    # Video direction — Morpheus sets these for downstream video generation.
    # Several legacy timing/duration fields below are DEPRECATED.
    suggested_duration: Optional[int] = None
    action_summary: str = ""
    video_optimized_prompt_block: str = ""
    rep_video_prompt: str = ""
    estimated_dialogue_duration_sec: Optional[float] = Field(default=None, exclude=True)
    primary_clip_duration_sec: Optional[float] = Field(default=None, exclude=True)
    video_extension_required: bool = False
    video_extension_count: int = 0
    video_extension_total_duration_sec: float = 0.0
    video_extension_paths: list[str] = Field(default_factory=list)
    video_extension_prompts: list[str] = Field(default_factory=list)

    # DEPRECATED — Continuity wiring (next/prev are derived from frame_order)
    continuity_chain: bool = Field(default=False, exclude=True)
    previous_frame_id: Optional[str] = Field(default=None, exclude=True)
    next_frame_id: Optional[str] = Field(default=None, exclude=True)

    # Generation tracking
    composed_image_path: Optional[str] = None
    video_path: Optional[str] = None
    status: str = "pending"
    refs_used: Optional[list[str]] = None  # Ref paths sent during frame generation

    # Phase 5 per-frame QC + single corrective-edit pass (priority-0 only).
    # None until the frame is composed and QC has run. Advisory: a flagged
    # frame still proceeds; the residual fixes are left to the user.
    frame_qc: Optional[FrameQCReport] = None

    # Supabase Storage pointers — written by sync_project_tree after the local
    # file is unlinked. The web pod (scaffold_only hydration) uses these to
    # build signed-URL redirects when the local file no longer exists.
    storage_object_path: Optional[str] = None    # e.g. "proj-abc/frames/composed/f_001_gen.png"
    storage_bucket: Optional[str] = None          # e.g. "project-assets"
    video_storage_object_path: Optional[str] = None
    video_storage_bucket: Optional[str] = None

    # Advisory continuity hints for inter-frame transitions. Optional graph
    # telemetry only; frame prompt assembly does not surface prior-frame
    # hints. The existing per-cast blocking on `cast_visible[*]` remains
    # authoritative. See FrameSensitivityHints in `schema_support.py`.
    # None = no hint authored this pass.
    sensitivity_hints: Optional[FrameSensitivityHints] = None

    # Room-intent (REQUIRED, authoritative): the LLM-authored per-frame staging
    # (cast/prop room XY + facing + camera placement, Phase 2). The directional
    # engine solves camera_facing, per-cast blocking, and the 2D composition from
    # this + the location floorplan — these are the source of truth. Replaces the
    # legacy LLM screen-space authoring (screen_position/facing enums +
    # cam_direction). Defaulted only so pre-refactor snapshots still load.
    scene_intent: Optional[FrameSceneIntent] = None

    # Solver-derived spatial grounding for the frame prompt: imperative lines
    # stating per-cast distance-to-camera / elevation / apparent size and
    # pairwise separations ("Lin is 7m BELOW Mei and 14m away"). Written by
    # directional_bridge.apply_frame_geometry from the SAME solve that drives
    # blocking + the previs, so the text can never contradict the geometry.
    spatial_grounding: list[str] = Field(default_factory=list)

    provenance: Provenance = Field(default_factory=Provenance)

    # Per-field provenance — sidecar map keyed by dotted field path
    # (e.g. "identity.era", "voice.accent", "associated_cast"). Empty
    # by default; writers stamp via graph.field_provenance.record_field_write
    # / stamp_field_provenance. Reads bypass this and go straight to the
    # field; provenance is metadata for forensics + targeted re-runs.
    field_provenance: dict[str, FieldProvenance] = Field(default_factory=dict)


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


class VideoPromptNode(BaseModel):
    """Prompt-facing video packet built directly from FrameNode fields.

    The composition order intentionally mirrors the Phase 6 handoff:
    dialogue/tone/speaker first, then the per-frame REP video prompt,
    then frame-authored visual/audio/camera fields.
    """

    video_prompt_id: str
    frame_id: str = ""
    dialogue_turns: list[VideoPromptDialogueTurn] = Field(default_factory=list)
    dialogue_text: str = ""
    dialogue_performance_prompt: str = ""
    rep_duration: int = 5
    rep_duration_reason: str = ""
    rep_sensitivities: str = ""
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
        "background_visual_description",
        "sfx_description",
        "atmospheric_sound_description",
        "shot_description",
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


# ═══════════════════════════════════════════════════════════════════════════════
# EDGES — Typed relationships between nodes
# ═══════════════════════════════════════════════════════════════════════════════


# ═══════════════════════════════════════════════════════════════════════════════
# THE GRAPH — Top-level container
# ═══════════════════════════════════════════════════════════════════════════════


from pipeline.graph.narrative_graph import NarrativeGraph
