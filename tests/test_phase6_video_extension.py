from __future__ import annotations

from pathlib import Path

from pipeline.phase6_video_extension import (
    build_transcript_dialogue_extension_plan,
    dialogue_extension_family_count,
    dialogue_family_chunk_capacity,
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


def test_dialogue_family_chunk_capacity_is_shared_between_worklist_and_worker() -> None:
    """O18: one source of truth for family capacity, identical defaults."""
    from pipeline import phase6_video_generation_worker

    # The worker module must use the canonical helper (not a parallel copy).
    assert (
        phase6_video_generation_worker.phase6_video_extension.dialogue_family_chunk_capacity
        is dialogue_family_chunk_capacity
    )

    # Defaulted inputs normalize identically regardless of caller.
    assert dialogue_family_chunk_capacity(
        primary_clip_seconds=None, segment_seconds=None
    ) == dialogue_family_chunk_capacity(primary_clip_seconds=0.0, segment_seconds=0.0)
    assert dialogue_family_chunk_capacity(
        primary_clip_seconds="bad", segment_seconds="bad"
    ) == dialogue_family_chunk_capacity(primary_clip_seconds=10.0, segment_seconds=7.0)
    # 31s cap, 6s primary, 7s segments -> 3 extensions + the primary chunk.
    assert dialogue_family_chunk_capacity(primary_clip_seconds=6, segment_seconds=7) == 4
    # Plan-level single-turn override flows through.
    assert dialogue_family_chunk_capacity(
        primary_clip_seconds=6, segment_seconds=7, max_total_seconds=100
    ) == 14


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
