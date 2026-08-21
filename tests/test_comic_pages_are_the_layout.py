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

import json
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


def _pipeline(engine: str, monkeypatch, tmp_path, *, primary: str = "comic") -> EnsemblePipeline:
    """A pipeline whose vendor phase plan follows `primary`, as the adapter does.

    ``project_scope`` reads the PRIMARY ``projectScope`` only, so `primary` is
    what decides whether Story Atom ever ran the `pages` phase for this project.
    """
    (tmp_path / "source_files").mkdir(parents=True, exist_ok=True)
    (tmp_path / "source_files" / "onboarding_config.json").write_text(
        json.dumps({"projectScope": primary, "projectScopes": [primary, "comic"]}),
        encoding="utf-8",
    )
    instance = EnsemblePipeline.__new__(EnsemblePipeline)
    instance.project_dir = tmp_path
    monkeypatch.setattr(EnsemblePipeline, "_story_engine", lambda _self: engine)
    return instance


def test_story_atom_pages_are_used_as_authored(monkeypatch, tmp_path) -> None:
    graph = _Graph([_page(number) for number in range(1, 31)])
    pipeline = _pipeline(STORY_ENGINE_STORYATOM, monkeypatch, tmp_path)

    def _must_not_run(*_args: Any, **_kwargs: Any) -> tuple[PageNode, ...]:
        raise AssertionError("the wire must not re-lay out a Story Atom comic")

    monkeypatch.setattr(EnsemblePipeline, "_phase5_comic_pass", _must_not_run)

    pages = pipeline._comic_page_layout(graph, {})

    assert [page.page_id for page in pages] == [f"page_{n:03d}" for n in range(1, 31)]
    # Every authored page survives: the issue is what the vendor laid out, not
    # a re-derivation of it.
    assert len(pages) == len(graph.pages)


def test_the_panels_the_vendor_wired_are_not_rebuilt(monkeypatch, tmp_path) -> None:
    # The failure was a page whose frames did not match its beats. Passing the
    # authored pages straight through makes that class of mismatch impossible:
    # the frame_ids ARE the ones translate wired onto the page.
    graph = _Graph([_page(1)])
    pipeline = _pipeline(STORY_ENGINE_STORYATOM, monkeypatch, tmp_path)
    monkeypatch.setattr(
        EnsemblePipeline,
        "_phase5_comic_pass",
        lambda *_a, **_k: pytest.fail("must not re-author"),
    )

    pages = pipeline._comic_page_layout(graph, {})

    assert pages[0].frame_ids == graph.pages[0].frame_ids
    assert pages[0].beat_ids == graph.pages[0].beat_ids


def test_no_comic_key_is_written(monkeypatch, tmp_path) -> None:
    # Matches the trailer: nothing reads reports/scope_authoring.json's comic
    # key, and writing a partial record invites a reader to trust it later.
    graph = _Graph([_page(1), _page(2)])
    pipeline = _pipeline(STORY_ENGINE_STORYATOM, monkeypatch, tmp_path)
    authoring: dict[str, Any] = {}

    pipeline._comic_page_layout(graph, authoring)

    assert "comic" not in authoring


def test_the_retained_ensemble_lane_still_lays_out_its_own_issue(monkeypatch, tmp_path) -> None:
    # When the wire authored the story, page_batch is still the layout.
    graph = _Graph([])
    pipeline = _pipeline(STORY_ENGINE_ENSEMBLE, monkeypatch, tmp_path)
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
def test_the_issue_is_as_long_as_the_vendor_laid_it_out(monkeypatch, tmp_path, count: int) -> None:
    graph = _Graph([_page(number) for number in range(1, count + 1)])
    pipeline = _pipeline(STORY_ENGINE_STORYATOM, monkeypatch, tmp_path)
    assert len(pipeline._comic_page_layout(graph, {})) == count


# ── multi-scope: the vendor did NOT lay this one out ───────────────────────


@pytest.mark.parametrize("primary", ["film", "short_story", "trailer"])
def test_a_comic_the_vendor_never_paginated_is_still_laid_out_here(
    monkeypatch, tmp_path, primary: str
) -> None:
    """The engine alone is not the question.

    Story Atom picks its phase plan from the PRIMARY projectScope, so a
    film+comic mix runs the film plan and never runs `pages`. Its graph carries
    no vendor layout — short-circuiting on the engine would have handed the
    comic render an empty issue, losing the deliverable outright.
    """
    graph = _Graph([])  # no vendor pages: the film plan authored beats/frames
    pipeline = _pipeline(STORY_ENGINE_STORYATOM, monkeypatch, tmp_path, primary=primary)
    called: list[str] = []

    def _pass(_self: Any, _graph: Any, authoring: dict[str, Any]) -> tuple[PageNode, ...]:
        called.append("ran")
        return (_page(1),)

    monkeypatch.setattr(EnsemblePipeline, "_phase5_comic_pass", _pass)

    pages = pipeline._comic_page_layout(graph, {})

    assert called == ["ran"], f"{primary}+comic must still get a wire layout"
    assert [page.page_id for page in pages] == ["page_001"]


def test_the_helper_tracks_the_vendor_phase_plan(tmp_path) -> None:
    # Asserted against the adapter rather than restated, so the two cannot
    # drift: whether `pages` is in the stage-3 plan IS the question.
    from pipeline.storyatom.adapter import stage_phases, storyatom_authors_pages

    for primary, expected in (("comic", True), ("film", False), ("trailer", False)):
        (tmp_path / "source_files").mkdir(parents=True, exist_ok=True)
        (tmp_path / "source_files" / "onboarding_config.json").write_text(
            json.dumps({"projectScope": primary, "projectScopes": [primary, "comic"]}),
            encoding="utf-8",
        )
        assert storyatom_authors_pages(tmp_path) is expected, primary
    # Comic stage 3 runs wave 4 (page) + wave 5 (panel).
    assert "4" in stage_phases("comic")[1]
    assert "5" in stage_phases("comic")[1]
    # A film's stage 3 is now the same shape: wave 4 cuts the scenes and wave 5
    # fills them with beats. The cut left the outline so the operator approves
    # the story before anything is cut from it; what a comic and a film argue
    # about is only which container the wave 4 agent mints.
    assert stage_phases("feature-length")[1] == ("4", "5")
