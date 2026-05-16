"""Support models for fields nested inside canonical graph nodes."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, model_validator

from pipeline.graph.field_provenance import FieldProvenance
from pipeline.graph.schema_enums import CastFrameRole, EdgeType, Posture, PropFrameRole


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

class CastVoice(BaseModel):
    """DEPRECATED — Voice and delivery profile.

    Per user directive: cast voice work is no longer performed by the REP
    overlay or production pipeline. Class kept for backward-compat with
    downstream code that still imports it (prompt_assembler/core.py);
    no fields tracked; all fields default-empty.
    """

    voice_description: str = Field(default="", exclude=True)
    quality_prefix: str = Field(default="", exclude=True)
    tone: Optional[str] = Field(default=None, exclude=True)
    pitch: Optional[str] = Field(default=None, exclude=True)
    accent: Optional[str] = Field(default=None, exclude=True)
    delivery_style: Optional[str] = Field(default=None, exclude=True)
    tempo: Optional[str] = Field(default=None, exclude=True)
    emotional_range: Optional[str] = Field(default=None, exclude=True)
    vocal_style: Optional[str] = Field(default=None, exclude=True)

class FrameCastVisible(BaseModel):
    """One visible cast member as authored on a `/:cast_visible` line.

    ACTIVE FIELDS (REP-overlay tracks):
      cast_id, frame_id, position, depth, head_facing, body_facing, state,
      interaction_document, action, movement, acting_cue, posture,
      eye_direction, clothing_state, clothing_current, injury, hair_state,
      active_state_tag, props_held, props_interacted, prop_relations
    DEPRECATED (excluded from operational schema, kept aliased for back-compat
    via the validator below):
      frame_role, voice_quality (→ tone_delivery on FrameNode),
      facing_direction (→ head_facing + body_facing),
      spatial_position (→ depth + position),
      screen_position (→ position),
      looking_at (→ eye_direction),
      emotion (→ frame-level emotion on FrameNode),
      emotion_intensity (not tracked)
    """

    cast_id: str
    frame_id: str = ""
    position: str = ""
    depth: str = ""
    head_facing: str = ""
    body_facing: str = ""
    state: str = "base"
    interaction_document: str = ""
    media_path: Optional[str] = None

    # DEPRECATED — frame_role no longer authored.
    frame_role: CastFrameRole = Field(default=CastFrameRole.BACKGROUND, exclude=True)
    action: str = ""
    movement: str = ""
    acting_cue: str = ""
    # DEPRECATED — voice authoring moved to FrameNode.tone_delivery.
    voice_quality: str = Field(default="", exclude=True)
    posture: Optional[Posture] = None
    # DEPRECATED — covered by head_facing + body_facing.
    facing_direction: str = Field(default="", exclude=True)
    # DEPRECATED — covered by depth + position.
    spatial_position: str = Field(default="", exclude=True)
    eye_direction: str = ""
    # DEPRECATED — covered by position.
    screen_position: str = Field(default="", exclude=True)
    # DEPRECATED — covered by eye_direction.
    looking_at: str = Field(default="", exclude=True)
    # DEPRECATED — frame-level emotion lives on FrameNode.emotion.
    emotion: str = Field(default="", exclude=True)
    # DEPRECATED — not tracked.
    emotion_intensity: Optional[float] = Field(default=None, exclude=True)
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

class VideoPromptDialogueTurn(BaseModel):
    """Ordered dialogue/performance item for a video prompt packet."""

    frame_id: str = ""
    cast_id: str = ""
    speaker_id: str = ""
    speaker_tag: str = ""
    tone_delivery: str = ""
    text: str = ""
    text_coordinate: str = ""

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
