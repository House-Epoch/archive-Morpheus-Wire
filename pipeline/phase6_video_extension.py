"""Canonical Phase 6 video-extension behavior.

This module is the single pipeline-facing boundary for video extension.  Low
level provider calls still live in the sidecar and stitching adapters; callers
that need Phase 6 extension behavior should route through this facade.
"""

from __future__ import annotations

import math
import subprocess
from pathlib import Path
from typing import Any

from pipeline import phase6_dialogue_extension
from pipeline import phase6_video_stitching
from pipeline import whisper_check


DialogueExtensionContext = phase6_dialogue_extension.DialogueExtensionContext
VideoStitchingContext = phase6_video_stitching.VideoStitchingContext


def build_transcript_dialogue_extension_plan(
    *,
    dialogue_text: str,
    fallback_prompt: str,
    max_iterations: int | None = None,
    segment_seconds: float | None = None,
    duration: float | None = None,
    primary_clip_seconds: float | None = None,
    max_total_seconds: float | None = None,
) -> dict[str, Any] | None:
    """Build the canonical transcript-verified dialogue extension plan."""
    return whisper_check.build_transcript_dialogue_extension_plan(
        dialogue_text=dialogue_text,
        fallback_prompt=fallback_prompt,
        max_iterations=max_iterations,
        segment_seconds=segment_seconds,
        duration=duration,
        primary_clip_seconds=primary_clip_seconds,
        max_total_seconds=max_total_seconds,
    )


def first_dialogue_extension_plan(prompt_state: dict[str, Any]) -> dict[str, Any] | None:
    """Return the first active dialogue extension plan from a video prompt state."""
    return phase6_dialogue_extension.first_dialogue_extension_plan(prompt_state)


def dialogue_family_chunk_capacity(
    *,
    primary_clip_seconds: Any = None,
    segment_seconds: Any = None,
    max_total_seconds: Any = None,
) -> int:
    """Return how many dialogue chunks fit in one capped clip family.

    Single source of truth shared by the worklist's expected-filename
    prediction and the generation worker's family planning (O18) -- both must
    normalize defaults identically or predicted final clip paths desync from
    actual outputs.
    """
    try:
        primary = float(primary_clip_seconds) if primary_clip_seconds is not None else 0.0
    except (TypeError, ValueError):
        primary = 0.0
    try:
        segment = float(segment_seconds) if segment_seconds is not None else 0.0
    except (TypeError, ValueError):
        segment = 0.0
    if primary <= 0:
        primary = 10.0
    if segment <= 0:
        segment = whisper_check.VIDEO_EXTENSION_SEGMENT_SECONDS
    extension_cap = whisper_check.dialogue_single_turn_extension_segment_cap(
        primary_clip_seconds=primary,
        segment_seconds=segment,
        max_total_seconds=max_total_seconds,
    )
    return max(1, extension_cap + 1)


def dialogue_extension_family_count(
    extension_plan: dict[str, Any],
    *,
    dialogue_text: str = "",
    primary_clip_seconds: float | None = None,
    segment_seconds: float | None = None,
) -> int:
    """Return how many capped dialogue clip families the plan will produce."""
    full_dialogue = str(extension_plan.get("dialogue_text") or dialogue_text or "")
    clean_dialogue = whisper_check.clean_dialogue_for_tracking(full_dialogue)
    if not clean_dialogue:
        return 1
    try:
        chunk_word_count = int(
            extension_plan.get("extension_dialogue_chunk_word_count")
            or whisper_check.VIDEO_EXTENSION_DIALOGUE_CHUNK_WORDS
        )
    except (TypeError, ValueError):
        chunk_word_count = whisper_check.VIDEO_EXTENSION_DIALOGUE_CHUNK_WORDS
    total_chunk_count = whisper_check.dialogue_chunk_count(
        clean_dialogue,
        chunk_word_count=max(1, chunk_word_count),
    )
    if total_chunk_count <= 0:
        return 1
    try:
        primary = (
            float(primary_clip_seconds)
            if primary_clip_seconds is not None
            else float(extension_plan.get("primary_clip_duration_sec") or 0.0)
        )
    except (TypeError, ValueError):
        primary = 0.0
    try:
        segment = (
            float(segment_seconds)
            if segment_seconds is not None
            else float(extension_plan.get("extension_segment_duration_sec") or 0.0)
        )
    except (TypeError, ValueError):
        segment = 0.0
    family_chunk_capacity = dialogue_family_chunk_capacity(
        primary_clip_seconds=primary,
        segment_seconds=segment,
        max_total_seconds=extension_plan.get("single_turn_max_duration_sec"),
    )
    return max(1, math.ceil(total_chunk_count / family_chunk_capacity))


def final_dialogue_extension_clip_path(
    out_path: Path,
    extension_plan: dict[str, Any] | None,
    *,
    dialogue_text: str = "",
    primary_clip_seconds: float | None = None,
    segment_seconds: float | None = None,
) -> Path | None:
    """Return the final clip path expected for an extension plan."""
    if not extension_plan:
        return None
    family_count = dialogue_extension_family_count(
        extension_plan,
        dialogue_text=dialogue_text,
        primary_clip_seconds=primary_clip_seconds,
        segment_seconds=segment_seconds,
    )
    if family_count > 1:
        return out_path.with_name(f"{out_path.stem}_frame_extended{out_path.suffix}")
    return out_path.with_name(f"{out_path.stem}_extended{out_path.suffix}")


def verify_and_extend_dialogue_clip(
    frame_id: str,
    source_video_path: Path,
    extension_plan: dict[str, Any],
    *,
    context: DialogueExtensionContext,
    fallback_prompt: str,
    original_dialogue_text: str,
    duration: int,
    out_path: Path,
    max_segments_cap: int,
    dry_run: bool,
) -> subprocess.CompletedProcess | None:
    """Verify spoken dialogue with transcript tracking and extend if needed."""
    return phase6_dialogue_extension.extend_dialogue_clip_from_remaining_text(
        frame_id,
        source_video_path,
        extension_plan,
        context=context,
        fallback_prompt=fallback_prompt,
        original_dialogue_text=original_dialogue_text,
        duration=duration,
        out_path=out_path,
        max_segments_cap=max_segments_cap,
        dry_run=dry_run,
    )


def extend_clip_from_tail(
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
    """Extend from the current clip tail and stitch only the continuation."""
    return phase6_video_stitching.extend_video_clip_from_tail(
        frame_id,
        source_video_path,
        prompt,
        duration,
        out_path,
        context=context,
        tail_seconds=tail_seconds,
        dry_run=dry_run,
    )


__all__ = [
    "DialogueExtensionContext",
    "VideoStitchingContext",
    "build_transcript_dialogue_extension_plan",
    "dialogue_extension_family_count",
    "dialogue_family_chunk_capacity",
    "extend_clip_from_tail",
    "final_dialogue_extension_clip_path",
    "first_dialogue_extension_plan",
    "verify_and_extend_dialogue_clip",
]
