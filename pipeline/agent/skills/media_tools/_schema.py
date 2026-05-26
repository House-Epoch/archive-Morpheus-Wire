"""Shared types for media-tool skills.

Stable identifiers and result envelopes only — no behavior. Skill modules
import from here so cross-skill types stay consistent.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ProjectRef(_Frozen):
    project_id: str


class FrameRef(_Frozen):
    project_id: str
    frame_id: str


MediaKind = Literal["image", "video"]


class MediaRef(_Frozen):
    project_id: str
    media_id: str
    kind: MediaKind
    rel_path: str = Field(description="Project-relative path under the project root")


class EditMediaResult(_Frozen):
    media_ref: MediaRef
    artifact_id: str = Field(description="Stable id of the produced artifact (new version)")
    output_rel_path: str
    seed: int | None = None
    prediction_id: str | None = None
    model: str | None = None
    source: str | None = None
