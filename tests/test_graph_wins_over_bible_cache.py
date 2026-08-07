"""The Studio must render the graph's story prose, not a stale bible cache.

`_build_outline_bible` already declares the rule in a comment — "Story Atom's
graph-v5 is authoritative after stage 1. Keep the bible files as a
compatibility cache" — and applies it to cast, locations and props. The story
summary was the exception: it read `bible_summary.json` FIRST and fell back to
the graph, so a graph edit to the story node was shadowed by a cache nothing
rewrites.

Observed live: Morpheus edited the story synopsis and reported it correctly,
and the Studio kept showing the old rig name across a full reload. An edit the
user cannot see is indistinguishable from one that never happened, which is
how this cost several rounds of chasing the wrong layer.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.ensemble.spec import PIPELINE_ENGINE
from web.workspace_outline import _build_outline_bible


def _project(tmp_path: Path, *, graph_synopsis: str, bible_premise: str) -> Path:
    root = tmp_path / "proj"
    (root / "graph").mkdir(parents=True)
    (root / "bible").mkdir(parents=True)
    (root / "graph" / "narrative_graph.v5.json").write_text(
        json.dumps(
            {
                "schema_version": 5,
                "project": {"project_id": "p", "pipeline_engine": PIPELINE_ENGINE},
                "story": {"synopsis": graph_synopsis},
                "cast": [],
                "locations": [],
                "props": [],
                "scenes": [],
                "frames": [],
                "beats": [],
                "dialogue": [],
                "dirty": [],
            }
        ),
        encoding="utf-8",
    )
    (root / "bible" / "bible_summary.json").write_text(
        json.dumps({"story_premise": bible_premise}), encoding="utf-8"
    )
    return root


def test_graph_synopsis_beats_a_stale_bible(tmp_path: Path) -> None:
    project = _project(
        tmp_path,
        graph_synopsis="A crew aboard Deepwater Sixteen wakes a leviathan.",
        bible_premise="A crew aboard Anvil Nine wakes a leviathan.",
    )
    summary = _build_outline_bible(project)["summary"]

    assert "Deepwater Sixteen" in summary["storyPremise"]
    assert "Anvil Nine" not in summary["storyPremise"]


def test_bible_is_still_used_when_the_graph_has_no_prose(tmp_path: Path) -> None:
    """The cache is a fallback, not dead weight — a graph without a synopsis
    should still render whatever the bible captured."""
    project = _project(tmp_path, graph_synopsis="", bible_premise="A courier changes sides.")
    summary = _build_outline_bible(project)["summary"]

    assert summary["storyPremise"] == "A courier changes sides."


@pytest.mark.parametrize("field", ["storyPremise", "foundationExcerpt"])
def test_both_prose_surfaces_follow_the_graph(tmp_path: Path, field: str) -> None:
    """The synopsis line and the foundation excerpt read the same story node."""
    project = _project(
        tmp_path,
        graph_synopsis="Deepwater Sixteen, and what it raised.",
        bible_premise="Anvil Nine, and what it raised.",
    )
    assert "Deepwater Sixteen" in _build_outline_bible(project)["summary"][field]
