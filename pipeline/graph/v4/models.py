"""Strict v4 authored-graph models (extra=forbid on core payloads)."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator


GRAPH_SCHEMA_VERSION_V4 = 4


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProjectSpecV4(_Strict):
    project_id: str = ""
    title: str = ""
    logline: str = ""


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


class AuthoredNodeV4(_Strict):
    """One authored entity; generated media/prompt fields are not allowed here."""

    node_id: str
    node_type: Literal["cast", "location", "sublocation", "prop", "beat"]
    fields: dict[str, Any] = Field(default_factory=dict)


class AuthoredLayerV4(_Strict):
    project: ProjectSpecV4 = Field(default_factory=ProjectSpecV4)
    world: WorldSpecV4 = Field(default_factory=WorldSpecV4)
    visual: VisualSpecV4 = Field(default_factory=VisualSpecV4)
    nodes: dict[str, dict[str, AuthoredNodeV4]] = Field(default_factory=dict)
    frames: list[FrameSpecV4] = Field(default_factory=list)
    frame_order: list[str] = Field(default_factory=list)
    beat_order: list[str] = Field(default_factory=list)
    edges: list[dict[str, Any]] = Field(default_factory=list)


class ProjectionArtifactV4(_Strict):
    logical_path: str
    kind: str
    source_content_hash: str = ""
    content_sha256: str = ""


class ProjectionLayerV4(_Strict):
    """References only; projection payloads live in their own artifacts."""

    generated_from_v3_hash: str = ""
    artifacts: dict[str, ProjectionArtifactV4] = Field(default_factory=dict)
    retired_aliases: dict[str, str] = Field(
        default_factory=lambda: {
            "scenes": "authored.nodes.beat",
            "scene_order": "authored.beat_order",
            "dialogue": "authored.frames[].dialogue",
            "frames[].cast_ids": "authored.frames[].cast",
            "frames[].prop_ids": "authored.frames[].props",
            "*_prompt_nodes": "projections.artifacts",
        }
    )


class NarrativeGraphV4(_Strict):
    """Strict authored graph plus references to separately stored projections."""

    schema_version: Literal[4] = GRAPH_SCHEMA_VERSION_V4
    content_hash: str = ""
    authored: AuthoredLayerV4 = Field(default_factory=AuthoredLayerV4)
    projections: ProjectionLayerV4 = Field(default_factory=ProjectionLayerV4)

    @model_validator(mode="before")
    @classmethod
    def _compat_constructor(cls, value: Any) -> Any:
        """Accept the short-lived flat v4 constructor, serialize layered only."""
        if not isinstance(value, dict) or "authored" in value:
            return value
        data = dict(value)
        authored = {
            "project": data.pop("project", {}),
            "world": data.pop("world", {}),
            "visual": data.pop("visual", {}),
            "frames": data.pop("frames", []),
            "nodes": data.pop("nodes", {}),
            "frame_order": data.pop("frame_order", []),
            "beat_order": data.pop("beat_order", []),
            "edges": data.pop("edges", []),
        }
        for retired in ("cast_ids", "location_ids", "prop_ids", "beat_ids"):
            data.pop(retired, None)
        data["authored"] = authored
        data.setdefault("projections", {})
        return data

    @property
    def frames(self) -> list[FrameSpecV4]:
        return self.authored.frames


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
    "AuthoredLayerV4",
    "AuthoredNodeV4",
    "CastBindingV4",
    "ContinuityConstraintV4",
    "DialogueLineV4",
    "FrameSpecV4",
    "LocationBindingV4",
    "NarrativeGraphV4",
    "ProjectSpecV4",
    "ProjectionArtifactV4",
    "ProjectionLayerV4",
    "PropBindingV4",
    "VisualSpecV4",
    "WorldSpecV4",
    "content_hash_payload",
    "stamp_content_hash",
]
