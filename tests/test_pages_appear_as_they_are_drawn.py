"""A comic page reaches the Studio when it is drawn, not when the batch ends.

``render_frames`` publishes each still as it finishes, so the timeline fills in
during the job. ``render_pages`` did not: it stamped every PageNode locally and
called ``_save_graph`` once, after the loop. A 30-page issue therefore showed
"0 of 30 pages drawn" for its entire run -- while the provider was visibly
returning images -- and then filled in all at once at the end.

Nothing was wrong with the client. ComicPageStrip already paints per page off
`media_artifact_id` and `comicStripMeta` already counts drawn ones; there was
simply nothing reaching them until the job finished.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from PIL import Image

from pipeline.ensemble.media_runtime import EnsembleMediaRuntime
from tests.test_comic_output_forms import (  # reuse the real-handler comic harness
    EXPECTED_PAGE_IDS,
    _StubPipeline,
    _comic_project,
)


class _PageFactory:
    """Handler stub that writes a real image per page, like the provider does."""

    def __init__(self, tmp_path: Path) -> None:
        self.tmp_path = tmp_path
        self.calls = 0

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
                out = factory.tmp_path / "stub_pages" / f"page_{factory.calls}.png"
                out.parent.mkdir(parents=True, exist_ok=True)
                Image.new("RGB", (32, 56), "white").save(out, format="PNG")
                return FrameOutput(
                    success=True,
                    frame_id=inp.frame_id,
                    image_path=out,
                    model_used="stub",
                )

        return _Handler()


def _runtime(tmp_path: Path, monkeypatch):
    graph = _comic_project(tmp_path)
    runtime = EnsembleMediaRuntime(
        _StubPipeline(tmp_path, graph, {"projectScopes": ["comic"]}),
        handler_factory=_PageFactory(tmp_path),
    )
    return runtime, graph


def test_each_page_is_published_as_it_is_drawn(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_REQUIRE_MEDIA_SPEND_AUTHORIZATION", "0")
    runtime, _graph = _runtime(tmp_path, monkeypatch)

    published: list[tuple[str, ...]] = []
    monkeypatch.setattr(
        EnsembleMediaRuntime,
        "_publish_live_media",
        lambda _self, *rels: published.append(tuple(rels)),
    )

    report = asyncio.run(runtime.render_pages())

    assert report.complete, report.item_errors
    # One publish per drawn page, naming that page's own artifact -- not a
    # single flush at the end.
    assert len(published) == len(EXPECTED_PAGE_IDS)
    assert [rels[0] for rels in published] == [
        f"comic/pages/{page_id}.png" for page_id in EXPECTED_PAGE_IDS
    ]


def test_the_publish_happens_before_the_next_page_is_drawn(tmp_path, monkeypatch) -> None:
    # Interleaving is the whole point: publishing all of them just before the
    # closing save would satisfy a count check while still showing nothing
    # until the end.
    monkeypatch.setenv("MORPHEUSWIRE_REQUIRE_MEDIA_SPEND_AUTHORIZATION", "0")
    runtime, _graph = _runtime(tmp_path, monkeypatch)

    events: list[str] = []
    monkeypatch.setattr(
        EnsembleMediaRuntime,
        "_publish_live_media",
        lambda _self, *rels: events.append(f"publish:{rels[0] if rels else ''}"),
    )
    real_relocate = EnsembleMediaRuntime._relocate

    def _tracked(source, target):
        events.append(f"draw:{Path(target).name}")
        return real_relocate(source, target)

    monkeypatch.setattr(EnsembleMediaRuntime, "_relocate", staticmethod(_tracked))

    asyncio.run(runtime.render_pages())

    draws = [index for index, item in enumerate(events) if item.startswith("draw:")]
    publishes = [index for index, item in enumerate(events) if item.startswith("publish:")]
    assert len(draws) == len(publishes) == len(EXPECTED_PAGE_IDS)
    # Every page is published before the following page is drawn.
    for drawn, published in zip(draws[1:], publishes[:-1]):
        assert published < drawn, events


def test_every_page_still_carries_its_stamp_at_the_end(tmp_path, monkeypatch) -> None:
    # The live publish must not replace the closing save: the graph still has
    # to end the job with every page stamped complete.
    monkeypatch.setenv("MORPHEUSWIRE_REQUIRE_MEDIA_SPEND_AUTHORIZATION", "0")
    runtime, graph = _runtime(tmp_path, monkeypatch)
    monkeypatch.setattr(EnsembleMediaRuntime, "_publish_live_media", lambda *_a, **_k: None)

    asyncio.run(runtime.render_pages())

    drawn = [
        page for page in graph.pages
        if page.render_status == "complete" and page.media_artifact_id
    ]
    assert {page.page_id for page in drawn} == set(EXPECTED_PAGE_IDS)
