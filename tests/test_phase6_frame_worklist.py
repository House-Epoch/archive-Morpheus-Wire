from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from pipeline.phase6_video_extension import first_dialogue_extension_plan
from pipeline.phase6_frame_worklist import (
    FrameWorklistContext,
    build_phase6_frame_worklist,
)


class FakeGraph:
    def __init__(self) -> None:
        self.video_prompt_nodes: dict[str, object] = {}


def _size_based_validator(path) -> bool:
    return path.exists() and path.stat().st_size > 5000


def _context(**overrides) -> FrameWorklistContext:
    values = {
        "assemble_video_prompt": lambda graph, fid, *, project_dir: {},
        "validate_video_prompt_node": lambda value: {"validated": value},
        "first_dialogue_extension_plan": lambda prompt_state: None,
        "project_relative_path": lambda project_dir, path: path.relative_to(project_dir).as_posix(),
        "frame_image_path": lambda fid: f"frames/{fid}.png",
        "log": lambda message: None,
        "log_warn": lambda message: None,
        "video_file_is_valid": _size_based_validator,
    }
    values.update(overrides)
    return FrameWorklistContext(**values)


def _write_image(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"image")


def test_build_worklist_raises_when_prompt_json_missing_without_graph(tmp_path) -> None:
    with pytest.raises(RuntimeError, match="Missing video prompt JSON"):
        build_phase6_frame_worklist(
            ["f_001"],
            graph=None,
            project_dir=tmp_path,
            video_prompt_dir=tmp_path / "video" / "prompts",
            clips_dir=tmp_path / "video" / "clips",
            context=_context(),
            dry_run=True,
        )


def test_build_worklist_reuses_existing_clip_and_records_video_update(tmp_path) -> None:
    image_path = tmp_path / "frames" / "f_001.png"
    _write_image(image_path)
    prompt_dir = tmp_path / "video" / "prompts"
    prompt_dir.mkdir(parents=True)
    (prompt_dir / "f_001_video.json").write_text(
        json.dumps({"input_image_path": "frames/f_001.png"}),
        encoding="utf-8",
    )
    clip_path = tmp_path / "video" / "clips" / "f_001.mp4"
    clip_path.parent.mkdir(parents=True)
    clip_path.write_bytes(b"x" * 5001)
    logs: list[str] = []

    result = build_phase6_frame_worklist(
        ["f_001"],
        graph=None,
        project_dir=tmp_path,
        video_prompt_dir=prompt_dir,
        clips_dir=clip_path.parent,
        context=_context(log=logs.append),
        dry_run=False,
    )

    assert result.frame_items == []
    assert result.existing_clip_skips == 1
    assert result.video_updates == {"f_001": "video/clips/f_001.mp4"}
    assert logs == ["  [1/1] f_001: clip exists (5,001B) -- skipping refinement/generation"]


def test_build_worklist_reuses_stitched_frame_extension_clip(tmp_path) -> None:
    image_path = tmp_path / "frames" / "f_001.png"
    _write_image(image_path)
    prompt_dir = tmp_path / "video" / "prompts"
    prompt_dir.mkdir(parents=True)
    dialogue = "Carmen: " + " ".join(f"word{i}" for i in range(1, 77))
    (prompt_dir / "f_001_video.json").write_text(
        json.dumps(
            {
                "input_image_path": "frames/f_001.png",
                "duration": 6,
                "dialogue_extension_required": True,
                "dialogue_extension_plans": [
                    {
                        "dialogue_text": dialogue,
                        "speaker": "Carmen",
                        "extension_count": 5,
                        "extension_dialogue_chunk_word_count": 15,
                        "extension_segment_duration_sec": 7,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    clips_dir = tmp_path / "video" / "clips"
    clip_path = clips_dir / "f_001.mp4"
    stitched_path = clips_dir / "f_001_frame_extended.mp4"
    clip_path.parent.mkdir(parents=True)
    clip_path.write_bytes(b"x" * 5001)
    stitched_path.write_bytes(b"y" * 5001)

    result = build_phase6_frame_worklist(
        ["f_001"],
        graph=None,
        project_dir=tmp_path,
        video_prompt_dir=prompt_dir,
        clips_dir=clips_dir,
        context=_context(first_dialogue_extension_plan=first_dialogue_extension_plan),
        dry_run=False,
    )

    assert result.frame_items == []
    assert result.existing_clip_skips == 1
    assert result.video_updates == {"f_001": "video/clips/f_001_frame_extended.mp4"}


def test_build_worklist_requeues_when_stitched_frame_extension_clip_missing(tmp_path) -> None:
    image_path = tmp_path / "frames" / "f_001.png"
    _write_image(image_path)
    prompt_dir = tmp_path / "video" / "prompts"
    prompt_dir.mkdir(parents=True)
    dialogue = "Carmen: " + " ".join(f"word{i}" for i in range(1, 77))
    (prompt_dir / "f_001_video.json").write_text(
        json.dumps(
            {
                "input_image_path": "frames/f_001.png",
                "duration": 6,
                "dialogue_extension_required": True,
                "dialogue_extension_plans": [
                    {
                        "dialogue_text": dialogue,
                        "speaker": "Carmen",
                        "extension_count": 5,
                        "extension_dialogue_chunk_word_count": 15,
                        "extension_segment_duration_sec": 7,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    clips_dir = tmp_path / "video" / "clips"
    clip_path = clips_dir / "f_001.mp4"
    primary_extended_path = clips_dir / "f_001_extended.mp4"
    clip_path.parent.mkdir(parents=True)
    clip_path.write_bytes(b"x" * 5001)
    primary_extended_path.write_bytes(b"y" * 5001)

    result = build_phase6_frame_worklist(
        ["f_001"],
        graph=None,
        project_dir=tmp_path,
        video_prompt_dir=prompt_dir,
        clips_dir=clips_dir,
        context=_context(first_dialogue_extension_plan=first_dialogue_extension_plan),
        dry_run=False,
    )

    assert result.existing_clip_skips == 0
    assert result.video_updates == {}
    assert len(result.frame_items) == 1


def test_build_worklist_requeues_clip_that_fails_media_validation(tmp_path) -> None:
    """W6: a >5KB but truncated/corrupt MP4 must not be a permanent checkpoint."""
    image_path = tmp_path / "frames" / "f_001.png"
    _write_image(image_path)
    prompt_dir = tmp_path / "video" / "prompts"
    prompt_dir.mkdir(parents=True)
    (prompt_dir / "f_001_video.json").write_text(
        json.dumps({"input_image_path": "frames/f_001.png"}),
        encoding="utf-8",
    )
    clip_path = tmp_path / "video" / "clips" / "f_001.mp4"
    clip_path.parent.mkdir(parents=True)
    clip_path.write_bytes(b"x" * 9000)  # big enough for the old size-only check
    warnings: list[str] = []

    result = build_phase6_frame_worklist(
        ["f_001"],
        graph=None,
        project_dir=tmp_path,
        video_prompt_dir=prompt_dir,
        clips_dir=clip_path.parent,
        context=_context(
            video_file_is_valid=lambda path: False,
            log_warn=warnings.append,
        ),
        dry_run=False,
    )

    assert result.existing_clip_skips == 0
    assert result.video_updates == {}
    assert len(result.frame_items) == 1
    assert any("failed validation" in message for message in warnings)


def test_build_worklist_invalidates_rep_checkpoint_when_assembled_prompt_changed(tmp_path) -> None:
    """O12: a graph edit that changes the video prompt without re-rendering the image must invalidate the checkpoint."""
    graph = FakeGraph()
    image_path = tmp_path / "frames" / "f_002.png"
    _write_image(image_path)
    prompt_dir = tmp_path / "video" / "prompts"
    prompt_dir.mkdir(parents=True)
    prompt_file = prompt_dir / "f_002_video.json"
    prompt_file.write_text(
        json.dumps(
            {
                "prompt": "old assembled prompt",
                "rep_video_prompt": "checkpoint prompt",
                "rep_video_prompt_status": "checkpoint_reused",
            }
        ),
        encoding="utf-8",
    )
    os.utime(image_path, (100, 100))
    os.utime(prompt_file, (200, 200))

    result = build_phase6_frame_worklist(
        ["f_002"],
        graph=graph,
        project_dir=tmp_path,
        video_prompt_dir=prompt_dir,
        clips_dir=tmp_path / "video" / "clips",
        context=_context(
            assemble_video_prompt=lambda graph, fid, *, project_dir: {
                "input_image_path": "frames/f_002.png",
                "prompt": "NEW assembled prompt",
            },
        ),
        dry_run=False,
    )

    prompt_state = result.frame_items[0][3]
    assert "_rep_video_prompt_checkpoint_current" not in prompt_state
    assert prompt_state.get("rep_video_prompt") != "checkpoint prompt"


def test_build_worklist_rejects_same_second_rep_checkpoint(tmp_path) -> None:
    """O12: mtime equal to the image mtime must not count as current (> not >=)."""
    graph = FakeGraph()
    image_path = tmp_path / "frames" / "f_002.png"
    _write_image(image_path)
    prompt_dir = tmp_path / "video" / "prompts"
    prompt_dir.mkdir(parents=True)
    prompt_file = prompt_dir / "f_002_video.json"
    prompt_file.write_text(
        json.dumps({"rep_video_prompt": "checkpoint prompt"}),
        encoding="utf-8",
    )
    os.utime(image_path, (100, 100))
    os.utime(prompt_file, (100, 100))

    result = build_phase6_frame_worklist(
        ["f_002"],
        graph=graph,
        project_dir=tmp_path,
        video_prompt_dir=prompt_dir,
        clips_dir=tmp_path / "video" / "clips",
        context=_context(
            assemble_video_prompt=lambda graph, fid, *, project_dir: {
                "input_image_path": "frames/f_002.png",
            },
        ),
        dry_run=False,
    )

    prompt_state = result.frame_items[0][3]
    assert "_rep_video_prompt_checkpoint_current" not in prompt_state


def test_build_worklist_regenerates_existing_clip_when_phase6_dirty(tmp_path) -> None:
    image_path = tmp_path / "frames" / "f_001.png"
    _write_image(image_path)
    prompt_dir = tmp_path / "video" / "prompts"
    prompt_dir.mkdir(parents=True)
    (prompt_dir / "f_001_video.json").write_text(
        json.dumps({"input_image_path": "frames/f_001.png"}),
        encoding="utf-8",
    )
    clip_path = tmp_path / "video" / "clips" / "f_001.mp4"
    clip_path.parent.mkdir(parents=True)
    clip_path.write_bytes(b"x" * 5001)

    result = build_phase6_frame_worklist(
        ["f_001"],
        graph=None,
        project_dir=tmp_path,
        video_prompt_dir=prompt_dir,
        clips_dir=clip_path.parent,
        context=_context(),
        dry_run=False,
        force_regenerate_existing_clips=True,
    )

    assert result.existing_clip_skips == 0
    assert result.video_updates == {}
    assert len(result.frame_items) == 1
    assert result.frame_items[0][3]["_force_regenerate_clip"] is True


def test_build_worklist_marks_current_rep_prompt_checkpoint_with_graph(tmp_path) -> None:
    graph = FakeGraph()
    image_path = tmp_path / "frames" / "f_002.png"
    _write_image(image_path)
    prompt_dir = tmp_path / "video" / "prompts"
    prompt_dir.mkdir(parents=True)
    prompt_file = prompt_dir / "f_002_video.json"
    prompt_file.write_text(
        json.dumps({"rep_video_prompt": "checkpoint prompt", "rep_video_prompt_status": "checkpoint_reused"}),
        encoding="utf-8",
    )
    os.utime(image_path, (100, 100))
    os.utime(prompt_file, (200, 200))

    result = build_phase6_frame_worklist(
        ["f_002"],
        graph=graph,
        project_dir=tmp_path,
        video_prompt_dir=prompt_dir,
        clips_dir=tmp_path / "video" / "clips",
        context=_context(
            assemble_video_prompt=lambda graph, fid, *, project_dir: {
                "input_image_path": "frames/f_002.png",
                "video_prompt_node": {"frame_id": fid},
            },
        ),
        dry_run=False,
    )

    item = result.frame_items[0]
    prompt_state = item[3]
    assert prompt_state["rep_video_prompt"] == "checkpoint prompt"
    assert prompt_state["_rep_video_prompt_checkpoint_current"] is True
    assert graph.video_prompt_nodes["f_002"] == {"validated": {"frame_id": "f_002"}}
    assert result.video_prompt_nodes_updated is True


def test_build_worklist_queues_each_frame_independently(tmp_path) -> None:
    graph = FakeGraph()
    for fid in ("f_003", "f_004"):
        _write_image(tmp_path / "frames" / f"{fid}.png")
    prompt_dir = tmp_path / "video" / "prompts"
    prompt_dir.mkdir(parents=True)
    (prompt_dir / "f_003_video.json").write_text("{}", encoding="utf-8")
    (prompt_dir / "f_004_video.json").write_text("{}", encoding="utf-8")

    result = build_phase6_frame_worklist(
        ["f_003", "f_004"],
        graph=graph,
        project_dir=tmp_path,
        video_prompt_dir=prompt_dir,
        clips_dir=tmp_path / "video" / "clips",
        context=_context(
            assemble_video_prompt=lambda graph, fid, *, project_dir: {
                "input_image_path": f"frames/{fid}.png",
                "prompt_for": fid,
            },
        ),
        dry_run=False,
    )

    assert [(item[1], item[6]) for item in result.frame_items] == [
        ("f_003", ["f_003"]),
        ("f_004", ["f_004"]),
    ]
