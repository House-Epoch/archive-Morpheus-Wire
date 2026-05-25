"""transition_clips skill — render an ffmpeg xfade preview between two clips.

v1 scope: produces a standalone transition preview clip at
``video/transitions/{left}_to_{right}_<ts>.mp4`` containing the full
crossfaded join of the two source clips (using ffmpeg's xfade filter).
The original left and right clips are not touched — the caller can
preview the join and decide whether to integrate it into the timeline
manifest in a follow-up slice.

Why standalone: integrating a transition into the timeline-manifest
slot structure (split the xfade into per-clip tails / heads) requires
manifest-write plumbing we haven't built yet. Producing the preview
file is a real, useful output without touching shared state — matches
the surface-level / additive principle.
"""

from __future__ import annotations

import logging
import os
import time
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from media.ffmpeg_runner import run_ffmpeg, run_ffprobe
from pipeline.agent.skills.media_tools._schema import MediaRef


logger = logging.getLogger("agent.skills.media_tools.transition_clips")


TransitionKind = Literal[
    "fade",
    "fadeblack",
    "fadewhite",
    "dissolve",
    "circleopen",
    "circleclose",
    "wipeleft",
    "wiperight",
]


class TransitionClipsInput(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    left_clip: MediaRef
    right_clip: MediaRef
    kind: TransitionKind = "fade"
    duration_ms: int = Field(default=500, ge=100, le=2000)
    output_rel_path: str | None = None


class TransitionClipsResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    output_rel_path: str
    output_duration_seconds: float
    left_duration_seconds: float
    right_duration_seconds: float
    transition_kind: TransitionKind
    transition_duration_seconds: float


def _probe_duration(abs_path: str) -> float:
    result = run_ffprobe(
        [
            "-v", "error",
            "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1",
            abs_path,
        ],
        step_label="transition_clips_probe",
    )
    if result.returncode != 0:
        raise RuntimeError(f"ffprobe failed: {result.stderr.strip()}")
    text = (result.stdout or "").strip()
    if not text:
        raise RuntimeError(f"ffprobe returned empty duration for {abs_path}")
    return float(text)


def run_transition_clips(
    *,
    inp: TransitionClipsInput,
    project_dir: Path,
) -> TransitionClipsResult:
    if inp.left_clip.kind != "video" or inp.right_clip.kind != "video":
        raise ValueError("transition_clips requires both MediaRefs of kind=video")
    project_dir_str = str(project_dir)
    left_abs = os.path.join(project_dir_str, inp.left_clip.rel_path)
    right_abs = os.path.join(project_dir_str, inp.right_clip.rel_path)
    for p in (left_abs, right_abs):
        if not os.path.exists(p):
            raise FileNotFoundError(f"source clip missing: {p}")

    left_dur = _probe_duration(left_abs)
    right_dur = _probe_duration(right_abs)
    t_seconds = inp.duration_ms / 1000.0
    if t_seconds >= min(left_dur, right_dur):
        raise ValueError(
            f"transition duration {t_seconds}s must be shorter than both clips "
            f"(left={left_dur:.2f}s, right={right_dur:.2f}s)"
        )

    left_id = inp.left_clip.media_id.removeprefix("frame:")
    right_id = inp.right_clip.media_id.removeprefix("frame:")
    ts = time.strftime("%Y%m%d%H%M%S")
    output_rel = (
        inp.output_rel_path
        or f"video/transitions/{left_id}_to_{right_id}_{inp.kind}_{ts}.mp4"
    )
    output_abs = os.path.join(project_dir_str, output_rel)
    os.makedirs(os.path.dirname(output_abs), exist_ok=True)

    # xfade starts at (left_dur - T) in the output timeline so the left
    # clip plays fully until T seconds before its end, then crossfades
    # into the right clip's opening T seconds.
    offset = left_dur - t_seconds
    filter_complex = (
        f"[0:v][1:v]xfade=transition={inp.kind}:duration={t_seconds:.3f}:offset={offset:.3f}"
    )
    args: list[str] = [
        "-y",
        "-i", left_abs,
        "-i", right_abs,
        "-filter_complex", filter_complex,
        # Strip audio for v1 — composing audio tracks across a crossfade
        # adds complexity we don't need for the preview.
        "-an",
        output_abs,
    ]
    result = run_ffmpeg(args, step_label="transition_clips_render")
    if result.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {(result.stderr or '').strip()[:500]}")

    output_duration = left_dur + right_dur - t_seconds
    logger.info(
        "transition_clips: rendered %s (%.2fs total, %s transition %dms)",
        output_rel,
        output_duration,
        inp.kind,
        inp.duration_ms,
    )
    return TransitionClipsResult(
        output_rel_path=output_rel,
        output_duration_seconds=output_duration,
        left_duration_seconds=left_dur,
        right_duration_seconds=right_dur,
        transition_kind=inp.kind,
        transition_duration_seconds=t_seconds,
    )
