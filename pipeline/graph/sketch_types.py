"""Lucid-merge sketch layer types (Tier A + B).

These expand node *roles* so mechanical Lucid-style extract can project onto
Morpheus ``NarrativeGraph`` without inventing a second SoT. All fields are
additive with empty defaults so legacy snapshots still load.

Roles:
  - Beat: operator triple + attachments owner + state trigger
  - Entity: candidate → confirmed canon + evidence + cull memory
  - Presence: who is on a scene/beat
  - Frame: camera consumer of beat attachments
  - Graph: culled_items, sketch_meta, correction_ledger, temporal_slots
"""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator


SketchStatus = Literal[
    "proposed",
    "confirmed",
    "provisional",
    "culled_restored",
    "dropped",
]

BeatOrigin = Literal["import", "claim", "user", "corrector", "tagger", "outline", ""]

AttachmentType = Literal["dialogue", "action", "signal", "frame"]

SignalType = Literal["narration", "sound", "visual_cue", "mood", "location", "time", ""]

PresenceRole = Literal[
    "focus",
    "supporting",
    "mentioned",
    "location",
    "prop",
    "background",
    "",
]

TemporalField = Literal[
    "mood",
    "status",
    "condition",
    "injury",
    "outfit",
    "possession",
    "active_state_tag",
    "other",
]

CorrectionActor = Literal["grok", "agent", "user", "system", ""]


class BeatAttachment(BaseModel):
    """Story atom attachment hanging off a beat (Lucid beat_attachments spirit).

    Attachments follow the beat on split; frames *consume* them for coverage.
    """

    attachment_id: str = ""
    attachment_type: AttachmentType = "action"
    ordinal: int = 0
    content: str = ""
    # dialogue
    speaker_id: str = ""
    speaker_name: str = ""
    tone: str = ""
    # frame seed (storyboard description, not gen media)
    frame_description: str = ""
    camera_direction: str = ""
    # signal
    signal_type: SignalType = ""
    signal_content: str = ""
    provenance_origin: str = "import"  # import|claim|corrector|user

    @model_validator(mode="before")
    @classmethod
    def _aliases(cls, data: Any) -> Any:
        if not isinstance(data, dict):
            return data
        d = dict(data)
        if not d.get("content") and d.get("signal_content") and d.get("attachment_type") == "signal":
            d["content"] = d.get("signal_content") or ""
        if not d.get("speaker_id") and d.get("speakerEntityId"):
            d["speaker_id"] = d.get("speakerEntityId") or ""
        if not d.get("speaker_name") and d.get("speaker"):
            d["speaker_name"] = d.get("speaker") or ""
        return d


class EntityPresenceRecord(BaseModel):
    """Who is “on” a scene or beat (Lucid scene_entity_presence spirit)."""

    entity_id: str
    grain_id: str = ""  # scene_id or beat_id this presence is keyed to
    grain_kind: Literal["scene", "beat", "frame", ""] = ""
    role: PresenceRole = "supporting"
    intensity: float = 0.0
    entity_type: str = ""  # cast|location|prop|…
    character_name: str = ""
    origin: str = "extract"  # extract|claim|corrector|pipeline

    @field_validator("intensity", mode="before")
    @classmethod
    def _clamp_intensity(cls, v: Any) -> float:
        try:
            x = float(v or 0.0)
        except (TypeError, ValueError):
            return 0.0
        return max(0.0, min(1.0, x))


class CulledItem(BaseModel):
    """Entity/name dropped by resolve/verifier — first-class corrector context."""

    name: str
    kind_guess: str = ""
    confidence: float = 0.0
    reason: str = ""
    evidence: list[str] = Field(default_factory=list)
    mention_count: int = 0
    source: str = "resolve"  # resolve|verifier|user|census
    suggested_op: str = ""  # restore|ignore|merge_into|""
    suggested_merge_into: str = ""
    original_candidate_id: str = ""


class TemporalStateSlot(BaseModel):
    """Beat-anchored temporal field (Lucid character_states / narrative-model)."""

    entity_id: str
    field: TemporalField | str = "condition"
    value: str = ""
    trigger_beat_id: str = ""
    resolution_beat_id: str = ""
    merge_strategy: Literal["temporal", "replace", "append"] = "temporal"
    origin: str = "extract"
    confidence: float = 0.0


class CorrectionOp(BaseModel):
    """One insertable correction applied (or proposed) against the graph."""

    op: str  # patch|confirm|drop|merge|restore|add_beat|…
    target_kind: str = ""  # cast|location|prop|beat|frame|scene|thread|graph
    target_id: str = ""
    fields: dict[str, Any] = Field(default_factory=dict)
    from_culled: str = ""
    into_id: str = ""
    by: CorrectionActor | str = ""
    at: str = ""  # ISO-8601
    note: str = ""


class SketchMeta(BaseModel):
    """How the sketch layer was produced (Lucid bootstrap / O2 / hybrid)."""

    source: str = ""  # lucid_bootstrap|o2_extract|claim|hybrid|""
    generator: str = ""
    extract_counts: dict[str, int] = Field(default_factory=dict)
    resolve_stats: dict[str, Any] = Field(default_factory=dict)
    id_map: dict[str, str] = Field(default_factory=dict)  # external_id → morpheus_id
    notes: list[str] = Field(default_factory=list)


class CompositionSeed(BaseModel):
    """Structural composition hints (Lucid composition-engine spirit) — Stage 2 may overwrite."""

    shot: str = ""
    angle: str = ""
    placement: str = ""
    grouping: str = ""
    focus: str = ""
    movement: str = ""
    blocking: str = ""
    transition: str = ""
    lens: str = ""
    rule: str = ""
    origin: str = "structural"  # structural|claim|corrector|stage2


class EntitySketchFields(BaseModel):
    """Shared sketch-layer fields projected onto cast/location/prop nodes."""

    sketch_status: SketchStatus | str = "proposed"
    extract_confidence: float = 0.0
    mention_count: int = 0
    significance: str = ""
    aliases: list[str] = Field(default_factory=list)
    evidence: list[str] = Field(default_factory=list)
    merged_from: list[str] = Field(default_factory=list)
    version_hash: str = ""
    breadcrumb: str = ""
    # Lucid entity sub-entry category keys pending enrich (field_contracts align)
    sub_entry_categories: list[str] = Field(default_factory=list)


class ThreadGrainTag(BaseModel):
    """Thread intensity on a scene or beat grain."""

    grain_id: str
    grain_kind: Literal["scene", "beat", ""] = "beat"
    intensity: float = 0.5
    origin: str = "synthesis"

    @field_validator("intensity", mode="before")
    @classmethod
    def _clamp(cls, v: Any) -> float:
        try:
            x = float(v or 0.0)
        except (TypeError, ValueError):
            return 0.0
        return max(0.0, min(1.0, x))


class ActContainer(BaseModel):
    """Coarse act/sequence container (Lucid CP2 spirit, lightweight)."""

    act_id: str
    title: str = ""
    ordinal: int = 0
    start_ordinal: int = 0  # inclusive scene/beat ordinal range
    end_ordinal: int = 0
    scene_ids: list[str] = Field(default_factory=list)
    beat_ids: list[str] = Field(default_factory=list)
    breadcrumb: str = ""


__all__ = [
    "ActContainer",
    "AttachmentType",
    "BeatAttachment",
    "BeatOrigin",
    "CompositionSeed",
    "CorrectionActor",
    "CorrectionOp",
    "CulledItem",
    "EntityPresenceRecord",
    "EntitySketchFields",
    "PresenceRole",
    "SignalType",
    "SketchMeta",
    "SketchStatus",
    "TemporalField",
    "TemporalStateSlot",
    "ThreadGrainTag",
]
