"""Canonical identifiers and directing graph for the Morpheus pipeline.

The graph in this module is deliberately small and executable. It is shared by
the worker bridge, Studio progression, approval routes, and the Morpheus agent's
``phase_state`` tool so those surfaces cannot silently invent different gate
ladders or resume targets.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass
from typing import Any, Literal


PIPELINE_SPEC_VERSION = "0.2.1"
PIPELINE_ENGINE = "ensemble_v0_2_1"

PIPELINE_ENGINE_ALIASES = frozenset({PIPELINE_ENGINE, "ensemble_v3_1"})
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
        "media_restyle",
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
    """One dependency node in the active production graph."""

    key: str
    phase: int
    label: str
    owners: tuple[str, ...]
    depends_on: tuple[str, ...]
    execution: Literal["single", "parallel", "fan_out", "mechanical", "render", "storyatom", "director"]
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


# Story Atom owns narrative truth through scenes/beats/events. Morpheus owns
# media planning and execution from the first frame onward. Phase integers are
# retained as UI/back-compat coordinates only; operation identity is canonical.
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
        owners=("story_atom",),
        depends_on=("source_freeze",),
        execution="storyatom",
        outputs=("world", "locations", "story", "events", "narratives"),
    ),
    AgentPipelineNode(
        key="entity_enrichment",
        phase=1,
        label="Cast, prop and continuity enrichment",
        owners=("story_atom",),
        depends_on=("story_foundation",),
        execution="storyatom",
        outputs=("cast_states", "prop_states", "dialogue", "chrono"),
    ),
    AgentPipelineNode(
        key="scene_outline",
        phase=1,
        label="Approved story outline",
        owners=("story_atom",),
        depends_on=("entity_enrichment",),
        execution="storyatom",
        outputs=("story_outline", "entity_edges"),
    ),
    AgentPipelineNode(
        key="spatial_build",
        phase=2,
        label="Reference preparation park",
        owners=(),
        depends_on=("scene_outline",),
        execution="mechanical",
        outputs=("reference_plan",),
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
        label="Story scenes, beats and events",
        owners=("story_atom",),
        depends_on=("reference_render",),
        execution="storyatom",
        outputs=("scenes", "beats", "events", "dialogue_bindings", "continuity_evidence"),
    ),
    AgentPipelineNode(
        key="frame_images",
        phase=4,
        label="Sequential Morpheus frame direction and render",
        owners=("frame_director", "frame_observer"),
        depends_on=("scene_beats",),
        execution="director",
        outputs=("frame_intents", "frame_directions", "accepted_frame_images", "frame_observations"),
    ),
    AgentPipelineNode(
        key="scope_media",
        phase=5,
        label="Sequential Morpheus video direction and render",
        owners=("video_director", "video_observer"),
        depends_on=("frame_images",),
        execution="director",
        outputs=("accepted_clips", "clip_observations", "export_plan"),
    ),
)


# Human gate ladder. References include the Story Atom scene/beat handoff, so
# the references approval is the last authoring gate. Everything after that is
# Morpheus-owned media production; no separate script approval is required.
GATE_CONTRACTS: tuple[GateContinueContract, ...] = (
    GateContinueContract(
        gate="outline",
        studio_gate="skeleton",
        approval_key="skeletonApprovedAt",
        stop_after="scene_outline",
        stop_status="skeleton_review",
        evidence=("world", "story", "cast", "props"),
        continue_operation="preproduction_build",
        resume_phase=2,
        requires_approved=(),
    ),
    GateContinueContract(
        gate="entity",
        studio_gate="entity_review",
        approval_key="preAssetsApprovedAt",
        stop_after="spatial_build",
        stop_status="entity_review",
        evidence=("reference_plan",),
        continue_operation="reference_build",
        resume_phase=None,
        requires_approved=("outline",),
    ),
    GateContinueContract(
        gate="references",
        studio_gate="references",
        approval_key="referencesApprovedAt",
        stop_after="reference_render_and_story_plan",
        stop_status="reference_review",
        evidence=("cast_references", "prop_references", "location_views", "scenes", "beats", "events"),
        continue_operation="frame_generation",
        resume_phase=None,
        requires_approved=("outline", "entity"),
    ),
    GateContinueContract(
        gate="script",
        studio_gate="script",
        approval_key="scriptApprovedAt",
        stop_after="scene_beats",
        stop_status="script_review",
        evidence=("scenes", "beats", "events", "dialogue_bindings", "continuity_evidence"),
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
        evidence=("accepted_frame_images", "frame_observations"),
        continue_operation="video_generation",
        resume_phase=None,
        requires_approved=("outline", "entity", "references"),
    ),
    GateContinueContract(
        gate="video",
        studio_gate="video",
        approval_key="videoApprovedAt",
        stop_after="scope_media",
        stop_status="video_review",
        evidence=("accepted_clips", "clip_observations", "export_plan"),
        continue_operation="export",
        resume_phase=None,
        requires_approved=("outline", "entity", "references", "timeline"),
    ),
)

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
