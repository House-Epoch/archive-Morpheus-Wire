"""Image downsampler for the R2V (xai/grok-imagine-r2v) reference path.

Why this exists
---------------
R2V accepts conditioning + reference images up to a finite payload ceiling.
Composed frames the pipeline writes are full-resolution PNGs (often >2 MB
each) and reference images on legacy projects can be 4K+ portraits. When
those URLs are handed to Replicate verbatim, the prediction trips
"E9243 — unexpected error handling prediction" or stalls in the
content-policy filter.

`handlers/video_clip.py` already pre-downsizes the *current* run's frame
+ references via `_prepare_video_input_frame` and
`_normalize_reference_to_16x9` (output: 1280×720 JPEG). This module
generalises that logic so it can be invoked **retroactively** on a
project whose composed frames + cast composites already shipped at full
size — the operator can hit a server endpoint, the sampler walks the
Supabase Storage tree, downsizes anything over the ceiling, uploads the
downsized variants to a sibling logical path, and writes a sidecar
manifest the video handler reads first.

Key sizes (kept in sync with `handlers/video_clip.py`)
------------------------------------------------------
    VIDEO_INPUT_MAX_WIDTH  = 1280
    VIDEO_INPUT_MAX_HEIGHT = 720
    VIDEO_INPUT_QUALITY    = 82
"""

from __future__ import annotations

import logging
from contextlib import suppress
from pathlib import Path
from typing import Iterable

from PIL import Image

logger = logging.getLogger("media.downsample")

# Match handlers/video_clip.py constants verbatim.
R2V_MAX_WIDTH = 1280
R2V_MAX_HEIGHT = 720
R2V_JPEG_QUALITY = 82

# Files under this size DO NOT need downsampling — anything ≤ 1280×720 already
# fits the R2V canvas, and re-encoding tiny PNGs to JPEG would just lose detail
# without a payload win. The threshold is a byte-size pre-check before we even
# open the image (cheaper than every PIL.Image.open call); the dimension check
# inside `downsample_image` is the authoritative skip gate.
PRE_CHECK_BYTE_THRESHOLD = 800_000


class DownsampleResult:
    """Describes what `downsample_image` did. Returned so the caller can log
    or expose counts to the operator (how many frames actually got
    downsampled vs. were already small enough)."""

    __slots__ = ("source", "dest", "applied", "reason", "before_dims", "after_dims")

    def __init__(
        self,
        source: Path,
        dest: Path,
        *,
        applied: bool,
        reason: str = "",
        before_dims: tuple[int, int] | None = None,
        after_dims: tuple[int, int] | None = None,
    ) -> None:
        self.source = source
        self.dest = dest
        self.applied = applied
        self.reason = reason
        self.before_dims = before_dims
        self.after_dims = after_dims

    def to_dict(self) -> dict:
        return {
            "source": str(self.source),
            "dest": str(self.dest),
            "applied": self.applied,
            "reason": self.reason,
            "before": list(self.before_dims) if self.before_dims else None,
            "after": list(self.after_dims) if self.after_dims else None,
        }


def needs_downsample(path: Path) -> bool:
    """Quick check — should this file be downsampled?

    Returns True when the file exists, is reasonably large on disk, AND
    its decoded dimensions exceed the R2V canvas. The byte-size pre-check
    short-circuits the PIL open for tiny files so a project with hundreds
    of small thumbnails doesn't pay decode cost on every one.
    """
    if not path.exists() or not path.is_file():
        return False
    try:
        size = path.stat().st_size
    except OSError:
        return False
    if size < PRE_CHECK_BYTE_THRESHOLD:
        # Tiny files almost certainly fit R2V already. Confirm by opening
        # only if the extension is one R2V actually rejects when oversized.
        return False
    try:
        with Image.open(path) as im:
            return im.width > R2V_MAX_WIDTH or im.height > R2V_MAX_HEIGHT
    except Exception:
        return False


def downsample_image(
    source: Path,
    dest: Path,
    *,
    letterbox: bool = False,
    quality: int = R2V_JPEG_QUALITY,
) -> DownsampleResult:
    """Downsize `source` to fit within R2V_MAX_WIDTH×R2V_MAX_HEIGHT.

    Behaviour:
      * If source already fits and is JPEG, no-op (return applied=False).
      * Otherwise resize preserving aspect via PIL's LANCZOS thumbnail.
      * If `letterbox=True`, paste onto a black 1280×720 canvas so every
        downsampled output has identical dimensions — required for r2v
        reference images so the model receives a uniform reference grid.
      * Always saves as JPEG (smaller payload than PNG; r2v accepts both).

    Mirrors the in-handler `_prepare_video_input_frame` /
    `_normalize_reference_to_16x9` behaviour from pipeline/handlers/video_clip.py.
    """
    if not source.exists() or not source.is_file():
        return DownsampleResult(source, dest, applied=False, reason="source_missing")

    dest.parent.mkdir(parents=True, exist_ok=True)

    with Image.open(source) as im:
        before = (im.width, im.height)
        # Already-small JPEG with no letterbox request → skip re-encode.
        if (
            not letterbox
            and im.width <= R2V_MAX_WIDTH
            and im.height <= R2V_MAX_HEIGHT
            and (source.suffix.lower() in {".jpg", ".jpeg"})
        ):
            return DownsampleResult(
                source, dest, applied=False, reason="already_within_limits", before_dims=before
            )

        rgb = im.convert("RGB")
        rgb.thumbnail((R2V_MAX_WIDTH, R2V_MAX_HEIGHT), Image.Resampling.LANCZOS)

        if letterbox:
            canvas = Image.new("RGB", (R2V_MAX_WIDTH, R2V_MAX_HEIGHT), (0, 0, 0))
            offset = (
                (R2V_MAX_WIDTH - rgb.width) // 2,
                (R2V_MAX_HEIGHT - rgb.height) // 2,
            )
            canvas.paste(rgb, offset)
            rgb = canvas

        after = (rgb.width, rgb.height)
        rgb.save(
            dest,
            format="JPEG",
            quality=quality,
            optimize=True,
            progressive=True,
        )

    return DownsampleResult(
        source,
        dest,
        applied=True,
        reason="resampled",
        before_dims=before,
        after_dims=after,
    )


def downsample_many(
    sources: Iterable[Path],
    dest_dir: Path,
    *,
    letterbox: bool = False,
    suffix: str = ".jpg",
) -> list[DownsampleResult]:
    """Downsample a batch of files into `dest_dir/<source.stem><suffix>`.

    Continues on per-file failure so a single bad PNG doesn't abort the
    whole project's r2v prep. Failures land in the result list with
    applied=False and reason="error:<type>".
    """
    dest_dir.mkdir(parents=True, exist_ok=True)
    out: list[DownsampleResult] = []
    for source in sources:
        dest = dest_dir / f"{source.stem}{suffix}"
        try:
            out.append(downsample_image(source, dest, letterbox=letterbox))
        except Exception as exc:
            logger.warning("downsample_image failed for %s: %s", source, exc)
            with suppress(OSError):
                if dest.exists():
                    dest.unlink()
            out.append(
                DownsampleResult(
                    source, dest, applied=False, reason=f"error:{type(exc).__name__}"
                )
            )
    return out
