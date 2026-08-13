"""Morpheus is a graph agent; Story Atom's authored-text layer is not its job.

Morpheus reads the graph, changes the graph, and explains the graph. Story Atom
is a separate agent that authors that graph from source text. On a
direct-graph-v5 project the authored-text artifacts do not exist at all — no
outline_skeleton.md, no scene_NN_draft.md, no creative_output/manifest.md — and
nothing rebuilds the graph from prose.

Offering those tools there advertises a way to fail, and the model takes it:
live, a World-gate rename came back "no graph nodes, manifest blocks, or frames
were updated" for a project that has no manifest blocks to update.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.ensemble.spec import PIPELINE_ENGINE
from pipeline.llm.morpheus_agent import MorpheusAgent
from pipeline.llm.project_tools import build_project_tools

LEGACY_TEXT_TOOLS = {
    "edit_skeleton_section",
    "edit_scene_draft",
    "reassemble_creative_output",
    "mark_text_dirty",
    "update_manifest_frame_blocks",
    "refresh_manifest_projection",
}


def _names(**kwargs) -> set[str]:
    return {str(tool.get("name") or "") for tool in build_project_tools(**kwargs)}


def _project(tmp_path: Path, *, direct: bool) -> Path:
    root = tmp_path / ("direct" if direct else "legacy")
    (root / "graph").mkdir(parents=True)
    (root / "graph" / "narrative_graph.v5.json").write_text(
        json.dumps(
            {
                "schema_version": 5,
                "project": {
                    "project_id": "p",
                    **({"pipeline_engine": PIPELINE_ENGINE} if direct else {}),
                },
            }
        ),
        encoding="utf-8",
    )
    return root


def _agent(project: Path) -> MorpheusAgent:
    return MorpheusAgent(
        api_key="test-key",
        project_root=project,
        repo_root=Path.cwd(),
        skills_dir=Path.cwd(),
    )


def test_legacy_text_tools_are_offered_by_default() -> None:
    """A manifest-backed project really does have that text to edit."""
    assert LEGACY_TEXT_TOOLS <= _names()


def test_legacy_text_tools_can_be_withheld() -> None:
    assert not (LEGACY_TEXT_TOOLS & _names(allow_legacy_text_tools=False))


def test_withholding_them_keeps_the_graph_and_media_tools() -> None:
    """Removing the wrong tools must not remove the right ones."""
    names = _names(allow_legacy_text_tools=False)
    for kept in (
        "update_graph_node",
        "update_graph_nodes",
        "get_graph_node",
        "edit_frame",
        "regenerate_frame_image",
        "update_entity_reference_and_propagate",
        "inventory_media",
        "list_missing_media",
        "plan_media_edit",
        "preview_contact_tree",
        "plan_lineage_edit",
        "apply_lineage_edit",
    ):
        assert kept in names, kept


def test_direct_graph_prompt_says_there_is_no_text_layer(tmp_path: Path) -> None:
    text = _agent(_project(tmp_path, direct=True))._legacy_text_pipeline_guidance()

    assert "NO authored-text layer" in text
    assert "update_graph_node" in text
    # It must not advertise the files as editable targets.
    assert "edit_skeleton_section" not in text
    assert "reassemble_creative_output" not in text


def test_legacy_project_still_gets_its_text_tools(tmp_path: Path) -> None:
    text = _agent(_project(tmp_path, direct=False))._legacy_text_pipeline_guidance()

    assert "edit_skeleton_section" in text
    assert "edit_scene_draft" in text


@pytest.mark.parametrize("direct", [True, False])
def test_guidance_keeps_the_bullet_shape(tmp_path: Path, direct: bool) -> None:
    text = _agent(_project(tmp_path, direct=direct))._legacy_text_pipeline_guidance()
    assert text.startswith("  - ")
    assert text.endswith("\n")
