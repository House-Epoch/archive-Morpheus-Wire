"""The agent's graph writes land as injects on a v5 project.

End to end: `update_graph_node` records an inject over Story Atom's output, the
authored value is untouched, the resolved read shows the change, and the nodes
built from it are marked dirty so the media can be re-rendered.

An edit that cannot apply RAISES, because the execute tier's receipt gate reads
a raised tool call as "did not commit". Returning a report of the failure would
let it be narrated as success — the exact bug that gate exists to close.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.ensemble.spec import PIPELINE_ENGINE
from pipeline.llm.project_tools import make_project_tool_executor


def _graph_payload(direct: bool = True) -> dict:
    return {
        "schema_version": 5,
        "project": {
            "project_id": "p",
            **({"pipeline_engine": PIPELINE_ENGINE} if direct else {}),
            "gates": [
                {"name": n, "status": "approved", "revision": 1}
                for n in ("outline", "entity", "references", "script", "timeline", "video")
            ],
        },
        "cast": [{"cast_id": "cast_ines", "name": "Ines Varo"}],
        "locations": [{"location_id": "loc_rig", "name": "Anvil Nine"}],
        "props": [],
        "scenes": [{"scene_id": "scene_1", "title": "Descent", "ordinal": 1}],
        "beats": [{"beat_id": "beat_1", "scene_id": "scene_1", "ordinal": 1,
                   "location_id": "loc_rig"}],
        "frames": [{"frame_id": "f_001", "beat_id": "beat_1", "scene_id": "scene_1",
                    "location_id": "loc_rig", "visible_entity_ids": ["cast_ines"]}],
        "dialogue": [],
        "dirty": [],
        "injects": [],
    }


@pytest.fixture
def project(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    (root / "graph").mkdir(parents=True)
    (root / "graph" / "narrative_graph.v5.json").write_text(
        json.dumps(_graph_payload()), encoding="utf-8"
    )
    return root


def _executor(root: Path):
    return make_project_tool_executor(
        project_root=root, repo_root=Path.cwd(), skills_dir=Path.cwd()
    )


def _stored(root: Path) -> dict:
    return json.loads((root / "graph" / "narrative_graph.v5.json").read_text(encoding="utf-8"))


def test_an_edit_becomes_an_inject_not_an_overwrite(project: Path) -> None:
    receipt = json.loads(
        _executor(project)(
            "update_graph_node",
            json.dumps({"node_type": "location", "node_id": "loc_rig",
                        "updates": {"name": "Deepwater Sixteen"}}),
        )
    )
    stored = _stored(project)

    assert receipt["committed"] is True
    assert len(stored["injects"]) == 1
    assert stored["locations"][0]["name"] == "Anvil Nine", "authored value intact"


def test_the_resolved_read_shows_the_change(project: Path) -> None:
    executor = _executor(project)
    executor(
        "update_graph_node",
        json.dumps({"node_type": "location", "node_id": "loc_rig",
                    "updates": {"name": "Deepwater Sixteen"}}),
    )
    node = json.loads(executor("get_graph_node",
                               json.dumps({"node_type": "location", "node_id": "loc_rig"})))

    assert node["name"] == "Deepwater Sixteen"


def test_the_edit_dirties_what_was_built_from_it(project: Path) -> None:
    """Trickle-down: the frame showing this location must be re-renderable."""
    _executor(project)(
        "update_graph_node",
        json.dumps({"node_type": "location", "node_id": "loc_rig",
                    "updates": {"name": "Deepwater Sixteen"}}),
    )
    dirty = {(d["kind"], d["target_id"]) for d in _stored(project)["dirty"]}

    assert ("entity", "loc_rig") in dirty
    assert ("frame", "f_001") in dirty


def test_an_unwritable_field_raises_rather_than_reporting_failure(project: Path) -> None:
    """The receipt gate reads a raised call as "did not commit".

    Returning a failure report instead would let the turn narrate it as done.
    """
    with pytest.raises(ValueError) as excinfo:
        _executor(project)(
            "update_graph_node",
            json.dumps({"node_type": "cast", "node_id": "cast_ines",
                        "updates": {"backstory": "dockside"}}),
        )

    assert "backstory" in str(excinfo.value)
    assert _stored(project)["injects"] == [], "a refused edit leaves no inject"


def test_a_batch_edit_uses_the_same_path(project: Path) -> None:
    """A batch must not bypass the inject layer and write the base directly."""
    _executor(project)(
        "update_graph_nodes",
        json.dumps({"patches": [
            {"node_type": "location", "node_id": "loc_rig", "updates": {"name": "Deepwater Sixteen"}},
            {"node_type": "cast", "node_id": "cast_ines", "updates": {"name": "Ines Varo-Kest"}},
        ]}),
    )
    stored = _stored(project)

    assert len(stored["injects"]) == 2
    assert stored["locations"][0]["name"] == "Anvil Nine"
    assert stored["cast"][0]["name"] == "Ines Varo"


def test_a_legacy_project_still_writes_in_place(tmp_path: Path) -> None:
    """Only direct-v5 injects. A manifest project has no inject layer."""
    root = tmp_path / "legacy"
    (root / "graph").mkdir(parents=True)
    (root / "graph" / "narrative_graph.v5.json").write_text(
        json.dumps(_graph_payload(direct=False)), encoding="utf-8"
    )

    with pytest.raises(Exception):
        # No legacy graph store here, so the in-place path fails — the point is
        # that it TRIED the in-place path rather than silently injecting.
        _executor(root)(
            "update_graph_node",
            json.dumps({"node_type": "location", "node_id": "loc_rig",
                        "updates": {"name": "x"}}),
        )
    assert json.loads((root / "graph" / "narrative_graph.v5.json").read_text())["injects"] == []
