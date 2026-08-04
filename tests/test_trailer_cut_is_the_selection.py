"""Story Atom's `cut` is the trailer's selection; the wire must not re-cut it.

A trailer's editorial pass happens at stage 3: Story Atom's `cut` phase selects
shots across the finished graph and orders them for effect, and what it writes
IS the set of scenes and beats the trailer is made of.

The wire kept its own phase-5 `trailer_cut` agent from the era when the wire
authored the story itself. Running it afterwards cut the piece twice — and
`_validate_trailer_cut_output` requires exactly one hook, one escalation and one
button, so every trailer rendered exactly three clips no matter how long the cut
was. Live 2026-08-04: 12 beats and 19 frames produced 3 videos.
"""
from __future__ import annotations

from typing import Any

import pytest

from pipeline.ensemble.runner import EnsemblePipeline
from pipeline.project_runtime_config import STORY_ENGINE_ENSEMBLE, STORY_ENGINE_STORYATOM


class _Beat:
    def __init__(self, beat_id: str, ordinal: int) -> None:
        self.beat_id = beat_id
        self.ordinal = ordinal
        self.scene_id = "scene_1"


class _Graph:
    """Only what the selection reads."""

    def __init__(self, beat_ids: list[str]) -> None:
        self.beats = [_Beat(beat_id, index + 1) for index, beat_id in enumerate(beat_ids)]
        self.scenes: list[Any] = []


def _pipeline(engine: str, monkeypatch) -> EnsemblePipeline:
    instance = EnsemblePipeline.__new__(EnsemblePipeline)
    monkeypatch.setattr(EnsemblePipeline, "_story_engine", lambda _self: engine)
    return instance


def test_story_atom_cut_supplies_every_beat_it_authored(monkeypatch) -> None:
    graph = _Graph(["beat_1", "beat_2", "beat_3", "beat_4", "beat_5"])
    pipeline = _pipeline(STORY_ENGINE_STORYATOM, monkeypatch)

    def _must_not_run(*_args: Any, **_kwargs: Any) -> tuple[str, ...]:
        raise AssertionError("the wire must not re-cut a Story Atom trailer")

    monkeypatch.setattr(EnsemblePipeline, "_phase5_trailer_pass", _must_not_run)

    authoring: dict[str, Any] = {}
    selected = pipeline._trailer_selected_beats(graph, authoring)

    assert selected == ("beat_1", "beat_2", "beat_3", "beat_4", "beat_5")
    # Not capped at the old three-slot shape.
    assert len(selected) == len(graph.beats)


def test_no_trailer_key_is_written_so_readers_fall_back_to_every_beat(monkeypatch) -> None:
    # Both readers of reports/scope_authoring.json treat an absent selection as
    # "no narrowing applies". Writing a partial one would re-introduce the cap.
    graph = _Graph(["beat_1", "beat_2"])
    pipeline = _pipeline(STORY_ENGINE_STORYATOM, monkeypatch)
    authoring: dict[str, Any] = {}

    pipeline._trailer_selected_beats(graph, authoring)

    assert "trailer" not in authoring


def test_the_retained_ensemble_lane_still_cuts_its_own_trailer(monkeypatch) -> None:
    # When the wire authored the story, its trailer_cut is still the selection.
    graph = _Graph(["beat_1", "beat_2", "beat_3"])
    pipeline = _pipeline(STORY_ENGINE_ENSEMBLE, monkeypatch)
    called: list[str] = []

    def _pass(_self: Any, _graph: Any, authoring: dict[str, Any]) -> tuple[str, ...]:
        called.append("ran")
        authoring["trailer"] = {"slots": [{"beat": "beat_2"}]}
        return ("beat_2",)

    monkeypatch.setattr(EnsemblePipeline, "_phase5_trailer_pass", _pass)

    authoring: dict[str, Any] = {}
    selected = pipeline._trailer_selected_beats(graph, authoring)

    assert called == ["ran"]
    assert selected == ("beat_2",)
    assert authoring["trailer"]["slots"] == [{"beat": "beat_2"}]


@pytest.mark.parametrize("count", [1, 3, 12, 40])
def test_the_selection_scales_with_the_cut_rather_than_a_fixed_three(
    monkeypatch, count: int
) -> None:
    graph = _Graph([f"beat_{index}" for index in range(1, count + 1)])
    pipeline = _pipeline(STORY_ENGINE_STORYATOM, monkeypatch)
    assert len(pipeline._trailer_selected_beats(graph, {})) == count
