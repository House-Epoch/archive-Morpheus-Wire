from __future__ import annotations

import subprocess
from pathlib import Path

from pipeline.phase6_video_queue import (
    Phase6VideoQueueContext,
    run_phase6_refine_generate_queue,
)
from pipeline.video_prompt_projection import build_video_request_projection


def _context(tmp_path: Path, **overrides) -> Phase6VideoQueueContext:
    values = {
        "project_dir": tmp_path,
        "frame_ids": ["f_001"],
        "image_paths_by_fid": {"f_001": tmp_path / "frames" / "f_001.png"},
        "manifest_context": "",
        "refine_enabled": False,
        "dry_run": False,
        "video_gen_concurrency": 1,
        "video_refine_concurrency": 1,
        "max_segments": 4,
        "extension_segment_seconds": 7.0,
        "cyan": "cyan",
        "yellow": "yellow",
        "red": "red",
        "run_async": lambda value: value,
        "refine_rep_video_prompt": lambda *args, **kwargs: {},
        "build_video_request_projection": build_video_request_projection,
        "refine_status_kind": lambda refined_by: "skipped" if str(refined_by).startswith("skipped:") else "refined",
        "first_dialogue_extension_plan": lambda prompt_state: None,
        "generate_video_clip": lambda *args: subprocess.CompletedProcess([], 0),
        "generate_frame_extension_image": lambda *args, **kwargs: subprocess.CompletedProcess([], 0),
        "dialogue_transcription_can_track": lambda *, dry_run: False,
        "build_transcript_dialogue_extension_plan": lambda **kwargs: None,
        "extend_dialogue_clip_from_remaining_text": lambda *args, **kwargs: subprocess.CompletedProcess([], 0),
        "concat_video_parts": lambda *args, **kwargs: subprocess.CompletedProcess([], 0),
        "project_relative_path": lambda project_dir, path: path.relative_to(project_dir).as_posix(),
        "progress_eta_suffix": lambda **kwargs: "",
        "log": lambda message: None,
        "log_ok": lambda message: None,
        "log_warn": lambda message: None,
        "log_err": lambda message: None,
        "live_log": lambda message, **kwargs: None,
    }
    values.update(overrides)
    return Phase6VideoQueueContext(**values)


def _item(tmp_path: Path, prompt_data: dict | None = None):
    image_path = tmp_path / "frames" / "f_001.png"
    image_path.parent.mkdir(parents=True, exist_ok=True)
    image_path.write_bytes(b"image")
    prompt_file = tmp_path / "video" / "prompts" / "f_001_video.json"
    prompt_file.parent.mkdir(parents=True, exist_ok=True)
    out_path = tmp_path / "video" / "clips" / "f_001.mp4"
    return (
        1,
        "f_001",
        image_path,
        prompt_data or {"prompt": "graph motion", "duration": 5},
        prompt_file,
        out_path,
        ["f_001"],
    )


def test_refine_generate_queue_records_prompt_and_video_updates(tmp_path: Path) -> None:
    live_logs: list[tuple[str, str | None]] = []
    ok_logs: list[str] = []

    def refine(prompt_state, *_args, **_kwargs):
        return {
            **prompt_state,
            "refined_by": "rep-video",
            "rep_video_prompt": "refined motion",
        }

    def generate_video_clip(_fid, _image_path, _prompt, _dur, out_path, *_args, **_kwargs):
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(b"video")
        return subprocess.CompletedProcess([], 0)

    result = run_phase6_refine_generate_queue(
        [_item(tmp_path)],
        existing_clip_skips=0,
        context=_context(
            tmp_path,
            refine_enabled=True,
            refine_rep_video_prompt=refine,
            generate_video_clip=generate_video_clip,
            live_log=lambda message, **kwargs: live_logs.append((message, kwargs.get("color"))),
            log_ok=ok_logs.append,
        ),
    )

    assert result.stats["refined"] == 1
    assert result.stats["generated"] == 1
    assert result.rep_prompt_updates == {"f_001": "refined motion"}
    assert result.video_updates == {"f_001": "video/clips/f_001.mp4"}
    assert any("REP Prompt 1/1" in message for message, _color in live_logs)
    assert any(color == "cyan" and "f_001 complete" in message for message, color in live_logs)
    assert ok_logs[:2] == [
        "REP video prompt: 1 refined, 0 skipped, 0 failed",
        "Generate: 1 generated, 0 skipped, 0 failed",
    ]


def test_refine_generate_queue_counts_existing_skips_in_summary(tmp_path: Path) -> None:
    ok_logs: list[str] = []

    result = run_phase6_refine_generate_queue(
        [],
        existing_clip_skips=2,
        context=_context(tmp_path, frame_ids=[], log_ok=ok_logs.append),
    )

    assert result.stats["generated"] == 0
    assert result.rep_prompt_updates == {}
    assert result.video_updates == {}
    assert ok_logs == [
        "REP video prompt: 0 refined, 0 skipped, 0 failed",
        "Generate: 0 generated, 2 skipped, 0 failed",
    ]


def test_refine_generate_queue_logs_refine_worker_exception(tmp_path: Path) -> None:
    errors: list[str] = []
    bad_item = (1, "f_bad")

    result = run_phase6_refine_generate_queue(
        [bad_item],  # type: ignore[list-item]
        existing_clip_skips=0,
        context=_context(tmp_path, log_err=errors.append),
    )

    assert result.stats["refined"] == 0
    assert result.stats["generated"] == 0
    # W3/O1(a): the dropped frame is counted, not silently lost.
    assert result.stats["refine_failed"] == 1
    assert result.stats["gen_failed"] == 1
    assert errors[0] == "  f_bad: refine raised unexpectedly -- frame dropped from clip generation"
    assert any(message.startswith("  Refine worker error:") for message in errors)


def test_gen_worker_survives_item_exception_and_keeps_processing(tmp_path: Path) -> None:
    """W3/O1(b): a per-item exception must not kill the daemon worker thread.

    With concurrency=1, an exception on the first item would previously kill
    the only worker and gen_queue.join() would deadlock forever. The worker
    must log, count the failure, and continue with the next item.
    """
    errors: list[str] = []
    generated: list[str] = []

    def generate_video_clip(fid, _image_path, _prompt, _dur, out_path, *_args, **_kwargs):
        if fid == "f_001":
            raise RuntimeError("disk full while writing step audit")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(b"video")
        generated.append(fid)
        return subprocess.CompletedProcess([], 0)

    def _item_for(idx: int, fid: str):
        image_path = tmp_path / "frames" / f"{fid}.png"
        image_path.parent.mkdir(parents=True, exist_ok=True)
        image_path.write_bytes(b"image")
        prompt_file = tmp_path / "video" / "prompts" / f"{fid}_video.json"
        prompt_file.parent.mkdir(parents=True, exist_ok=True)
        out_path = tmp_path / "video" / "clips" / f"{fid}.mp4"
        return (idx, fid, image_path, {"prompt": "motion", "duration": 5}, prompt_file, out_path, [fid])

    result = run_phase6_refine_generate_queue(
        [_item_for(1, "f_001"), _item_for(2, "f_002")],
        existing_clip_skips=0,
        context=_context(
            tmp_path,
            frame_ids=["f_001", "f_002"],
            video_gen_concurrency=1,
            generate_video_clip=generate_video_clip,
            log_err=errors.append,
        ),
    )

    assert generated == ["f_002"]
    assert result.stats["gen_failed"] == 1
    assert result.stats["generated"] == 1
    assert result.video_updates == {"f_002": "video/clips/f_002.mp4"}
    assert any("video generation worker error" in message and "f_001" in message for message in errors)
