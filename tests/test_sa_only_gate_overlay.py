"""SA-ready projects take Story Atom story facts; sealed v5 is not overlaid."""

from __future__ import annotations

import json
from pathlib import Path

from web.workspace_progress_v5 import _graph_facts, _overlay_storyatom_facts


def _sa_sandbox(tmp_path: Path, *, beats: bool) -> None:
    sandbox = tmp_path / "story_atom" / "proj" / "graph"
    sandbox.mkdir(parents=True)
    nodes = [
        {"cid": "cast_a", "type": "cast_"},
        {"cid": "loc_a", "type": "location_"},
    ]
    if beats:
        nodes.append({"cid": "beat_1", "type": "beat_"})
    (sandbox / "project_graph.json").write_text(
        json.dumps({"nodes": nodes}),
        encoding="utf-8",
    )


def test_legacy_v5_overlay_leaves_v5_facts_alone(tmp_path: Path) -> None:
    graph_dir = tmp_path / "graph"
    graph_dir.mkdir()
    (graph_dir / "narrative_graph.v5.json").write_text(
        json.dumps({"schema_version": 5, "scenes": [{"scene_id": "s1"}]}),
        encoding="utf-8",
    )
    facts = {"beats_compiled": False, "frames_rendered": False}
    _overlay_storyatom_facts(facts, tmp_path)
    assert facts["beats_compiled"] is False


def test_sa_ready_assigns_beats_compiled_from_story_atom(tmp_path: Path) -> None:
    _sa_sandbox(tmp_path, beats=True)
    facts = {"beats_compiled": False, "frames_rendered": False}
    _overlay_storyatom_facts(facts, tmp_path)
    assert facts["beats_compiled"] is True


def test_short_film_stage3_uses_scenes_and_chronicle(tmp_path: Path) -> None:
    sandbox = tmp_path / "story_atom" / "proj" / "graph"
    sandbox.mkdir(parents=True)
    (sandbox / "project_graph.json").write_text(
        json.dumps(
            {
                "nodes": [
                    {"cid": "scene_0001", "type": "scene"},
                    {"cid": "chr_0001", "type": "chr", "fields": {"line": "The ship sinks"}},
                ]
            }
        ),
        encoding="utf-8",
    )
    onboard = tmp_path / "source_files"
    onboard.mkdir()
    (onboard / "onboarding_config.json").write_text(
        json.dumps({"projectScope": "short_story"}),
        encoding="utf-8",
    )
    facts = {"beats_compiled": False, "frames_rendered": False}
    _overlay_storyatom_facts(facts, tmp_path)
    assert facts["beats_compiled"] is True


def test_sa_ready_does_not_keep_a_false_v5_beats_compiled(tmp_path: Path) -> None:
    _sa_sandbox(tmp_path, beats=False)
    facts = {"beats_compiled": True, "frames_rendered": False}
    _overlay_storyatom_facts(facts, tmp_path)
    assert facts["beats_compiled"] is False


def test_graph_facts_without_project_dir_still_read_the_passed_graph() -> None:
    graph = {
        "project": {"pipeline_engine": "ensemble_v0_2_1", "scope": "film"},
        "scenes": [{"scene_id": "s1"}],
        "cast": [{"cast_id": "c1", "states": [{}]}],
        "locations": [],
        "beats": [{"beat_id": "b1", "act": {"status": "compiled"}}],
        "frames": [],
        "spatial_world": {"status": "pending"},
    }
    facts = _graph_facts(graph)
    assert facts["beats_compiled"] is True
