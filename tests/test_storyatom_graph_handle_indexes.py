"""The memoised picture, leaf and dialogue-link indexes equal the old scans.

Profiled 2026-09-04 on the frozen Orchid fixture: one uncached workspace
snapshot spent 93 of 100 seconds in ``StoryAtomGraph.pictures()``, called
238 times, each call rescanning every dialogue row and every graph edge for
every picture. These tests pin the indexed paths to a brute-force
reimplementation of the scans they replaced, on the real fixture graph.
"""
from __future__ import annotations

import json
import shutil
import time
from pathlib import Path
from typing import Any

import pytest

from pipeline.storyatom import graph_handle as gh

FIXTURE = (
    Path(__file__).resolve().parent
    / "fixtures"
    / "storyatom_package_smoke"
    / "orchid_confident_short_film_20260818"
)


@pytest.fixture(scope="module")
def project_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("orchid_profile")
    shutil.copytree(FIXTURE / "story_atom", root / "story_atom")
    (root / "graph").mkdir()
    shutil.copy(FIXTURE / "smoke_production_state.json", root / "graph" / "production_state.json")
    (root / "project_manifest.json").write_text(json.dumps({"project_id": root.name}), encoding="utf-8")
    return root


@pytest.fixture(scope="module")
def graph(project_dir: Path) -> gh.StoryAtomGraph:
    handle = gh.StoryAtomGraph.open(project_dir)
    assert handle.ready, "fixture graph did not open"
    return handle


def _brute_force_dialogue_ids(graph: gh.StoryAtomGraph, row: dict[str, Any]) -> tuple[str, ...]:
    """The scan `_dialogue_ids_on_picture` performed before the index existed."""
    cid = gh._text(row.get("cid") or row.get("id"))
    found: list[str] = []

    def add(token: Any) -> None:
        did = gh._text(token)
        if gh._is_spoken_line_id(did) and did not in found:
            found.append(did)

    for item in gh._rows(row.get("dialogue")):
        add(item.get("cid") or item.get("id") or item.get("dialogue_id") if isinstance(item, dict) else item)
    for edge in gh._rows(row.get("edges")):
        if isinstance(edge, dict):
            add(edge.get("to") or edge.get("to_cid") or edge.get("cid"))
            add(edge.get("from") or edge.get("from_cid"))
    if cid:
        for dlg in graph.dialogue():
            did = gh._text(dlg.get("cid"))
            placed = gh._text(dlg.get("frame_id") or dlg.get("panel_id") or dlg.get("of"))
            if placed == cid:
                add(did)
            for edge in gh._rows(dlg.get("edges")):
                if not isinstance(edge, dict):
                    continue
                dest = gh._text(edge.get("to") or edge.get("to_cid"))
                src = gh._text(edge.get("from") or edge.get("from_cid"))
                if dest == cid or src == cid:
                    add(did)
        for edge in gh._rows(graph.graph.get("edges")):
            if not isinstance(edge, dict):
                continue
            src = gh._text(edge.get("from_cid") or edge.get("from"))
            dest = gh._text(edge.get("to_cid") or edge.get("to"))
            if src == cid:
                add(dest)
            if dest == cid:
                add(src)
    return tuple(found)


def _brute_force_leaf(graph: gh.StoryAtomGraph, cid: str, prefix: str) -> dict[str, Any] | None:
    want = gh._text(cid)
    for row in graph.nodes(prefix):
        if gh._text(row.get("cid")) == want:
            return row
    for row in graph.nodes(prefix):
        of = row.get("of") or row.get("picture") or row.get("parent")
        if gh._text(of) and want.endswith(gh._text(of)):
            return row
        if gh._text(of) and want == f"{prefix.rstrip('_')}_{gh._text(of)}":
            return row
    return None


def test_dialogue_link_index_matches_the_scan_for_every_picture(graph: gh.StoryAtomGraph) -> None:
    rows = graph.nodes("frame_") or graph.nodes("evt_")
    assert rows, "fixture has no pictures"
    for row in rows:
        assert graph._dialogue_ids_on_picture(row) == _brute_force_dialogue_ids(graph, row), row.get("cid")


def test_leaf_index_matches_the_scan(graph: gh.StoryAtomGraph) -> None:
    for unit in graph.pictures():
        for prefix in ("image_", "video_", "sound_"):
            leaf_cid = f"{prefix}{unit.cid}"
            indexed = graph._leaf_for(leaf_cid, prefix)
            scanned = _brute_force_leaf(graph, leaf_cid, prefix)
            assert (indexed is None) == (scanned is None), (leaf_cid, prefix)
            if indexed is not None and scanned is not None:
                assert gh._text(indexed.get("cid")) == gh._text(scanned.get("cid"))


def test_pictures_are_memoised_and_stable(graph: gh.StoryAtomGraph) -> None:
    first = graph.pictures()
    second = graph.pictures()
    assert first == second
    assert first is not second, "callers must get their own list"
    assert len(first) > 0
    # A repeated call must be cheap: the original rebuilt everything every time.
    started = time.perf_counter()
    for _ in range(50):
        graph.pictures()
    assert time.perf_counter() - started < 1.0


def test_memo_invalidates_when_the_node_list_changes(graph: gh.StoryAtomGraph) -> None:
    before = graph.pictures()
    graph.graph["nodes"] = list(graph.graph.get("nodes") or []) + [
        {"cid": "frame_zz_added", "fields": {"composition": "added"}}
    ]
    try:
        after = graph.pictures()
        assert len(after) == len(before) + 1
    finally:
        graph.graph["nodes"] = [n for n in graph.graph["nodes"] if n.get("cid") != "frame_zz_added"]
        graph._memo.clear()
        graph._projection.clear()
