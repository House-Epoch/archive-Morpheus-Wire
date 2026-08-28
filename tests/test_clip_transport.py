"""Morpheus owns clip pricing: Story Atom duration in, billed provider seconds out."""

from __future__ import annotations

import pytest

from pipeline.ensemble.spend import _clip_second_price, finalize_spend_plan
from pipeline.storyatom.packages.clip_transport import (
    billed_clip_seconds,
    plan_provider_windows,
    provider_primary_duration_s,
    provider_request_seconds,
)


def test_billed_seconds_are_authored_duration_not_one_grok_window() -> None:
    assert billed_clip_seconds({"duration_s": 4}) == 4.0
    assert billed_clip_seconds({"duration_s": 14}) == 14.0
    assert billed_clip_seconds({"duration_s": 8, "extension": {"budget_s": 6}}) == 14.0
    assert billed_clip_seconds({"duration_s": 8, "extension": {"duration_s": 6}}) == 14.0
    assert billed_clip_seconds({"duration_s": 8, "extension": {"budget_s": 0, "duration_s": 6}}) == 8.0
    assert billed_clip_seconds({}) == 0.0


def test_provider_windows_split_long_primaries_without_dropping_seconds() -> None:
    assert provider_primary_duration_s(4) == (4, 0)
    assert sum(provider_primary_duration_s(12)) == 12
    assert sum(provider_primary_duration_s(14)) == 14
    assert sum(provider_primary_duration_s(11)) == 11


def test_provider_windows_prefer_speech_then_motion_over_fixed_ten() -> None:
    assert plan_provider_windows(14.0, dialogue=((9.1, 11.0),)) == ((0.0, 9.1), (9.1, 14.0))
    assert plan_provider_windows(14.0, motion=((0.0, 8.5), (8.5, 14.0))) == (
        (0.0, 8.5),
        (8.5, 14.0),
    )
    assert plan_provider_windows(6.0) == ((0.0, 6.0),)
    assert plan_provider_windows(
        6.0,
        dialogue=((4.5, 7.0),),
        allow_dialogue_overflow=True,
    ) == ((0.0, 6.0),)
    assert provider_request_seconds(6.3) == 7


def test_clip_spend_plan_prices_the_seconds_morpheus_will_request() -> None:
    per_second = _clip_second_price()
    assert per_second is not None
    plan = finalize_spend_plan(
        project_id="brandon_test",
        stage="clips",
        authoring_hash="ab" * 32,
        items=("clip:clip_scene_0002_0001", "clip:clip_scene_0001_0001"),
        clip_seconds={
            "clip_scene_0002_0001": 14.0,
            "clip_scene_0001_0001": 4.0,
        },
    )
    assert plan.estimated_max_usd == pytest.approx(per_second * 18.0)
    worst = finalize_spend_plan(
        project_id="brandon_test",
        stage="clips",
        authoring_hash="cd" * 32,
        items=("clip:clip_scene_0002_0001",),
    )
    assert worst.estimated_max_usd == pytest.approx(per_second * 10.0)
    assert plan.estimated_max_usd > worst.estimated_max_usd
