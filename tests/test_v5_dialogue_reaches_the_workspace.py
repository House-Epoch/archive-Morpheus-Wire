"""A graph-v5 project's dialogue, through the real projection.

The existing coverage fed hand-built legacy-shaped registries straight into
`_graph_dialogue_lines`, which skips `project_graph_v5_for_workspace` — the
step that actually turns a v5 graph into what that reader consumes. So the
tests passed while live reported zero dialogue blocks on every v5 project.

This starts from a v5 graph on disk, exactly as `load_graph_v5` returns it.
"""
from __future__ import annotations

import json
from pathlib import Path

from web.workspace_dialogue import _build_dialogue_blocks, _graph_dialogue_lines
from web.workspace_graph_data import load_workspace_graph_data


def _v5_graph() -> dict:
    """The shape the comic on the instance actually had."""
    return {
        # Int, not "5": load_graph_v5 rejects anything else and returns {}.
        "schema_version": 5,
        "project": {
            "project_id": "p1",
            "title": "Trace",
            "scope": "comic",
            "pipeline_engine": "ensemble_v0_2_1",
        },
        "cast": [
            {"cast_id": "cast_1", "name": "Kaelin"},
            {"cast_id": "cast_2", "name": "Veyra"},
        ],
        "scenes": [{"scene_id": "scene_1", "ordinal": 1, "title": "The Drifting Canopies"}],
        "beats": [{"beat_id": "beat_1", "scene_id": "scene_1", "ordinal": 1}],
        "frames": [
            {
                "frame_id": "frame_a",
                "beat_id": "beat_1",
                "scene_id": "scene_1",
                "dialogue_ids": ["dlg_1"],
            },
            {
                "frame_id": "frame_b",
                "beat_id": "beat_1",
                "scene_id": "scene_1",
                "dialogue_ids": ["dlg_2"],
            },
        ],
        "dialogue": [
            {
                "dialogue_id": "dlg_1",
                "speaker_id": "cast_1",
                "text": "The bridges are dying and nobody wants to hear it.",
                "delivery": "flat",
            },
            {
                "dialogue_id": "dlg_2",
                "speaker_id": "cast_2",
                "text": "We have listened to those bridges for six hundred years.",
                "delivery": "measured",
            },
        ],
    }


def _write_v5(project_dir: Path, graph: dict) -> None:
    path = project_dir / "graph" / "narrative_graph.v5.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(graph), encoding="utf-8")


def test_the_dialogue_reader_loads_the_same_graph_the_workspace_does(tmp_path: Path) -> None:
    """The shadowed loader, asserted directly.

    `workspace_dialogue` defined its own `_graph_data` reading only
    `graph/narrative_graph.json`, while `workspace_snapshot` imports
    `load_workspace_graph_data` under that same alias. Same name, two loaders,
    and the dialogue one could not see a v5 graph at all — which is invisible
    from either module on its own.
    """
    import web.workspace_dialogue as workspace_dialogue

    _write_v5(tmp_path, _v5_graph())

    assert workspace_dialogue._graph_data(tmp_path) == load_workspace_graph_data(tmp_path)
    # And it is not empty, so the equality above is not two blanks agreeing.
    assert workspace_dialogue._graph_data(tmp_path).get("dialogue")


def test_the_projection_hands_the_reader_dialogue_it_can_use(tmp_path: Path) -> None:
    _write_v5(tmp_path, _v5_graph())

    projected = load_workspace_graph_data(tmp_path)

    assert projected.get("dialogue"), "v5 dialogue did not survive the projection"
    assert set(projected["dialogue"]) == {"dlg_1", "dlg_2"}
    assert projected.get("frames"), "v5 frames did not survive the projection"


def test_v5_dialogue_becomes_lines(tmp_path: Path) -> None:
    _write_v5(tmp_path, _v5_graph())

    rows = {row["dialogueId"]: row for row in _graph_dialogue_lines(load_workspace_graph_data(tmp_path))}

    assert set(rows) == {"dlg_1", "dlg_2"}
    assert rows["dlg_1"]["line"] == "The bridges are dying and nobody wants to hear it."
    assert rows["dlg_1"]["castId"] == "cast_1"
    # Placement comes from FrameNode.dialogue_ids -- the moment that speaks it.
    assert rows["dlg_1"]["primaryVisualFrame"] == "frame_a"
    assert rows["dlg_2"]["primaryVisualFrame"] == "frame_b"


def test_v5_dialogue_reaches_the_blocks_a_comic_renders(tmp_path: Path) -> None:
    _write_v5(tmp_path, _v5_graph())
    # A comic renders no clips, so only panels exist.
    storyboard_frames = [
        {"id": "frame_a", "sequence": 1, "dialogueIds": ["dlg_1"]},
        {"id": "frame_b", "sequence": 2, "dialogueIds": ["dlg_2"]},
    ]

    blocks = {b["id"]: b for b in _build_dialogue_blocks(tmp_path, [], storyboard_frames)}

    assert set(blocks) == {"dlg_1", "dlg_2"}
    assert blocks["dlg_1"]["text"] == "The bridges are dying and nobody wants to hear it."
    assert blocks["dlg_1"]["linkedFrameIds"] == ["frame_a"]
