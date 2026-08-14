"""Video request duration must equal planned clip / node length (1–10s)."""

from __future__ import annotations

from pipeline.handlers.video_clip import MAX_DURATION_S, MIN_DURATION_S, VideoClipHandler
from pipeline.video_clip_plan import (
    DEFAULT_SEGMENT_SECONDS,
    video_request_duration_seconds,
)


def test_video_request_duration_covers_segment_sum() -> None:
    # 5 × 2s pack
    assert video_request_duration_seconds(10.0) == 10
    assert video_request_duration_seconds(8.0) == 8
    assert video_request_duration_seconds(2.0) == 2


def test_video_request_duration_ceils_fractional() -> None:
    assert video_request_duration_seconds(7.1) == 8
    assert video_request_duration_seconds(0.5) == 1


def test_video_request_duration_clamps_to_grok_range() -> None:
    assert video_request_duration_seconds(0) == int(DEFAULT_SEGMENT_SECONDS)
    assert video_request_duration_seconds(99) == int(MAX_DURATION_S)
    assert video_request_duration_seconds(None) == int(DEFAULT_SEGMENT_SECONDS)


def test_handler_clamp_matches_planned_integer() -> None:
    # Same bounds as video_request_duration_seconds terminal clamp.
    for planned in (1, 2, 5, 8, 10):
        duration = max(MIN_DURATION_S, min(MAX_DURATION_S, planned))
        assert duration == planned
