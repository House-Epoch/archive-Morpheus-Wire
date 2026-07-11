"""Top-level graph container for canonical schema nodes."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field, model_validator

from pipeline.graph.schema_migrations import (
    _coerce_beat_registry,
    backfill_frame_cast_roles,
    migrate_dialogue_registry_to_frames,
    migrate_legacy_frame_sidecars,
    migrate_legacy_scenes_to_beats,
)
from pipeline.graph.schema_support import (
    GraphEdge,
    Provenance,
    SpatialWorldState,
    canonical_edge_id,
)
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

    # Native spatial index. Empty on legacy projects until the Phase 3 handoff
    # compiles location constructs and exact act frames.
    spatial_world: SpatialWorldState = Field(default_factory=SpatialWorldState)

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

    # Inter-cast spatial relations carved per frame by the context-pack
    # assembler — see `pipeline.graph.context_packs.build_frame_context_pack`.
    # Keyed by frame_id (legacy snapshots may still carry beat_id keys); each
    # entry is the list of `spatial_relations` prose lines for that frame
    # that mention ≥2 cast tags from CAST_PRESENT.
    # Frame agents read this as a first-class advisory constraint surface;
    # the legacy `relational_position` / `position_sensitivities` on
    # `FrameCastVisible` remain the authoritative per-cast blocking.
    cast_to_cast_relations: dict[str, list[str]] = Field(default_factory=dict)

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
        # Compose the G1 presence backfill after the sidecar fold-in so it sees
        # the final cast_visible payloads regardless of validator ordering.
        return backfill_frame_cast_roles(migrate_legacy_frame_sidecars(data))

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
