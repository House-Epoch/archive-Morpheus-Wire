"""Dialogue de-duplication for Outline/Script rendering."""

from __future__ import annotations

from web.workspace_dialogue import dedupe_dialogue_records
from web.workspace_graph_v5 import direct_outline_scenes, render_script_markdown


def test_dedupe_dialogue_records_by_id_and_body() -> None:
    records = [
        {"dialogueId": "dlg_1", "speaker": "Nova", "text": "Hold the door."},
        {"dialogueId": "dlg_1", "speaker": "Nova", "line": "Hold the door."},
        {"dialogueId": "dlg_2", "speaker": "Nova", "text": "Hold the door."},
        {"speaker": "Kai", "line": "Move."},
        {"speaker": "Kai", "text": "Move."},
        {"speaker": "Kai", "text": "Different line."},
    ]

    out = dedupe_dialogue_records(records)

    assert [item.get("text") or item.get("line") for item in out] == [
        "Hold the door.",
        "Move.",
        "Different line.",
    ]


def test_outline_and_script_do_not_repeat_shared_beat_dialogue() -> None:
    graph = {
        "schema_version": 5,
        "project": {"pipeline_engine": "ensemble_v0_2_1", "project_id": "p1"},
        "cast": [{"cast_id": "cast_nova", "name": "Nova"}],
        "locations": [{"location_id": "loc_atrium", "name": "Atrium"}],
        "props": [],
        "story": {"narratives": []},
        "dialogue": [
            {
                "dialogue_id": "dlg_shared",
                "speaker_id": "cast_nova",
                "text": "The signal is here.",
            }
        ],
        "scenes": [
            {
                "scene_id": "scene_1",
                "ordinal": 1,
                "title": "Arrival",
                "dialogue_ids": ["dlg_shared"],
                "cast_ids": ["cast_nova"],
                "location_ids": ["loc_atrium"],
            }
        ],
        "beats": [
            {
                "beat_id": "beat_1",
                "scene_id": "scene_1",
                "ordinal": 1,
                "initial_action": "Nova enters.",
                "dialogue_ids": ["dlg_shared"],
            },
            {
                "beat_id": "beat_2",
                "scene_id": "scene_1",
                "ordinal": 2,
                "initial_action": "Nova freezes.",
                # Same line re-linked on a later beat — must not re-render in script.
                "dialogue_ids": ["dlg_shared"],
            },
        ],
        "frames": [],
    }

    scenes = direct_outline_scenes(graph)
    assert len(scenes) == 1
    lines = scenes[0]["dialogueLines"]
    assert len(lines) == 1
    assert lines[0]["text"] == "The signal is here."

    script = render_script_markdown(graph)
    assert script.count("The signal is here.") == 1
    assert script.count("**Nova:** The signal is here.") == 1
