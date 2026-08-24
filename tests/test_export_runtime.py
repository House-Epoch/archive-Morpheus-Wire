from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from pipeline.ensemble.export_runtime import (
    ExportRuntimeError,
    _duration,
    _frame_exact_duration,
    _probe,
    export_ordered_clips,
)


def _media_tools() -> tuple[str, str]:
    ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not ffmpeg or not ffprobe:
        pytest.skip("ffmpeg/ffprobe are required for export integration coverage")
    return ffmpeg, ffprobe


def _clip(path: Path, color: str) -> None:
    ffmpeg, _ = _media_tools()
    path.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c={color}:s=320x180:r=24:d=0.5",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            str(path),
        ],
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr.decode(errors="replace")[-500:]


def test_export_normalizes_concatenates_verifies_and_reuses(tmp_path: Path) -> None:
    _media_tools()
    first = tmp_path / "video" / "clips" / "first.mp4"
    second = tmp_path / "video" / "clips" / "second.mp4"
    _clip(first, "red")
    _clip(second, "blue")

    result = export_ordered_clips(
        tmp_path,
        project_id="project-test",
        ordered_clip_paths=[second, first],
    )
    assert result.artifact_id == "video/export/project_project-test_final.mp4"
    assert result.video_codec == "h264"
    assert result.audio_codec == "aac"
    assert result.resolution == "1280x720"
    assert 0.8 <= result.duration_seconds <= 1.2
    manifest = json.loads(
        (tmp_path / "video/export/project_project-test_final.json").read_text(encoding="utf-8")
    )
    assert [Path(item["path"]).name for item in manifest["orderedClips"]] == [
        "second.mp4",
        "first.mp4",
    ]

    cached = export_ordered_clips(
        tmp_path,
        project_id="project-test",
        ordered_clip_paths=[second, first],
    )
    assert cached.reused is True
    assert cached.content_hash == result.content_hash


def _clip_with_short_audio(
    path: Path, *, video_seconds: float, audio_seconds: float
) -> None:
    """A provider-shaped clip: dialogue ends before the shot does."""
    ffmpeg, _ = _media_tools()
    path.parent.mkdir(parents=True, exist_ok=True)
    result = subprocess.run(
        [
            ffmpeg,
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"color=c=green:s=320x180:r=24:d={video_seconds}",
            "-f",
            "lavfi",
            "-t",
            f"{audio_seconds}",
            "-i",
            "sine=frequency=440:sample_rate=48000",
            "-map",
            "0:v:0",
            "-map",
            "1:a:0",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            str(path),
        ],
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr.decode(errors="replace")[-500:]


def test_short_audio_does_not_truncate_the_shot(tmp_path: Path) -> None:
    """Audio shorter than video must be padded, not used to cut the picture.

    Live 2026-08-21, project the_last_signal_24f: three of seven provider clips
    carried ~1.0-1.2s less audio than video, `-shortest` ended each normalized
    clip at its audio track, and the film came out 64.833s against 68.174s of
    ordered clips -- past the max(0.25, n/24) tolerance, so phase 7 failed and
    the run could not deliver. The picture loss was the real damage; the
    contract violation was just how it announced itself.
    """
    _media_tools()
    clip = tmp_path / "video" / "clips" / "short_audio.mp4"
    _clip_with_short_audio(clip, video_seconds=2.0, audio_seconds=1.0)

    result = export_ordered_clips(
        tmp_path,
        project_id="project-test",
        ordered_clip_paths=[clip],
    )

    # The shot is 2s. Truncating to the 1s audio track was the bug.
    assert result.duration_seconds >= 1.9, result.duration_seconds
    assert result.audio_codec == "aac"


def test_fractional_provider_clips_stay_on_the_24fps_clock(tmp_path: Path) -> None:
    """Nine off-grid provider durations must not inflate the assembled film.

    Live strangers_wraps_0824_0715 assembled every clip, then failed:
    final 94.130s vs ordered 93.196s. ``-r 24`` plus a raw probed ``-t``
    had been emitting extra frames on each shot.
    """
    _media_tools()
    clips = []
    for index, seconds in enumerate((1.04, 1.07, 1.11, 1.03), start=1):
        path = tmp_path / "video" / "clips" / f"clip_{index}.mp4"
        _clip_with_short_audio(path, video_seconds=seconds, audio_seconds=seconds - 0.2)
        clips.append(path)

    result = export_ordered_clips(
        tmp_path,
        project_id="project-frames",
        ordered_clip_paths=clips,
    )
    ffprobe = _media_tools()[1]
    expected = sum(
        _frame_exact_duration(_duration(_probe(path, ffprobe))) for path in clips
    )
    assert abs(result.duration_seconds - expected) <= max(0.25, len(clips) / 24.0)


def test_export_rejects_empty_required_inputs(tmp_path: Path) -> None:
    empty = tmp_path / "empty.mp4"
    empty.write_bytes(b"")
    with pytest.raises(ExportRuntimeError, match="missing or empty"):
        export_ordered_clips(
            tmp_path,
            project_id="project-test",
            ordered_clip_paths=[empty],
        )
