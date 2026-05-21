"""Top-level graph container for canonical schema nodes."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, model_validator

from pipeline.graph.schema_migrations import (
    _coerce_beat_registry,
    migrate_dialogue_registry_to_frames,
    migrate_legacy_frame_sidecars,
    migrate_legacy_scenes_to_beats,
)
from pipeline.graph.schema_support import GraphEdge, Provenance, canonical_edge_id
from pipeline.graph.schema import (
    GRAPH_SCHEMA_VERSION,
    BeatNode,
    BeatPromptNode,
    CastNode,
    CastPromptNode,
    FrameNode,
    FramePromptNode,
    LocationNode,
    LocationPromptNode,
    ProjectNode,
    PropNode,
    PropPromptNode,
    SubLocationNode,
    VideoPromptNode,
    VisualDirection,
    WorldContext,
)


class NarrativeGraph(BaseModel):
    """The complete narrative graph for a project.
    Morpheus builds this incrementally. Downstream agents query it."""

    schema_version: int = GRAPH_SCHEMA_VERSION

    @model_validator(mode="before")
    @classmethod
    def _migrate_dialogue_registry_to_frames(cls, data: Any) -> Any:
        return migrate_dialogue_registry_to_frames(data)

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
    # Legacy saved graphs may still carry top-level dialogue payloads. New
    # graph writes store dialogue on FrameNode.dialogue; this raw map only
    # exists so validators/readers can migrate old JSON without a dedicated dialogue
    # class.
    dialogue: dict[str, dict[str, Any]] = Field(default_factory=dict)

    # Prompt-facing packets derived from canonical graph nodes.
    cast_prompt_nodes: dict[str, CastPromptNode] = Field(default_factory=dict)
    location_prompt_nodes: dict[str, LocationPromptNode] = Field(default_factory=dict)
    prop_prompt_nodes: dict[str, PropPromptNode] = Field(default_factory=dict)
    beat_prompt_nodes: dict[str, BeatPromptNode] = Field(default_factory=dict)
    frame_prompt_nodes: dict[str, FramePromptNode] = Field(default_factory=dict)
    video_prompt_nodes: dict[str, VideoPromptNode] = Field(default_factory=dict)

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

    # ─── New plan entities (morpheuswire_plan.md §3.3 — additive only) ───
    # Structural hierarchy: SERIES → CHAPTER → ACT → SCENE → BEAT
    plan_series: dict[str, Any] = Field(default_factory=dict)      # {tag: SeriesEntity.dict}
    plan_chapters: dict[str, Any] = Field(default_factory=dict)    # {id: ChapterEntity.dict}
    plan_acts: dict[str, Any] = Field(default_factory=dict)        # {id: ActEntity.dict}
    plan_scenes: dict[str, Any] = Field(default_factory=dict)      # {id: SceneEntity.dict}
    # Plan-translated entities (new schema versions of cast/location/prop/world)
    plan_world: dict[str, Any] = Field(default_factory=dict)
    plan_cast: dict[str, Any] = Field(default_factory=dict)
    plan_locations: dict[str, Any] = Field(default_factory=dict)
    plan_props: dict[str, Any] = Field(default_factory=dict)
    # DSL preamble — serialised DSL text for the entire project
    dsl_preamble: str = ""
    # Context packs (persisted for traceability — §4.4, §4.5.5)
    scene_context_packs: dict[str, Any] = Field(default_factory=dict)
    frame_context_packs: dict[str, Any] = Field(default_factory=dict)
    # Sensitivity packs (per beat/frame per wave — §3.3)
    beat_sensitivity_packs: dict[str, Any] = Field(default_factory=dict)
    frame_sensitivity_packs: dict[str, Any] = Field(default_factory=dict)
    # Ripple history — wave convergence records
    ripple_history: list[dict[str, Any]] = Field(default_factory=list)
    # Job-level orchestration metadata (§5.1)
    morpheus_job_state: str = ""
    morpheus_job_config: dict[str, Any] = Field(default_factory=dict)

    # Build stats
    total_tokens_used: int = 0
    build_log: list[str] = Field(default_factory=list)

    @property
    def scenes(self) -> dict[str, BeatNode]:
        return self.beats

    @scenes.setter
    def scenes(self, value: Any) -> None:
        self.beats = _coerce_beat_registry(value, BeatNode)

    @property
    def scene_order(self) -> list[str]:
        return self.beat_order

    @scene_order.setter
    def scene_order(self, value: Any) -> None:
        self.beat_order = list(value or [])

    @model_validator(mode="before")
    @classmethod
    def _migrate_legacy_scenes_to_beats(cls, data: Any) -> Any:
        return migrate_legacy_scenes_to_beats(data, BeatNode)

    @model_validator(mode="before")
    @classmethod
    def _migrate_legacy_frame_sidecars(cls, data: Any) -> Any:
        return migrate_legacy_frame_sidecars(data)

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
        ]
        for registry_name, registry in node_registries:
            for node_id, node in registry.items():
                if isinstance(node, dict):
                    provenance = node.get("provenance") or {}
                    source_prose_chunk = (
                        provenance.get("source_prose_chunk", "")
                        if isinstance(provenance, dict)
                        else getattr(provenance, "source_prose_chunk", "")
                    )
                else:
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
