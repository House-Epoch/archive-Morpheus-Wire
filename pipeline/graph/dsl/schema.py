"""New pipeline schema models per morpheuswire_plan.md §3.3.

These models represent the *new* canonical entities introduced by the plan.
They coexist alongside the existing ``pipeline.graph.schema`` models; existing
models are NOT removed or altered.  The translation layer maps between old
and new at each pipeline contact point.

Naming follows the plan's DSL prefix convention normalised to Python:
  ///WORLD            → WorldEntity
  ///CAST_{TAG}       → CastEntity
  ///PROP_{TAG}       → PropEntity
  ///LOCATION_{TAG}   → LocationEntity
  ///SERIES_{TAG}     → SeriesEntity
  ///CHAPTER_{ID}     → ChapterEntity
  ///ACT_{ID}         → ActEntity
  ///SCENE_{ID}       → SceneEntity (with //:BEAT children)
  ///BEAT_SENSITIVITY_PACK_{id} → BeatSensitivityPack
  ///FRAME_SENSITIVITY_PACK_{id} → FrameSensitivityPack
  ///SCENE_CONTEXT_PACK_{id}     → SceneContextPack
  ///FRAME_CONTEXT_PACK_{id}     → FrameContextPack
"""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field


# ═══════════════════════════════════════════════════════════════════════════════
# DSL Canonical entities — §3.3
# ═══════════════════════════════════════════════════════════════════════════════


class SpeciesRecord(BaseModel):
    """``//:SPECIES_{TAG}`` under ``///WORLD``."""
    tag: str = ""
    anatomy: str = ""


class PrincipleRecord(BaseModel):
    """``//:PRINCIPLE_{TAG}`` under ``///WORLD``."""
    tag: str = ""
    description: str = ""


class WorldEntity(BaseModel):
    """``///WORLD`` — new plan fields layered on top of legacy WorldContext."""
    era: str = ""
    advancement: str = ""
    capabilities: str = ""
    species: list[SpeciesRecord] = Field(default_factory=list)
    principles: list[PrincipleRecord] = Field(default_factory=list)


# ─── Cast ─────────────────────────────────────────────────────────────────────

class CastStateRecord(BaseModel):
    """//:STATE_{TAG} under ///CAST_{TAG}."""
    tag: str = ""
    when: str = ""
    head: str = ""
    top: str = ""
    bottom: str = ""
    footware: str = ""
    condition: str = ""


class CastAgeVariant(BaseModel):
    """//:AGE_{TAG} — optional age-variant container."""
    tag: str = ""
    summary: str = ""
    height: str = ""
    build: str = ""
    hair_length: str = ""
    hair_color: str = ""
    states: list[CastStateRecord] = Field(default_factory=list)


class CastEntity(BaseModel):
    """///CAST_{TAG} — new plan canonical record."""
    tag: str = ""
    species: str = "human"
    gender: str = ""
    colors: str = ""                 # /:colors — physical coloring summary (skin, hair, eyes)
    eye_color: str = ""
    hair_color: str = ""
    hair_length: str = ""
    age: str = ""
    summary: str = ""
    height: str = ""
    build: str = ""
    states: list[CastStateRecord] = Field(default_factory=list)
    age_variants: list[CastAgeVariant] = Field(default_factory=list)


# ─── Prop ─────────────────────────────────────────────────────────────────────

class PropStateRecord(BaseModel):
    """//:STATE_{TAG} under ///PROP_{TAG}."""
    tag: str = ""
    when: str = ""
    visual_description: str = ""


class PropEntity(BaseModel):
    """///PROP_{TAG} — new plan canonical record."""
    tag: str = ""
    visual_description: str = ""
    states: list[PropStateRecord] = Field(default_factory=list)


# ─── Location ─────────────────────────────────────────────────────────────────

class LandmarkRecord(BaseModel):
    """/::LANDMARK_{TAG} — architectural/scenic feature under a sub-location."""
    tag: str = ""
    visual_description: str = ""
    wall_or_floor: str = ""
    fixed_or_movable: str = ""


class SubLocationRecord(BaseModel):
    """//:SUB_LOCATION_{TAG} under ///LOCATION_{TAG}."""
    tag: str = ""
    description: str = ""
    north_view: str = ""
    east_view: str = ""
    south_view: str = ""
    west_view: str = ""
    landmarks: list[LandmarkRecord] = Field(default_factory=list)


class LocationEntity(BaseModel):
    """///LOCATION_{TAG} — new plan canonical record."""
    tag: str = ""
    visual_description: str = ""
    sub_locations: list[SubLocationRecord] = Field(default_factory=list)


# ─── Series / Chapter / Act ──────────────────────────────────────────────────

class KeyPlotRecord(BaseModel):
    """/::KEY_PLOT_{TAG} under ///CHAPTER_{ID}."""
    tag: str = ""
    scene_descriptions: dict[str, str] = Field(default_factory=dict)


class SeriesEntity(BaseModel):
    """///SERIES_{TAG} — exactly one chapter in Morpheus."""
    tag: str = ""
    summary: str = ""
    chapter_ids: list[str] = Field(default_factory=list)


class ChapterEntity(BaseModel):
    """///CHAPTER_{ID} — one per job."""
    chapter_id: str = ""
    parent_series: str = ""
    summary: str = ""
    act_ids: list[str] = Field(default_factory=list)
    key_plots: list[KeyPlotRecord] = Field(default_factory=list)


class ActEntity(BaseModel):
    """///ACT_{ID} — structural unit within a chapter."""
    act_id: str = ""
    parent_chapter: str = ""
    summary: str = ""
    scene_ids: list[str] = Field(default_factory=list)
    # Outline Agent allocates the JobInput.frameBudget across reserved scenes.
    # Maps scene_id → frame_count; the sum across all acts must equal the
    # operator-set frame budget. Story Agent then distributes each scene's
    # allocation across its beats. Empty when no budget is set.
    scene_frame_counts: dict[str, int] = Field(default_factory=dict)


# ─── Scene / Beat ────────────────────────────────────────────────────────────

class BeatRecord(BaseModel):
    """//:BEAT_{ID} — child of ///SCENE_{ID}."""
    beat_id: str = ""
    event: str = ""
    dialogue_cast_id: str = ""
    dialogue: str = ""
    # Story Agent allocates frame budget per beat. Must sum across all beats
    # to JobInput.frame_budget (see story_agent prompt). 0 means "use the
    # FRAMES_PER_BEAT_DEFAULT fallback" — only valid when no frame budget set.
    frame_count: int = 0


class SceneEntity(BaseModel):
    """///SCENE_{ID} — output of the Story Agent."""
    scene_id: str = ""
    parent_act: str = ""
    summary: str = ""
    involved_cast: list[str] = Field(default_factory=list)
    active_state: str = ""
    sub_location: str = ""
    beats: list[BeatRecord] = Field(default_factory=list)


# ═══════════════════════════════════════════════════════════════════════════════
# Sensitivity packs — §3.3
# ═══════════════════════════════════════════════════════════════════════════════


class BeatWriterSection(BaseModel):
    """/::BEAT_WRITER section of BEAT_SENSITIVITY_PACK."""
    summary_of_action: str = ""
    unresolved_threads: str = ""
    mood_at_end: str = ""
    to_next_beat: str = ""
    to_next_beat_kind: str = "none"
    to_prev_beat: str = ""
    to_prev_beat_directive_kind: str = "none"
    to_self_next_pass: str = ""
    to_self_next_pass_kind: str = "none"
    to_frame_agents: str = ""
    to_frame_agents_kind: str = "none"


class StateManagerSection(BaseModel):
    """/::STATE_MANAGER section of BEAT_SENSITIVITY_PACK."""
    final_states_summary: str = ""
    state_transitions: str = ""
    to_next_beat: str = ""
    to_next_beat_kind: str = "none"
    to_prev_beat: str = ""
    to_prev_beat_directive_kind: str = "none"
    to_self_next_pass: str = ""
    to_self_next_pass_kind: str = "none"
    to_frame_agents: str = ""
    to_frame_agents_kind: str = "none"


class LocationTrackerSection(BaseModel):
    """/::LOCATION_TRACKER section of BEAT_SENSITIVITY_PACK."""
    final_sub_location: str = ""
    final_facing: str = ""
    visible_direction_chosen: str = ""
    transition_during_beat: str = ""
    spatial_relations: list[str] = Field(default_factory=list)
    to_next_beat: str = ""
    to_next_beat_kind: str = "none"
    to_prev_beat: str = ""
    to_prev_beat_directive_kind: str = "none"
    to_self_next_pass: str = ""
    to_self_next_pass_kind: str = "none"
    to_frame_agents: str = ""
    to_frame_agents_kind: str = "none"


class BeatSensitivityPack(BaseModel):
    """///BEAT_SENSITIVITY_PACK_{beat_id} — shared form per beat per pass."""
    beat_id: str = ""
    pass_number: int = 1
    wave: str = "forward"
    beat_writer: BeatWriterSection = Field(default_factory=BeatWriterSection)
    state_manager: StateManagerSection = Field(default_factory=StateManagerSection)
    location_tracker: LocationTrackerSection = Field(default_factory=LocationTrackerSection)


class ShotDescriptionSection(BaseModel):
    """/::SHOT_DESCRIPTION section of FRAME_SENSITIVITY_PACK."""
    camera_intent: str = ""
    delta_summary: str = ""
    to_next_frame: str = ""
    to_next_frame_kind: str = "none"
    to_prev_frame: str = ""
    to_prev_frame_directive_kind: str = "none"
    to_self_next_pass: str = ""
    to_self_next_pass_kind: str = "none"


class BlockingSection(BaseModel):
    """/::BLOCKING section of FRAME_SENSITIVITY_PACK."""
    cast_positions_summary: str = ""
    dialogue_orientation: str = ""
    to_next_frame: str = ""
    to_next_frame_kind: str = "none"
    to_prev_frame: str = ""
    to_prev_frame_directive_kind: str = "none"
    to_self_next_pass: str = ""
    to_self_next_pass_kind: str = "none"


class FrameSensitivityPack(BaseModel):
    """///FRAME_SENSITIVITY_PACK_{frame_id} — shared form per frame per pass."""
    frame_id: str = ""
    pass_number: int = 1
    wave: str = "forward"
    parent_beat_id: str = ""
    shot_description: ShotDescriptionSection = Field(default_factory=ShotDescriptionSection)
    blocking: BlockingSection = Field(default_factory=BlockingSection)


# ═══════════════════════════════════════════════════════════════════════════════
# Context Packs — §4.4, §4.5.5
# ═══════════════════════════════════════════════════════════════════════════════


class SceneContextPack(BaseModel):
    """///SCENE_CONTEXT_PACK_{SCENE_ID} — deterministic join for beat workers."""
    scene_id: str = ""
    parent_act: str = ""
    parent_chapter: str = ""
    parent_series: str = ""
    summary: str = ""
    world: WorldEntity = Field(default_factory=WorldEntity)
    tagged_species: list[SpeciesRecord] = Field(default_factory=list)
    involved_cast: list[dict[str, Any]] = Field(default_factory=list)
    sub_location: Optional[dict[str, Any]] = None
    props: list[dict[str, Any]] = Field(default_factory=list)
    beats: list[dict[str, Any]] = Field(default_factory=list)


class CastPresentRecord(BaseModel):
    """Per-cast entry in Frame_Context_Pack."""
    cast_tag: str = ""
    species: str = "human"
    cast_state_id: str = ""
    beat_parent_id: str = ""
    active_age: str = ""
    state_visible_summary: str = ""


class FrameContextPack(BaseModel):
    """///FRAME_CONTEXT_PACK_{BEAT_ID} — deterministic join for frame workers."""
    beat_id: str = ""
    scene_parent_id: str = ""
    act_parent_id: str = ""
    event: str = ""
    prose: str = ""
    beat_intent_for_frames: str = ""
    world: WorldEntity = Field(default_factory=WorldEntity)
    tagged_species: list[SpeciesRecord] = Field(default_factory=list)
    cast_present: list[CastPresentRecord] = Field(default_factory=list)
    location: Optional[dict[str, Any]] = None
    tagged_cast: list[dict[str, Any]] = Field(default_factory=list)
    tagged_location: Optional[dict[str, Any]] = None
    tagged_landmarks: list[dict[str, Any]] = Field(default_factory=list)
    tagged_props: list[dict[str, Any]] = Field(default_factory=list)
    media_references: dict[str, str] = Field(default_factory=dict)
    spatial_relations: list[str] = Field(default_factory=list)
    # Cast-to-cast subset of spatial_relations — extracted at FCP assembly
    # time so frame agents see inter-cast relations as their own constraint
    # surface instead of buried in mixed spatial_relations. Each entry is the
    # original lower_snake prose line; frame agents read them but never write
    # them (relation ownership stays at location_tracker per §4.5.3).
    cast_to_cast_relations: list[str] = Field(default_factory=list)
