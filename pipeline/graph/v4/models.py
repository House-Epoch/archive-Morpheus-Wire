"""Strict v4 authored-graph models (extra=forbid on core payloads)."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field


GRAPH_SCHEMA_VERSION_V4 = 4


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProjectSpecV4(_Strict):
    project_id: str = ""
    title: str = ""
    logline: str = ""
    schema_version: int = GRAPH_SCHEMA_VERSION_V4


class WorldSpecV4(_Strict):
    era: str = ""
    culture: str = ""
    technology_level: str = ""
    world_description: str = ""


class VisualSpecV4(_Strict):
    media_style: str = ""
    color_palette: str = ""
    lighting_philosophy: str = ""


class CastBindingV4(_Strict):
    cast_id: str = ""
    state_tag: str = ""
    screen_position: str = ""


class PropBindingV4(_Strict):
    prop_id: str = ""
    state_tag: str = ""


class LocationBindingV4(_Strict):
    location_id: str = ""
    sublocation_id: str = ""


class DialogueLineV4(_Strict):
    """Authored dialogue for the **video** path only (not frame image prompts)."""

    speaker_id: str = ""
    text: str = ""
    tone_delivery: str = ""


class CameraIntentV4(_Strict):
    shot_scale: str = ""
    camera_height: str = ""
    cam_direction: str = ""
    framing_notes: str = ""


class ContinuityConstraintV4(_Strict):
    kind: str = ""
    detail: str = ""


class FrameSpecV4(_Strict):
    """Authored intent only — no media paths, QC, provider jobs, or ActFrame."""

    frame_id: str
    beat_id: str = ""
    ordinal: int = 0
    shot_description: str = ""
    lighting: str = ""
    emotion: str = ""
    location: LocationBindingV4 = Field(default_factory=LocationBindingV4)
    cast: list[CastBindingV4] = Field(default_factory=list)
    props: list[PropBindingV4] = Field(default_factory=list)
    dialogue: list[DialogueLineV4] = Field(default_factory=list)
    camera: CameraIntentV4 = Field(default_factory=CameraIntentV4)
    continuity: list[ContinuityConstraintV4] = Field(default_factory=list)


class NarrativeGraphV4(_Strict):
    """Strict authored graph revision (projections live outside this document)."""

    schema_version: int = GRAPH_SCHEMA_VERSION_V4
    content_hash: str = ""
    project: ProjectSpecV4 = Field(default_factory=ProjectSpecV4)
    world: WorldSpecV4 = Field(default_factory=WorldSpecV4)
    visual: VisualSpecV4 = Field(default_factory=VisualSpecV4)
    cast_ids: list[str] = Field(default_factory=list)
    location_ids: list[str] = Field(default_factory=list)
    prop_ids: list[str] = Field(default_factory=list)
    beat_ids: list[str] = Field(default_factory=list)
    frames: list[FrameSpecV4] = Field(default_factory=list)
    # Entity node bodies remain in v3 models during migration; full node
    # dictionaries land here as opaque maps until PR-04 completes migration.
    nodes: dict[str, Any] = Field(default_factory=dict)


def content_hash_payload(payload: dict[str, Any]) -> str:
    """Stable content hash: sorted JSON of payload with content_hash stripped."""
    data = dict(payload)
    data.pop("content_hash", None)
    blob = json.dumps(data, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def stamp_content_hash(graph: NarrativeGraphV4) -> NarrativeGraphV4:
    dumped = graph.model_dump(mode="json")
    digest = content_hash_payload(dumped)
    return graph.model_copy(update={"content_hash": digest})


__all__ = [
    "GRAPH_SCHEMA_VERSION_V4",
    "CameraIntentV4",
    "CastBindingV4",
    "ContinuityConstraintV4",
    "DialogueLineV4",
    "FrameSpecV4",
    "LocationBindingV4",
    "NarrativeGraphV4",
    "ProjectSpecV4",
    "PropBindingV4",
    "VisualSpecV4",
    "WorldSpecV4",
    "content_hash_payload",
    "stamp_content_hash",
]
