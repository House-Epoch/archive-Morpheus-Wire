"""Workspace media path resolution and timeline media annotations."""

from __future__ import annotations

import logging
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from media.paths import (
    entity_image_candidates,
    frame_image_candidates,
    frame_image_path,
    frame_video_candidates,
    frame_video_path_for_storage,
)
from web.workspace_assets import project_file_url as _project_file_url
from web.workspace_assets import project_thumbnail_url as _project_thumbnail_url
from web.workspace_utils import _safe_float, _safe_int

logger = logging.getLogger(__name__)


def _story_atom_media_index(project_dir: Path) -> dict[str, dict[str, str]]:
    """Story Atom cid → the picture and clip Morpheus recorded for it.

    These resolvers find media by naming convention from the frame id, which
    works whenever the renderer that drew the file used the same id. The older
    media runtime did not: it named its output after its own frame id, so a
    shot the graph calls ``frame_scene_0001_0001`` is on disk as
    ``frame_beat_scene_0001_01_frame_scene_0001_0001_gen.png``. No candidate
    matched, so 34 rendered frames and their clips all reported as missing.

    The production overlay holds the true path for each cid, so it answers when
    convention comes up empty. Cached on the overlay file's mtime — it would
    otherwise be re-read once per frame, and it changes whenever a render
    stamps it.
    """
    state_path = project_dir / "graph" / "production_state.json"
    try:
        stamp = state_path.stat().st_mtime_ns
    except OSError:
        return {}
    return _story_atom_media_index_cached(str(project_dir), stamp)


@lru_cache(maxsize=8)
def _story_atom_media_index_cached(project_dir: str, _mtime: int) -> dict[str, dict[str, str]]:
    try:
        from pipeline.storyatom.graph_handle import open_story_atom_graph

        sa = open_story_atom_graph(Path(project_dir))
        if not sa.ready:
            return {}
        index: dict[str, dict[str, str]] = {}
        for picture in sa.pictures():
            entry: dict[str, str] = {}
            image_rel = sa.image_artifact(picture.cid)
            if image_rel:
                entry["image"] = image_rel
            video_rel = sa.video_artifact(picture.cid)
            if video_rel:
                entry["video"] = video_rel
            if entry:
                index[picture.cid] = entry
        return index
    except Exception:  # noqa: BLE001 - a missing overlay must not blank the tab
        logger.warning("story_atom_media_index_failed dir=%s", project_dir, exc_info=True)
        return {}


def _story_atom_media_rel(project_dir: Path, frame_id: str, kind: str) -> str | None:
    """The recorded path for this shot, when the file is really there."""
    rel = (_story_atom_media_index(project_dir).get(str(frame_id)) or {}).get(kind)
    if rel and (project_dir / rel).is_file():
        return rel
    return None


def _manifest_frame_map(manifest: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {
        frame.get("frameId"): frame
        for frame in (manifest.get("frames") or [])
        if isinstance(frame, dict) and frame.get("frameId")
    }


def _relative_image_path_from_url(image_url: str | None) -> str | None:
    if not image_url:
        return None
    image_url = str(image_url).split("?", 1)[0]
    project_prefix = "/api/projects/"
    legacy_prefix = "/api/project/file/"
    if image_url.startswith(project_prefix):
        parts = image_url.split("/", 5)
        if len(parts) >= 6 and parts[4] == "file":
            return parts[5]
    if image_url.startswith(legacy_prefix):
        return image_url[len(legacy_prefix):]
    return image_url


_IMAGE_ASSET_SUFFIXES = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp")


def _resolve_path_with_variants(project_dir: Path, rel_path: str | None) -> str | None:
    if not rel_path:
        return None
    normalized = Path(rel_path).as_posix().lstrip("./")
    if not normalized:
        return None

    if any(token in normalized for token in ("*", "?", "[")):
        for match in sorted(project_dir.glob(normalized)):
            if match.is_file():
                return match.relative_to(project_dir).as_posix()
        return None

    target = project_dir / normalized
    if target.exists() and target.is_file():
        return normalized

    stem = target.with_suffix("")
    for suffix in _IMAGE_ASSET_SUFFIXES:
        variant = stem.with_suffix(suffix)
        if variant.exists() and variant.is_file():
            return variant.relative_to(project_dir).as_posix()
    return None


def _resolve_frame_image_rel(
    project_dir: Path,
    frame_id: str,
    declared: str | None = None,
    *,
    storage_object_path: str | None = None,
) -> str | None:
    """Return the project-relative image path for a frame, or None if unavailable.

    Resolution order:
    1. `declared` path or standard candidates -- if the file exists in the
       current runtime cache.
    2. Storage-backed declared path -- when the graph/asset index confirms the
       object is on Supabase Storage and the file is absent locally.
    3. `storage_object_path` canonical fallback -- when the local file is gone and
       `composed_image_path` was never set, but the frame was uploaded to
       Supabase Storage. Returns the canonical rel-path so the file-serving
       endpoint can look up the asset by logical_path and sign-redirect.
    """
    result = _resolve_existing_rel_path(
        project_dir,
        frame_image_candidates(frame_id),
        declared,
        allow_declared_absent=bool(storage_object_path),
    )
    if result is not None:
        return result
    # Drawn under a different id than the graph uses for it.
    recorded = _story_atom_media_rel(project_dir, frame_id, "image")
    if recorded is not None:
        return recorded
    # Local file absent and no composed_image_path in graph. If we know the
    # frame reached Supabase Storage (storage_object_path is set), return the
    # canonical rel-path so _project_file_url builds a URL that the server's
    # _project_file_response can sign-redirect to Storage.
    if storage_object_path:
        return frame_image_path(frame_id)
    return None


def _resolve_frame_image_display_rel(
    project_dir: Path,
    frame_id: str,
    declared: str | None = None,
    *,
    storage_object_path: str | None = None,
) -> str | None:
    """Return a signable display path, even while completion is still pending.

    The web file endpoint can resolve declared logical paths through
    `morpheuswire_project_assets` even before the graph snapshot has a storage
    pointer. Completion/status code must stay stricter and use
    `_resolve_frame_image_rel`; display code uses this helper so frame-review and
    timeline cards do not blank during asset-index/graph sync races.
    """
    result = _resolve_existing_rel_path(
        project_dir,
        frame_image_candidates(frame_id),
        declared,
        allow_declared_absent=True,
    )
    if result is not None:
        return result
    if storage_object_path:
        return frame_image_path(frame_id)
    return None


def _resolve_frame_video_rel(
    project_dir: Path,
    frame_id: str,
    declared: str | None = None,
    *,
    storage_object_path: str | None = None,
) -> str | None:
    result = _resolve_existing_rel_path(
        project_dir,
        frame_video_candidates(frame_id),
        declared,
        allow_declared_absent=bool(storage_object_path),
    )
    if result is not None:
        return result
    recorded = _story_atom_media_rel(project_dir, frame_id, "video")
    if recorded is not None:
        return recorded
    if storage_object_path:
        return frame_video_path_for_storage(frame_id, storage_object_path)
    return None


def _resolve_entity_image_rel(
    project_dir: Path,
    entity_type: str,
    entity_id: str,
    declared: str | None = None,
    *,
    storage_object_path: str | None = None,
) -> str | None:
    """Return the project-relative image path for a cast/location/prop entity, or None.

    Mirrors _resolve_frame_image_rel for entity card images.

    Resolution order:
    1. `declared` path or standard candidates -- if the file exists locally.
    2. `declared` unconditional fallback -- non-None declared path even when the
       file is absent (server will sign-redirect via Supabase Storage).
    3. `storage_object_path` fallback -- when the local file is gone and the
       declared path was never set, but the entity image was uploaded to Supabase
       Storage. Returns the canonical rel-path (first candidate) so the
       file-serving endpoint can sign-redirect to Storage.
    """
    candidates = _entity_path_candidates(entity_type, entity_id)
    result = _resolve_existing_rel_path(
        project_dir,
        candidates,
        declared,
        allow_declared_absent=bool(storage_object_path),
    )
    if result is not None:
        return result
    # Local file absent and no declared path. If we know the entity image reached
    # Supabase Storage, return the canonical rel-path so _project_file_url builds
    # a URL the server's _project_file_response can sign-redirect to Storage.
    if storage_object_path:
        return candidates[0]
    return None


def _resolve_entity_image_display_rel(
    project_dir: Path,
    entity_type: str,
    entity_id: str,
    declared: str | None = None,
    *,
    storage_object_path: str | None = None,
) -> str | None:
    """Return a signable entity image path for UI display.

    Completion checks stay stricter via _resolve_entity_image_rel. Display can
    safely emit a declared logical path because /api/projects/{id}/file signs
    through morpheuswire_project_assets and fails closed when no Storage row
    exists. This preserves web-only behavior without blanking cards during
    graph/storage-pointer sync races.
    """
    candidates = _entity_path_candidates(entity_type, entity_id)
    result = _resolve_existing_rel_path(
        project_dir,
        candidates,
        declared,
        allow_declared_absent=True,
    )
    if result is not None:
        return result
    if storage_object_path:
        return candidates[0]
    return None


def _asset_available(project_dir: Path, rel_path: str | None, storage_object_path: str | None = None) -> bool:
    if not rel_path:
        return False
    if str(storage_object_path or "").strip():
        return True
    return (project_dir / rel_path).exists()


def _build_expanded_frame(project_dir: Path, source_frame: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    rel_image = override.get("imageRel") or _relative_image_path_from_url(source_frame.get("imageUrl"))
    rel_video = override.get("videoRel") or _relative_image_path_from_url(source_frame.get("videoUrl"))
    source_duration = _safe_float(source_frame.get("duration"), 5.0)
    frame = {
        "id": override.get("id"),
        "storyboardId": override.get("storyboardId") or source_frame.get("storyboardId") or source_frame.get("id"),
        "sequence": 0,
        "imageUrl": _project_file_url(project_dir, rel_image),
        "thumbnailUrl": _project_thumbnail_url(project_dir, rel_image),
        "videoUrl": _project_file_url(project_dir, rel_video),
        "imagePath": rel_image,
        "videoPath": rel_video,
        "mediaShape": "image_frame",
        "prompt": override.get("prompt") or source_frame.get("prompt") or "",
        "status": "complete" if rel_image else "pending",
        "duration": max(2, min(10, _safe_float(override.get("duration"), source_duration or 5.0))),
        "dialogueId": override.get("dialogueId", source_frame.get("dialogueId")),
        "trimStart": _safe_float(
            override.get("trimStart") if override.get("trimStart") is not None else source_frame.get("trimStart"),
            0.0,
        ),
        "trimEnd": _safe_float(
            override.get("trimEnd") if override.get("trimEnd") is not None else source_frame.get("trimEnd"),
            0.0,
        ),
        "sourceFrameId": override.get("sourceFrameId") or source_frame.get("sourceFrameId") or source_frame.get("id"),
        "isExpanded": True,
        "direction": override.get("direction"),
    }
    return frame


def _video_push_base_id(video_path: str | None, fallback: str) -> str:
    source = Path(str(video_path or fallback)).stem or str(fallback)
    slug = re.sub(r"[^a-zA-Z0-9_-]+", "_", source).strip("_")
    return slug or str(fallback)


def _annotate_timeline_video_pushes(timeline: list[dict[str, Any]]) -> None:
    """Annotate contiguous timeline frames that resolve to the same generated clip.

    Phase 6 can now produce one clip from several continuous frames. The image
    timeline remains one cell per frame, but the video timeline needs clip-level
    metadata so the client does not assume frame/video 1:1 alignment.
    """
    cursor = 0
    while cursor < len(timeline):
        frame = timeline[cursor]
        video_url = frame.get("videoUrl")
        video_path = frame.get("videoPath")
        if not video_url:
            cursor += 1
            continue

        key = str(video_path or video_url)
        end = cursor + 1
        while end < len(timeline):
            next_frame = timeline[end]
            if not next_frame.get("videoUrl"):
                break
            next_key = str(next_frame.get("videoPath") or next_frame.get("videoUrl"))
            if next_key != key:
                break
            end += 1

        segment = timeline[cursor:end]
        span = len(segment)
        frame_ids = [str(item.get("id") or "") for item in segment if item.get("id")]
        sequences = [_safe_int(item.get("sequence"), 0) for item in segment]
        start_sequence = min(sequences) if sequences else _safe_int(frame.get("sequence"), cursor + 1)
        end_sequence = max(sequences) if sequences else start_sequence
        push_id = f"vpush_{start_sequence}_{_video_push_base_id(str(video_path or ''), str(frame.get('id') or start_sequence))}"
        push_duration = round(sum(_safe_float(item.get("duration"), 0.0) for item in segment), 1)
        video_shape = "bundle" if span > 1 else "single"

        for offset, item in enumerate(segment):
            if span == 1:
                role = "single"
            elif offset == 0:
                role = "start"
            elif offset == span - 1:
                role = "end"
            else:
                role = "middle"
            item["videoPushId"] = push_id
            item["videoPushFrameIds"] = frame_ids
            item["videoPushStartFrameId"] = frame_ids[0] if frame_ids else item.get("id")
            item["videoPushEndFrameId"] = frame_ids[-1] if frame_ids else item.get("id")
            item["videoPushStartSequence"] = start_sequence
            item["videoPushEndSequence"] = end_sequence
            item["videoPushSpan"] = span
            item["videoPushIndex"] = offset
            item["videoPushRole"] = role
            item["videoPushDuration"] = push_duration
            item["videoShape"] = video_shape

        cursor = end


def _entity_path_candidates(entity_type: str, entity_id: str) -> list[str]:
    return entity_image_candidates(entity_type, entity_id)


def _resolve_existing_rel_path(
    project_dir: Path,
    candidates: list[str],
    declared: str | None = None,
    *,
    allow_declared_absent: bool = True,
) -> str | None:
    paths = ([declared] if declared else []) + candidates
    for rel in paths:
        if not rel:
            continue
        resolved = _resolve_path_with_variants(project_dir, rel)
        if resolved:
            return resolved
    if allow_declared_absent and declared:
        normalized = Path(declared).as_posix().lstrip("./")
        if normalized:
            return normalized
    return None
