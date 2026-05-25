"""Round-trip tests for media/format_transforms.py.

Synthesises tiny test inputs via ffmpeg (lavfi color source, sine wave
audio) and runs each transform against them. Skipped automatically when
ffmpeg isn't on PATH so CI runs without ffmpeg don't fail.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest

from media.format_transforms import (
    convert_aspect_ratio,
    convert_image_format,
    convert_video_codec,
    extract_audio,
    extract_thumbnail,
    probe_dimensions,
    probe_duration_seconds,
    strip_audio,
)
from pipeline.agent.skills.media_tools._schema import MediaRef
from pipeline.agent.skills.media_tools.transform_media import (
    TransformMediaInput,
    run_transform_media,
)


pytestmark = pytest.mark.skipif(
    shutil.which("ffmpeg") is None or shutil.which("ffprobe") is None,
    reason="ffmpeg / ffprobe not on PATH",
)


@pytest.fixture()
def tiny_video(tmp_path: Path) -> Path:
    """A 2s 160x90 H264 mp4 with a 440Hz sine audio track."""
    out = tmp_path / "tiny.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", "color=red:s=160x90:r=10:d=2",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "64k",
            "-t", "2",
            str(out),
        ],
        check=True,
        capture_output=True,
    )
    assert out.exists() and out.stat().st_size > 0
    return out


@pytest.fixture()
def tiny_image(tmp_path: Path) -> Path:
    """A 320x180 solid-color PNG."""
    out = tmp_path / "tiny.png"
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", "color=blue:s=320x180:d=0.04",
            "-frames:v", "1",
            str(out),
        ],
        check=True,
        capture_output=True,
    )
    assert out.exists() and out.stat().st_size > 0
    return out


def test_probe_dimensions_and_duration(tiny_video: Path) -> None:
    w, h = probe_dimensions(str(tiny_video))
    assert (w, h) == (160, 90)
    dur = probe_duration_seconds(str(tiny_video))
    assert 1.5 < dur < 3.0


def test_convert_aspect_ratio_pad_to_9x16(tmp_path: Path, tiny_video: Path) -> None:
    out = tmp_path / "padded.mp4"
    convert_aspect_ratio(str(tiny_video), str(out), "9:16", mode="pad")
    w, h = probe_dimensions(str(out))
    # 160 wide source padded into a 9:16 frame → height grows.
    assert w == 160
    assert abs(h - int(160 * 16 / 9)) <= 2  # rounding tolerance


def test_convert_aspect_ratio_crop_to_1x1(tmp_path: Path, tiny_video: Path) -> None:
    out = tmp_path / "cropped.mp4"
    convert_aspect_ratio(str(tiny_video), str(out), "1:1", mode="crop")
    w, h = probe_dimensions(str(out))
    # Center-crop of 160x90 to 1:1 → 90x90.
    assert (w, h) == (90, 90)


def test_convert_video_codec_to_vp9_changes_container(tmp_path: Path, tiny_video: Path) -> None:
    out = tmp_path / "vp9.webm"
    convert_video_codec(str(tiny_video), str(out), "vp9", keep_audio=True, target_audio_codec="opus")
    assert out.exists() and out.stat().st_size > 0
    # Confirm we got a working video stream
    w, h = probe_dimensions(str(out))
    assert (w, h) == (160, 90)


def test_convert_image_format_png_to_webp(tmp_path: Path, tiny_image: Path) -> None:
    out = tmp_path / "tiny.webp"
    convert_image_format(str(tiny_image), str(out), "webp", quality=80)
    assert out.exists() and out.stat().st_size > 0


def test_extract_thumbnail_at_one_second(tmp_path: Path, tiny_video: Path) -> None:
    out = tmp_path / "thumb.jpg"
    extract_thumbnail(str(tiny_video), str(out), at_seconds=1.0, width=80)
    assert out.exists() and out.stat().st_size > 0


def test_strip_audio_removes_track(tmp_path: Path, tiny_video: Path) -> None:
    out = tmp_path / "muted.mp4"
    strip_audio(str(tiny_video), str(out))
    # Verify there's no audio stream
    result = subprocess.run(
        [
            "ffprobe", "-v", "error",
            "-select_streams", "a",
            "-show_entries", "stream=codec_type",
            "-of", "csv=p=0",
            str(out),
        ],
        capture_output=True, text=True, check=True,
    )
    assert (result.stdout or "").strip() == ""


def test_extract_audio_pulls_track(tmp_path: Path, tiny_video: Path) -> None:
    out = tmp_path / "track.mp3"
    extract_audio(str(tiny_video), str(out), target_codec="mp3")
    assert out.exists() and out.stat().st_size > 0


def test_transform_media_skill_end_to_end(tmp_path: Path, tiny_video: Path) -> None:
    # Move tiny_video into a faux project structure
    project_dir = tmp_path / "proj"
    (project_dir / "video" / "clips").mkdir(parents=True)
    src_rel = "video/clips/f_001.mp4"
    (project_dir / src_rel).write_bytes(tiny_video.read_bytes())
    ref = MediaRef(project_id="p1", media_id="frame:f_001", kind="video", rel_path=src_rel)
    result = run_transform_media(
        inp=TransformMediaInput(
            media_ref=ref,
            kind="aspect_ratio",
            target_aspect="1:1",
            aspect_mode="crop",
        ),
        project_dir=project_dir,
    )
    assert "aspect_ratio_" in result.output_rel_path
    abs_out = project_dir / result.output_rel_path
    assert abs_out.exists()
    w, h = probe_dimensions(str(abs_out))
    assert (w, h) == (90, 90)
    # Source is intact (additive)
    assert (project_dir / src_rel).read_bytes() == tiny_video.read_bytes()
    assert result.output_size_bytes == abs_out.stat().st_size
    assert result.source_media_ref == ref
