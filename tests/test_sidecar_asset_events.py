from __future__ import annotations

from pathlib import Path

from media.paths import (
    cast_composites_dir,
    frame_composed_dir,
    location_primary_dir,
    video_clips_dir,
)
from web.sidecar_asset_events import (
    notify_project_asset_event,
    parse_asset_event,
    record_project_asset_event,
)


def _url(rel_path: str | Path | None) -> str | None:
    return f"/file/{Path(rel_path).as_posix()}" if rel_path else None


def test_parse_asset_event_recognizes_frame_entity_and_video_paths(tmp_path: Path) -> None:
    frame_path = tmp_path / frame_composed_dir() / "f_001.png"
    cast_path = tmp_path / cast_composites_dir() / "cast_nova_ref.png"
    location_path = tmp_path / location_primary_dir() / "loc_platform.png"
    video_path = tmp_path / video_clips_dir() / "f_002.mp4"

    assert parse_asset_event(tmp_path, _url, frame_path) == {
        "type": "frame_generated",
        "data": {"frameId": "f_001", "imageUrl": f"/file/{frame_composed_dir()}/f_001.png"},
    }
    assert parse_asset_event(tmp_path, _url, cast_path) == {
        "type": "entity_image_generated",
        "data": {"entityId": "cast_nova", "imageUrl": f"/file/{cast_composites_dir()}/cast_nova_ref.png"},
    }
    assert parse_asset_event(tmp_path, _url, location_path) == {
        "type": "entity_image_generated",
        "data": {"entityId": "loc_platform", "imageUrl": f"/file/{location_primary_dir()}/loc_platform.png"},
    }
    assert parse_asset_event(tmp_path, _url, video_path) == {
        "type": "video_complete",
        "data": {"jobId": "f_002", "url": f"/file/{video_clips_dir()}/f_002.mp4"},
    }


def test_record_project_asset_event_increments_revision_and_ignores_non_assets(tmp_path: Path) -> None:
    revision, event = record_project_asset_event(
        tmp_path,
        _url,
        tmp_path / "notes.txt",
        current_revision=7,
    )

    assert revision == 8
    assert event is None


def test_notify_project_asset_event_uses_threadsafe_loop_callback(tmp_path: Path) -> None:
    called: list[Path] = []

    class FakeLoop:
        def call_soon_threadsafe(self, callback, path: Path) -> None:
            callback(path)

    notify_project_asset_event(FakeLoop(), called.append, tmp_path / "frames" / "f_001.png")  # type: ignore[arg-type]

    assert called == [tmp_path / "frames" / "f_001.png"]
