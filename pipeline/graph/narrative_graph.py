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
    normalize_graph_schema_version,
)
from pipeline.graph.schema_support import GraphEdge, Provenance, canonical_edge_id
from pipeline.graph.schema import (
    GRAPH_ONTOLOGY_VERSION_V1,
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
    SceneNode,
    StorySpine,
    SubLocationNode,
    VideoPromptNode,
    VisualDirection,
    WorldContext,
)
from pipeline.graph.sketch_types import (
    ActContainer,
    CorrectionOp,
    CulledItem,
    EntityPresenceRecord,
    SketchMeta,
    TemporalStateSlot,
)


class NarrativeGraph(BaseModel):
    """The complete narrative graph for a project.
    Morpheus builds this incrementally. Downstream agents query it."""

    # Field-migration version (legacy wrappers, dialogue fold-in, …).
    schema_version: int = GRAPH_SCHEMA_VERSION
    # Ontology version: 1 = beat-as-scene (live); 2 = Scene→Beat→Frame(camera).
    # Missing on load ⇒ treat as 1 (see normalize_graph_schema_version).
    graph_schema_version: int = GRAPH_ONTOLOGY_VERSION_V1

    @model_validator(mode="before")
    @classmethod
    def _normalize_graph_schema_version(cls, data: Any) -> Any:
        return normalize_graph_schema_version(data)

    @model_validator(mode="before")
    @classmethod
    def _migrate_dialogue_registry_to_frames(cls, data: Any) -> Any:
        return migrate_dialogue_registry_to_frames(data)

    # Root — onboarding details only
    project: ProjectNode

    # World & Visual — standalone top-level nodes (seeded before cast)
    world: WorldContext = Field(default_factory=WorldContext)
    visual: VisualDirection = Field(default_factory=VisualDirection)

    # Whole-piece narrative spine (Q1). Additive; empty on legacy snapshots.
    story_spine: StorySpine = Field(default_factory=StorySpine)

    # Entity registries (base identity — static or slowly evolving)
    cast: dict[str, CastNode] = Field(default_factory=dict)
    locations: dict[str, LocationNode] = Field(default_factory=dict)
    sublocations: dict[str, SubLocationNode] = Field(default_factory=dict)
    props: dict[str, PropNode] = Field(default_factory=dict)

    # Story structure
    # v2 SceneNode registry (empty on v1). Dual-read via .scenes property / ontology helpers.
    scene_nodes: dict[str, SceneNode] = Field(default_factory=dict)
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
    # v2 scene id order (empty on v1 — scene_order property falls back to beat_order)
    scene_order_ids: list[str] = Field(default_factory=list)
    dialogue_order: list[str] = Field(default_factory=list)    # dialogue_ids in sequence

    # ─── Graph metadata ──────────────────────────────────────────────────

    # Completeness tracking — Morpheus uses this to know what's seeded
    seeded_domains: dict[str, bool] = Field(default_factory=lambda: {
        "world_context": False,
        "visual_direction": False,
        "story_spine": False,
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

    # ─── Claim-mode narrative tracking (S3 / Q1b) — additive, empty on legacy ──
    narrative_threads: list[dict[str, Any]] = Field(default_factory=list)
    beat_entity_presence: list[dict[str, Any]] = Field(default_factory=list)
    story_projection_findings: list[dict[str, Any]] = Field(default_factory=list)
    continuity_chain: dict[str, Any] = Field(default_factory=dict)
    claim_tensions: list[dict[str, Any]] = Field(default_factory=list)
    provisional_entity_ids: list[str] = Field(default_factory=list)
    enrichment_ledger: dict[str, str] = Field(default_factory=dict)
    claim_meta: dict[str, Any] = Field(default_factory=dict)

    # ─── Sketch layer (Lucid-merge Tier A/B) — additive, empty on legacy ──
    # Mechanical extract + resolve cull memory; correctors consume these.
    sketch_meta: SketchMeta = Field(default_factory=SketchMeta)
    culled_items: list[CulledItem] = Field(default_factory=list)
    correction_ledger: list[CorrectionOp] = Field(default_factory=list)
    temporal_slots: list[TemporalStateSlot] = Field(default_factory=list)
    # Typed presence join (mirrors / extends beat_entity_presence dict list).
    entity_presence: list[EntityPresenceRecord] = Field(default_factory=list)
    # Coarse act/sequence containers (CP2 spirit, lightweight).
    acts: list[ActContainer] = Field(default_factory=list)
    act_order: list[str] = Field(default_factory=list)

    @property
    def scenes(self) -> dict[str, Any]:
        """Dual-read: v2 SceneNode registry when present, else beat-as-scene (v1)."""
        if int(self.graph_schema_version or 1) >= 2 and self.scene_nodes:
            return self.scene_nodes
        return self.beats

    @scenes.setter
    def scenes(self, value: Any) -> None:
        if int(self.graph_schema_version or 1) >= 2:
            self.scene_nodes = _coerce_scene_registry(value)
        else:
            self.beats = _coerce_beat_registry(value, BeatNode)

    @property
    def scene_order(self) -> list[str]:
        if int(self.graph_schema_version or 1) >= 2 and self.scene_order_ids:
            return self.scene_order_ids
        if int(self.graph_schema_version or 1) >= 2 and self.scene_nodes:
            return list(self.scene_nodes.keys())
        return self.beat_order

    @scene_order.setter
    def scene_order(self, value: Any) -> None:
        ordered = list(value or [])
        if int(self.graph_schema_version or 1) >= 2:
            self.scene_order_ids = ordered
        else:
            self.beat_order = ordered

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


def _coerce_scene_registry(value: Any) -> dict[str, SceneNode]:
    if isinstance(value, dict):
        raw_items = value.items()
    elif isinstance(value, list):
        raw_items = ((None, item) for item in value)
    else:
        raw_items = []
    scenes: dict[str, SceneNode] = {}
    for raw_id, payload in raw_items:
        if isinstance(payload, SceneNode):
            scenes[payload.scene_id] = payload
            continue
        data = dict(payload) if isinstance(payload, dict) else {}
        if raw_id and not data.get("scene_id") and not data.get("beat_id"):
            data["scene_id"] = str(raw_id)
        scene = SceneNode.model_validate(data)
        scenes[scene.scene_id] = scene
    return scenes
