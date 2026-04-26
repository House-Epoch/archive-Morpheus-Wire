"""Canonical media path helpers.

This module is the shared source of truth for project-relative media paths.
Writers still own when bytes are generated; readers should use these helpers
instead of rebuilding path templates locally.
"""
from __future__ import annotations

import re
from pathlib import Path

MIRRORABLE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".mp4", ".webm", ".mov"}

KIND_BY_PREFIX: tuple[tuple[str, str], ...] = (
    ("reports/project_cover", "covers"),
    ("cast/variants/", "cast"),
    ("cast/composites/", "cast"),
    ("cast/", "cast"),
    ("locations/", "locations"),
    ("props/", "props"),
    ("frames/composed/", "frames"),
    ("video/clips/", "clips"),
    ("video/export/", "exports"),
)

INDEXED_ASSET_KIND_BY_MEDIA_KIND: dict[str, str] = {
    "cast": "cast_asset",
    "locations": "location_asset",
    "props": "prop_asset",
    "frames": "frame_image",
    "covers": "report_artifact",
    "clips": "video_clip",
    "exports": "video_export",
}


def safe_media_filename(filename: str | Path) -> str:
    """Return a basename-only filename suitable for URL/path lookups."""
    return Path(str(filename or "")).name


def safe_state_tag(tag: str) -> str:
    normalized = re.sub(r"[^a-zA-Z0-9_-]+", "_", str(tag or "").strip().lower())
    return normalized.strip("_") or "variant"


def cast_composite_path(cast_id: str, suffix: str = ".png") -> str:
    return f"cast/composites/{cast_id}_ref{suffix}"


def cast_variant_path(cast_id: str, state_tag: str, suffix: str = ".png") -> str:
    return f"cast/variants/{cast_id}_{safe_state_tag(state_tag)}{suffix}"


def location_primary_path(location_id: str, suffix: str = ".png") -> str:
    return f"locations/primary/{location_id}{suffix}"


def prop_image_path(prop_id: str, suffix: str = ".png") -> str:
    return f"props/generated/{prop_id}{suffix}"


def frame_image_path(frame_id: str, suffix: str = ".png") -> str:
    return f"frames/composed/{frame_id}_gen{suffix}"


def frame_video_path(frame_id: str, suffix: str = ".mp4") -> str:
    return f"video/clips/{frame_id}{suffix}"


def project_cover_path() -> str:
    return "reports/project_cover.png"


def storage_kind_for_relative_path(relative_path: str) -> str | None:
    normalized = str(relative_path or "").replace("\\", "/").lstrip("/")
    suffix = Path(normalized).suffix.lower()
    if suffix not in MIRRORABLE_SUFFIXES:
        return None
    for prefix, kind in KIND_BY_PREFIX:
        if normalized.startswith(prefix):
            return kind
    return None


def indexed_asset_kind_for_media_kind(kind: str) -> str | None:
    return INDEXED_ASSET_KIND_BY_MEDIA_KIND.get(str(kind or "").strip().lower())


def relative_media_path_candidates(kind: str, filename: str) -> list[str]:
    """Return canonical project-relative candidates for a media kind/basename.

    The first path is the default write location for that kind. Additional
    candidates cover legacy suffixes and newer subdirectories such as cast
    state variants.
    """
    kind_norm = str(kind or "").strip().lower()
    safe = safe_media_filename(filename)
    if not safe:
        return []
    stem = Path(safe).stem
    suffix = Path(safe).suffix or ".png"

    candidates: list[str] = []
    if kind_norm == "covers":
        candidates = [project_cover_path()]
    elif kind_norm == "cast":
        candidates = [f"cast/composites/{safe}"]
        if not stem.endswith("_ref"):
            candidates.append(cast_composite_path(stem, suffix))
        candidates.append(f"cast/variants/{safe}")
    elif kind_norm == "locations":
        candidates = [f"locations/primary/{safe}"]
    elif kind_norm == "props":
        candidates = [f"props/generated/{safe}"]
    elif kind_norm == "frames":
        candidates = [f"frames/composed/{safe}"]
        if not stem.endswith("_gen"):
            candidates.append(frame_image_path(stem, suffix))
    elif kind_norm == "clips":
        candidates = [f"video/clips/{safe}"]
    elif kind_norm == "exports":
        candidates = [f"video/export/{safe}"]

    deduped: list[str] = []
    for candidate in candidates:
        normalized = candidate.replace("\\", "/").lstrip("/")
        if normalized and normalized not in deduped:
            deduped.append(normalized)
    return deduped


def canonical_relative_media_path(kind: str, filename: str) -> str | None:
    candidates = relative_media_path_candidates(kind, filename)
    return candidates[0] if candidates else None
