"""A text edit must be applyable at any stage, and must dirty what it affects.

Two properties the product depends on and the agent must be able to rely on:

1. Editing node text (a name, a description, wardrobe wording) is a direct
   graph write. It costs nothing, so it must not require the
   plan_preview/plan_commit ceremony — that path resolves references to FRAMES,
   so prose on a world/story/scene/beat node can never resolve through it.
   Live, the agent kept routing renames through it and reporting "the plan
   preview flagged missing references ... the commit failed because the
   preview expired".

2. The edit marks the node dirty and the dirt trickles downstream, so the
   media built from that text can be re-rendered afterwards. Without this an
   edit is cosmetic: the words change and the pictures keep showing the old
   thing forever.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.ensemble.spec import PIPELINE_ENGINE


def _graph() -> dict:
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
        "frames": [
            {
                "frame_id": "f_001",
                "beat_id": "beat_1",
                "scene_id": "scene_1",
                "location_id": "loc_rig",
                "visible_entity_ids": ["cast_ines"],
            }
        ],
        "cast": [{"cast_id": "cast_ines", "name": "Ines Varo", "description": "scar on left hand"}],
        "props": [],
        "locations": [{"location_id": "loc_rig", "name": "Anvil Nine"}],
        "beats": [{"beat_id": "beat_1", "scene_id": "scene_1", "ordinal": 1}],
        "scenes": [{"scene_id": "scene_1", "title": "Descent", "ordinal": 1}],
        "dialogue": [],
        "dirty": [],
    }


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    (root / "graph").mkdir(parents=True)
    (root / "graph" / "narrative_graph.v5.json").write_text(
        json.dumps(_graph()), encoding="utf-8"
    )
    return root


def _dirty(root: Path) -> set[tuple[str, str]]:
    payload = json.loads(
        (root / "graph" / "narrative_graph.v5.json").read_text(encoding="utf-8")
    )
    return {(d["kind"], d["target_id"]) for d in payload.get("dirty") or []}


def _resolved(root: Path) -> dict:
    """The graph as the product reads it: authored base with injects resolved.

    Morpheus edits by injection rather than in place, so an agent edit survives
    a phase re-run instead of being overwritten by it. The base file therefore
    keeps what Story Atom authored, and both readers that matter resolve the
    injects on top of it -- ``web/workspace_graph_v5.py`` for the Studio and
    ``resolve_injects`` in ``media_runtime`` for the render. Asserting against
    the raw file would test a layer no consumer looks at.
    """
    from pipeline.agent.graph_sdk import resolve_injects
    from pipeline.graph.v5.models import NarrativeGraphV5

    raw = (root / "graph" / "narrative_graph.v5.json").read_text(encoding="utf-8")
    resolved = resolve_injects(NarrativeGraphV5.model_validate_json(raw))
    return resolved.model_dump(mode="json")


def _executor(root: Path):
    from pipeline.llm.project_tools import make_project_tool_executor

    return make_project_tool_executor(
        project_root=root, repo_root=Path.cwd(), skills_dir=Path.cwd()
    )


def test_a_node_text_edit_applies_without_any_preview(project: Path) -> None:
    """update_graph_node alone changes the graph — no preview, no commit."""
    out = json.loads(
        _executor(project)(
            "update_graph_node",
            json.dumps(
                {
                    "node_type": "location",
                    "node_id": "loc_rig",
                    "updates": {"name": "Deepwater Sixteen"},
                }
            ),
        )
    )
    assert out.get("committed") is True, out
    assert not out.get("error"), out

    assert _resolved(project)["locations"][0]["name"] == "Deepwater Sixteen"


def test_the_edit_dirties_the_node_and_its_downstream(project: Path) -> None:
    """The trickle-down: an entity edit must reach the frames built from it.

    Without this the words change and the rendered frame keeps showing the old
    wardrobe forever, with nothing recording that it is now stale.
    """
    assert _dirty(project) == set(), "fixture must start clean"

    _executor(project)(
        "update_graph_node",
        json.dumps(
            {
                "node_type": "cast",
                "node_id": "cast_ines",
                "updates": {"description": "burn scar on right forearm"},
            }
        ),
    )

    dirty = _dirty(project)
    assert ("entity", "cast_ines") in dirty, "the edited node itself must be dirty"
    assert ("frame", "f_001") in dirty, (
        "the frame showing this cast member must be dirty so it can re-render"
    )


def test_cast_appearance_prose_lands_in_phenotype(project: Path) -> None:
    """CastNode has no prose field; appearance belongs in `phenotype`.

    Every key here used to be rejected with "no field in this update is
    writable on the graph-v5 cast model" — the live "model error on the cast
    node" that stopped a scar edit from ever applying.
    """
    _executor(project)(
        "update_graph_node",
        json.dumps(
            {
                "node_type": "cast",
                "node_id": "cast_ines",
                "updates": {"description": "burn scar on right forearm"},
            }
        ),
    )
    node = _resolved(project)["cast"][0]
    assert node["phenotype"]["appearance"] == "burn scar on right forearm"


def test_editing_appearance_keeps_the_other_descriptors(project: Path) -> None:
    """The fold is a merge: hair_length and height must survive it."""
    executor = _executor(project)
    executor(
        "update_graph_node",
        json.dumps(
            {
                "node_type": "cast",
                "node_id": "cast_ines",
                "updates": {"phenotype": {"hair_length": "cropped"}},
            }
        ),
    )
    executor(
        "update_graph_node",
        json.dumps(
            {
                "node_type": "cast",
                "node_id": "cast_ines",
                "updates": {"appearance": "burn scar on right forearm"},
            }
        ),
    )
    phenotype = _resolved(project)["cast"][0]["phenotype"]
    assert phenotype["hair_length"] == "cropped"
    assert phenotype["appearance"] == "burn scar on right forearm"


def test_editing_text_after_approval_is_still_allowed(project: Path) -> None:
    """Every gate in the fixture is approved; the edit must still apply.

    Text has to stay editable at every stage — a project that locks its prose
    once a gate is signed off cannot be revised, only restarted.
    """
    _executor(project)(
        "update_graph_node",
        json.dumps(
            {
                "node_type": "scene",
                "node_id": "scene_1",
                "updates": {"title": "The Descent"},
            }
        ),
    )
    assert _resolved(project)["scenes"][0]["title"] == "The Descent"
    assert ("frame", "f_001") in _dirty(project)
