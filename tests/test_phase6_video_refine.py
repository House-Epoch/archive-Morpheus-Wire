from __future__ import annotations

import json
from pathlib import Path

from pipeline.phase6_video_refine import (
    VideoRefineContext,
    neighbor_frame_image,
    refine_phase6_video_item,
)
from pipeline.video_prompt_projection import build_video_request_projection


def _context(tmp_path, **overrides) -> VideoRefineContext:
    values = {
        "project_dir": tmp_path,
        "frame_ids": ["f_001"],
        "image_paths_by_fid": {"f_001": tmp_path / "frames" / "f_001.png"},
        "manifest_context": "",
        "refine_enabled": False,
        "dry_run": False,
        "run_async": lambda value: value,
        "refine_rep_video_prompt": lambda *args, **kwargs: {},
        "build_video_request_projection": build_video_request_projection,
        "refine_status_kind": lambda refined_by: "skipped" if str(refined_by).startswith("skipped:") else "refined",
        "first_dialogue_extension_plan": lambda prompt_state: None,
        "log": lambda message: None,
        "log_warn": lambda message: None,
    }
    values.update(overrides)
    return VideoRefineContext(**values)


def _item(tmp_path, prompt_data: dict, *, fid: str = "f_001"):
    image_path = tmp_path / "frames" / f"{fid}.png"
    image_path.parent.mkdir(parents=True, exist_ok=True)
    image_path.write_bytes(b"image")
    prompt_file = tmp_path / "video" / "prompts" / f"{fid}_video.json"
    prompt_file.parent.mkdir(parents=True, exist_ok=True)
    out_path = tmp_path / "video" / "clips" / f"{fid}.mp4"
    return (1, fid, image_path, prompt_data, prompt_file, out_path, [fid])


def test_neighbor_frame_image_returns_adjacent_existing_paths(tmp_path) -> None:
    images = {
        "f_001": tmp_path / "f_001.png",
        "f_002": tmp_path / "f_002.png",
        "f_003": tmp_path / "f_003.png",
    }

    assert neighbor_frame_image("f_002", -1, frame_ids=["f_001", "f_002", "f_003"], image_paths_by_fid=images) == images["f_001"]
    assert neighbor_frame_image("f_002", 1, frame_ids=["f_001", "f_002", "f_003"], image_paths_by_fid=images) == images["f_003"]
    assert neighbor_frame_image("f_001", -1, frame_ids=["f_001", "f_002", "f_003"], image_paths_by_fid=images) is None


def test_refine_phase6_video_item_reuses_checkpoint_and_writes_prompt_state(tmp_path) -> None:
    logs: list[str] = []
    item = _item(
        tmp_path,
        {
            "prompt": "fallback motion",
            "duration": 5,
            "rep_video_prompt": "checkpoint prompt",
            "_rep_video_prompt_checkpoint_current": True,
        },
    )

    result = refine_phase6_video_item(
        item,
        context=_context(tmp_path, log=logs.append),
        total=1,
    )

    prompt_file = item[4]
    written = json.loads(prompt_file.read_text(encoding="utf-8"))
    assert result.stats_key == "refine_skipped"
    assert result.rep_prompt_text == "checkpoint prompt"
    assert result.generation_item[3] == "checkpoint prompt"
    assert result.generation_item[5] == 5
    assert written["refined_by"] == "skipped:rep_video_prompt_checkpoint"
    assert logs == ["  [1/1] f_001: REP video prompt checkpoint current -- reusing"]


def test_refine_phase6_video_item_refines_and_uses_bundle_duration(tmp_path) -> None:
    calls: list[dict] = []
    previous_image = tmp_path / "frames" / "f_000.png"
    next_image = tmp_path / "frames" / "f_002.png"
    item = _item(
        tmp_path,
        {
            "prompt": "fallback",
            "duration": 3,
            "video_bundle_frame_ids": ["f_000", "f_001"],
            "video_bundle_compiled_context": {
                "frames": [{"suggested_duration": 2.2}, {"suggested_duration": 3.4}],
            },
            "reference_images": ["ref.png"],
        },
    )

    def refine(prompt_state, project_dir, *, manifest_context, previous_image_path, next_image_path):
        calls.append(
            {
                "manifest_context": manifest_context,
                "previous_image_path": previous_image_path,
                "next_image_path": next_image_path,
            }
        )
        return {
            **prompt_state,
            "refined_by": "rep-video",
            "rep_video_prompt": "refined motion",
        }

    result = refine_phase6_video_item(
        item,
        context=_context(
            tmp_path,
            frame_ids=["f_000", "f_001", "f_002"],
            image_paths_by_fid={"f_000": previous_image, "f_001": item[2], "f_002": next_image},
            manifest_context="manifest text",
            refine_enabled=True,
            refine_rep_video_prompt=refine,
        ),
        total=3,
    )

    assert result.stats_key == "refined"
    assert result.rep_prompt_text == "refined motion"
    assert result.generation_item[3] == "refined motion"
    assert result.generation_item[5] == 6
    assert result.generation_item[9] == ["ref.png"]
    assert calls == [
        {
            "manifest_context": "manifest text",
            "previous_image_path": previous_image,
            "next_image_path": next_image,
        }
    ]


def test_refine_phase6_video_item_handles_refiner_exception_as_failed(tmp_path) -> None:
    warnings: list[str] = []
    item = _item(tmp_path, {"prompt": "fallback motion", "duration": 5})

    def raise_refiner(*args, **kwargs):
        raise RuntimeError("boom")

    result = refine_phase6_video_item(
        item,
        context=_context(
            tmp_path,
            refine_enabled=True,
            refine_rep_video_prompt=raise_refiner,
            refine_status_kind=lambda refined_by: "failed" if str(refined_by).startswith("failed:") else "unknown",
            log_warn=warnings.append,
        ),
        total=1,
    )

    assert result.stats_key == "refine_failed"
    assert result.generation_item[3] == "fallback motion"
    assert warnings == [
        "  [1/1] f_001: REP video prompt raised RuntimeError -- using graph prompt",
        "  [1/1] f_001: REP video prompt failed (RuntimeError) -- using graph prompt",
    ]


def test_refine_phase6_video_item_dry_run_does_not_write_prompt_file(tmp_path) -> None:
    item = _item(tmp_path, {"prompt": "fallback motion", "duration": 5})

    result = refine_phase6_video_item(
        item,
        context=_context(tmp_path, dry_run=True),
        total=1,
    )

    assert result.stats_key == "refine_skipped"
    assert result.generation_item[3] == "fallback motion"
    assert not Path(item[4]).exists()
