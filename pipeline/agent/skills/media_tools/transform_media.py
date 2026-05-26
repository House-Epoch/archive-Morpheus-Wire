"""transform_media skill — mechanical wrapper around media.format_transforms.

One skill that drives every server-side media-format transform we care
about. Each call picks a ``kind`` (aspect_ratio / video_codec /
image_format / thumbnail / strip_audio / extract_audio) and the kind-
specific options. The skill writes the output to a versioned sibling of
the source path (additive — never overwrites the original) and returns
a typed TransformMediaResult.

No network, no LLM — pure subprocess work via media/ffmpeg_runner.
"""

from __future__ import annotations

import logging
import os
import time
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from media.format_transforms import (
    AspectMode,
    AudioCodec,
    ImageFormat,
    VideoCodec,
    convert_aspect_ratio,
    convert_image_format,
    convert_video_codec,
    extract_audio,
    extract_thumbnail,
    strip_audio,
)
from pipeline.agent.skills.media_tools._schema import MediaRef


logger = logging.getLogger("agent.skills.media_tools.transform_media")


TransformKind = Literal[
    "aspect_ratio",
    "video_codec",
    "image_format",
    "thumbnail",
    "strip_audio",
    "extract_audio",
]


class TransformMediaInput(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    media_ref: MediaRef
    kind: TransformKind

    # Kind-specific options (only the relevant subset is honored per kind):
    target_aspect: str | None = Field(default=None, description="e.g. '16:9', '9:16', '1:1'")
    aspect_mode: AspectMode = "pad"
    pad_color: str = "black"
    target_video_codec: VideoCodec = "h264"
    keep_audio: bool = True
    target_audio_codec: AudioCodec = "aac"
    target_image_format: ImageFormat = "webp"
    image_quality: int = Field(default=85, ge=1, le=100)
    thumbnail_at_seconds: float = Field(default=0.0, ge=0.0)
    thumbnail_width: int | None = Field(default=None, ge=1, le=4096)
    output_rel_path: str | None = None


class TransformMediaResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    source_media_ref: MediaRef
    output_media_ref: MediaRef
    output_rel_path: str
    kind: TransformKind
    output_size_bytes: int


_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
_VIDEO_EXTS = {".mp4", ".mov", ".webm", ".mkv"}


def _split_rel(rel_path: str) -> tuple[str, str]:
    """Return (stem_with_dir, ext_with_dot). 'a/b/c.mp4' -> ('a/b/c', '.mp4')."""
    base, dot, ext = rel_path.rpartition(".")
    if not dot:
        return rel_path, ""
    return base, "." + ext.lower()


def _derive_output_rel(rel_path: str, kind: TransformKind, target_ext: str | None) -> str:
    stem, ext = _split_rel(rel_path)
    ts = time.strftime("%Y%m%d%H%M%S")
    final_ext = target_ext if target_ext else ext or ""
    if not final_ext.startswith(".") and final_ext:
        final_ext = "." + final_ext
    return f"{stem}_{kind}_{ts}{final_ext}"


def _extension_for_image(target_format: ImageFormat) -> str:
    fmt = target_format.lower()
    return ".jpg" if fmt in ("jpg", "jpeg") else f".{fmt}"


def _extension_for_video(target_codec: VideoCodec) -> str:
    # Keep container compatible with the codec by default.
    return {
        "h264": ".mp4",
        "h265": ".mp4",
        "vp9": ".webm",
        "prores": ".mov",
    }[target_codec]


def _extension_for_audio(target_codec: AudioCodec) -> str:
    return {
        "aac": ".m4a",
        "mp3": ".mp3",
        "wav": ".wav",
        "opus": ".opus",
    }[target_codec]


def run_transform_media(
    *,
    inp: TransformMediaInput,
    project_dir: Path,
) -> TransformMediaResult:
    project_dir_str = str(project_dir)
    input_abs = os.path.join(project_dir_str, inp.media_ref.rel_path)
    if not os.path.exists(input_abs):
        raise FileNotFoundError(f"source media missing: {input_abs}")

    # Pick the output extension based on the transform kind / options.
    target_ext: str | None
    if inp.kind == "image_format":
        target_ext = _extension_for_image(inp.target_image_format)
    elif inp.kind == "video_codec":
        target_ext = _extension_for_video(inp.target_video_codec)
    elif inp.kind == "extract_audio":
        target_ext = _extension_for_audio(inp.target_audio_codec)
    elif inp.kind == "thumbnail":
        # Thumbnails are JPGs by convention; caller can override via
        # output_rel_path if they need a different format.
        target_ext = ".jpg"
    else:
        target_ext = None  # keep source extension

    output_rel = inp.output_rel_path or _derive_output_rel(
        inp.media_ref.rel_path, inp.kind, target_ext,
    )
    output_abs = os.path.join(project_dir_str, output_rel)

    if inp.kind == "aspect_ratio":
        if not inp.target_aspect:
            raise ValueError("aspect_ratio transform requires target_aspect (e.g. '9:16')")
        convert_aspect_ratio(
            input_abs, output_abs, inp.target_aspect,
            mode=inp.aspect_mode,
            pad_color=inp.pad_color,
            target_video_codec=inp.target_video_codec,
        )
    elif inp.kind == "video_codec":
        convert_video_codec(
            input_abs, output_abs, inp.target_video_codec,
            keep_audio=inp.keep_audio,
            target_audio_codec=inp.target_audio_codec,
        )
    elif inp.kind == "image_format":
        convert_image_format(
            input_abs, output_abs, inp.target_image_format,
            quality=inp.image_quality,
        )
    elif inp.kind == "thumbnail":
        extract_thumbnail(
            input_abs, output_abs,
            at_seconds=inp.thumbnail_at_seconds,
            width=inp.thumbnail_width,
        )
    elif inp.kind == "strip_audio":
        strip_audio(input_abs, output_abs)
    elif inp.kind == "extract_audio":
        extract_audio(input_abs, output_abs, target_codec=inp.target_audio_codec)
    else:
        raise ValueError(f"unknown transform kind: {inp.kind!r}")

    output_size = os.path.getsize(output_abs) if os.path.exists(output_abs) else 0
    # Derive the output kind from the target extension (thumbnail/image_format/
    # extract_audio change the media kind; everything else preserves source kind).
    out_kind: str = inp.media_ref.kind
    if inp.kind == "thumbnail" or inp.kind == "image_format":
        out_kind = "image"
    elif inp.kind == "extract_audio":
        # AudioRef would be ideal but the existing MediaRef union is
        # image|video; track audio as a video-kind ref pointing at the
        # extracted file so commits/storage treat it consistently.
        out_kind = "video"
    output_ref = MediaRef(
        project_id=inp.media_ref.project_id,
        media_id=f"{inp.media_ref.media_id}@{inp.kind}_{int(time.time())}",
        kind=out_kind,  # type: ignore[arg-type]
        rel_path=output_rel,
    )
    return TransformMediaResult(
        source_media_ref=inp.media_ref,
        output_media_ref=output_ref,
        output_rel_path=output_rel,
        kind=inp.kind,
        output_size_bytes=int(output_size),
    )
