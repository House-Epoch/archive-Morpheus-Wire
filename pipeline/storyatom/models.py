"""Small pydantic contracts shared by Story Atom modules.

These classes were carried over verbatim from the retired
``pipeline.graph.v5.models`` module when the legacy narrative graphs were
removed (2026-09-03). They describe source provenance spans and location
camera views, both of which Story Atom still authors; nothing here depends
on a narrative graph.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class _Strict(BaseModel):
    # Live Story Atom graphs evolve with fields the worker may not know yet
    # (age_ids, space_kind, authored_camera extras, transient storage pointers).
    # Forbid-mode aborted video_generation after frames completed; ignore keeps
    # pipeline resume tolerant while known fields stay validated.
    model_config = ConfigDict(extra="ignore")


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


class CameraPose(_Strict):
    eye: tuple[float, float, float]
    target: tuple[float, float, float]
    fov_degrees: float = Field(default=50.0, gt=0, lt=180)
    basis: tuple[float, float, float] | None = None


class CameraFrustum(_Strict):
    near: float = Field(default=0.1, gt=0)
    far: float = Field(default=1000.0, gt=0)
    horizontal_fov_degrees: float = Field(default=60.0, gt=0, lt=180)
    vertical_fov_degrees: float = Field(default=40.0, gt=0, lt=180)

    @model_validator(mode="after")
    def _ordered(self) -> "CameraFrustum":
        if self.far <= self.near:
            raise ValueError("camera frustum far plane must exceed near plane")
        return self


class LocationCameraView(_Strict):
    view_id: str = Field(min_length=1)
    location_id: str = Field(min_length=1)
    view_class: Literal["interior", "exterior", "environment"]
    role: str = ""
    camera: CameraPose
    frustum: CameraFrustum = Field(default_factory=CameraFrustum)
    visible_surface_ids: list[str] = Field(default_factory=list)
    asset_path: str = ""
    untagged_asset_path: str = ""
    construct_hash: str = Field(default="", pattern=r"^$|^[a-f0-9]{64}$")
    label: str = ""


__all__ = [
    "CameraFrustum",
    "CameraPose",
    "LocationCameraView",
    "SourceDocumentRef",
    "SourcePoint",
    "SourceSpan",
]
