"""A spoken line that runs past the provider window is started, not dropped.

Acting may deliberately carry a line beyond the planner's primary cut
(``allow_dialogue_overflow``). The window formatter used to skip any spoken
row that crossed the window end, so the provider never heard the line at all
and only the bounded Whisper repair loop could add it back. The row is now
clamped to the window so the provider starts it; a row that began in an
earlier window is still left to the completion path.
"""

from __future__ import annotations

from pipeline.storyatom.packages.clip_runtime import format_v2_provider_prose


def _rows() -> list[dict]:
    return [
        {"dialogue_id": "spk_a", "speaker_id": "cast_mara", "text": "The fog is why I brought the lantern.", "start_s": 0.5, "end_s": 3.0},
        {"dialogue_id": "spk_b", "speaker_id": "cast_teo", "text": "Not in this fog.", "start_s": 4.0, "end_s": 7.5},
    ]


def test_a_line_crossing_the_window_end_is_started_inside_it() -> None:
    prose = format_v2_provider_prose(
        direction="Teo turns toward the water.",
        motion_timeline=None,
        motion_label="motion.timeline",
        acting_rows=_rows(),
        window_start=0.0,
        window_end=6.0,
        include_spoken=True,
    )
    assert "brought the lantern" in prose
    assert "Not in this fog" in prose
    # clamped to the window, never past it
    assert "4.00–6.00s" in prose or "4.00-6.00s" in prose


def test_a_line_begun_in_an_earlier_window_is_left_to_the_completion_path() -> None:
    prose = format_v2_provider_prose(
        direction="Teo turns toward the water.",
        motion_timeline=None,
        motion_label="motion.timeline",
        acting_rows=_rows(),
        window_start=6.0,
        window_end=10.0,
        include_spoken=True,
    )
    assert "Not in this fog" not in prose
    assert "brought the lantern" not in prose
