"""Contact-point registry — inventories every API contact form against the plan.

Each contact point is a named boundary where data crosses between pipeline
stages, agent prompts, persistence, or external APIs.  The registry maps
each contact to:

  - The morpheuswire_plan.md section it derives from (§ ref)
  - The expected request schema (Pydantic model or field list)
  - The expected response schema
  - The upstream/downstream stage names
  - The validation function that checks conformance

This registry is the single source of truth for the observability harness.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Optional


class ContactLevel(str, Enum):
    """Where in the pipeline the contact point lives."""
    INGESTION = "ingestion"
    OUTLINE = "outline"
    STORY = "story"
    BEAT_ROW = "beat_row"
    FRAME_ROW = "frame_row"
    FRAME_ASSEMBLY = "frame_assembly"
    PERSISTENCE = "persistence"
    AUTHORITATIVE_EXECUTION = "authoritative_execution"


class CheckStatus(str, Enum):
    PASS = "pass"
    FAIL = "fail"
    WARN = "warn"
    SKIP = "skip"


@dataclass
class ContactPoint:
    """A single registered contact-point definition."""
    name: str
    plan_section: str                           # e.g. "§4.2"
    level: ContactLevel
    upstream: str                               # stage or module name
    downstream: str
    description: str = ""
    expected_request_fields: list[str] = field(default_factory=list)
    expected_response_fields: list[str] = field(default_factory=list)
    required_new_plan_fields: list[str] = field(default_factory=list)
    validator: Optional[Callable[..., "CheckResult"]] = None


@dataclass
class CheckResult:
    """Result of validating one contact point."""
    contact_name: str
    status: CheckStatus
    message: str = ""
    missing_fields: list[str] = field(default_factory=list)
    extra_fields: list[str] = field(default_factory=list)
    schema_errors: list[str] = field(default_factory=list)
    auto_fix_applied: str = ""
    details: dict[str, Any] = field(default_factory=dict)


# ═══════════════════════════════════════════════════════════════════════════════
# Registry
# ═══════════════════════════════════════════════════════════════════════════════

CONTACT_REGISTRY: list[ContactPoint] = [
    # ── Stage 1 → Stage 2: Normalizer → Outline Agent ────────────────────
    ContactPoint(
        name="normalizer_to_outline",
        plan_section="§4.1→§4.2",
        level=ContactLevel.INGESTION,
        upstream="normalizer",
        downstream="outline_agent",
        description="Normalised source text + index handed to Outline Agent",
        expected_request_fields=[
            "source_text", "creative_freedom", "tone_directive",
            "world_constraints",
        ],
        expected_response_fields=[
            "format", "creative_freedom", "token_estimate",
            "span_count", "index_path",
        ],
        required_new_plan_fields=[
            "creative_freedom", "token_estimate", "format",
        ],
    ),

    # ── Stage 2 → Stage 3: Outline Agent → Story Agent ──────────────────
    ContactPoint(
        name="outline_to_story",
        plan_section="§4.2→§4.3",
        level=ContactLevel.OUTLINE,
        upstream="outline_agent",
        downstream="story_agent",
        description="DSL outline (WORLD, CAST, PROP, LOCATION, SERIES, CHAPTER, ACT) to Story Agent",
        expected_request_fields=[
            "outline_dsl", "source_text", "creative_freedom",
        ],
        expected_response_fields=[
            "///WORLD", "///CAST_*", "///PROP_*", "///LOCATION_*",
            "///SERIES", "///CHAPTER_*", "///ACT_*",
        ],
        required_new_plan_fields=[
            "///WORLD./:era", "///WORLD./:advancement", "///WORLD./:capabilities",
            "///CAST_*./:species", "///CAST_*./:gender", "///CAST_*./:colors",
            "///LOCATION_*.//SUB_LOCATION_*",
            "///SERIES", "///CHAPTER_*", "///ACT_*",
        ],
    ),

    # ── Stage 3 output: Story Agent → Scene_Context_Pack ─────────────────
    ContactPoint(
        name="story_to_scene_context",
        plan_section="§4.3→§4.4",
        level=ContactLevel.STORY,
        upstream="story_agent",
        downstream="scene_context_pack_builder",
        description="Story Agent DSL scenes/beats → deterministic Scene_Context_Pack assembly",
        expected_request_fields=[
            "///SCENE_*./:summary", "///SCENE_*./:involved_cast",
            "///SCENE_*./:sub_location",
            "///SCENE_*.//:BEAT_*./:event",
        ],
        expected_response_fields=[
            "scene_id", "parent_act", "summary", "world",
            "tagged_species", "involved_cast", "sub_location",
            "props", "beats",
        ],
        required_new_plan_fields=[
            "scene_id", "involved_cast", "sub_location",
            "beats[].event",
        ],
    ),

    # ── Stage 4: Scene_Context_Pack → Beat-row micro-sequence ────────────
    ContactPoint(
        name="scene_context_to_beat_row",
        plan_section="§4.4→§4.5",
        level=ContactLevel.BEAT_ROW,
        upstream="scene_context_pack_builder",
        downstream="beat_row_agents",
        description="Scene_Context_Pack + beat event → location_tracker → state_manager → beat_writer",
        expected_request_fields=[
            "scene_context_pack", "beat_event", "prev_beat_pack",
            "wave", "directives",
        ],
        expected_response_fields=[
            "beat_sensitivity_pack",
            "beat_sensitivity_pack./::LOCATION_TRACKER",
            "beat_sensitivity_pack./::STATE_MANAGER",
            "beat_sensitivity_pack./::BEAT_WRITER",
        ],
        required_new_plan_fields=[
            "final_sub_location", "facing", "visible_direction_chosen",
            "spatial_relations", "state_changes", "prose",
            "to_next_beat", "to_prev_beat", "to_frame_agents",
        ],
    ),

    # ── Stage 4 convergence: Beat ripple ─────────────────────────────────
    ContactPoint(
        name="beat_ripple_convergence",
        plan_section="§4.5.4",
        level=ContactLevel.BEAT_ROW,
        upstream="ripple_controller",
        downstream="frame_context_pack_builder",
        description="Wave mechanics convergence check — zero non-/:none directives",
        expected_request_fields=[
            "beat_ids", "wave_1_packs", "wave_2_packs",
        ],
        expected_response_fields=[
            "converged", "total_waves", "directives_issued",
            "directives_satisfied", "directives_conflicted",
            "final_packs",
        ],
        required_new_plan_fields=[
            "converged", "directives_issued", "final_packs",
        ],
    ),

    # ── Stage 4→5: Converged Beat → Frame_Context_Pack ───────────────────
    ContactPoint(
        name="beat_to_frame_context",
        plan_section="§4.5.5",
        level=ContactLevel.FRAME_ROW,
        upstream="beat_row_agents",
        downstream="frame_context_pack_builder",
        description="Converged beat sensitivity pack → Frame_Context_Pack assembly",
        expected_request_fields=[
            "beat_id", "beat_sensitivity_pack", "world",
            "cast_registry", "prop_registry", "location_registry",
            "cast_present_tags",
        ],
        expected_response_fields=[
            "beat_id", "event", "prose", "beat_intent_for_frames",
            "world", "cast_present", "location",
            "tagged_cast", "tagged_location", "tagged_landmarks",
            "tagged_props", "spatial_relations",
        ],
        required_new_plan_fields=[
            "beat_intent_for_frames", "cast_present",
            "spatial_relations", "tagged_landmarks",
        ],
    ),

    # ── Stage 5: Frame_Context_Pack → Frame-row micro-sequence ───────────
    ContactPoint(
        name="frame_context_to_frame_row",
        plan_section="§4.5.5→§4.6",
        level=ContactLevel.FRAME_ROW,
        upstream="frame_context_pack_builder",
        downstream="frame_row_agents",
        description="Frame_Context_Pack + prev frame pack → shot_description → blocking",
        expected_request_fields=[
            "frame_context_pack", "beat_sensitivity_pack",
            "prev_frame_pack", "frame_global_index",
            "wave", "directives",
        ],
        expected_response_fields=[
            "frame_sensitivity_pack",
            "frame_sensitivity_pack./::SHOT_DESCRIPTION",
            "frame_sensitivity_pack./::BLOCKING",
        ],
        required_new_plan_fields=[
            "camera_angle", "camera_distance", "camera_motion",
            "framing_note", "cast_in_shot",
            "blocking_per_cast.frame_position",
            "blocking_per_cast.distance",
            "blocking_per_cast.action",
            "blocking_per_cast.facing",
            "blocking_per_cast.pose",
        ],
    ),

    # ── Stage 5→6: Frame_Sensitivity_Pack → Frame Prompt Assembler ───────
    ContactPoint(
        name="frame_pack_to_prompt_assembler",
        plan_section="§4.6→§4.7",
        level=ContactLevel.FRAME_ASSEMBLY,
        upstream="frame_row_agents",
        downstream="frame_prompt_assembler",
        description="Converged frame sensitivity pack → deterministic frame prompt",
        expected_request_fields=[
            "world_context", "shot_description", "sub_location_tag",
            "visible_description_interaction", "cast_visible",
            "spatial_relations", "style_config",
        ],
        expected_response_fields=[
            "frame_prompt",  # The assembled text prompt
        ],
        required_new_plan_fields=[
            "hidden_context", "shot_description",
            "SUB_LOCATION", "CAST_VISIBLE", "spatial_relation",
            "STYLE",
        ],
    ),

    # ── Authoritative graph write: Morpheus execution → NarrativeGraph ───
    ContactPoint(
        name="morpheus_to_graph_authority",
        plan_section="§3.3→§5.1",
        level=ContactLevel.AUTHORITATIVE_EXECUTION,
        upstream="morpheus_pipeline.execution",
        downstream="narrative_graph",
        description="Morpheus Stage 1-4 owns plan DSL, graph fields, context packs, sensitivity packs, and frame prompts",
        expected_request_fields=[
            "PlanBundle", "SceneContextPack", "BeatSensitivityPack",
            "FrameContextPack", "FrameSensitivityPack",
        ],
        expected_response_fields=[
            "NarrativeGraph.plan_*", "NarrativeGraph.beats",
            "NarrativeGraph.frames", "FramePromptNode.prompt_text",
        ],
        required_new_plan_fields=[
            "authoritative_stage_1_4", "morpheus_job_state",
            "scene_context_packs", "beat_sensitivity_packs",
            "frame_context_packs", "frame_sensitivity_packs",
        ],
    ),

    # ── Persistence: Graph → Supabase ────────────────────────────────────
    ContactPoint(
        name="graph_to_supabase_persistence",
        plan_section="§5.4",
        level=ContactLevel.PERSISTENCE,
        upstream="orchestrator",
        downstream="supabase",
        description="New pipeline tables — jobs, packs, artifacts, directives",
        expected_request_fields=[
            "morpheus_jobs", "morpheus_stage_records",
            "morpheus_beat_sensitivity_packs",
            "morpheus_frame_sensitivity_packs",
            "morpheus_scene_context_packs",
            "morpheus_frame_context_packs",
            "morpheus_ripple_directives",
            "morpheus_dsl_artifacts",
        ],
        expected_response_fields=[
            "id", "job_id", "created_at",
        ],
        required_new_plan_fields=[
            "morpheus_jobs.state", "morpheus_beat_sensitivity_packs.pack_data",
            "morpheus_ripple_directives.directive_kind",
        ],
    ),
]
