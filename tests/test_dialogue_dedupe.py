"""Dialogue de-duplication for Outline/Script rendering."""

from __future__ import annotations

from web.workspace_dialogue import dedupe_dialogue_records
from web.workspace_graph_v5 import direct_outline_scenes, render_script_markdown


def test_dedupe_dialogue_records_collapses_repeated_ids_only() -> None:
    records = [
        {"dialogueId": "dlg_1", "speaker": "Nova", "text": "Hold the door."},
        # Same id re-linked on another beat — one paint.
        {"dialogueId": "dlg_1", "speaker": "Nova", "line": "Hold the door."},
        # A DIFFERENT line that happens to read the same. Story Atom gave it
        # its own id, so it is its own line and must survive.
        {"dialogueId": "dlg_2", "speaker": "Nova", "text": "Hold the door."},
        {"speaker": "Kai", "line": "Move."},
        {"speaker": "Kai", "text": "Different line."},
    ]

    out = dedupe_dialogue_records(records)

    assert [item.get("text") or item.get("line") for item in out] == [
        "Hold the door.",
        "Hold the door.",
        "Move.",
        "Different line.",
    ]


def test_a_character_saying_the_same_thing_twice_keeps_both_lines() -> None:
    # The regression this guards: a speaker+text key silenced every repeat
    # after the first, so "No." ... "No." rendered once and the script quietly
    # lost a line with nothing to explain the gap.
    records = [
        {"dialogueId": "dlg_1", "speaker": "Mei", "text": "No."},
        {"dialogueId": "dlg_2", "speaker": "Mei", "text": "No."},
        {"dialogueId": "dlg_3", "speaker": "Mei", "text": "No."},
    ]

    assert len(dedupe_dialogue_records(records)) == 3


def test_two_characters_sharing_a_short_line_both_speak() -> None:
    records = [
        {"dialogueId": "dlg_1", "speaker": "Mei", "text": "Wait."},
        {"dialogueId": "dlg_2", "speaker": "Aud", "text": "Wait."},
    ]

    assert len(dedupe_dialogue_records(records)) == 2


def test_machine_placeholders_are_dropped_but_the_word_no_is_not() -> None:
    records = [
        {"dialogueId": "dlg_1", "speaker": "Mei", "text": "No"},
        {"dialogueId": "dlg_2", "speaker": "Mei", "text": "none"},
        {"dialogueId": "dlg_3", "speaker": "Mei", "text": "silent"},
        {"dialogueId": "dlg_4", "speaker": "Mei", "text": "false"},
    ]

    out = dedupe_dialogue_records(records)

    assert [item["text"] for item in out] == ["No"]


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
                "event_ids": ["evt_chr_0001"],
                "dialogue_ids": ["dlg_shared"],
                "cast_ids": ["cast_nova"],
                "location_ids": ["loc_atrium"],
            }
        ],
        "events": [
            {
                "event_id": "evt_chr_0001",
                "summary": "Nova enters.",
                "dialogue_ids": ["dlg_shared"],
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
