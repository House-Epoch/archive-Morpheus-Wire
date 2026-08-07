"""Withholding a tool from the spec is not enforcement — the executor is.

Observed live on a timeline gate: `plan_commit` was withheld from the offered
spec for a pre-approved edit, and the model called it anyway. m_core.md lists
it by name, so the model did not need the spec to know it exists, and the
executor's tool map contains every tool regardless of what was offered. The
call ran and the edit died on `KeyError: 'preview_id'`.

Leaving a tool off the menu while the kitchen still cooks it just moves the
failure. Both halves have to withhold the same set.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.ensemble.spec import PIPELINE_ENGINE
from pipeline.llm.project_tools import make_project_tool_executor


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    (root / "graph").mkdir(parents=True)
    (root / "graph" / "narrative_graph.v5.json").write_text(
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
                "cast": [],
                "locations": [{"location_id": "loc_rig", "name": "Anvil Nine"}],
                "props": [],
                "scenes": [],
                "beats": [],
                "frames": [],
                "dialogue": [],
                "dirty": [],
                "injects": [],
            }
        ),
        encoding="utf-8",
    )
    return root


def _executor(root: Path, blocked: frozenset[str] = frozenset()):
    return make_project_tool_executor(
        project_root=root,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd(),
        blocked_tools=blocked,
    )


def test_a_withheld_tool_is_refused_at_the_executor(project: Path) -> None:
    execute = _executor(project, frozenset({"plan_commit"}))

    with pytest.raises(ValueError, match="not available for this request"):
        execute("plan_commit", json.dumps({"preview_id": "x", "idempotency_key": "y",
                                           "confirmed": True}))


def test_the_refusal_says_what_to_use_instead(project: Path) -> None:
    """A bare refusal makes the model retry the same call and burn the turn."""
    execute = _executor(project, frozenset({"plan_preview"}))

    with pytest.raises(ValueError) as excinfo:
        execute("plan_preview", json.dumps({"target_refs": ["loc_rig"]}))

    assert "update_graph_node" in str(excinfo.value)


def test_tools_that_were_not_withheld_still_run(project: Path) -> None:
    execute = _executor(project, frozenset({"plan_commit"}))
    node = json.loads(
        execute("get_graph_node", json.dumps({"node_type": "location", "node_id": "loc_rig"}))
    )

    assert node["name"] == "Anvil Nine"


def test_nothing_is_withheld_by_default(project: Path) -> None:
    """Ordinary chat turns keep the whole surface."""
    execute = _executor(project)

    # Reaches the tool rather than the block; the KeyError is the tool's own
    # argument validation, which proves it was not refused up front.
    with pytest.raises(Exception) as excinfo:
        execute("plan_commit", json.dumps({}))
    assert "not available for this request" not in str(excinfo.value)


def test_an_unknown_tool_still_reports_unknown(project: Path) -> None:
    with pytest.raises(ValueError, match="unknown tool"):
        _executor(project)("no_such_tool", "{}")
