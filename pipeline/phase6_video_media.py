"""Phase 6 video media utility helpers."""

from __future__ import annotations

import base64
import mimetypes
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


DEFAULT_MIN_VIDEO_CHECKPOINT_BYTES = 5000


@dataclass(frozen=True)
class VideoMediaContext:
    run_ffmpeg: Callable[..., subprocess.CompletedProcess]
    run_ffprobe: Callable[..., subprocess.CompletedProcess]


def _default_media_context() -> VideoMediaContext:
    from media.ffmpeg_runner import run_ffmpeg, run_ffprobe

    return VideoMediaContext(run_ffmpeg=run_ffmpeg, run_ffprobe=run_ffprobe)


def video_duration_seconds(path: Path, *, context: VideoMediaContext) -> float | None:
    """Return the container duration, or ``None`` when the probe fails.

    ``None`` (unknown duration) must never be coerced to ``0.0`` by callers:
    "extract the last N seconds" of a clip with unknown duration would
    silently extract the *first* N seconds instead.
    """
    try:
        probe = context.run_ffprobe(
            [
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(path),
            ],
            step_label="video duration",
            timeout=10,
        )
    except Exception:  # noqa: bare-except-ok — None is the explicit "unknown duration" contract
        return None
    if probe.returncode != 0:
        return None
    try:
        return float((probe.stdout or "").strip())
    except Exception:  # noqa: bare-except-ok — None is the explicit "unknown duration" contract
        return None


def video_file_is_valid(
    path: Path,
    *,
    context: VideoMediaContext | None = None,
    min_size_bytes: int = DEFAULT_MIN_VIDEO_CHECKPOINT_BYTES,
) -> bool:
    """Checkpoint-validity check for generated video artifacts.

    A SIGKILL mid-ffmpeg can leave a truncated >5KB MP4 on disk, so a bare
    size check is not enough for skip decisions. This validates that the
    container actually parses and reports a positive duration. Intended for
    checkpoint-skip decisions only (one cheap ffprobe per decision), not for
    hot loops.
    """
    try:
        if not path.is_file() or path.stat().st_size <= min_size_bytes:
            return False
    except OSError:
        return False
    duration = video_duration_seconds(path, context=context or _default_media_context())
    return duration is not None and duration > 0.0


def extract_video_tail(
    source_path: Path,
    tail_path: Path,
    *,
    context: VideoMediaContext,
    tail_seconds: float,
    dry_run: bool = False,
) -> subprocess.CompletedProcess:
    duration = video_duration_seconds(source_path, context=context) if source_path.exists() else None
    if duration is None:
        if not dry_run:
            # Unknown duration must be an explicit error: falling back to 0.0
            # would extract the FIRST tail_seconds instead of the last.
            return subprocess.CompletedProcess(
                ["ffprobe", str(source_path)],
                1,
                stdout="",
                stderr=(
                    f"could not determine duration of {source_path}; "
                    "refusing to extract video tail from an unknown position"
                ),
            )
        duration = 0.0
    start = max(duration - tail_seconds, 0.0)
    tail_path.parent.mkdir(parents=True, exist_ok=True)
    return context.run_ffmpeg(
        [
            "-y",
            "-i",
            str(source_path),
            "-ss",
            f"{start:.3f}",
            "-t",
            f"{tail_seconds:.3f}",
            *_ACCURATE_MP4_ENCODE_ARGS,
            "-avoid_negative_ts",
            "make_zero",
            str(tail_path),
        ],
        step_label="extract video tail for extension",
        timeout=120,
        dry_run=dry_run,
    )


def extract_video_head(
    source_path: Path,
    head_path: Path,
    *,
    context: VideoMediaContext,
    head_seconds: float,
    dry_run: bool = False,
) -> subprocess.CompletedProcess:
    head_path.parent.mkdir(parents=True, exist_ok=True)
    return context.run_ffmpeg(
        [
            "-y",
            "-i",
            str(source_path),
            "-t",
            f"{head_seconds:.3f}",
            *_ACCURATE_MP4_ENCODE_ARGS,
            "-avoid_negative_ts",
            "make_zero",
            str(head_path),
        ],
        step_label="extract video head for transition",
        timeout=120,
        dry_run=dry_run,
    )


def extract_video_audio(
    source_path: Path,
    audio_path: Path,
    *,
    context: VideoMediaContext,
    dry_run: bool = False,
) -> subprocess.CompletedProcess:
    audio_path.parent.mkdir(parents=True, exist_ok=True)
    return context.run_ffmpeg(
        [
            "-y",
            "-i",
            str(source_path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-f",
            "wav",
            str(audio_path),
        ],
        step_label="extract video audio for transcription",
        timeout=180,
        dry_run=dry_run,
    )


def file_to_data_uri(file_path: Path) -> str:
    mime_type = mimetypes.guess_type(str(file_path))[0] or "application/octet-stream"
    return f"data:{mime_type};base64,{base64.b64encode(file_path.read_bytes()).decode()}"
