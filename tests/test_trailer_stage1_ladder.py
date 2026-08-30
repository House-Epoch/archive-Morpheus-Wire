"""The outline authors a world, not scenes — and must not wedge on it.

The outline stage stops after ``enrich``: wave 4 is the first wave that cuts, and
it runs in stage 3 once the reference images are approved, so there is nothing to
segment beforehand (see ``pipeline.storyatom.adapter._SCOPE_STAGE_PHASES``).

Every reader downstream once asked "are there scenes?" as a proxy for "did the
outline finish". Live on 2026-08-04 that pinned trailer projects three separate
ways at once, back when the trailer was the only scope whose plan stopped early:

* the phase-1 job contract failed them outright ("0 scenes after atom_outline"),
* the status ladder could never leave the phase-1 authoring window, and
* ``ensemble_next_operation`` kept re-issuing ``atom_outline`` for a pass that
  had already succeeded.

Now that the cut moved out of the outline for every scope, that proxy would wedge
every project the same three ways, so these tests cover all of them rather than
the trailer alone.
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


def _sa_node(cid: str, node_type: str, **fields: Any) -> dict[str, Any]:
    return {"cid": cid, "type": node_type, "fields": {"cid": cid, **fields}}


def _storyatom_project(
    tmp_path: Path,
    *,
    scope: str,
    scenes: int = 0,
    moments: int = 0,
    cast: int = 1,
    locations: int = 1,
) -> Path:
    """A project whose Story Atom sandbox looks the way the vendor leaves it.

    The phase-1 contract measures the AUTHOR now, so its fixtures have to be
    the author's own artifact. A v5 graph is a derived copy — a fixture built
    from one could pass while Story Atom had written nothing at all.
    """
    sandbox = tmp_path / "story_atom" / "sw_test"
    (sandbox / "graph").mkdir(parents=True, exist_ok=True)

    nodes: list[dict[str, Any]] = []
    nodes += [_sa_node(f"scene_{i:04d}", "scene", ordinal=i + 1) for i in range(scenes)]
    nodes += [
        _sa_node(f"chr_{i:04d}", "chr", line=f"moment {i}", lane_seq=i + 1)
        for i in range(moments)
    ]
    nodes += [_sa_node(f"cast_{i}", "cast", name=f"Cast {i}") for i in range(cast)]
    nodes += [_sa_node(f"loc_{i}", "loc", name=f"Place {i}") for i in range(locations)]

    (sandbox / "graph" / "project_graph.json").write_text(
        json.dumps(
            {"format": "storyatom.graph/v1.5", "project": "sw_test", "nodes": nodes, "edges": []}
        ),
        encoding="utf-8",
    )

    # Scope is the user's own onboarding answer, never a graph derivative.
    source = tmp_path / "source_files"
    source.mkdir(parents=True, exist_ok=True)
    (source / "onboarding_config.json").write_text(
        json.dumps({"scope": scope, "projectScopes": [scope]}), encoding="utf-8"
    )
    return tmp_path


# --------------------------------------------------------------------------
# The predicate the three readers share
# --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "scope", ["film", "short_story", "music_video", "trailer", "comic"]
)
def test_no_scope_cuts_containers_during_the_outline(scope: str) -> None:
    # The outline is the reading of the source: index, extract, declare. Wave 4
    # is the first wave that cuts, and it runs in stage 3 once the reference
    # images are approved -- so the gate after the outline approves the story
    # that was found rather than a scene list nobody has been shown.
    assert stage1_authors_scenes(scope) is False


def test_an_unknown_scope_is_graded_on_the_film_plan() -> None:
    # map_scope falls back to the film plan, so an unrecognised scope is graded
    # exactly as a film is rather than silently skipping the contract.
    assert stage1_authors_scenes("") is False
    assert stage1_authors_scenes("something_new") is False


# --------------------------------------------------------------------------
# The phase-1 job contract
# --------------------------------------------------------------------------


@pytest.mark.parametrize("scope", ["film", "short_story", "trailer", "comic"])
def test_phase1_contract_accepts_a_world_without_scenes(scope: str, tmp_path: Path) -> None:
    project = _storyatom_project(tmp_path / scope, scope=scope, scenes=0, moments=5)
    assert _phase1_skeleton_success_contract_issues(project) == []


def test_phase1_contract_fails_an_outline_that_indexed_no_story(tmp_path: Path) -> None:
    """The chronology is the one thing the outline exists to produce.

    Its `chr_` nodes are what scenes, beats, dialogue and states all cite later,
    so an outline that declared a cast and a world but indexed nothing has not
    produced an outline anyone can approve — however populated the tab looks.
    """
    project = _storyatom_project(tmp_path, scope="film", scenes=0, moments=0)
    assert _phase1_skeleton_success_contract_issues(project) == [
        "Story Atom finished with no chronology after atom_outline "
        "(no chr_ nodes: the source was never indexed)"
    ]


def test_a_film_with_moments_but_no_scene_bags_still_has_a_story(tmp_path: Path) -> None:
    """The chronicle is the story; the scene bags are a later reading of it.

    Counting only scenes reported such a project as having no story at all —
    which is what put "0 scenes" on a project whose synopsis, cast, locations
    and five moments were all sitting on the graph. It is now the normal shape
    of a finished outline rather than a tolerated edge case.
    """
    project = _storyatom_project(tmp_path, scope="film", scenes=0, moments=5)
    assert _phase1_skeleton_success_contract_issues(project) == []


def test_phase1_contract_still_requires_a_world(tmp_path: Path) -> None:
    # Dropping the scenes requirement must not make the rung unfalsifiable:
    # world/story/enrich is what the outline actually owes.
    project = _storyatom_project(tmp_path, scope="trailer", scenes=0, moments=5, cast=0)
    assert _phase1_skeleton_success_contract_issues(project) == [
        "atom_outline missing cast after Story Atom enrich"
    ]

    project = _storyatom_project(
        tmp_path / "b", scope="trailer", scenes=0, moments=5, locations=0
    )
    assert _phase1_skeleton_success_contract_issues(project) == [
        "atom_outline missing locations after Story Atom world/enrich"
    ]


def test_phase1_contract_accepts_authored_character_free_story(tmp_path: Path) -> None:
    project = _storyatom_project(
        tmp_path, scope="short_story", scenes=0, moments=1, cast=0, locations=1
    )
    sandbox = project / "story_atom" / "sw_test"
    (sandbox / "run_report.json").write_text(
        json.dumps(
            {
                "waves": [
                    {
                        "wave": "2",
                        "agents": [
                            {"agent": "cast_agent", "calls": 1, "problems": []}
                        ],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )

    assert _phase1_skeleton_success_contract_issues(project) == []


def test_no_story_atom_graph_is_reported_as_the_author_producing_nothing(tmp_path: Path) -> None:
    """The failure names the author, not a derived file the user never sees."""
    (tmp_path / "graph").mkdir(parents=True, exist_ok=True)
    issues = _phase1_skeleton_success_contract_issues(tmp_path)
    assert issues == [
        "Story Atom produced no graph after atom_outline "
        "(no story_atom/<id>/graph/project_graph.json, or it is unreadable)"
    ]


def test_phase1_contract_no_longer_depends_on_scope_at_all(tmp_path: Path) -> None:
    """Every scope runs the same outline, so its contract cannot branch.

    Scope used to decide whether scenes were demanded here, and reading it off
    the graph once meant "is this a trailer?" depended on whether a translate
    had succeeded — a project could change scope by failing. The plans converged,
    so the question is gone rather than merely sourced more carefully.
    """
    verdicts = set()
    for scope in ("film", "short_story", "trailer", "comic", "something_new"):
        project = _storyatom_project(tmp_path / scope, scope=scope, scenes=0, moments=3)
        (project / "source_files" / "onboarding_config.json").write_text(
            json.dumps({"projectScope": scope, "projectScopes": [scope]}),
            encoding="utf-8",
        )
        verdicts.add(tuple(_phase1_skeleton_success_contract_issues(project)))
    assert verdicts == {()}


# --------------------------------------------------------------------------
# The status ladder and the progression check
# --------------------------------------------------------------------------


@pytest.mark.parametrize("scope", ["film", "short_story", "trailer", "comic"])
def test_a_finished_outline_reaches_its_world_gate(scope: str) -> None:
    graph = _stage1_graph(scope, scenes=False)
    status, _progress = ensemble_phase_status(graph, {}, concept_submitted=True)
    assert status == "skeleton_review"


@pytest.mark.parametrize("scope", ["film", "short_story", "trailer", "comic"])
def test_a_finished_outline_stops_re_running_atom_outline(scope: str) -> None:
    # The wedge: with the scene test, this returned ("atom_outline", 1) forever
    # on a project whose outline had already succeeded.
    graph = _stage1_graph(scope, scenes=False)
    assert ensemble_next_operation(graph, {}) != ("atom_outline", 1)
