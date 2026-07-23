from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from pipeline.ensemble.export_runtime import ExportRuntimeError, export_ordered_clips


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


def test_export_rejects_empty_required_inputs(tmp_path: Path) -> None:
    empty = tmp_path / "empty.mp4"
    empty.write_bytes(b"")
    with pytest.raises(ExportRuntimeError, match="missing or empty"):
        export_ordered_clips(
            tmp_path,
            project_id="project-test",
            ordered_clip_paths=[empty],
        )
