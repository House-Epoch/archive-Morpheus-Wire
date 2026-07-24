"""Deterministic 3x3 construct walkthrough views and bounded selection."""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass
from typing import Iterable, Sequence

from pipeline.graph.v5.models import CameraPose, LocationCameraView
from pipeline.spatial.constructs import LocationConstruct


WALKTHROUGH_ROLES: tuple[tuple[str, str], ...] = (
    ("interior", "orbital_close"),
    ("interior", "orbital_wide"),
    ("interior", "structure_focus"),
    ("exterior", "wide"),
    ("exterior", "high"),
    ("exterior", "featured_area"),
    ("environment", "context"),
    ("environment", "approach"),
    ("environment", "skyline"),
)


def _surface_ids(construct: LocationConstruct) -> list[str]:
    geometry = construct.canonical_geometry or {}
    scene_ir = geometry.get("scene_ir") or {}
    values = [
        str(item.get("id") or "")
        for item in scene_ir.get("entities") or []
        if item.get("id")
    ]
    values.extend(
        "rule:" + hashlib.sha256(str(rule).encode("utf-8")).hexdigest()[:12]
        for rule in scene_ir.get("rules") or []
    )
    return values or [f"surface:{construct.location_id}:shell"]


def build_walkthrough_views(
    location_id: str,
    construct: LocationConstruct,
    *,
    label: str,
) -> list[LocationCameraView]:
    """Build the nine stable camera records that feed the location grid."""
    seed = int(construct.construct_hash[:16], 16)
    surfaces = _surface_ids(construct)
    views: list[LocationCameraView] = []
    for index, (view_class, role) in enumerate(WALKTHROUGH_ROLES):
        angle = math.radians((seed % 360 + index * 40) % 360)
        radius = 4.0 if view_class == "interior" else 12.0 if view_class == "exterior" else 30.0
        height = 1.7 if role not in {"high", "skyline"} else radius * 0.65
        start = index % len(surfaces)
        visible = [surfaces[(start + offset) % len(surfaces)] for offset in range(min(6, len(surfaces)))]
        views.append(
            LocationCameraView(
                view_id=f"view_{location_id}_{index + 1:02d}",
                location_id=location_id,
                view_class=view_class,
                role=role,
                camera=CameraPose(
                    eye=(round(math.cos(angle) * radius, 4), round(height, 4), round(math.sin(angle) * radius, 4)),
                    target=(0.0, 1.2, 0.0),
                    fov_degrees=45.0 if role in {"orbital_close", "featured_area"} else 60.0,
                ),
                visible_surface_ids=visible,
                construct_hash=construct.construct_hash,
                label=f"{label} — {role.replace('_', ' ')}",
            )
        )
    return views


def build_descriptive_views(
    location_id: str,
    *,
    label: str,
    description: str,
    space_kind: str = "interior",
) -> list[LocationCameraView]:
    """Build the six 2x3 photo-tour cells when no native construct is available.

    This used to emit the nine WALKTHROUGH_ROLES slots (orbital_close, skyline,
    ...), which is the SHOT_SPECTRUM_3X3 model that location_contract already
    marks legacy. The delivered artifact is a 2x3 tour with six cells, so nine
    slots could never be filled one-to-one: the caller assigned crops with
    `index % len(variants)`, which duplicated three cells and left every view's
    role unrelated to the crop behind it (an interior sublocation carried slots
    tagged exterior/environment). Observed live on railway-dev 2026-07-24.

    Views are now exactly SIX_DIR_VIEW_KEYS in row-major grid order, and `role`
    IS the six-dir key so `frame.camera_facing_direction` resolves by shared
    edge instead of by array position.

    The camera numbers are stable prompt metadata only; they are not presented
    as solved Spatial3D truth. Empty construct hashes make that distinction
    machine-readable while retaining the location-grid contract.
    """
    from pipeline.spatial.location_contract import SIX_DIR_VIEW_KEYS

    digest = hashlib.sha256(f"{location_id}\0{description}".encode("utf-8")).hexdigest()
    seed = int(digest[:16], 16)
    detail_ids = [
        f"detail:{location_id}:{index + 1:02d}:{hashlib.sha256(value.encode('utf-8')).hexdigest()[:8]}"
        for index, value in enumerate(
            [part.strip() for part in description.replace(";", ".").split(".") if part.strip()]
            or [label or location_id]
        )
    ]
    view_class = "exterior" if str(space_kind or "").strip().lower() == "exterior" else "interior"
    radius = 12.0 if view_class == "exterior" else 4.0
    views: list[LocationCameraView] = []
    for index, direction in enumerate(SIX_DIR_VIEW_KEYS):
        angle = math.radians((seed % 360 + index * 60) % 360)
        views.append(
            LocationCameraView(
                view_id=f"view_{location_id}_{direction}",
                location_id=location_id,
                view_class=view_class,
                role=direction,
                camera=CameraPose(
                    eye=(round(math.cos(angle) * radius, 4), 1.7, round(math.sin(angle) * radius, 4)),
                    target=(0.0, 1.2, 0.0),
                    fov_degrees=60.0,
                ),
                visible_surface_ids=[detail_ids[index % len(detail_ids)]],
                construct_hash="",
                label=f"{label} — {direction} — description fallback",
            )
        )
    return views


@dataclass(frozen=True, slots=True)
class ScoredLocationView:
    view: LocationCameraView
    score: float


def select_location_views(
    camera_role: str,
    views: Sequence[LocationCameraView],
    *,
    visible_surface_ids: Iterable[str] = (),
    max_k: int = 4,
    threshold: float = 0.0,
) -> list[ScoredLocationView]:
    """Select stable, provenance-recorded location references for frame gen.

    v3.1 requires segmented location references; the supporting v3.2 guidance
    adds this bounded overlap selector. The selector therefore remains a
    mechanical optimization, never a graph-authoring agent.
    """
    if max_k < 1 or max_k > 4:
        raise ValueError("location view selection max_k must be between 1 and 4")
    target = set(visible_surface_ids)
    establishing = camera_role in {"establishing", "wide_action"}
    scored: list[ScoredLocationView] = []
    for view in views:
        available = set(view.visible_surface_ids)
        union = target | available
        overlap = len(target & available) / len(union) if union else 0.0
        class_boost = 0.2 if establishing and view.view_class in {"exterior", "environment"} else 0.0
        class_boost += 0.2 if not establishing and view.view_class == "interior" else 0.0
        role_boost = 0.1 if camera_role == "detail_insert" and view.role == "structure_focus" else 0.0
        scored.append(ScoredLocationView(view=view, score=round(overlap + class_boost + role_boost, 6)))
    scored.sort(key=lambda item: (-item.score, item.view.view_id))
    selected = [item for item in scored if item.score > threshold][:max_k]
    if selected or not scored:
        return selected
    fallback_roles = ("wide", "orbital_wide", "context")
    fallback = [item for role in fallback_roles for item in scored if item.view.role == role]
    deduped: list[ScoredLocationView] = []
    seen: set[str] = set()
    for item in fallback or scored:
        if item.view.view_id not in seen:
            deduped.append(item)
            seen.add(item.view.view_id)
        if len(deduped) >= min(2, max_k):
            break
    return deduped


__all__ = [
    "ScoredLocationView",
    "WALKTHROUGH_ROLES",
    "build_walkthrough_views",
    "build_descriptive_views",
    "select_location_views",
]
