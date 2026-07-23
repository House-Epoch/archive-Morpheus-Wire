"""Typed graph slices passed through Spatial3D BUILD and ACTS.

These envelopes keep each spatial department on the smallest authoritative
portion of graph-v5.  They are intentionally graph projections, not a second
story schema: IDs and node payloads remain owned by ``NarrativeGraphV5``.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from pipeline.graph.v5.models import BeatNode, FrameNode, NarrativeGraphV5, SceneNode
from pipeline.spatial.spatiallang.compiler import CompiledSpatialDocument


class _Slice(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1] = 1
    slice_kind: str = Field(min_length=1)

    @property
    def content_hash(self) -> str:
        payload = self.model_dump(mode="json")
        return hashlib.sha256(
            json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()


class SpatialLocationSlice(_Slice):
    slice_kind: Literal["spatial_location_build"] = "spatial_location_build"
    location: dict[str, Any]
    scene_requirements: list[dict[str, Any]] = Field(default_factory=list)
    cast: list[dict[str, Any]] = Field(default_factory=list)
    props: list[dict[str, Any]] = Field(default_factory=list)


class SpatialWorldSlice(_Slice):
    slice_kind: Literal["spatial_world_build"] = "spatial_world_build"
    graph_schema_version: int = 5
    graph_content_hash: str = ""
    world: dict[str, Any]
    story: dict[str, Any]
    location_slices: list[SpatialLocationSlice]


class SpatialSceneActsSlice(_Slice):
    slice_kind: Literal["spatial_scene_acts"] = "spatial_scene_acts"
    graph_content_hash: str = ""
    scene: dict[str, Any]
    events: list[dict[str, Any]] = Field(default_factory=list)
    dialogue: list[dict[str, Any]] = Field(default_factory=list)
    cast: list[dict[str, Any]] = Field(default_factory=list)
    props: list[dict[str, Any]] = Field(default_factory=list)
    locations: list[dict[str, Any]] = Field(default_factory=list)
    cast_spawn_map: dict[str, str] = Field(default_factory=dict)
    canonical_worlds: dict[str, str] = Field(default_factory=dict)
    world_hashes: dict[str, str] = Field(default_factory=dict)


class SpatialBeatActsSlice(_Slice):
    slice_kind: Literal["spatial_beat_acts"] = "spatial_beat_acts"
    scene_id: str
    beat_id: str
    location_id: str
    beat: dict[str, Any]
    scene: dict[str, Any]
    cast_spawn_map: dict[str, str]
    canonical_world: str
    canonical_world_hash: str
    existing_act: dict[str, Any]


class SpatialFrameActsSlice(_Slice):
    slice_kind: Literal["spatial_frame_acts"] = "spatial_frame_acts"
    scene_id: str
    beat_id: str
    frame_id: str
    location_id: str
    world_version: int = Field(ge=1)
    world_hash: str
    construct_hash: str
    act_hash: str
    beat: dict[str, Any]
    frame: dict[str, Any]
    visible_entity_ids: list[str]
    bound_states: list[dict[str, Any]]
    act_lines: list[str]


SPATIAL_SLICE_SCHEMAS: dict[str, type[_Slice]] = {
    "spatial_world_build": SpatialWorldSlice,
    "spatial_location_build": SpatialLocationSlice,
    "spatial_scene_acts": SpatialSceneActsSlice,
    "spatial_beat_acts": SpatialBeatActsSlice,
    "spatial_frame_acts": SpatialFrameActsSlice,
}


def spatial_slice_schema(name: str) -> dict[str, Any]:
    """Expose the input/handoff JSON Schemas for prompts and diagnostics."""

    try:
        return SPATIAL_SLICE_SCHEMAS[name].model_json_schema()
    except KeyError as exc:
        raise KeyError(f"unknown spatial graph slice: {name}") from exc


def build_spatial_world_slice(graph: NarrativeGraphV5) -> SpatialWorldSlice:
    props = {item.prop_id: item for item in graph.props}
    cast = {item.cast_id: item for item in graph.cast}
    locations: list[SpatialLocationSlice] = []
    for location in graph.locations:
        scenes = [scene for scene in graph.scenes if location.location_id in scene.location_ids]
        prop_ids = list(dict.fromkeys(value for scene in scenes for value in scene.prop_ids))
        cast_ids = list(dict.fromkeys(value for scene in scenes for value in scene.cast_ids))
        locations.append(
            SpatialLocationSlice(
                location=location.model_dump(mode="json"),
                scene_requirements=[
                    {
                        "scene_id": scene.scene_id,
                        "cast_ids": list(scene.cast_ids),
                        "prop_ids": list(scene.prop_ids),
                    }
                    for scene in scenes
                ],
                cast=[cast[value].model_dump(mode="json") for value in cast_ids if value in cast],
                props=[props[value].model_dump(mode="json") for value in prop_ids if value in props],
            )
        )
    return SpatialWorldSlice(
        graph_schema_version=graph.schema_version,
        graph_content_hash=graph.content_hash,
        world=graph.world.model_dump(mode="json"),
        story=graph.story.model_dump(mode="json"),
        location_slices=locations,
    )


def build_spatial_scene_acts_slice(
    graph: NarrativeGraphV5,
    scene: SceneNode,
    documents: dict[str, CompiledSpatialDocument],
    *,
    cast_spawn_map: dict[str, str],
) -> SpatialSceneActsSlice:
    return SpatialSceneActsSlice(
        graph_content_hash=graph.content_hash,
        scene=scene.model_dump(mode="json"),
        events=[item.model_dump(mode="json") for item in graph.events if item.event_id in scene.event_ids],
        dialogue=[item.model_dump(mode="json") for item in graph.dialogue if item.dialogue_id in scene.dialogue_ids],
        cast=[item.model_dump(mode="json") for item in graph.cast if item.cast_id in scene.cast_ids],
        props=[item.model_dump(mode="json") for item in graph.props if item.prop_id in scene.prop_ids],
        locations=[item.model_dump(mode="json") for item in graph.locations if item.location_id in scene.location_ids],
        cast_spawn_map=cast_spawn_map,
        canonical_worlds={
            value: documents[value].canonical_source if value in documents else ""
            for value in scene.location_ids
        },
        world_hashes={
            value: documents[value].world_hash if value in documents else ""
            for value in scene.location_ids
        },
    )


def build_spatial_beat_acts_slice(
    scene_slice: SpatialSceneActsSlice,
    beat: dict[str, Any],
) -> SpatialBeatActsSlice:
    location_id = str(beat.get("location_id") or "")
    return SpatialBeatActsSlice(
        scene_id=str(scene_slice.scene.get("scene_id") or ""),
        beat_id=str(beat.get("id") or beat.get("beat_id") or ""),
        location_id=location_id,
        beat=beat,
        scene=scene_slice.scene,
        cast_spawn_map=scene_slice.cast_spawn_map,
        canonical_world=scene_slice.canonical_worlds[location_id],
        canonical_world_hash=scene_slice.world_hashes[location_id],
        existing_act=dict(beat.get("act") or {}),
    )


def build_spatial_frame_acts_slice(
    graph: NarrativeGraphV5,
    beat: BeatNode,
    frame: FrameNode,
    *,
    construct_hash: str,
) -> SpatialFrameActsSlice:
    return SpatialFrameActsSlice(
        scene_id=beat.scene_id,
        beat_id=beat.beat_id,
        frame_id=frame.frame_id,
        location_id=beat.location_id,
        world_version=graph.spatial_world.world_version,
        world_hash=graph.spatial_world.world_hash,
        construct_hash=construct_hash,
        act_hash=beat.act.act_hash,
        beat=beat.model_dump(mode="json"),
        frame=frame.model_dump(mode="json"),
        visible_entity_ids=list(frame.visible_entity_ids),
        bound_states=[item.model_dump(mode="json") for item in frame.bound_states],
        act_lines=list(beat.act.lines),
    )


__all__ = [
    "SpatialBeatActsSlice",
    "SpatialFrameActsSlice",
    "SpatialLocationSlice",
    "SpatialSceneActsSlice",
    "SpatialWorldSlice",
    "SPATIAL_SLICE_SCHEMAS",
    "build_spatial_beat_acts_slice",
    "build_spatial_frame_acts_slice",
    "build_spatial_scene_acts_slice",
    "build_spatial_world_slice",
    "spatial_slice_schema",
]
