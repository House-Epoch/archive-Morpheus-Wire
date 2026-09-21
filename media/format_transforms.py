"""Server-side media format transforms.

Mechanical ffmpeg/ffprobe wrappers for the transforms that the existing
``media/`` modules don't cover:

- ``convert_aspect_ratio`` — pad or crop to a target aspect ratio
- ``convert_video_codec`` — re-encode video to a target codec/container
- ``convert_image_format`` — re-encode image to a target format (png/jpg/webp)
- ``extract_thumbnail`` — pull a still from a video at a chosen timestamp
- ``strip_audio`` / ``extract_audio`` — remove or extract the audio track

Each function is a thin layer over ``media.ffmpeg_runner.run_ffmpeg`` /
``run_ffprobe`` plus a small amount of math. No network, no LLM. The
caller picks input + output paths and the transform parameters; the
function writes the output file or raises a clear RuntimeError on
failure.

These utilities are the basis of the ``transform_media`` skill but are
also usable directly by other pipeline phases (export, social cuts,
poster generation, audio mastering hooks) so they live under
``media/`` rather than the agent skills tree.
"""

from __future__ import annotations

import logging
import os
from typing import Literal

from media.ffmpeg_runner import run_ffmpeg, run_ffprobe


logger = logging.getLogger("media.format_transforms")


AspectMode = Literal["pad", "crop", "stretch"]
ImageFormat = Literal["png", "jpg", "jpeg", "webp"]
VideoCodec = Literal["h264", "h265", "vp9", "prores"]
AudioCodec = Literal["aac", "mp3", "wav", "opus"]


# Canonical encoder mappings. We pin sensible defaults instead of letting
# ffmpeg pick — different ffmpeg builds default to different encoders and
# that's exactly the kind of drift we want to eliminate from the server-side
# transform surface.
_VIDEO_ENCODERS: dict[VideoCodec, list[str]] = {
    "h264":   ["-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p"],
    "h265":   ["-c:v", "libx265", "-preset", "veryfast", "-pix_fmt", "yuv420p"],
    "vp9":    ["-c:v", "libvpx-vp9", "-b:v", "0", "-crf", "32", "-row-mt", "1"],
    "prores": ["-c:v", "prores_ks", "-profile:v", "3", "-pix_fmt", "yuv422p10le"],
}

_AUDIO_ENCODERS: dict[AudioCodec, list[str]] = {
    "aac":   ["-c:a", "aac", "-b:a", "192k"],
    "mp3":   ["-c:a", "libmp3lame", "-q:a", "2"],
    "wav":   ["-c:a", "pcm_s16le"],
    "opus":  ["-c:a", "libopus", "-b:a", "128k"],
}


def probe_dimensions(abs_path: str) -> tuple[int, int]:
    """Return (width, height) of the first video stream in abs_path."""
    result = run_ffprobe(
        [
            "-v", "error",
            "-select_streams", "v:0",
            "-show_entries", "stream=width,height",
            "-of", "csv=p=0:s=x",
            abs_path,
        ],
        step_label="format_transforms_probe_dims",
    )
    if result.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {(result.stderr or '').strip()}")
    text = (result.stdout or "").strip()
    if "x" not in text:
        raise RuntimeError(f"ffprobe returned unexpected dim output: {text!r}")
    w_str, h_str = text.split("x", 1)
    return int(w_str), int(h_str)


def probe_duration_seconds(abs_path: str) -> float:
    result = run_ffprobe(
        [
            "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            abs_path,
        ],
        step_label="format_transforms_probe_duration",
    )
    if result.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {(result.stderr or '').strip()}")
    return float((result.stdout or "0").strip() or 0)


def _parse_aspect(spec: str) -> tuple[int, int]:
    """Parse '16:9' / '9:16' / '1:1' etc. into (w_units, h_units)."""
    if ":" not in spec:
        raise ValueError(f"aspect ratio must be 'w:h', got {spec!r}")
    w_str, h_str = spec.split(":", 1)
    w, h = int(w_str), int(h_str)
    if w <= 0 or h <= 0:
        raise ValueError(f"aspect components must be positive, got {spec!r}")
    return w, h


def _ensure_dir(abs_path: str) -> None:
    parent = os.path.dirname(abs_path)
    if parent:
        os.makedirs(parent, exist_ok=True)


def convert_aspect_ratio(
    input_abs: str,
    output_abs: str,
    target_aspect: str,
    *,
    mode: AspectMode = "pad",
    pad_color: str = "black",
    target_video_codec: VideoCodec = "h264",
) -> None:
    """Reframe ``input_abs`` to ``target_aspect``.

    mode='pad' adds letterbox/pillarbox bars to fit the new aspect
    without cropping the source. mode='crop' center-crops the source to
    fill the new aspect. mode='stretch' squishes (rarely what you want
    — included for completeness).
    """
    src_w, src_h = probe_dimensions(input_abs)
    a_w, a_h = _parse_aspect(target_aspect)
    target_w_over_h = a_w / a_h
    src_w_over_h = src_w / src_h
    _ensure_dir(output_abs)

    if mode == "stretch":
        # Compute new dimensions divisible by 2 (yuv420p constraint).
        new_h = src_h
        new_w = int(round(new_h * target_w_over_h))
        new_w += new_w % 2
        new_h += new_h % 2
        filter_arg = f"scale={new_w}:{new_h}"
    elif mode == "crop":
        # Center-crop to fit the target aspect within the source.
        if src_w_over_h > target_w_over_h:
            # Source is wider — crop the sides.
            new_h = src_h
            new_w = int(round(new_h * target_w_over_h))
        else:
            # Source is taller — crop top/bottom.
            new_w = src_w
            new_h = int(round(new_w / target_w_over_h))
        new_w -= new_w % 2
        new_h -= new_h % 2
        filter_arg = f"crop={new_w}:{new_h}"
    elif mode == "pad":
        # Letterbox/pillarbox the source inside the new aspect.
        if src_w_over_h > target_w_over_h:
            # Source is wider; pad top + bottom.
            out_w = src_w
            out_h = int(round(out_w / target_w_over_h))
        else:
            # Source is taller; pad left + right.
            out_h = src_h
            out_w = int(round(out_h * target_w_over_h))
        out_w += out_w % 2
        out_h += out_h % 2
        filter_arg = (
            f"pad={out_w}:{out_h}:(ow-iw)/2:(oh-ih)/2:color={pad_color}"
        )
    else:
        raise ValueError(f"unknown aspect mode: {mode!r}")

    encoder = _VIDEO_ENCODERS[target_video_codec]
    args = [
        "-y",
        "-i", input_abs,
        "-vf", filter_arg,
        *encoder,
        "-an",
        output_abs,
    ]
    result = run_ffmpeg(args, step_label="format_transforms_aspect")
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg aspect convert failed: {(result.stderr or '').strip()[:500]}")


def convert_video_codec(
    input_abs: str,
    output_abs: str,
    target_codec: VideoCodec = "h264",
    *,
    keep_audio: bool = True,
    target_audio_codec: AudioCodec = "aac",
) -> None:
    """Re-encode the video stream into target_codec, preserving audio."""
    _ensure_dir(output_abs)
    args: list[str] = ["-y", "-i", input_abs, *_VIDEO_ENCODERS[target_codec]]
    if keep_audio:
        args.extend(_AUDIO_ENCODERS[target_audio_codec])
    else:
        args.append("-an")
    args.append(output_abs)
    result = run_ffmpeg(args, step_label="format_transforms_codec")
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg codec convert failed: {(result.stderr or '').strip()[:500]}")


def convert_image_format(
    input_abs: str,
    output_abs: str,
    target_format: ImageFormat = "webp",
    *,
    quality: int = 85,
) -> None:
    """Re-encode an image to target_format with ``quality`` (1-100)."""
    _ensure_dir(output_abs)
    fmt = target_format.lower()
    args: list[str] = ["-y", "-i", input_abs]
    if fmt in ("jpg", "jpeg"):
        # libjpeg quality is on a 2-31 scale; map 1-100 → 31-2 (inverted).
        q = max(2, min(31, int(round(31 - (quality / 100.0) * 29))))
        args.extend(["-q:v", str(q)])
    elif fmt == "webp":
        args.extend(["-c:v", "libwebp", "-quality", str(max(0, min(100, quality)))])
    elif fmt == "png":
        # PNG is lossless; compression_level 0-9.
        args.extend(["-compression_level", "6"])
    else:
        raise ValueError(f"unknown image format: {target_format!r}")
    args.append(output_abs)
    result = run_ffmpeg(args, step_label="format_transforms_image")
    if result.returncode != 0:
        stderr = (result.stderr or "")
        # Homebrew ffmpeg 8.x often knows the webp codec but ships without
        # libwebp. Falling back to Pillow keeps the same public convert
        # contract instead of requiring a custom ffmpeg build.
        if fmt == "webp" and ("Unknown encoder 'libwebp'" in stderr or "Encoder not found" in stderr):
            from PIL import Image
            Image.open(input_abs).convert("RGB").save(
                output_abs, "WEBP", quality=max(1, min(100, quality)))
            return
        raise RuntimeError(f"ffmpeg image convert failed: {stderr.strip()[:500]}")


def extract_thumbnail(
    input_abs: str,
    output_abs: str,
    *,
    at_seconds: float = 0.0,
    width: int | None = None,
) -> None:
    """Pull a single still from input_abs at ``at_seconds``.

    When ``width`` is set, the still is scaled to that width preserving
    aspect ratio (height computed by ffmpeg via -2 = "match aspect").
    """
    _ensure_dir(output_abs)
    args = ["-y", "-ss", f"{max(0.0, at_seconds):.3f}", "-i", input_abs, "-vframes", "1"]
    if width is not None and width > 0:
        args.extend(["-vf", f"scale={int(width)}:-2"])
    args.extend(["-q:v", "2", output_abs])
    result = run_ffmpeg(args, step_label="format_transforms_thumbnail")
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg thumbnail failed: {(result.stderr or '').strip()[:500]}")
    if not os.path.exists(output_abs):
        raise RuntimeError(f"ffmpeg produced no thumbnail at {output_abs}")


def strip_audio(input_abs: str, output_abs: str) -> None:
    """Re-mux input_abs without its audio track (video re-copied if possible)."""
    _ensure_dir(output_abs)
    args = ["-y", "-i", input_abs, "-c:v", "copy", "-an", output_abs]
    result = run_ffmpeg(args, step_label="format_transforms_strip_audio")
    if result.returncode != 0:
        # Fall back to re-encode if stream-copy fails (some codecs / containers
        # mismatch on copy across MP4 boundaries).
        args = ["-y", "-i", input_abs, *_VIDEO_ENCODERS["h264"], "-an", output_abs]
        result = run_ffmpeg(args, step_label="format_transforms_strip_audio_reencode")
        if result.returncode != 0:
            raise RuntimeError(f"ffmpeg strip-audio failed: {(result.stderr or '').strip()[:500]}")


def extract_audio(
    input_abs: str,
    output_abs: str,
    *,
    target_codec: AudioCodec = "mp3",
) -> None:
    """Extract the first audio stream into a standalone file."""
    _ensure_dir(output_abs)
    args = [
        "-y",
        "-i", input_abs,
        "-vn",
        *_AUDIO_ENCODERS[target_codec],
        output_abs,
    ]
    result = run_ffmpeg(args, step_label="format_transforms_extract_audio")
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg extract-audio failed: {(result.stderr or '').strip()[:500]}")
