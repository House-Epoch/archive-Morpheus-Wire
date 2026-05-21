from __future__ import annotations

import subprocess

from pipeline.phase6_video_stitching import (
    VideoStitchingContext,
    concat_video_parts,
    extend_video_clip_from_tail,
    trim_extension_continuation,
)


def _context(*, run_ffmpeg=None, extract_video_tail=None, extend_video_clip=None) -> VideoStitchingContext:
    return VideoStitchingContext(
        run_ffmpeg=run_ffmpeg or (lambda args, **kwargs: subprocess.CompletedProcess(args, 0, stdout="", stderr="")),
        extract_video_tail=extract_video_tail
        or (lambda source, tail, *, dry_run: subprocess.CompletedProcess([source, tail], 0, stdout="", stderr="")),
        extend_video_clip=extend_video_clip
        or (
            lambda frame_id, video_path, prompt, duration, out_path, dry_run: subprocess.CompletedProcess(
                [frame_id, video_path, prompt, duration, out_path, dry_run],
                0,
                stdout="",
                stderr="",
            )
        ),
    )


def test_trim_extension_continuation_builds_ffmpeg_command_and_creates_parent(tmp_path) -> None:
    extended = tmp_path / "extended.mp4"
    continuation = tmp_path / "nested" / "continuation.mp4"
    calls: list[dict] = []

    def run_ffmpeg(args, *, step_label, timeout, dry_run):
        calls.append({"args": args, "step_label": step_label, "timeout": timeout, "dry_run": dry_run})
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    trim_extension_continuation(
        extended,
        continuation,
        context=_context(run_ffmpeg=run_ffmpeg),
        tail_seconds=3.0,
        dry_run=True,
    )

    assert continuation.parent.exists()
    assert calls == [
        {
            "args": [
                "-y",
                "-i",
                str(extended),
                "-ss",
                "3.000",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "18",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "128k",
                "-movflags",
                "+faststart",
                "-avoid_negative_ts",
                "make_zero",
                str(continuation),
            ],
            "step_label": "trim extension continuation",
            "timeout": 120,
            "dry_run": True,
        }
    ]


def test_concat_video_parts_writes_escaped_concat_list_and_builds_ffmpeg_command(tmp_path) -> None:
    part_with_quote = tmp_path / "a'b.mp4"
    second_part = tmp_path / "c.mp4"
    output = tmp_path / "out" / "stitched.mp4"
    calls: list[dict] = []

    def run_ffmpeg(args, *, step_label, timeout, dry_run):
        calls.append({"args": args, "step_label": step_label, "timeout": timeout, "dry_run": dry_run})
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    concat_video_parts(
        [part_with_quote, second_part],
        output,
        context=_context(run_ffmpeg=run_ffmpeg),
        dry_run=True,
    )

    concat_list = output.with_suffix(".concat.txt")
    escaped_quote_path = str(part_with_quote).replace("'", "'\\''")
    assert output.parent.exists()
    assert concat_list.read_text(encoding="utf-8") == (
        f"file '{escaped_quote_path}'\n"
        f"file '{second_part}'\n"
    )
    assert calls == [
        {
            "args": [
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_list),
                "-c",
                "copy",
                str(output),
            ],
            "step_label": "concat original and extension continuation",
            "timeout": 240,
            "dry_run": True,
        }
    ]


def test_extend_video_clip_from_tail_extracts_extends_trims_and_concats(tmp_path) -> None:
    source = tmp_path / "source.mp4"
    output = tmp_path / "clips" / "final.mp4"
    calls: list[tuple] = []

    def extract_video_tail(source_path, tail_path, *, dry_run):
        calls.append(("tail", source_path, tail_path, dry_run))
        return subprocess.CompletedProcess([source_path, tail_path], 0, stdout="", stderr="")

    def extend_video_clip(frame_id, video_path, prompt, duration, out_path, dry_run):
        calls.append(("extend", frame_id, video_path, prompt, duration, out_path, dry_run))
        return subprocess.CompletedProcess([frame_id, video_path, out_path], 0, stdout="", stderr="")

    def run_ffmpeg(args, *, step_label, timeout, dry_run):
        calls.append(("ffmpeg", step_label, args, timeout, dry_run))
        return subprocess.CompletedProcess(args, 0, stdout="", stderr="")

    result = extend_video_clip_from_tail(
        "f_001",
        source,
        "continue this dialogue",
        7,
        output,
        context=_context(
            run_ffmpeg=run_ffmpeg,
            extract_video_tail=extract_video_tail,
            extend_video_clip=extend_video_clip,
        ),
        tail_seconds=3.0,
        dry_run=True,
    )

    tail_path = output.with_name("final_tail3_source.mp4")
    raw_extended_tail_path = output.with_name("final_tail3_extended_raw.mp4")
    continuation_path = output.with_name("final_continuation_only.mp4")
    concat_list = output.with_suffix(".concat.txt")

    assert result is not None
    assert result.returncode == 0
    assert calls == [
        ("tail", source, tail_path, True),
        ("extend", "f_001", tail_path, "continue this dialogue", 7, raw_extended_tail_path, True),
        (
            "ffmpeg",
            "trim extension continuation",
            [
                "-y",
                "-i",
                str(raw_extended_tail_path),
                "-ss",
                "3.000",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "18",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "128k",
                "-movflags",
                "+faststart",
                "-avoid_negative_ts",
                "make_zero",
                str(continuation_path),
            ],
            120,
            True,
        ),
        (
            "ffmpeg",
            "concat original and extension continuation",
            [
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(concat_list),
                "-c",
                "copy",
                str(output),
            ],
            240,
            True,
        ),
    ]


def test_extend_video_clip_from_tail_returns_tail_failure_without_extension(tmp_path) -> None:
    source = tmp_path / "source.mp4"
    output = tmp_path / "final.mp4"
    calls: list[str] = []
    failure = subprocess.CompletedProcess(["tail"], 1, stdout="", stderr="failed")

    def extract_video_tail(source_path, tail_path, *, dry_run):
        calls.append("tail")
        return failure

    def extend_video_clip(*args):
        calls.append("extend")
        return subprocess.CompletedProcess([], 0, stdout="", stderr="")

    result = extend_video_clip_from_tail(
        "f_002",
        source,
        "prompt",
        7,
        output,
        context=_context(extract_video_tail=extract_video_tail, extend_video_clip=extend_video_clip),
        tail_seconds=3.0,
        dry_run=False,
    )

    assert result is failure
    assert calls == ["tail"]
