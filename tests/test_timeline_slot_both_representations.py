"""An uncurated beat must still contribute frames to a deliverable.

The two TimelineSlot fields are NOT interchangeable:

* ``frames`` is the curated selection -- what the timeline actually uses.
* ``frame_ids`` is the beat's authored candidate pool, normally larger (six
  camera roles per beat in the story-order fixture).

So the planners fall back rather than union: a curated selection always wins,
and the pool is only consulted when nothing was curated.

Live consequence of having no fallback at all: a comic reached the timeline
gate with all 60 beats holding a populated ``frame_ids`` and an empty
``frames``. Every mechanical page came out with zero panels,
comic_page_render_set filtered them all away, and the gate failed with
"pages plan has no payable items" -- 64 frames rendered and stamped to the
graph with no reachable deliverable.
"""
from __future__ import annotations

import pytest

from pipeline.ensemble.media_plan import (
    _comic_pages,
    comic_page_render_set,
    page_panel_frame_ids,
    timeline_selected_frame_ids,
)
from pipeline.graph.v5.models import (
    BeatNode,
    NarrativeGraphV5,
    TimelineFrameSelection,
    TimelineSlot,
)


def _beat(beat_id: str, *, frames=(), frame_ids=()) -> BeatNode:
    return BeatNode(
        beat_id=beat_id,
        scene_id="scene_001",
        ordinal=1,
        timeline_slot=TimelineSlot(
            frames=[TimelineFrameSelection(frame_id=value) for value in frames],
            frame_ids=list(frame_ids),
        ),
    )


def test_reads_the_frames_representation():
    beat = _beat("b1", frames=["f1", "f2"])
    assert timeline_selected_frame_ids(beat) == ("f1", "f2")


def test_reads_the_frame_ids_representation():
    """The shape that wedged the live comic run."""
    beat = _beat("b1", frame_ids=["f1", "f2"])
    assert timeline_selected_frame_ids(beat) == ("f1", "f2")


def test_curated_selection_wins_over_the_candidate_pool():
    """The pool is usually the whole beat; unioning it would silently widen
    the deliverable to every authored camera role."""
    beat = _beat("b1", frames=["f1"], frame_ids=["f1", "f2", "f3", "f4", "f5", "f6"])
    assert timeline_selected_frame_ids(beat) == ("f1",)


def test_pool_is_only_consulted_when_nothing_is_curated():
    beat = _beat("b1", frames=["f2"], frame_ids=["f1"])
    assert timeline_selected_frame_ids(beat) == ("f2",)


def test_empty_slot_selects_nothing():
    assert timeline_selected_frame_ids(_beat("b1")) == ()


def test_blank_pool_ids_are_dropped():
    """frame_ids is a plain list[str] with no min-length, unlike
    TimelineFrameSelection.frame_id which pydantic rejects when empty."""
    beat = _beat("b1", frame_ids=["", "f1"])
    assert timeline_selected_frame_ids(beat) == ("f1",)


@pytest.mark.parametrize("use_frame_ids", [False, True])
def test_comic_pages_have_panels_under_either_representation(use_frame_ids, monkeypatch):
    """The page planner must not care which field curation wrote."""
    from pipeline.ensemble import media_plan

    ids = ["frame_a", "frame_b"]
    beat = _beat(
        "beat_1",
        frames=() if use_frame_ids else ids,
        frame_ids=ids if use_frame_ids else (),
    )

    class _Scene:
        scene_id = "scene_001"
        ordinal = 1

    class _Graph:
        scenes = [_Scene()]
        beats = [beat]
        pages: list = []

    pages = _comic_pages(_Graph())  # type: ignore[arg-type]

    assert pages, "scene with beats must bucket into pages"
    panels = [pid for page in pages for pid in page_panel_frame_ids(_Graph(), page)]  # type: ignore[arg-type]
    assert set(panels) == set(ids)

    # And the paid render set must not filter those pages away.
    monkeypatch.setattr(media_plan, "_active_scopes", lambda _graph, _scopes: ("comic",))
    assert comic_page_render_set(_Graph(), scopes=("comic",))  # type: ignore[arg-type]
