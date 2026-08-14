"""A near-miss id must not end the turn, and must never carry a price.

Live on Phycho Cheer the hair edit died the same way three runs running: the
agent called resolve_reference, got `cast_julie` back at score 1.0, then asked
for `cast_julie_rivera` — an id rebuilt from the character's NAME. get_graph_node
returned a bare 404 and the agent stopped, reporting that the node fetch failed.

The same hallucinated id then went to estimate_edit_cost, which happily priced
it and returned `available: true`, because quote_edit expands the DAG from a
target without ever checking the target exists.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.ensemble.spec import PIPELINE_ENGINE
from pipeline.llm.project_tools import make_project_tool_executor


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
                    {"cast_id": "cast_julie", "name": "Julie Rivera"},
                    {"cast_id": "cast_marcus", "name": "Marcus Rivera"},
                ],
                "locations": [], "props": [], "scenes": [], "beats": [],
                "frames": [], "dialogue": [], "dirty": [],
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


def test_near_miss_id_resolves_and_names_the_canonical_id(tmp_path: Path) -> None:
    out = json.loads(
        _run(_project(tmp_path), "get_graph_node",
             {"node_type": "cast", "node_id": "cast_julie_rivera"})
    )

    assert out["cast_id"] == "cast_julie"
    # The model has to learn the real id, or it will hallucinate it again on
    # the write that follows.
    assert out["resolved_from"]["canonical_id"] == "cast_julie"
    assert "cast_julie" in out["resolved_from"]["note"]


def test_an_exact_id_is_returned_untouched(tmp_path: Path) -> None:
    out = json.loads(
        _run(_project(tmp_path), "get_graph_node",
             {"node_type": "cast", "node_id": "cast_julie"})
    )

    assert out["cast_id"] == "cast_julie"
    assert "resolved_from" not in out, "an exact hit must not be annotated"


def test_an_ambiguous_id_still_fails_but_names_the_candidates(tmp_path: Path) -> None:
    """Resolution only fires when there is exactly one thing it could mean."""
    with pytest.raises(FileNotFoundError) as excinfo:
        _run(_project(tmp_path), "get_graph_node",
             {"node_type": "cast", "node_id": "cast"})

    message = str(excinfo.value)
    assert "cast_julie" in message and "cast_marcus" in message


def test_an_unrelated_id_lists_what_does_exist(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError) as excinfo:
        _run(_project(tmp_path), "get_graph_node",
             {"node_type": "cast", "node_id": "cast_nobody"})

    assert "cast_julie" in str(excinfo.value)


def test_a_nonexistent_node_is_not_priced(tmp_path: Path) -> None:
    """The approval card must never show a cost for a node that isn't there."""
    out = json.loads(
        _run(_project(tmp_path), "estimate_edit_cost",
             {"node_kind": "entity", "node_id": "cast_julie_rivera", "mode": "targeted"})
    )

    assert out["available"] is False
    assert "cast_julie_rivera" in out["reason"]
    assert "cast_julie" in out["did_you_mean"]


def test_a_real_node_still_prices(tmp_path: Path) -> None:
    out = json.loads(
        _run(_project(tmp_path), "estimate_edit_cost",
             {"node_kind": "entity", "node_id": "cast_julie", "mode": "targeted"})
    )

    assert out["available"] is True


# ── the write path ──────────────────────────────────────────────────────────
# Fixing the read alone was not enough: with the read resolving, the model
# called update_graph_node with the SAME invented id and the write raised
# "no entity node named 'cast_julie_rivera'". Every path taking an id has to
# tolerate the reconstruction, or the edit dies one step later.


def test_the_write_path_resolves_a_near_miss(tmp_path: Path) -> None:
    project = _project(tmp_path)
    out = json.loads(
        _run(project, "update_graph_node",
             {"node_type": "cast", "node_id": "cast_julie_rivera",
              "updates": {"phenotype": {"hair": "blunt platinum bob"}}})
    )

    assert out["target_id"] == "cast_julie"

    graph = json.loads((project / "graph" / "narrative_graph.v5.json").read_text(encoding="utf-8"))
    injects = graph["injects"]
    assert len(injects) == 1
    # The inject MUST carry the canonical id: resolve_injects matches exactly,
    # so one stamped cast_julie_rivera would resolve against nothing forever.
    assert injects[0]["target_id"] == "cast_julie"
    assert injects[0]["fields"]["phenotype"]["hair"] == "blunt platinum bob"


def test_the_write_leaves_the_authored_value_alone(tmp_path: Path) -> None:
    """Story Atom owns the authored node; an edit is an overlay over it."""
    project = _project(tmp_path)
    _run(project, "update_graph_node",
         {"node_type": "cast", "node_id": "cast_julie_rivera",
          "updates": {"phenotype": {"hair": "blunt platinum bob"}}})

    graph = json.loads((project / "graph" / "narrative_graph.v5.json").read_text(encoding="utf-8"))
    julie = next(c for c in graph["cast"] if c["cast_id"] == "cast_julie")
    assert "hair" not in (julie.get("phenotype") or {})


def test_an_ambiguous_write_target_is_refused(tmp_path: Path) -> None:
    """Resolution is not guessing — two candidates means stop."""
    with pytest.raises(Exception) as excinfo:
        _run(_project(tmp_path), "update_graph_node",
             {"node_type": "cast", "node_id": "cast", "updates": {"name": "X"}})

    assert "cast" in str(excinfo.value)
