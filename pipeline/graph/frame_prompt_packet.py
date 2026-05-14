"""Runtime prompt packet structures derived from FrameNode data.

These are not graph schema nodes. They are transient assembly objects used by
prompt builders and validators while the prompt layer moves toward direct
FramePromptNode usage.
"""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field, model_validator


_LEGACY_SHOT_INTENT_FIELDS = (
    "formula_tag",
    "shot",
    "angle",
    "movement",
    "focus",
    "placement",
    "grouping",
    "transition",
    "rule",
    "dramatic_purpose",
    "beat_turn",
    "pov_owner",
    "viewer_knowledge_delta",
    "power_dynamic",
    "tension_source",
    "camera_motivation",
    "movement_motivation",
    "movement_path",
    "reaction_target",
)


def _legacy_shot_description(value: object) -> str:
    if not value:
        return ""
    if isinstance(value, dict):
        parts = [str(value.get(field) or "").strip() for field in _LEGACY_SHOT_INTENT_FIELDS]
    else:
        parts = [str(getattr(value, field, "") or "").strip() for field in _LEGACY_SHOT_INTENT_FIELDS]
    seen: set[str] = set()
    unique = []
    for part in parts:
        if not part or part in seen:
            continue
        seen.add(part)
        unique.append(part)
    return " | ".join(unique)


class FrameNeighborBeat(BaseModel):
    """Previous/next frame context used when assembling continuity-aware prompts."""

    frame_id: Optional[str] = None
    narrative_beat: str = ""
    action_summary: str = ""
    formula_tag: Optional[str] = None
    beat_id: Optional[str] = None
    is_dialogue: bool = False

    @model_validator(mode="before")
    @classmethod
    def _migrate_scene_payload(cls, data):
        if not isinstance(data, dict):
            return data
        migrated = dict(data)
        if not migrated.get("beat_id") and "scene_id" in migrated:
            migrated["beat_id"] = migrated.get("scene_id")
        return migrated

    @property
    def scene_id(self) -> Optional[str]:
        return self.beat_id

    @scene_id.setter
    def scene_id(self, value: Optional[str]) -> None:
        self.beat_id = value or None


class FrameAudioTurn(BaseModel):
    """A single audible dialogue turn during the frame."""

    dialogue_id: str = ""
    cast_id: str = ""
    speaker: str = ""
    line: str = ""
    performance_direction: str = ""
    env_intensity: Optional[str] = None
    env_distance: Optional[str] = None
    env_medium: Optional[str] = None
    env_atmosphere: list[str] = Field(default_factory=list)


class FrameAudioBeat(BaseModel):
    """Native-audio context passed into image/video prompt assembly."""

    dialogue_present: bool = False
    turns: list[FrameAudioTurn] = Field(default_factory=list)
    ambient_layers: list[str] = Field(default_factory=list)
    background_music: Optional[str] = None


class FramePromptPacket(BaseModel):
    """Transient per-frame prompt packet derived from canonical graph nodes."""

    frame_id: str
    beat_id: str
    sequence_index: int
    location_id: Optional[str] = None
    subject_count: int = 0
    visible_cast_ids: list[str] = Field(default_factory=list)
    visible_prop_ids: list[str] = Field(default_factory=list)
    previous_beat: Optional[FrameNeighborBeat] = None
    current_beat: str = ""
    video_optimized_prompt_block: str = ""
    next_beat: Optional[FrameNeighborBeat] = None
    continuity_deltas: list[str] = Field(default_factory=list)
    cast_invariants: list[str] = Field(default_factory=list)
    prop_invariants: list[str] = Field(default_factory=list)
    location_invariants: list[str] = Field(default_factory=list)
    blocking: list[str] = Field(default_factory=list)
    background: list[str] = Field(default_factory=list)
    shot_description: str = ""
    audio: FrameAudioBeat = Field(default_factory=FrameAudioBeat)

    @model_validator(mode="before")
    @classmethod
    def _migrate_scene_payload(cls, data):
        if not isinstance(data, dict):
            return data
        migrated = dict(data)
        if not migrated.get("beat_id") and "scene_id" in migrated:
            migrated["beat_id"] = migrated.get("scene_id")
        if not migrated.get("shot_description") and migrated.get("shot_intent"):
            migrated["shot_description"] = _legacy_shot_description(migrated.get("shot_intent"))
        return migrated

    @property
    def scene_id(self) -> str:
        return self.beat_id

    @scene_id.setter
    def scene_id(self, value: str) -> None:
        self.beat_id = value or ""
