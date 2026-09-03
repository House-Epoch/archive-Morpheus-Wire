"""Dialogue de-duplication for Outline/Script rendering."""

from __future__ import annotations

from web.workspace_dialogue import dedupe_dialogue_records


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


