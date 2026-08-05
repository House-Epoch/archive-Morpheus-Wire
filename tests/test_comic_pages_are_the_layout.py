"""Story Atom's `pages` IS the comic's layout; the wire must not re-lay it out.

A comic's layout pass happens at stage 3, and deliberately as ONE pass: panel
count, panel size and the page turn are a single decision taken over the whole
issue, because deciding them per unit produced an issue that was 49% undrawable
(vendor ``pipeline.phase_pages``). What it writes IS the set of scenes, beats
and frames the comic is made of.

The wire kept its own phase-5 `page_batch` agent from the era when the wire
authored the story itself. Running it afterwards lays the issue out twice —
re-deriving pages scene by scene from a graph that already has them — and its
own validator then rejects the result. Live 2026-08-05, `Interknotted ep 1`:

    ValueError: page page_scene_003_2 frame frame_beat_scene_003_01_... is not
    attached to one of its beats

after three repair attempts, which failed the whole video_generation job. The
page ids are the tell: the graph carried page_001..page_030 from the vendor, and
nothing on it was ever named page_scene_003_2.

Exactly the trailer defect in tests/test_trailer_cut_is_the_selection.py, one
scope over.
"""
from __future__ import annotations

from typing import Any

import pytest

from pipeline.ensemble.runner import EnsemblePipeline
from pipeline.graph.v5.models import PageNode
from pipeline.project_runtime_config import STORY_ENGINE_ENSEMBLE, STORY_ENGINE_STORYATOM


def _page(number: int, *, scene_id: str = "scene_001") -> PageNode:
    """A vendor-authored page: panels wired, dialogue carried by the beats."""
    return PageNode(
        page_id=f"page_{number:03d}",
        scene_id=scene_id,
        number=number,
        beat_ids=[f"beat_{scene_id}_01"],
        frame_ids=[f"frame_{scene_id}_{number:02d}_01"],
    )


class _Graph:
    """Only what the layout reads."""

    def __init__(self, pages: list[PageNode]) -> None:
        self.pages = pages
        self.scenes: list[Any] = []


def _pipeline(engine: str, monkeypatch) -> EnsemblePipeline:
    instance = EnsemblePipeline.__new__(EnsemblePipeline)
    monkeypatch.setattr(EnsemblePipeline, "_story_engine", lambda _self: engine)
    return instance


def test_story_atom_pages_are_used_as_authored(monkeypatch) -> None:
    graph = _Graph([_page(number) for number in range(1, 31)])
    pipeline = _pipeline(STORY_ENGINE_STORYATOM, monkeypatch)

    def _must_not_run(*_args: Any, **_kwargs: Any) -> tuple[PageNode, ...]:
        raise AssertionError("the wire must not re-lay out a Story Atom comic")

    monkeypatch.setattr(EnsemblePipeline, "_phase5_comic_pass", _must_not_run)

    pages = pipeline._comic_page_layout(graph, {})

    assert [page.page_id for page in pages] == [f"page_{n:03d}" for n in range(1, 31)]
    # Every authored page survives: the issue is what the vendor laid out, not
    # a re-derivation of it.
    assert len(pages) == len(graph.pages)


def test_the_panels_the_vendor_wired_are_not_rebuilt(monkeypatch) -> None:
    # The failure was a page whose frames did not match its beats. Passing the
    # authored pages straight through makes that class of mismatch impossible:
    # the frame_ids ARE the ones translate wired onto the page.
    graph = _Graph([_page(1)])
    pipeline = _pipeline(STORY_ENGINE_STORYATOM, monkeypatch)
    monkeypatch.setattr(
        EnsemblePipeline,
        "_phase5_comic_pass",
        lambda *_a, **_k: pytest.fail("must not re-author"),
    )

    pages = pipeline._comic_page_layout(graph, {})

    assert pages[0].frame_ids == graph.pages[0].frame_ids
    assert pages[0].beat_ids == graph.pages[0].beat_ids


def test_no_comic_key_is_written(monkeypatch) -> None:
    # Matches the trailer: nothing reads reports/scope_authoring.json's comic
    # key, and writing a partial record invites a reader to trust it later.
    graph = _Graph([_page(1), _page(2)])
    pipeline = _pipeline(STORY_ENGINE_STORYATOM, monkeypatch)
    authoring: dict[str, Any] = {}

    pipeline._comic_page_layout(graph, authoring)

    assert "comic" not in authoring


def test_the_retained_ensemble_lane_still_lays_out_its_own_issue(monkeypatch) -> None:
    # When the wire authored the story, page_batch is still the layout.
    graph = _Graph([])
    pipeline = _pipeline(STORY_ENGINE_ENSEMBLE, monkeypatch)
    called: list[str] = []

    def _pass(_self: Any, _graph: Any, authoring: dict[str, Any]) -> tuple[PageNode, ...]:
        called.append("ran")
        authoring["comic"] = {"scene_001": {"pages": []}}
        return (_page(1),)

    monkeypatch.setattr(EnsemblePipeline, "_phase5_comic_pass", _pass)

    authoring: dict[str, Any] = {}
    pages = pipeline._comic_page_layout(graph, authoring)

    assert called == ["ran"]
    assert [page.page_id for page in pages] == ["page_001"]
    assert authoring["comic"] == {"scene_001": {"pages": []}}


@pytest.mark.parametrize("count", [1, 5, 30, 60])
def test_the_issue_is_as_long_as_the_vendor_laid_it_out(monkeypatch, count: int) -> None:
    graph = _Graph([_page(number) for number in range(1, count + 1)])
    pipeline = _pipeline(STORY_ENGINE_STORYATOM, monkeypatch)
    assert len(pipeline._comic_page_layout(graph, {})) == count
