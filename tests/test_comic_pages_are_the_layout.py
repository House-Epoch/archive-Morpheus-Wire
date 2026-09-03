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

from pipeline.project_runtime_config import STORY_ENGINE_ENSEMBLE, STORY_ENGINE_STORYATOM


# ── multi-scope: the vendor did NOT lay this one out ───────────────────────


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
