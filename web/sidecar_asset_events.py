from __future__ import annotations

import asyncio
import hashlib
from collections.abc import Callable
from pathlib import Path
from typing import Any

from media.paths import (
    cast_composites_dir,
    cast_id_from_composite_path,
    frame_composed_dir,
    frame_id_from_frame_image_path,
    frame_id_from_frame_video_path,
    location_primary_dir,
    prop_generated_dir,
    video_clips_dir,
)


ProjectFileUrlFn = Callable[[str | Path | None], str | None]
RecordAssetEventFn = Callable[[Path], None]

_ASSET_EVENT_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".mp4", ".mov", ".webm"}


def parse_asset_event(
    project_dir: Path,
    project_file_url: ProjectFileUrlFn,
    path: Path,
) -> dict[str, Any] | None:
    try:
        rel_path = path.relative_to(project_dir).as_posix()
    except ValueError:
        return None

    suffix = path.suffix.lower()
    if suffix not in _ASSET_EVENT_SUFFIXES:
        return None

    url = project_file_url(rel_path)
    if rel_path.startswith(f"{frame_composed_dir()}/"):
        frame_id = frame_id_from_frame_image_path(rel_path)
        return {"type": "frame_generated", "data": {"frameId": frame_id, "imageUrl": url}}
    if rel_path.startswith(f"{cast_composites_dir()}/"):
        entity_id = cast_id_from_composite_path(rel_path)
        return {"type": "entity_image_generated", "data": {"entityId": entity_id, "imageUrl": url}}
    if rel_path.startswith(f"{location_primary_dir()}/") or rel_path.startswith(f"{prop_generated_dir()}/"):
        return {"type": "entity_image_generated", "data": {"entityId": path.stem, "imageUrl": url}}
    if rel_path.startswith(f"{video_clips_dir()}/"):
        frame_id = frame_id_from_frame_video_path(rel_path)
        return {"type": "video_complete", "data": {"jobId": frame_id, "url": url}}
    return None


def record_project_asset_event(
    project_dir: Path,
    project_file_url: ProjectFileUrlFn,
    path: Path,
    *,
    current_revision: int,
) -> tuple[int, dict[str, Any] | None]:
    revision = current_revision + 1
    event = parse_asset_event(project_dir, project_file_url, path)
    if event is not None:
        # The asset has already been written before the sentinel reaches this
        # function.  The stable identity lets reconnecting clients collapse a
        # replay without treating it as a second artifact or charge.
        try:
            relative = path.relative_to(project_dir).as_posix()
        except ValueError:
            relative = str(path)
        event["eventId"] = hashlib.sha256(relative.encode("utf-8")).hexdigest()
        event["durableRevision"] = revision
    return revision, event


def notify_project_asset_event(
    loop: asyncio.AbstractEventLoop | None,
    record_project_asset_event: RecordAssetEventFn,
    path: Path,
) -> None:
    if loop is None:
        return
    try:
        loop.call_soon_threadsafe(record_project_asset_event, path)
    except RuntimeError:
        return
