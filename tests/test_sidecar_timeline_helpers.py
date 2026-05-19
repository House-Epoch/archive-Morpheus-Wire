from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from web.sidecar_timeline_helpers import (
    TimelineHelperContext,
    normalize_timeline_duration,
    normalize_timeline_trim,
    normalize_video_request_duration,
    redistribute_dialogue_frames,
    set_timeline_frame_duration,
    set_timeline_frame_prompt,
    timeline_image_rel_from_url,
)


def _load_json(path: Path, fallback: Any) -> Any:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else fallback


def _context(project_dir: Path, *, snapshot: dict[str, Any] | None = None) -> TimelineHelperContext:
    return TimelineHelperContext(
        project_dir=project_dir,
        load_json=_load_json,
        workspace_snapshot=lambda _project_id: snapshot or {"dialogueBlocks": []},
    )


def test_timeline_normalizers_clamp_values() -> None:
    assert normalize_timeline_duration(None) == 5.0
    assert normalize_timeline_duration(1) == 2.0
    assert normalize_timeline_duration(12) == 10.0
    assert normalize_timeline_duration(3.26) == 3.3

    assert normalize_video_request_duration(2.1) == 3
    assert normalize_video_request_duration(0) == 2
    assert normalize_video_request_duration(99) == 10

    assert normalize_timeline_trim(-1) == 0.0
    assert normalize_timeline_trim(12) == 10.0


def test_timeline_image_rel_from_project_and_legacy_urls() -> None:
    assert timeline_image_rel_from_url("/api/projects/proj/file/frames/f_001.png?v=1") == "frames/f_001.png"
    assert timeline_image_rel_from_url("/api/project/file/frames/f_002.png?v=1") == "frames/f_002.png"
    assert timeline_image_rel_from_url("frames/f_003.png?v=1") == "frames/f_003.png"


def test_set_timeline_frame_duration_updates_expanded_frame(tmp_path: Path) -> None:
    overrides: dict[str, Any] = {"expandedFrames": [{"id": "f_extra"}]}

    set_timeline_frame_duration("f_extra", 7.25, overrides, context=_context(tmp_path))

    assert overrides["expandedFrames"] == [{"id": "f_extra", "duration": 7.2}]
    assert not (tmp_path / "video").exists()


def test_set_timeline_frame_prompt_writes_image_prompt(tmp_path: Path) -> None:
    set_timeline_frame_prompt("f_001", "New prompt", {}, context=_context(tmp_path))

    prompt_path = tmp_path / "frames" / "prompts" / "f_001_image.json"
    assert json.loads(prompt_path.read_text(encoding="utf-8")) == {"prompt": "New prompt"}


def test_redistribute_dialogue_frames_respects_pinned_duration(tmp_path: Path) -> None:
    snapshot = {
        "dialogueBlocks": [
            {
                "id": "dlg_1",
                "duration": 9,
                "linkedFrameIds": ["f_001", "f_002", "f_003"],
            }
        ]
    }

    redistribute_dialogue_frames(
        "project-a",
        "dlg_1",
        {},
        context=_context(tmp_path, snapshot=snapshot),
        pinned_frame_id="f_001",
        pinned_duration=5,
    )

    prompt_dir = tmp_path / "video" / "prompts"
    durations = {
        frame_id: json.loads((prompt_dir / f"{frame_id}_video.json").read_text(encoding="utf-8"))["duration"]
        for frame_id in ("f_001", "f_002", "f_003")
    }
    assert durations == {"f_001": 5.0, "f_002": 2.0, "f_003": 2.0}
