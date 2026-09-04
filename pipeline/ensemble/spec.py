"""Canonical identifiers and directing graph for the Morpheus pipeline.

The graph in this module is deliberately small and executable.  It is shared by
the ensemble runner, Studio progression, approval routes, and the Morpheus
agent's ``phase_state`` tool so those surfaces cannot silently invent different
gate ladders or resume targets.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass
from typing import Any, Literal


PIPELINE_SPEC_VERSION = "0.2.1"
PIPELINE_ENGINE = "ensemble_v0_2_1"

# Existing graph-v5 projects keep running without a migration rewrite. New
# projects are stamped with PIPELINE_ENGINE so the selected product contract is
# explicit instead of being inferred from the graph schema version.
PIPELINE_ENGINE_ALIASES = frozenset({PIPELINE_ENGINE, "ensemble_v3_1"})
# atom_outline = Story Atom phases 1–4 (world, story, enrich, scenes).
# skeleton_generation is a deprecated alias accepted by the worker bridge only.
PIPELINE_OPERATIONS = frozenset(
    {
        "atom_outline",
        "skeleton_generation",  # legacy alias → atom_outline
        "preproduction_build",
        "reference_build",
        "script_generation",
        "frame_generation",
        "video_generation",
        "export",
        # Not a phase: converts rendered media to a newly chosen media style,
        # then re-renders the clips its converted frames feed.
        "media_restyle",
        # Not a phase: edits an entity into every rendered frame that shows it
        # (WP-11 O6), priced as frame images; clips go stale by content hash.
        "entity_swap",
    }
)
CANONICAL_PIPELINE_OPERATIONS = frozenset(
    {
        "atom_outline",
        "preproduction_build",
        "reference_build",
        "script_generation",
        "frame_generation",
        "video_generation",
        "export",
    }
)


@dataclass(frozen=True)
class AgentPipelineNode:
    """One dependency node in the Story-Atom-shaped authoring graph."""

    key: str
    phase: int
    label: str
    owners: tuple[str, ...]
    depends_on: tuple[str, ...]
    execution: Literal["single", "parallel", "fan_out", "mechanical", "render", "storyatom"]
    outputs: tuple[str, ...]


@dataclass(frozen=True)
class GateContinueContract:
    """A clean stop boundary and the only allowed continuation from it."""

    gate: str
    studio_gate: str
    approval_key: str
    stop_after: str
    stop_status: str
    evidence: tuple[str, ...]
    continue_operation: str
    resume_phase: int | None
    requires_approved: tuple[str, ...]


# Story Atom supplies the directing shape (foundation -> enrichment -> scenes ->
# beats -> frames). Morpheus keeps its graph-v5, SpatialLang, reference-render,
# frame-authoring, and scope-media boundaries.
AGENT_PIPELINE: tuple[AgentPipelineNode, ...] = (
    AgentPipelineNode(
        key="source_freeze",
        phase=0,
        label="Source intake and coordinate freeze",
        owners=(),
        depends_on=(),
        execution="mechanical",
        outputs=("onboarding_config", "source_freeze", "normalized_sources"),
    ),
    AgentPipelineNode(
        key="story_foundation",
        phase=1,
        label="World and story foundation",
        owners=("world", "story"),
        depends_on=("source_freeze",),
        execution="parallel",
        outputs=("world", "locations", "story", "events", "narratives"),
    ),
    AgentPipelineNode(
        key="entity_enrichment",
        phase=1,
        label="Cast and prop enrichment",
        owners=("cast", "prop"),
        depends_on=("story_foundation",),
        execution="single",
        outputs=("cast_states", "prop_states"),
    ),
    AgentPipelineNode(
        key="scene_outline",
        phase=1,
        label="Scene plan",
        owners=("scene",),
        depends_on=("entity_enrichment",),
        execution="single",
        outputs=("scenes", "dialogue", "entity_edges"),
    ),
    AgentPipelineNode(
        key="spatial_build",
        phase=2,
        label="Spatial world build",
        owners=("spatial",),
        depends_on=("scene_outline",),
        execution="fan_out",
        outputs=(
            "spatial_world_build_slice",
            "spatial_world",
            "location_constructs",
            "reference_plan",
        ),
    ),
    AgentPipelineNode(
        key="reference_render",
        phase=2,
        label="Entity reference render",
        owners=(),
        depends_on=("spatial_build",),
        execution="render",
        outputs=("cast_references", "prop_references", "location_views"),
    ),
    AgentPipelineNode(
        key="scene_beats",
        phase=3,
        label="Per-scene beat and act authoring",
        owners=("beat", "spatial_act"),
        depends_on=("reference_render",),
        execution="fan_out",
        outputs=(
            "spatial_scene_acts_slice",
            "spatial_beat_acts_slices",
            "beats",
            "compiled_acts",
            "continuity_evidence",
        ),
    ),
    AgentPipelineNode(
        key="frame_images",
        phase=4,
        label="Story Atom frame images",
        owners=("frame", "frame_validator"),
        depends_on=("scene_beats",),
        execution="storyatom",
        outputs=("frame_descriptions", "frame_images"),
    ),
    AgentPipelineNode(
        key="scope_media",
        phase=5,
        label="Scope-specific media",
        owners=("trailer_cut", "page_batch"),
        depends_on=("frame_images",),
        execution="render",
        outputs=("clips_or_pages", "export_plan"),
    ),
)


# Human gate ladder matches northstar Stages 1–6:
#   Stage1 stop outline → Stage2 spatial, stop entity (reference upload
#   window) → reference renders, stop references → Stage3 stop script →
#   Stage4 stop timeline → Stage5/6 stop video.
# The ``entity`` rung is the reference-upload park: after spatial lands the
# pipeline waits so the operator can drop their own cast/prop/location
# reference images (base or per-state). Continuing renders only the
# references that are still missing (media_runtime skips artifacts that
# already exist on disk or are stamped on the graph).
GATE_CONTRACTS: tuple[GateContinueContract, ...] = (
    GateContinueContract(
        gate="outline",
        # studio_gate kept as "skeleton" only for stored UI gate strings;
        # operation that produces this stop is atom_outline (SA 1–4).
        studio_gate="skeleton",
        approval_key="skeletonApprovedAt",
        stop_after="scene_outline",
        stop_status="skeleton_review",
        # Declarative only -- nothing reads `evidence` at runtime. `scenes` is
        # scope-dependent: a trailer's stage-1 plan stops after `enrich` and
        # its containers arrive with the stage-3 `cut`, so its rung approves
        # the world (Studio labels it "World Approval"). The executable form of
        # this distinction is pipeline.storyatom.adapter.stage1_authors_scenes,
        # which the phase-1 job contract and the status ladder both gate on.
        evidence=("world", "story", "cast", "props", "scenes"),
        continue_operation="preproduction_build",
        resume_phase=2,
        requires_approved=(),
    ),
    GateContinueContract(
        gate="entity",
        # studio_gate matches the stored UI gate string for this park
        # (WorkflowGate 'entity_review' in Studio / older checkpoint rows).
        studio_gate="entity_review",
        approval_key="preAssetsApprovedAt",
        stop_after="spatial_build",
        stop_status="entity_review",
        evidence=("spatial_world", "reference_plan"),
        # reference_build is a render-only operation: resume_phase must stay
        # None so DIRECT_PHASE_BY_OPERATION keeps it off the authoring CLI.
        continue_operation="reference_build",
        resume_phase=None,
        requires_approved=("outline",),
    ),
    GateContinueContract(
        gate="references",
        studio_gate="references",
        approval_key="referencesApprovedAt",
        stop_after="reference_render",
        stop_status="reference_review",
        evidence=("cast_references", "prop_references", "location_views"),
        continue_operation="script_generation",
        resume_phase=3,
        requires_approved=("outline", "entity"),
    ),
    GateContinueContract(
        gate="script",
        studio_gate="script",
        approval_key="scriptApprovedAt",
        stop_after="scene_beats",
        stop_status="script_review",
        evidence=("beats", "compiled_acts", "continuity_evidence"),
        # Studio reviews the wave-7 scripts packet, then this starts stills.
        continue_operation="frame_generation",
        resume_phase=None,
        requires_approved=("outline", "entity", "references"),
    ),
    GateContinueContract(
        gate="timeline",
        studio_gate="timeline",
        approval_key="timelineApprovedAt",
        stop_after="frame_images",
        stop_status="timeline_review",
        evidence=("frame_images", "frame_review"),
        continue_operation="video_generation",
        resume_phase=5,
        requires_approved=("outline", "entity", "references", "script"),
    ),
    GateContinueContract(
        gate="video",
        studio_gate="video",
        approval_key="videoApprovedAt",
        stop_after="scope_media",
        stop_status="video_review",
        evidence=("clips_or_pages", "export_plan"),
        continue_operation="export",
        resume_phase=None,
        requires_approved=("outline", "entity", "references", "script", "timeline"),
    ),
)

# Alias for the entity gate's approval key. Older code paths refer to it as
# the "pre-assets" stamp; it is now a real human rung again (the reference
# upload window), not an auto-stamped soft key.
LEGACY_ENTITY_APPROVAL_KEY = "preAssetsApprovedAt"

GATE_ORDER = tuple(item.gate for item in GATE_CONTRACTS)
GATE_APPROVAL_KEYS = tuple((item.gate, item.approval_key) for item in GATE_CONTRACTS)
GATE_CONTRACTS_BY_NAME = {item.gate: item for item in GATE_CONTRACTS}
GATE_CONTRACTS_BY_STATUS = {item.stop_status: item for item in GATE_CONTRACTS}


def pipeline_graph_payload() -> dict[str, Any]:
    """Return the stable JSON shape used by reports and directing agents."""

    return {
        "engine": PIPELINE_ENGINE,
        "spec_version": PIPELINE_SPEC_VERSION,
        "nodes": [asdict(item) for item in AGENT_PIPELINE],
        "gates": [asdict(item) for item in GATE_CONTRACTS],
    }


def continue_contract_for_status(status: str) -> dict[str, Any] | None:
    contract = GATE_CONTRACTS_BY_STATUS.get(str(status or "").strip())
    return asdict(contract) if contract is not None else None


def uses_ensemble_engine(config: Mapping[str, Any] | None) -> bool:
    """Return whether an onboarding payload selects the direct ensemble."""

    payload = config or {}
    marker = payload.get("pipelineEngine") or payload.get("pipeline_engine") or ""
    return str(marker).strip() in PIPELINE_ENGINE_ALIASES


__all__ = [
    "AGENT_PIPELINE",
    "GATE_APPROVAL_KEYS",
    "GATE_CONTRACTS",
    "GATE_CONTRACTS_BY_NAME",
    "GATE_ORDER",
    "PIPELINE_ENGINE",
    "PIPELINE_ENGINE_ALIASES",
    "PIPELINE_OPERATIONS",
    "PIPELINE_SPEC_VERSION",
    "continue_contract_for_status",
    "pipeline_graph_payload",
    "uses_ensemble_engine",
]
