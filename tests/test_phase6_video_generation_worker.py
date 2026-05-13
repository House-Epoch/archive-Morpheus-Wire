from __future__ import annotations

import subprocess

from pipeline.phase6_video_generation_worker import (
    VideoGenerationWorkerContext,
    process_generation_item,
)


def _context(tmp_path, **overrides) -> VideoGenerationWorkerContext:
    values = {
        "project_dir": tmp_path,
        "dry_run": False,
        "max_segments": 4,
        "extension_segment_seconds": 7.0,
        "cyan": "cyan",
        "yellow": "yellow",
        "red": "red",
        "generate_video_clip": lambda *args: subprocess.CompletedProcess([], 0),
        "dialogue_transcription_can_track": lambda *, dry_run: False,
        "build_transcript_dialogue_extension_plan": lambda **kwargs: None,
        "extend_dialogue_clip_from_remaining_text": lambda *args, **kwargs: subprocess.CompletedProcess([], 0),
        "project_relative_path": lambda project_dir, path: path.relative_to(project_dir).as_posix(),
        "log": lambda message: None,
        "log_warn": lambda message: None,
        "log_err": lambda message: None,
    }
    values.update(overrides)
    return VideoGenerationWorkerContext(**values)


def _item(tmp_path, *, extension_plan=None, dialogue_text: str = "", update_frame_ids=None):
    image_path = tmp_path / "frames" / "f_001.png"
    out_path = tmp_path / "video" / "clips" / "f_001.mp4"
    return (
        1,
        "f_001",
        image_path,
        "video prompt",
        dialogue_text,
        6,
        out_path,
        extension_plan,
        list(update_frame_ids or ["f_001"]),
        ["ref.png"],
        "sheet text",
    )


def test_process_generation_item_records_generated_video_update(tmp_path) -> None:
    out_path = tmp_path / "video" / "clips" / "f_001.mp4"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(b"video")
    calls: list[tuple] = []

    def generate_video_clip(*args):
        calls.append(args)
        return subprocess.CompletedProcess([], 0)

    result = process_generation_item(
        _item(tmp_path),
        context=_context(tmp_path, generate_video_clip=generate_video_clip),
        total=1,
    )

    assert result.stats_delta["generated"] == 1
    assert result.video_updates == {"f_001": "video/clips/f_001.mp4"}
    assert result.status == "complete"
    assert result.color == "cyan"
    assert calls[0][6:] == (["ref.png"], "sheet text", False)


def test_process_generation_item_handles_existing_clip_skip_without_extension(tmp_path) -> None:
    out_path = tmp_path / "video" / "clips" / "f_001.mp4"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(b"video")

    result = process_generation_item(
        _item(tmp_path),
        context=_context(tmp_path, generate_video_clip=lambda *args: None),
        total=1,
    )

    assert result.stats_delta["gen_skipped"] == 1
    assert result.video_updates == {"f_001": "video/clips/f_001.mp4"}
    assert result.status == "skipped"
    assert result.color == "yellow"


def test_process_generation_item_extends_dialogue_plan_and_updates_extended_path(tmp_path) -> None:
    out_path = tmp_path / "video" / "clips" / "f_001.mp4"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(b"video")
    extension_calls: list[dict] = []

    def extend_dialogue_clip_from_remaining_text(frame_id, source_path, extension_plan, **kwargs):
        extension_calls.append(
            {
                "frame_id": frame_id,
                "source_path": source_path,
                "extension_plan": extension_plan,
                **kwargs,
            }
        )
        kwargs["out_path"].write_bytes(b"extended")
        return subprocess.CompletedProcess([], 0)

    plan = {"extension_count": 2, "extension_segment_duration_sec": 8, "extension_prompt": "extend prompt"}
    result = process_generation_item(
        _item(tmp_path, extension_plan=plan, update_frame_ids=["f_001", "f_002"]),
        context=_context(
            tmp_path,
            generate_video_clip=lambda *args: None,
            extend_dialogue_clip_from_remaining_text=extend_dialogue_clip_from_remaining_text,
        ),
        total=1,
    )

    assert result.stats_delta["gen_skipped"] == 1
    assert result.stats_delta["extended"] == 1
    assert result.video_updates == {
        "f_001": "video/clips/f_001_extended.mp4",
        "f_002": "video/clips/f_001_extended.mp4",
    }
    assert result.status == "dialogue verified/extended"
    assert result.color == "cyan"
    assert extension_calls[0]["duration"] == 8
    assert extension_calls[0]["fallback_prompt"] == "extend prompt"


def test_process_generation_item_builds_transcript_extension_plan_when_tracking(tmp_path) -> None:
    out_path = tmp_path / "video" / "clips" / "f_001.mp4"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(b"video")
    plan = {"extension_count": 1, "extension_prompt": "generated extension"}
    build_calls: list[dict] = []

    def build_plan(**kwargs):
        build_calls.append(kwargs)
        return plan

    result = process_generation_item(
        _item(tmp_path, dialogue_text="spoken line"),
        context=_context(
            tmp_path,
            dialogue_transcription_can_track=lambda *, dry_run: True,
            build_transcript_dialogue_extension_plan=build_plan,
        ),
        total=1,
    )

    assert build_calls == [{"dialogue_text": "spoken line", "fallback_prompt": "video prompt", "duration": 6}]
    assert result.stats_delta["generated"] == 1
    assert result.stats_delta["extended"] == 0


def test_process_generation_item_records_generation_failure(tmp_path) -> None:
    errors: list[str] = []

    result = process_generation_item(
        _item(tmp_path),
        context=_context(
            tmp_path,
            generate_video_clip=lambda *args: subprocess.CompletedProcess([], 9),
            log_err=errors.append,
        ),
        total=1,
    )

    assert result.stats_delta["gen_failed"] == 1
    assert result.video_updates == {}
    assert result.status == "failed (exit=9)"
    assert result.color == "red"
    assert errors == ["  f_001 clip generation failed (exit=9)"]
