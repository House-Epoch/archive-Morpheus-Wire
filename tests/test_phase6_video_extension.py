from __future__ import annotations

from pathlib import Path

from pipeline.phase6_video_extension import (
    build_transcript_dialogue_extension_plan,
    dialogue_extension_family_count,
    final_dialogue_extension_clip_path,
)
from pipeline.phases.phase_6_video import _build_transcript_dialogue_extension_plan


def test_canonical_extension_plan_accepts_worker_timing_keywords() -> None:
    plan = build_transcript_dialogue_extension_plan(
        dialogue_text="Carmen: one two three four five six",
        fallback_prompt="motion",
        segment_seconds=7.0,
        primary_clip_seconds=6,
    )

    assert plan is not None
    assert plan["extension_segment_duration_sec"] == 7
    assert plan["single_turn_max_duration_sec"] == 31.0


def test_legacy_phase6_context_plan_wrapper_accepts_worker_timing_keywords() -> None:
    # Phase 6 context-level wrapper (moved from legacy_runner to
    # pipeline.phases.phase_6_video per B.2 slice 18 part 2).
    plan = _build_transcript_dialogue_extension_plan(
        dialogue_text="Carmen: one two three four five six",
        fallback_prompt="motion",
        segment_seconds=7.0,
        primary_clip_seconds=6,
    )

    assert plan is not None
    assert plan["extension_segment_duration_sec"] == 7


def test_final_dialogue_extension_clip_path_uses_frame_extended_for_overflow_families() -> None:
    dialogue = "Carmen: " + " ".join(f"word{i}" for i in range(1, 77))
    out_path = Path("video/clips/f_001.mp4")
    plan = {
        "dialogue_text": dialogue,
        "extension_count": 5,
        "extension_dialogue_chunk_word_count": 15,
        "extension_segment_duration_sec": 7,
    }

    assert final_dialogue_extension_clip_path(
        out_path,
        plan,
        primary_clip_seconds=6,
    ) == Path("video/clips/f_001_frame_extended.mp4")


def test_dialogue_extension_family_count_honors_single_turn_cap_override() -> None:
    dialogue = "Carmen: " + " ".join(f"word{i}" for i in range(1, 77))
    plan = {
        "dialogue_text": dialogue,
        "extension_count": 5,
        "extension_dialogue_chunk_word_count": 15,
        "extension_segment_duration_sec": 7,
        "single_turn_max_duration_sec": 100,
    }

    assert dialogue_extension_family_count(plan, primary_clip_seconds=6) == 1
    assert final_dialogue_extension_clip_path(
        Path("video/clips/f_001.mp4"),
        plan,
        primary_clip_seconds=6,
    ) == Path("video/clips/f_001_extended.mp4")
