"""Phase 6 video tail-extension stitching helpers."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Callable


_ACCURATE_MP4_ENCODE_ARGS = [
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
]


@dataclass(frozen=True)
class VideoStitchingContext:
    run_ffmpeg: Callable[..., subprocess.CompletedProcess]
    extract_video_tail: Callable[..., subprocess.CompletedProcess]
    extend_video_clip: Callable[..., subprocess.CompletedProcess | None]


def trim_extension_continuation(
    extended_tail_path: Path,
    continuation_path: Path,
    *,
    context: VideoStitchingContext,
    tail_seconds: float,
    dry_run: bool = False,
) -> subprocess.CompletedProcess:
    continuation_path.parent.mkdir(parents=True, exist_ok=True)
    return context.run_ffmpeg(
        [
            "-y",
            "-i",
            str(extended_tail_path),
            "-ss",
            f"{tail_seconds:.3f}",
            *_ACCURATE_MP4_ENCODE_ARGS,
            "-avoid_negative_ts",
            "make_zero",
            str(continuation_path),
        ],
        step_label="trim extension continuation",
        timeout=120,
        dry_run=dry_run,
    )


def concat_video_parts(
    part_paths: list[Path],
    out_path: Path,
    *,
    context: VideoStitchingContext,
    dry_run: bool = False,
) -> subprocess.CompletedProcess:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    concat_list = out_path.with_suffix(".concat.txt")

    def _concat_escape(path: Path) -> str:
        return str(path).replace("'", "'\\''")

    concat_list.write_text(
        "".join(f"file '{_concat_escape(path)}'\n" for path in part_paths),
        encoding="utf-8",
    )
    return context.run_ffmpeg(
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
            str(out_path),
        ],
        step_label="concat original and extension continuation",
        timeout=240,
        dry_run=dry_run,
    )


def extend_video_clip_from_tail(
    frame_id: str,
    source_video_path: Path,
    prompt: str,
    duration: int,
    out_path: Path,
    *,
    context: VideoStitchingContext,
    tail_seconds: float,
    dry_run: bool,
) -> subprocess.CompletedProcess | None:
    """Extend from the last tail segment, then stitch only the new continuation."""
    stem = out_path.stem
    tail_path = out_path.with_name(f"{stem}_tail3_source{out_path.suffix}")
    raw_extended_tail_path = out_path.with_name(f"{stem}_tail3_extended_raw{out_path.suffix}")
    continuation_path = out_path.with_name(f"{stem}_continuation_only{out_path.suffix}")

    tail_result = context.extract_video_tail(source_video_path, tail_path, dry_run=dry_run)
    if tail_result.returncode != 0:
        return tail_result

    extend_result = context.extend_video_clip(
        frame_id,
        tail_path,
        prompt,
        duration,
        raw_extended_tail_path,
        dry_run,
    )
    if extend_result is not None and extend_result.returncode != 0:
        return extend_result

    trim_result = trim_extension_continuation(
        raw_extended_tail_path,
        continuation_path,
        context=context,
        tail_seconds=tail_seconds,
        dry_run=dry_run,
    )
    if trim_result.returncode != 0:
        return trim_result

    return concat_video_parts([source_video_path, continuation_path], out_path, context=context, dry_run=dry_run)
