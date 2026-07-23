from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from web.sidecar_timeline_runtime import SidecarTimelineRuntime


def _load_json(path: Path, fallback: Any) -> Any:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else fallback


def _runtime(tmp_path: Path, snapshot: dict[str, Any] | None = None) -> SidecarTimelineRuntime:
    return SidecarTimelineRuntime(
        project_dir=lambda: tmp_path,
        load_json=_load_json,
        workspace_snapshot=lambda _project_id: snapshot or {"dialogueBlocks": []},
    )


def test_timeline_runtime_delegates_override_persistence(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)

    runtime.save_timeline_overrides(
        {
            "hiddenFrameIds": ["f_hidden"],
            "expandedFrames": [{"id": "f_extra", "duration": 4}],
            "frameOverrides": {"f_001": {"dialogueId": "dlg_1"}},
            "dialogueOverrides": {"dlg_1": {"duration": 6}},
        }
    )

    assert runtime.timeline_overrides() == {
        "hiddenFrameIds": ["f_hidden"],
        "expandedFrames": [{"id": "f_extra", "duration": 4}],
        "frameOverrides": {"f_001": {"dialogueId": "dlg_1"}},
        "dialogueOverrides": {"dlg_1": {"duration": 6}},
        "heroFrameByBeat": {},
    }


def test_timeline_runtime_paths_and_normalizers_use_helper_contract(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)

    assert runtime.timeline_prompt_path("f_001", "image") == tmp_path / "frames" / "prompts" / "f_001_image.json"
    assert runtime.timeline_prompt_path("f_001", "video") == tmp_path / "video" / "prompts" / "f_001_video.json"
    assert runtime.normalize_timeline_duration(1) == 2.0
    assert runtime.normalize_video_request_duration(2.2) == 3
    assert runtime.normalize_timeline_trim(12) == 10.0
    assert runtime.timeline_image_rel_from_url("/api/projects/proj/file/frames/f_001.png?v=1") == "frames/f_001.png"


def test_timeline_runtime_writes_frame_prompt_and_duration_prompts(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    overrides: dict[str, Any] = {}

    runtime.set_timeline_frame_prompt("f_001", "New image prompt", overrides)
    runtime.set_timeline_frame_duration("f_001", 7.25, overrides)

    assert json.loads((tmp_path / "frames" / "prompts" / "f_001_image.json").read_text(encoding="utf-8")) == {
        "prompt": "New image prompt"
    }
    assert json.loads((tmp_path / "video" / "prompts" / "f_001_video.json").read_text(encoding="utf-8")) == {
        "duration": 7.2
    }


def test_timeline_runtime_updates_override_only_fields(tmp_path: Path) -> None:
    runtime = _runtime(tmp_path)
    overrides: dict[str, Any] = {"expandedFrames": [{"id": "f_extra"}]}

    runtime.set_timeline_frame_dialogue("f_001", "dlg_1", overrides)
    runtime.set_timeline_frame_trim("f_001", overrides, trim_start=0.25, trim_end=4.75)
    runtime.set_timeline_dialogue_override("dlg_1", "text", "Line", overrides)
    runtime.set_timeline_frame_image("f_extra", "frames/uploads/f_extra.png", overrides)

    assert overrides["frameOverrides"] == {
        "f_001": {"dialogueId": "dlg_1", "trimStart": 0.2, "trimEnd": 4.8}
    }
    assert overrides["dialogueOverrides"] == {"dlg_1": {"text": "Line"}}
    assert overrides["expandedFrames"] == [{"id": "f_extra", "imageRel": "frames/uploads/f_extra.png"}]


def test_timeline_runtime_redistributes_dialogue_frames(tmp_path: Path) -> None:
    runtime = _runtime(
        tmp_path,
        snapshot={
            "dialogueBlocks": [
                {
                    "id": "dlg_1",
                    "duration": 9,
                    "linkedFrameIds": ["f_001", "f_002", "f_003"],
                }
            ]
        },
    )
    overrides: dict[str, Any] = {}

    runtime.redistribute_dialogue_frames(
        "project-a",
        "dlg_1",
        overrides,
        pinned_frame_id="f_001",
        pinned_duration=5,
    )

    prompt_dir = tmp_path / "video" / "prompts"
    durations = {
        frame_id: json.loads((prompt_dir / f"{frame_id}_video.json").read_text(encoding="utf-8"))["duration"]
        for frame_id in ("f_001", "f_002", "f_003")
    }
    assert durations == {"f_001": 5.0, "f_002": 2.0, "f_003": 2.0}
