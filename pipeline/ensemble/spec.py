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
    execution: Literal["single", "parallel", "fan_out", "mechanical", "render"]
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
# six-camera, and scope-media boundaries.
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
        key="camera_frames",
        phase=4,
        label="Mechanical six-camera frames",
        owners=("frame_validator",),
        depends_on=("scene_beats",),
        execution="mechanical",
        outputs=("spatial_frame_acts_slices", "act_frames", "camera_views", "timeline_slots"),
    ),
    AgentPipelineNode(
        key="scope_media",
        phase=5,
        label="Scope-specific media",
        owners=("trailer_cut", "page_batch"),
        depends_on=("camera_frames",),
        execution="render",
        outputs=("clips_or_pages", "export_plan"),
    ),
)


# Human gate ladder matches northstar Stages 1–6:
#   Stage1 stop outline → Stage2 (spatial + refs, auto-chained) stop references
#   → Stage3 stop script → Stage4 stop timeline → Stage5/6 stop video.
# Legacy ``entity`` / ``preAssetsApprovedAt`` remains a soft compatibility key
# (auto-stamped when Stage 2 continues into reference_build) and is not a
# blocking human park.
GATE_CONTRACTS: tuple[GateContinueContract, ...] = (
    GateContinueContract(
        gate="outline",
        # studio_gate kept as "skeleton" only for stored UI gate strings;
        # operation that produces this stop is atom_outline (SA 1–4).
        studio_gate="skeleton",
        approval_key="skeletonApprovedAt",
        stop_after="scene_outline",
        stop_status="skeleton_review",
        evidence=("world", "story", "cast", "props", "scenes"),
        continue_operation="preproduction_build",
        resume_phase=2,
        requires_approved=(),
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
        requires_approved=("outline",),
    ),
    GateContinueContract(
        gate="script",
        studio_gate="script",
        approval_key="scriptApprovedAt",
        stop_after="scene_beats",
        stop_status="script_review",
        evidence=("beats", "compiled_acts", "continuity_evidence"),
        continue_operation="frame_generation",
        resume_phase=4,
        requires_approved=("outline", "references"),
    ),
    GateContinueContract(
        gate="timeline",
        studio_gate="timeline",
        approval_key="timelineApprovedAt",
        stop_after="camera_frames",
        stop_status="timeline_review",
        evidence=("six_camera_frames", "selected_timeline_slots"),
        continue_operation="video_generation",
        resume_phase=5,
        requires_approved=("outline", "references", "script"),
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
        requires_approved=("outline", "references", "script", "timeline"),
    ),
)

# Soft Stage-2 mid key (not in GATE_ORDER). Auto-stamped when spatial is ready
# and reference_build is enqueued so older clients/checkpoints stay valid.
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
