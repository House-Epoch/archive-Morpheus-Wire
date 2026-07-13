"""Strict direct graph contracts for the transactional Studio pipeline."""

from __future__ import annotations

import hashlib
import json
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


GRAPH_SCHEMA_VERSION_V5 = 5
CameraRole = Literal[
    "establishing",
    "wide_action",
    "medium_primary",
    "medium_secondary",
    "close_emotion",
    "detail_insert",
]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SourcePoint(_Strict):
    line: int = Field(ge=1)
    column: int = Field(ge=1)
    offset: int = Field(ge=0)


class SourceSpan(_Strict):
    """Half-open span into one normalized source document."""

    document_id: str = Field(min_length=1)
    normalized_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    start: SourcePoint
    end: SourcePoint
    excerpt: str = ""

    @model_validator(mode="after")
    def _ordered(self) -> "SourceSpan":
        if self.end.offset < self.start.offset:
            raise ValueError("source span end must not precede start")
        return self


class SourceDocumentRef(_Strict):
    document_id: str = Field(min_length=1)
    name: str = ""
    original_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    normalized_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    normalized_path: str = ""


class ProjectNode(_Strict):
    project_id: str = Field(min_length=1)
    title: str = ""
    scope: Literal["film", "comic", "trailer"] = "film"
    creativity: Literal["strict", "balanced", "creative"] = "balanced"


class StoryNode(_Strict):
    story_id: str = "story"
    synopsis: str = ""
    key_events: list[str] = Field(default_factory=list)
    possible_narratives: list[str] = Field(default_factory=list)
    source_spans: list[SourceSpan] = Field(default_factory=list)


class WorldPrinciple(_Strict):
    principle_id: str = Field(min_length=1)
    description: str = ""


class WorldNode(_Strict):
    world_id: str = "world"
    era: str = ""
    advancements: str = ""
    description: str = ""
    principles: list[WorldPrinciple] = Field(default_factory=list)
    source_spans: list[SourceSpan] = Field(default_factory=list)


class EntityState(_Strict):
    state_id: str = Field(min_length=1)
    label: str = ""
    description: str = ""
    reference_artifact_ids: list[str] = Field(default_factory=list)


class CastNode(_Strict):
    cast_id: str = Field(min_length=1)
    name: str = ""
    genotype: dict[str, str] = Field(default_factory=dict)
    phenotype: dict[str, str] = Field(default_factory=dict)
    states: list[EntityState] = Field(default_factory=list)
    source_spans: list[SourceSpan] = Field(default_factory=list)


class LocationSpatialSpec(_Strict):
    size: str = ""
    structures: list[dict[str, Any]] = Field(default_factory=list)
    navigable_areas: list[str] = Field(default_factory=list)
    grid_artifact_ids: list[str] = Field(default_factory=list)


class LocationNode(_Strict):
    location_id: str = Field(min_length=1)
    name: str = ""
    description: str = ""
    implied: bool = False
    spatial: LocationSpatialSpec = Field(default_factory=LocationSpatialSpec)
    states: list[EntityState] = Field(default_factory=list)
    source_spans: list[SourceSpan] = Field(default_factory=list)


class PropNode(_Strict):
    prop_id: str = Field(min_length=1)
    name: str = ""
    appearance: str = ""
    function: str = ""
    states: list[EntityState] = Field(default_factory=list)
    source_spans: list[SourceSpan] = Field(default_factory=list)


class DialogueLine(_Strict):
    dialogue_id: str = Field(min_length=1)
    speaker_id: str = ""
    text: str = ""
    delivery: str = ""
    source_span: SourceSpan | None = None


class SceneEvent(_Strict):
    event_id: str = Field(min_length=1)
    summary: str = ""
    source_spans: list[SourceSpan] = Field(default_factory=list)


class SceneNode(_Strict):
    scene_id: str = Field(min_length=1)
    ordinal: int = Field(ge=1)
    title: str = ""
    start: str = ""
    events: list[SceneEvent] = Field(default_factory=list)
    end: str = ""
    cast_ids: list[str] = Field(default_factory=list)
    location_ids: list[str] = Field(default_factory=list)
    prop_ids: list[str] = Field(default_factory=list)
    dialogue_ids: list[str] = Field(default_factory=list)
    source_spans: list[SourceSpan] = Field(default_factory=list)


class SpatialPosition(_Strict):
    entity_id: str = Field(min_length=1)
    x: float = 0
    y: float = 0
    z: float = 0
    facing_degrees: float = Field(default=0, ge=0, lt=360)


class BeatNode(_Strict):
    beat_id: str = Field(min_length=1)
    scene_id: str = Field(min_length=1)
    ordinal: int = Field(ge=1)
    initial_action: str = ""
    resolving_action: str = ""
    dialogue_ids: list[str] = Field(default_factory=list)
    entity_positions: list[SpatialPosition] = Field(default_factory=list)
    source_spans: list[SourceSpan] = Field(default_factory=list)


class CameraIntent(_Strict):
    role: CameraRole
    shot_scale: str = ""
    elevation: str = "eye"
    azimuth_degrees: float = Field(default=0, ge=0, lt=360)
    target_entity_ids: list[str] = Field(default_factory=list)
    framing_notes: str = ""


class FrameNode(_Strict):
    frame_id: str = Field(min_length=1)
    beat_id: str = Field(min_length=1)
    scene_id: str = Field(min_length=1)
    camera_ordinal: Annotated[int, Field(ge=1, le=6)]
    camera: CameraIntent
    visible_entity_ids: list[str] = Field(default_factory=list)
    image_prompt: str = ""
    previs_artifact_id: str = ""
    image_artifact_id: str = ""


class VideoClipNode(_Strict):
    clip_id: str = Field(min_length=1)
    beat_id: str = Field(min_length=1)
    hero_frame_id: str = Field(min_length=1)
    video_artifact_id: str = ""


class NarrativeGraphV5(_Strict):
    """Direct typed graph; authored facts never contain generated media blobs."""

    schema_version: Literal[5] = GRAPH_SCHEMA_VERSION_V5
    revision: int = Field(default=1, ge=1)
    content_hash: str = ""
    project: ProjectNode
    sources: list[SourceDocumentRef] = Field(default_factory=list)
    story: StoryNode = Field(default_factory=StoryNode)
    world: WorldNode = Field(default_factory=WorldNode)
    cast: list[CastNode] = Field(default_factory=list)
    locations: list[LocationNode] = Field(default_factory=list)
    props: list[PropNode] = Field(default_factory=list)
    dialogue: list[DialogueLine] = Field(default_factory=list)
    scenes: list[SceneNode] = Field(default_factory=list)
    beats: list[BeatNode] = Field(default_factory=list)
    frames: list[FrameNode] = Field(default_factory=list)
    video_clips: list[VideoClipNode] = Field(default_factory=list)

    @model_validator(mode="after")
    def _validate_graph(self) -> "NarrativeGraphV5":
        groups = {
            "source": [item.document_id for item in self.sources],
            "cast": [item.cast_id for item in self.cast],
            "location": [item.location_id for item in self.locations],
            "prop": [item.prop_id for item in self.props],
            "dialogue": [item.dialogue_id for item in self.dialogue],
            "scene": [item.scene_id for item in self.scenes],
            "beat": [item.beat_id for item in self.beats],
            "frame": [item.frame_id for item in self.frames],
            "clip": [item.clip_id for item in self.video_clips],
        }
        for label, values in groups.items():
            if len(values) != len(set(values)):
                raise ValueError(f"duplicate {label} id")

        cast_ids = set(groups["cast"])
        location_ids = set(groups["location"])
        prop_ids = set(groups["prop"])
        dialogue_ids = set(groups["dialogue"])
        scene_ids = set(groups["scene"])
        beat_ids = set(groups["beat"])
        frame_ids = set(groups["frame"])
        for scene in self.scenes:
            _require_subset(scene.cast_ids, cast_ids, f"scene {scene.scene_id} cast")
            _require_subset(scene.location_ids, location_ids, f"scene {scene.scene_id} locations")
            _require_subset(scene.prop_ids, prop_ids, f"scene {scene.scene_id} props")
            _require_subset(scene.dialogue_ids, dialogue_ids, f"scene {scene.scene_id} dialogue")
        for beat in self.beats:
            if beat.scene_id not in scene_ids:
                raise ValueError(f"beat {beat.beat_id} references unknown scene {beat.scene_id}")
            _require_subset(beat.dialogue_ids, dialogue_ids, f"beat {beat.beat_id} dialogue")
        frames_by_beat: dict[str, list[FrameNode]] = {}
        for frame in self.frames:
            if frame.beat_id not in beat_ids:
                raise ValueError(f"frame {frame.frame_id} references unknown beat {frame.beat_id}")
            if frame.scene_id not in scene_ids:
                raise ValueError(f"frame {frame.frame_id} references unknown scene {frame.scene_id}")
            frames_by_beat.setdefault(frame.beat_id, []).append(frame)
        for beat_id, frames in frames_by_beat.items():
            if len(frames) != 6:
                raise ValueError(f"beat {beat_id} must have exactly six frames once framed")
            ordinals = {frame.camera_ordinal for frame in frames}
            roles = {frame.camera.role for frame in frames}
            if ordinals != set(range(1, 7)) or len(roles) != 6:
                raise ValueError(f"beat {beat_id} must use six unique ordinals and camera roles")
        for clip in self.video_clips:
            if clip.beat_id not in beat_ids or clip.hero_frame_id not in frame_ids:
                raise ValueError(f"clip {clip.clip_id} has an invalid beat or hero frame")
            if not any(
                frame.frame_id == clip.hero_frame_id
                for frame in frames_by_beat.get(clip.beat_id, [])
            ):
                raise ValueError(
                    f"clip {clip.clip_id} hero frame does not belong to beat {clip.beat_id}"
                )
        return self


def _require_subset(values: list[str], allowed: set[str], label: str) -> None:
    missing = sorted(set(values) - allowed)
    if missing:
        raise ValueError(f"{label} references unknown ids: {', '.join(missing)}")


def content_hash_payload(payload: dict[str, Any]) -> str:
    data = dict(payload)
    data.pop("content_hash", None)
    encoded = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def stamp_content_hash(graph: NarrativeGraphV5) -> NarrativeGraphV5:
    digest = content_hash_payload(graph.model_dump(mode="json"))
    return graph.model_copy(update={"content_hash": digest})


__all__ = [
    "GRAPH_SCHEMA_VERSION_V5",
    "BeatNode",
    "CameraIntent",
    "CameraRole",
    "CastNode",
    "DialogueLine",
    "EntityState",
    "FrameNode",
    "LocationNode",
    "NarrativeGraphV5",
    "ProjectNode",
    "PropNode",
    "SceneEvent",
    "SceneNode",
    "SourceDocumentRef",
    "SourcePoint",
    "SourceSpan",
    "SpatialPosition",
    "StoryNode",
    "VideoClipNode",
    "WorldNode",
    "content_hash_payload",
    "stamp_content_hash",
]

