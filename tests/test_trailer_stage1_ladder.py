"""A trailer's stage 1 authors a world, not scenes — and must not wedge on it.

Story Atom runs a different phase plan per scope. A trailer's stage 1 stops
after ``enrich``: the ``cut`` phase builds its containers at stage 3, selecting
across the finished graph, so there is nothing to segment beforehand (see
``pipeline.storyatom.adapter._SCOPE_STAGE_PHASES``).

Every reader downstream still asked "are there scenes?" as a proxy for "did
stage 1 finish", which is only true for the scene-segmenting scopes. Live on
2026-08-04 that pinned trailer projects three separate ways at once:

* the phase-1 job contract failed them outright ("0 scenes after atom_outline"),
* the status ladder could never leave the phase-1 authoring window, and
* ``ensemble_next_operation`` kept re-issuing ``atom_outline`` for a pass that
  had already succeeded.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from pipeline.storyatom.adapter import stage1_authors_scenes
from web.workspace_progress_v5 import ensemble_next_operation, ensemble_phase_status
from workers.supabase_pipeline_worker import _phase1_skeleton_success_contract_issues


GATE_NAMES = ("outline", "entity", "references", "script", "timeline", "video")


def _stage1_graph(scope: str, *, scenes: bool) -> dict[str, Any]:
    """A graph exactly as stage 1 leaves it for ``scope``."""
    return {
        "schema_version": 5,
        "project": {
            "pipeline_engine": "ensemble_v0_2_1",
            "scope": scope,
            "gates": [{"name": name, "status": "pending"} for name in GATE_NAMES],
        },
        "scenes": [{"scene_id": "scene_1", "ordinal": 1}] if scenes else [],
        "cast": [{"cast_id": "cast_a", "states": [{"state_id": "base"}]}],
        "locations": [{"location_id": "loc_a", "camera_views": []}],
        "spatial_world": {"status": "pending"},
        "beats": [],
        "frames": [],
    }


def _project_with(tmp_path: Path, graph: dict[str, Any]) -> Path:
    (tmp_path / "graph").mkdir(parents=True, exist_ok=True)
    (tmp_path / "graph" / "narrative_graph.v5.json").write_text(
        json.dumps(graph), encoding="utf-8"
    )
    return tmp_path


# --------------------------------------------------------------------------
# The predicate the three readers share
# --------------------------------------------------------------------------


@pytest.mark.parametrize("scope", ["film", "short_story", "music_video"])
def test_every_scene_segmenting_scope_authors_scenes_at_stage_one(scope: str) -> None:
    assert stage1_authors_scenes(scope) is True


def test_a_trailer_does_not_author_scenes_at_stage_one() -> None:
    assert stage1_authors_scenes("trailer") is False


def test_a_comic_does_not_author_scenes_at_stage_one() -> None:
    # Comic stage 1 stops after enrich; pages/panels land in stage 3 (waves 4–5).
    assert stage1_authors_scenes("comic") is False


def test_an_unknown_scope_keeps_the_scene_shaped_answer() -> None:
    # map_scope falls back to the film plan, so an unrecognised scope is graded
    # exactly as before rather than silently skipping the contract.
    assert stage1_authors_scenes("") is True
    assert stage1_authors_scenes("something_new") is True


# --------------------------------------------------------------------------
# The phase-1 job contract
# --------------------------------------------------------------------------


def test_phase1_contract_accepts_a_trailer_world_without_scenes(tmp_path: Path) -> None:
    project = _project_with(tmp_path, _stage1_graph("trailer", scenes=False))
    assert _phase1_skeleton_success_contract_issues(project) == []


def test_phase1_contract_still_fails_a_film_without_scenes(tmp_path: Path) -> None:
    project = _project_with(tmp_path, _stage1_graph("film", scenes=False))
    assert _phase1_skeleton_success_contract_issues(project) == [
        "narrative_graph.v5.json has 0 scenes after atom_outline "
        "(Story Atom stages world/story/enrich/scenes incomplete)"
    ]


def test_phase1_contract_still_requires_a_trailer_world(tmp_path: Path) -> None:
    # Dropping the scenes requirement must not make the rung unfalsifiable:
    # world/story/enrich is what a trailer's stage 1 actually owes.
    graph = _stage1_graph("trailer", scenes=False)
    graph["cast"] = []
    project = _project_with(tmp_path, graph)
    assert _phase1_skeleton_success_contract_issues(project) == [
        "atom_outline missing cast after Story Atom enrich"
    ]

    graph = _stage1_graph("trailer", scenes=False)
    graph["locations"] = []
    project = _project_with(tmp_path / "b", graph)
    assert _phase1_skeleton_success_contract_issues(project) == [
        "atom_outline missing locations after Story Atom world/enrich"
    ]


def test_phase1_contract_falls_back_to_onboarding_scope(tmp_path: Path) -> None:
    # Graphs written before ProjectNode.scope existed carry no scalar; the
    # onboarding declaration is the fallback, not "film by default".
    graph = _stage1_graph("trailer", scenes=False)
    graph["project"].pop("scope")
    project = _project_with(tmp_path, graph)
    (project / "source_files").mkdir(parents=True, exist_ok=True)
    (project / "source_files" / "onboarding_config.json").write_text(
        json.dumps({"projectScope": "trailer", "projectScopes": ["trailer"]}),
        encoding="utf-8",
    )
    assert _phase1_skeleton_success_contract_issues(project) == []


# --------------------------------------------------------------------------
# The status ladder and the progression check
# --------------------------------------------------------------------------


def test_a_finished_trailer_stage_one_reaches_its_world_gate() -> None:
    graph = _stage1_graph("trailer", scenes=False)
    status, _progress = ensemble_phase_status(graph, {}, concept_submitted=True)
    assert status == "skeleton_review"


def test_a_film_without_scenes_stays_in_the_authoring_window() -> None:
    graph = _stage1_graph("film", scenes=False)
    status, _progress = ensemble_phase_status(graph, {}, concept_submitted=True)
    assert status == "generating_assets"


def test_a_finished_trailer_stage_one_stops_re_running_atom_outline() -> None:
    # The wedge: with the scene test, this returned ("atom_outline", 1) forever
    # on a project whose stage 1 had already succeeded.
    graph = _stage1_graph("trailer", scenes=False)
    assert ensemble_next_operation(graph, {}) != ("atom_outline", 1)


def test_a_film_without_scenes_still_needs_its_outline() -> None:
    graph = _stage1_graph("film", scenes=False)
    assert ensemble_next_operation(graph, {}) == ("atom_outline", 1)
