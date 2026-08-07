"""An entity that exists but has no frames yet is not a missing reference.

Observed live (2026-08-07) at the World gate of a fresh trailer, where nothing
has been framed yet. Asked to rename a rig and move a character's scar,
Morpheus reported:

    Plan preview found zero matches for Anvil Nine, Deepwater Sixteen, or
    Captain Ines Varo, so nothing could be scoped, and the commit failed with
    a preview-not-found error.

Both nodes were present in the graph. `plan_edit` resolves references to
FRAMES, and with zero frames every entity fell into `missing_refs` — so the
agent was told the nodes did not exist and abandoned an edit it could have
applied directly with update_graph_node.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.ensemble.spec import PIPELINE_ENGINE


def _graph(*, with_frames: bool) -> dict:
    return {
        "schema_version": 5,
        "project": {
            "project_id": "p",
            "pipeline_engine": PIPELINE_ENGINE,
            "gates": [
                {"name": n, "status": "approved", "revision": 1}
                for n in ("outline", "entity", "references", "script", "timeline", "video")
            ],
        },
        "frames": (
            [
                {
                    "frame_id": "f_001",
                    "beat_id": "beat_1",
                    "scene_id": "scene_1",
                    "location_id": "loc_anvil_nine",
                    "visible_entity_ids": ["cast_ines_varo"],
                }
            ]
            if with_frames
            else []
        ),
        "cast": [{"cast_id": "cast_ines_varo", "name": "Ines Varo"}],
        "props": [],
        "locations": [{"location_id": "loc_anvil_nine", "name": "Anvil Nine"}],
        "beats": [{"beat_id": "beat_1", "scene_id": "scene_1", "ordinal": 1}],
        "scenes": [{"scene_id": "scene_1", "title": "Descent", "ordinal": 1}],
        "dialogue": [],
        "dirty": [],
    }


@pytest.fixture
def project(tmp_path: Path):
    def _make(*, with_frames: bool) -> Path:
        root = tmp_path / ("framed" if with_frames else "unframed")
        (root / "graph").mkdir(parents=True)
        (root / "graph" / "narrative_graph.v5.json").write_text(
            json.dumps(_graph(with_frames=with_frames)), encoding="utf-8"
        )
        return root

    return _make


def _plan_edit(root: Path, ref: str) -> dict:
    from pipeline.llm.project_tools import make_project_tool_executor

    execute = make_project_tool_executor(
        project_root=root, repo_root=Path.cwd(), skills_dir=Path.cwd()
    )
    return json.loads(
        execute("plan_edit", json.dumps({"request": "rename it", "target_refs": [ref]}))
    )


def test_frameless_entity_is_reported_as_resolved_not_missing(project) -> None:
    payload = _plan_edit(project(with_frames=False), "cast_ines_varo")

    assert payload["missing_refs"] == [], "an existing node must never read as missing"
    assert [item["ref"] for item in payload["resolved_without_frames"]] == [
        "cast_ines_varo"
    ]
    # The summary is what the model reads; it must say the node can still be edited.
    assert "update_graph_node" in payload["summary"]
    assert "no frames yet" in payload["summary"]


def test_a_genuinely_unknown_reference_is_still_missing(project) -> None:
    payload = _plan_edit(project(with_frames=False), "zzz_total_nonsense")

    assert payload["missing_refs"] == ["zzz_total_nonsense"]
    assert payload["resolved_without_frames"] == []


def test_a_fuzzy_hit_with_no_frames_is_not_promoted_to_resolved(project) -> None:
    """resolve_reference matches loosely; do not launder a guess into a target.

    On a project with one cast member, the invented id `cast_nobody_at_all`
    comes back as `cast:cast_ines_varo`. With zero frames there is nothing to
    sanity-check that against, so it must stay missing — otherwise the agent
    gets a confident-looking target it never asked for and edits the wrong
    entity.
    """
    payload = _plan_edit(project(with_frames=False), "cast_nobody_at_all")

    assert payload["missing_refs"] == ["cast_nobody_at_all"]
    assert payload["resolved_without_frames"] == []


def test_an_exact_name_with_no_frames_is_resolved(project) -> None:
    """Naming the node outright is what earns the promotion."""
    payload = _plan_edit(project(with_frames=False), "Anvil Nine")

    assert payload["missing_refs"] == []
    assert [i["resolved_as"] for i in payload["resolved_without_frames"]] == [
        "location:loc_anvil_nine"
    ]


@pytest.mark.parametrize(
    "phrasing",
    ["Captain Ines Varo", "ines varo", "Ines"],
)
def test_a_human_phrasing_of_the_name_resolves(project, phrasing: str) -> None:
    """People add titles and drop surnames; that is still naming the node.

    Requiring an exact string stalled the live World-gate edit: the location
    resolved and the cast did not, purely because the request said "Captain
    Ines Varo" for a node named "Ines Varo".
    """
    payload = _plan_edit(project(with_frames=False), phrasing)

    assert payload["missing_refs"] == []
    assert [i["resolved_as"] for i in payload["resolved_without_frames"]] == [
        "cast:cast_ines_varo"
    ]


def test_an_entity_with_frames_still_resolves_to_them(project) -> None:
    """The normal path is unchanged: frames resolve as frames."""
    payload = _plan_edit(project(with_frames=True), "cast_ines_varo")

    assert payload["resolved_frame_ids"] == ["f_001"]
    assert payload["resolved_without_frames"] == []
    assert payload["missing_refs"] == []


def test_preview_of_a_frameless_entity_stays_ready(project) -> None:
    """`needs_review` is for unresolved targets, not for un-framed ones."""
    from pipeline.llm.project_tools import make_project_tool_executor

    root = project(with_frames=False)
    execute = make_project_tool_executor(
        project_root=root, repo_root=Path.cwd(), skills_dir=Path.cwd()
    )
    payload = json.loads(
        execute(
            "plan_preview",
            json.dumps({"request": "rename", "target_refs": ["loc_anvil_nine"]}),
        )
    )
    assert payload["status"] == "ready"
    assert payload["missing_refs"] == []
