"""A gate change request must be pointed at tools the project actually has.

Observed live on a fresh trailer project (2026-08-07, direct-graph-v5): asked
at the World gate to rename a rig and move a character's scar, Morpheus replied

    Reference lookup found loc_anvil_nine and cast_ines_varo, but no graph
    nodes, manifest blocks, or frames were updated.

It resolved both targets and then applied nothing. The gate prompt hard-coded
"skeleton -> outline/manifest text (edit_skeleton_section,
update_manifest_frame_blocks)" for every project, and a direct-v5 project has
neither outline_skeleton.md nor creative_output/manifest.md — so the agent was
steered at artifacts that do not exist there.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.ensemble.spec import PIPELINE_ENGINE
from web.sidecar_chat_runtime import _DIRECT_GRAPH_GATE_SCOPE_HINTS, _gate_scope_hints


def test_story_atom_project_uses_native_graph_tools_without_v5(tmp_path: Path) -> None:
    project = tmp_path / "native"
    graph = project / "story_atom" / "sa" / "graph" / "project_graph.json"
    graph.parent.mkdir(parents=True)
    graph.write_text('{"nodes":[{"cid":"cast_ada","fields":{"name":"Ada"}}]}', encoding="utf-8")

    hints = _gate_scope_hints(project)

    assert hints == _DIRECT_GRAPH_GATE_SCOPE_HINTS
    assert "Story Atom native" in hints


@pytest.mark.parametrize(
    "banned",
    ["outline_skeleton.md", "creative_output/manifest.md"],
)
def test_direct_hints_do_not_send_the_agent_to_absent_files(banned: str) -> None:
    """The direct-v5 hints may mention these only as things that do NOT exist."""
    text = _DIRECT_GRAPH_GATE_SCOPE_HINTS
    assert banned in text
    assert "no outline_skeleton.md and no creative_output/manifest.md" in text
