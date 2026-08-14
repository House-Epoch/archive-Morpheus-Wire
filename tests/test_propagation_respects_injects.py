"""The tool that manages the media must not bypass the inject layer.

`update_entity_reference_and_propagate` is the whole workflow for "the user
changed how someone LOOKS": it updates the node, refreshes the reference image,
and carries the new look into every frame showing them. Its node-update step
called `patch_graph_node` directly, writing Story Atom's authored value in
place, while the plain text edit next to it injected.

So the propagation worked and the edit behind it was gone on the next
re-author, with no record it existed. An appearance change is the worst case for
that: it is the most likely thing to be re-authored and the most expensive to
lose, because the renders it paid for no longer match anything on the graph.
"""

from __future__ import annotations

import json
from pathlib import Path

from pipeline.ensemble.spec import PIPELINE_ENGINE
from pipeline.llm.project_tools import make_project_tool_executor

AUTHORED_HAIR = "style: loose waves, length: shoulder-length"
NEW_HAIR = "blunt platinum bob"


def _project(tmp_path: Path) -> Path:
    project = tmp_path / "proj"
    (project / "graph").mkdir(parents=True)
    (project / "graph" / "narrative_graph.v5.json").write_text(
        json.dumps(
            {
                "schema_version": 5,
                "project": {
                    "project_id": "p",
                    "pipeline_engine": PIPELINE_ENGINE,
                    "gates": [
                        {"name": n, "status": "approved", "revision": 1}
                        for n in ("outline", "entity", "references", "script", "timeline", "video")
                    ],
                },
                "cast": [
                    {
                        "cast_id": "cast_julie",
                        "name": "Julie Rivera",
                        "phenotype": {"hair": AUTHORED_HAIR},
                    }
                ],
                "locations": [], "props": [], "scenes": [], "beats": [],
                "frames": [], "dialogue": [], "dirty": [], "injects": [],
            }
        ),
        encoding="utf-8",
    )
    return project


def _run(project: Path, tool: str, args: dict) -> str:
    execute = make_project_tool_executor(
        project_root=project, repo_root=Path.cwd(), skills_dir=Path.cwd()
    )
    return execute(tool, json.dumps(args))


def _graph(project: Path) -> dict:
    return json.loads(
        (project / "graph" / "narrative_graph.v5.json").read_text(encoding="utf-8")
    )


def test_the_node_update_becomes_an_inject(tmp_path: Path) -> None:
    project = _project(tmp_path)

    _run(project, "update_entity_reference_and_propagate", {
        "entity_kind": "cast",
        "entity_id": "cast_julie",
        "updates": {"phenotype": {"hair": NEW_HAIR}},
        # No frames in this fixture and no reference work: this test is about
        # where the node edit lands, not about the render sweep.
        "propagate": False,
    })

    graph = _graph(project)
    assert len(graph["injects"]) == 1
    assert graph["injects"][0]["target_id"] == "cast_julie"
    assert graph["injects"][0]["fields"]["phenotype"]["hair"] == NEW_HAIR


def test_story_atoms_authored_value_is_left_alone(tmp_path: Path) -> None:
    project = _project(tmp_path)

    _run(project, "update_entity_reference_and_propagate", {
        "entity_kind": "cast",
        "entity_id": "cast_julie",
        "updates": {"phenotype": {"hair": NEW_HAIR}},
        "propagate": False,
    })

    julie = _graph(project)["cast"][0]
    assert julie["phenotype"]["hair"] == AUTHORED_HAIR


def test_it_reads_back_as_the_new_value(tmp_path: Path) -> None:
    """Authored untouched plus inject applied has to resolve to the edit."""
    from pipeline.agent.graph_sdk import GraphSDK

    project = _project(tmp_path)
    _run(project, "update_entity_reference_and_propagate", {
        "entity_kind": "cast",
        "entity_id": "cast_julie",
        "updates": {"phenotype": {"hair": NEW_HAIR}},
        "propagate": False,
    })

    resolved = GraphSDK(project).node("entity", "cast_julie")
    assert resolved["phenotype"]["hair"] == NEW_HAIR


def test_a_dry_run_changes_nothing(tmp_path: Path) -> None:
    project = _project(tmp_path)

    _run(project, "update_entity_reference_and_propagate", {
        "entity_kind": "cast",
        "entity_id": "cast_julie",
        "updates": {"phenotype": {"hair": NEW_HAIR}},
        "dry_run": True,
    })

    graph = _graph(project)
    assert graph["injects"] == []
    assert graph["cast"][0]["phenotype"]["hair"] == AUTHORED_HAIR
