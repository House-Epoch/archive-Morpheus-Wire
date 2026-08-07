"""The execute tier must not name the manifest as primary on a v5 project.

Observed live (2026-08-07) on a fresh direct-graph-v5 trailer. A World-gate
rename resolved `loc_anvil_nine` and `cast_ines_varo` and then executed
nothing, twice. Fixing the gate's *system prompt* to point at the graph was not
enough, because the execute prompt still carried:

    Canonical manifest edits: ... This is the primary write contact point
    because the graph is derived from the manifest. Use graph write tools only
    as legacy fallback when the manifest source is absent.

That line is more specific and is phrased as a rule about precedence, so it
outranked the corrected guidance. Naming the wrong tool as primary is worse
than naming no tool at all.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.ensemble.spec import PIPELINE_ENGINE
from pipeline.llm.morpheus_agent import MorpheusAgent


def _project(tmp_path: Path, *, direct: bool) -> Path:
    project = tmp_path / ("direct" if direct else "legacy")
    (project / "graph").mkdir(parents=True)
    payload = {
        "schema_version": 5,
        "project": {
            "project_id": "p",
            **({"pipeline_engine": PIPELINE_ENGINE} if direct else {}),
        },
    }
    (project / "graph" / "narrative_graph.v5.json").write_text(
        json.dumps(payload), encoding="utf-8"
    )
    return project


def _agent(project: Path) -> MorpheusAgent:
    return MorpheusAgent(
        api_key="test-key",
        project_root=project,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd(),
    )


def test_direct_graph_names_the_graph_as_primary(tmp_path: Path) -> None:
    text = _agent(_project(tmp_path, direct=True))._write_contact_point_guidance()

    assert "source of truth and is the primary write contact point" in text
    assert "update_graph_node" in text
    # The absent tools must be named as not applying. Silence is what let the
    # model reach for them and then declare itself blocked.
    assert "do NOT apply" in text
    assert "update_manifest_frame_blocks" in text


def test_direct_graph_never_calls_the_manifest_primary(tmp_path: Path) -> None:
    text = _agent(_project(tmp_path, direct=True))._write_contact_point_guidance()
    assert "primary write contact point because the graph is derived" not in text
    assert "legacy fallback" not in text


def test_legacy_project_keeps_the_manifest_as_primary(tmp_path: Path) -> None:
    """A manifest-backed project really does derive its graph; do not invert it."""
    text = _agent(_project(tmp_path, direct=False))._write_contact_point_guidance()
    assert "primary write contact point because the graph is derived" in text


def test_unreadable_project_degrades_to_legacy(tmp_path: Path) -> None:
    empty = tmp_path / "empty"
    empty.mkdir()
    agent = _agent(empty)
    assert agent._project_is_direct_graph() is False
    assert "Canonical manifest edits" in agent._write_contact_point_guidance()


@pytest.mark.parametrize("direct", [True, False])
def test_guidance_is_always_a_single_tool_family_bullet(
    tmp_path: Path, direct: bool
) -> None:
    """It is spliced into a bullet list; keep the shape so the list stays readable."""
    text = _agent(_project(tmp_path, direct=direct))._write_contact_point_guidance()
    assert text.startswith("  - ")
    assert text.endswith("\n")
