"""Story Atom authors comic page/panel grouping; Morpheus must not re-author it.

A comic's structural layout pass happens in Story Atom as ONE planning pass:
panel grouping, default page membership and the page turn are a single
decision over the issue (vendor ``pipeline.phase_pages``). What it writes IS
the set of ``page_`` / ``panel_`` nodes and which ``chr_`` they cover.

The wire kept a phase-5 ``page_batch`` agent from the era when the wire authored
the story itself. Running it afterwards laid the issue out twice — minting
new page ids (``page_scene_003_2``) over a graph that already had ``page_001``
and its validator then rejected the result. Live 2026-08-05, Interknotted ep 1.

ADR-012 does not revive ``page_batch``. Morpheus Page Director writes a
presentation PagePlan over accepted panels. Coverage changes go through the
Story Atom store, never a second story graph of pages.

Exactly the trailer defect in tests/test_trailer_cut_is_the_selection.py, one
scope over: do not replace vendor selection with a second author.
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
