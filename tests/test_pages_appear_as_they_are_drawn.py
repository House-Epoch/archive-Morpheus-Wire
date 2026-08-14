"""A comic page reaches the Studio when it is drawn, not when the batch ends.

``render_frames`` publishes each still as it finishes, so the timeline fills in
during the job. ``render_pages`` did not: it stamped every PageNode locally and
called ``_save_graph`` once, after the loop. A 30-page issue therefore showed
"0 of 30 pages drawn" for its entire run -- while the provider was visibly
returning images -- and then filled in all at once at the end.

Nothing was wrong with the client. ComicPageStrip already paints per page off
`media_artifact_id` and `comicStripMeta` already counts drawn ones; there was
simply nothing reaching them until the job finished.

The lane now draws its pages concurrently, which splits that one invariant in
two. A page still publishes the moment it is drawn -- but the publishes no
longer follow the issue's page order, because the pages no longer finish in it.
What must still hold is that they never *overlap*: a publish uploads the whole
graph, so two in the air at once is a last-writer-wins race in which the loser
uploads a graph missing the stamps the winner had already written.
"""
from __future__ import annotations

import asyncio
from pathlib import Path

from PIL import Image

from pipeline.ensemble.media_runtime import EnsembleMediaRuntime
from tests.test_comic_output_forms import (  # reuse the real-handler comic harness
    EXPECTED_PAGE_IDS,
    _StubPipeline,
    _comic_project,
)


class _PageFactory:
    """Handler stub that writes a real image per page, like the provider does.

    ``generate`` suspends, which is what makes the lane's concurrency
    observable at all: a stub that returns without ever awaiting runs each
    page to completion before the next one starts, so a serial lane and a
    concurrent one produce identical traces.
    """

    def __init__(self, tmp_path: Path) -> None:
        self.tmp_path = tmp_path
        self.calls = 0
        self.in_flight = 0
        self.peak_in_flight = 0

    def __call__(self, name: str, **_kwargs):
        from pipeline.handlers.models import FrameOutput

        factory = self

        class _Handler:
            async def __aenter__(self):
                return self

            async def __aexit__(self, *_exc):
                return False

            async def generate(self, inp):
                factory.calls += 1
                factory.in_flight += 1
                factory.peak_in_flight = max(
                    factory.peak_in_flight, factory.in_flight
                )
                try:
                    await asyncio.sleep(0.02)
                    out = (
                        factory.tmp_path / "stub_pages" / f"page_{factory.calls}.png"
                    )
                    out.parent.mkdir(parents=True, exist_ok=True)
                    Image.new("RGB", (32, 56), "white").save(out, format="PNG")
                    return FrameOutput(
                        success=True,
                        frame_id=inp.frame_id,
                        image_path=out,
                        model_used="stub",
                    )
                finally:
                    factory.in_flight -= 1

        return _Handler()


def _runtime(tmp_path: Path, monkeypatch):
    graph = _comic_project(tmp_path)
    factory = _PageFactory(tmp_path)
    runtime = EnsembleMediaRuntime(
        _StubPipeline(tmp_path, graph, {"projectScopes": ["comic"]}),
        handler_factory=factory,
    )
    return runtime, graph, factory


def _record_publishes(monkeypatch, sink) -> None:
    async def _flush(_self, *rels):
        sink(rels)

    monkeypatch.setattr(EnsembleMediaRuntime, "_flush_live_media", _flush)


def test_each_page_is_published_as_it_is_drawn(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_REQUIRE_MEDIA_SPEND_AUTHORIZATION", "0")
    runtime, _graph, _factory = _runtime(tmp_path, monkeypatch)

    published: list[tuple[str, ...]] = []
    _record_publishes(monkeypatch, published.append)

    report = asyncio.run(runtime.render_pages())

    assert report.complete, report.item_errors
    # One publish per drawn page, naming that page's own artifact -- not a
    # single flush at the end. Compared as a set: the pages are drawn
    # concurrently, so they publish in the order they finish.
    assert len(published) == len(EXPECTED_PAGE_IDS)
    assert {rels[0] for rels in published} == {
        f"comic/pages/{page_id}.png" for page_id in EXPECTED_PAGE_IDS
    }


def test_a_page_publishes_before_the_issue_has_finished_drawing(
    tmp_path, monkeypatch
) -> None:
    # Interleaving is the whole point: publishing all of them just before the
    # closing save would satisfy a count check while still showing nothing
    # until the end. Pinned to two slots against three pages so there is a
    # page still waiting to be drawn when the first two publish -- at a limit
    # wider than the issue every page is in flight at once and the question
    # cannot be asked.
    monkeypatch.setenv("MORPHEUSWIRE_REQUIRE_MEDIA_SPEND_AUTHORIZATION", "0")
    monkeypatch.setenv("MORPHEUSWIRE_PAGE_CONCURRENCY", "2")
    assert len(EXPECTED_PAGE_IDS) > 2
    runtime, _graph, _factory = _runtime(tmp_path, monkeypatch)

    events: list[str] = []
    _record_publishes(monkeypatch, lambda rels: events.append(f"publish:{rels[0]}"))
    real_relocate = EnsembleMediaRuntime._relocate

    def _tracked(source, target):
        events.append(f"draw:{Path(target).name}")
        return real_relocate(source, target)

    monkeypatch.setattr(EnsembleMediaRuntime, "_relocate", staticmethod(_tracked))

    asyncio.run(runtime.render_pages())

    draws = [index for index, item in enumerate(events) if item.startswith("draw:")]
    publishes = [
        index for index, item in enumerate(events) if item.startswith("publish:")
    ]
    assert len(draws) == len(publishes) == len(EXPECTED_PAGE_IDS)
    assert publishes[0] < draws[-1], events


def test_pages_are_drawn_concurrently(tmp_path, monkeypatch) -> None:
    # The pages of an issue have no edges between them -- each is drawn in one
    # call from its own panel prose and its own reference plates -- so they are
    # a flat fan-out. Drawing them one at a time made a 30-page issue take
    # thirty page-renders of wall clock for no reason.
    monkeypatch.setenv("MORPHEUSWIRE_REQUIRE_MEDIA_SPEND_AUTHORIZATION", "0")
    runtime, _graph, factory = _runtime(tmp_path, monkeypatch)
    _record_publishes(monkeypatch, lambda _rels: None)

    report = asyncio.run(runtime.render_pages())

    assert report.complete, report.item_errors
    assert factory.peak_in_flight == len(EXPECTED_PAGE_IDS)


def test_the_page_concurrency_limit_is_respected(tmp_path, monkeypatch) -> None:
    # Unbounded would mean a 30-page issue opening 30 simultaneous provider
    # calls, which is a rate-limit refusal rather than a fast render.
    monkeypatch.setenv("MORPHEUSWIRE_REQUIRE_MEDIA_SPEND_AUTHORIZATION", "0")
    monkeypatch.setenv("MORPHEUSWIRE_PAGE_CONCURRENCY", "2")
    runtime, _graph, factory = _runtime(tmp_path, monkeypatch)
    _record_publishes(monkeypatch, lambda _rels: None)

    report = asyncio.run(runtime.render_pages())

    assert report.complete, report.item_errors
    assert factory.peak_in_flight == 2


def test_two_pages_never_publish_the_graph_at_once(tmp_path, monkeypatch) -> None:
    # A publish saves and uploads the WHOLE graph. Two of them in flight is a
    # last-writer-wins race over one object -- the same shape that froze
    # `narrative_graph.v5.json` at a pre-stage-4 revision and wedged the comic
    # ladder. Pages draw together; they publish one at a time.
    monkeypatch.setenv("MORPHEUSWIRE_REQUIRE_MEDIA_SPEND_AUTHORIZATION", "0")
    runtime, _graph, _factory = _runtime(tmp_path, monkeypatch)

    state = {"in_flight": 0, "peak": 0}

    async def _flush(_self, *_rels):
        state["in_flight"] += 1
        state["peak"] = max(state["peak"], state["in_flight"])
        try:
            await asyncio.sleep(0.02)
        finally:
            state["in_flight"] -= 1

    monkeypatch.setattr(EnsembleMediaRuntime, "_flush_live_media", _flush)

    report = asyncio.run(runtime.render_pages())

    assert report.complete, report.item_errors
    assert state["peak"] == 1


def test_the_report_keeps_the_issue_in_page_order(tmp_path, monkeypatch) -> None:
    # The pages finish out of order, but `rendered` is read as the issue's
    # running order -- it is what the export index and the page strip
    # enumerate. Each page reports into its own record and the caller folds
    # them back in page order.
    monkeypatch.setenv("MORPHEUSWIRE_REQUIRE_MEDIA_SPEND_AUTHORIZATION", "0")
    runtime, _graph, _factory = _runtime(tmp_path, monkeypatch)
    _record_publishes(monkeypatch, lambda _rels: None)

    report = asyncio.run(runtime.render_pages())

    assert report.rendered == [
        f"comic/pages/{page_id}.png" for page_id in EXPECTED_PAGE_IDS
    ]
    assert report.completed == [f"page:{page_id}" for page_id in EXPECTED_PAGE_IDS]


def test_every_page_still_carries_its_stamp_at_the_end(tmp_path, monkeypatch) -> None:
    # The live publish must not replace the closing save: the graph still has
    # to end the job with every page stamped complete.
    monkeypatch.setenv("MORPHEUSWIRE_REQUIRE_MEDIA_SPEND_AUTHORIZATION", "0")
    runtime, graph, _factory = _runtime(tmp_path, monkeypatch)
    _record_publishes(monkeypatch, lambda _rels: None)

    asyncio.run(runtime.render_pages())

    drawn = [
        page for page in graph.pages
        if page.render_status == "complete" and page.media_artifact_id
    ]
    assert {page.page_id for page in drawn} == set(EXPECTED_PAGE_IDS)
