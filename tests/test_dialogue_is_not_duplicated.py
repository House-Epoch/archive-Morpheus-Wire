"""One saying, one row — however many frames it is carried on.

A dialogue line that spans frames is recorded on every frame it covers. The
frame walk in ``_graph_dialogue_lines`` emitted a row per frame, so the Script
tab and the timeline both painted the same line two or three times over (live
2026-08-21).

The bug survived its own coverage because every existing assertion keys rows
into a dict by ``dialogueId`` before looking at them, which collapses duplicates
before they can be counted. Everything here counts a list.
"""
from __future__ import annotations

import json
from pathlib import Path

from web.workspace_dialogue import (
    _build_dialogue_blocks,
    _graph_dialogue_lines,
    dedupe_dialogue_records,
)

SPAN = ("frame_a", "frame_b", "frame_c")


def _graph_with_one_line_spanning(*frame_ids: str) -> dict:
    """A projected graph where a single saying is carried on several frames.

    This is the shape ``_graph_dialogue_lines`` consumes: registries keyed by
    id, plus a frame order. Each frame carries the same turn, which is what a
    multi-frame span looks like once projected.
    """
    turn = {"text": "Hold the line.", "cast_id": "cast_1", "dialogue_id": "dlg_1"}
    return {
        "cast": {"cast_1": {"name": "Kaelin"}},
        "frame_order": list(frame_ids),
        "frames": {
            frame_id: {"dialogue": [turn], "dialogue_ids": ["dlg_1"]}
            for frame_id in frame_ids
        },
        "dialogue": {},
    }


def test_a_line_carried_on_three_frames_is_one_row() -> None:
    rows = _graph_dialogue_lines(_graph_with_one_line_spanning(*SPAN))

    assert [row["dialogueId"] for row in rows] == ["dlg_1"]


def test_the_row_keeps_the_frame_the_line_was_placed_on() -> None:
    # Collapsing the repeats must not cost the placement: the first frame in
    # order is the one it was placed on, and that is what the timeline reads.
    rows = _graph_dialogue_lines(_graph_with_one_line_spanning(*SPAN))

    assert rows[0]["primaryVisualFrame"] == "frame_a"


def test_two_speakers_in_one_frame_stay_two_rows() -> None:
    # The guard keys on the dialogue id, so it must not collapse distinct
    # sayings that happen to share a frame.
    graph = {
        "cast": {"cast_1": {"name": "Kaelin"}, "cast_2": {"name": "Veyra"}},
        "frame_order": ["frame_a"],
        "frames": {
            "frame_a": {
                "dialogue": [
                    {"text": "Hold the line.", "cast_id": "cast_1", "dialogue_id": "dlg_1"},
                    {"text": "It is already gone.", "cast_id": "cast_2", "dialogue_id": "dlg_2"},
                ],
            }
        },
        "dialogue": {},
    }

    rows = _graph_dialogue_lines(graph)

    assert [row["dialogueId"] for row in rows] == ["dlg_1", "dlg_2"]


def test_the_same_line_said_twice_is_still_said_twice() -> None:
    # Two separate sayings of the same words are two rows, because they are two
    # ids. Deduping on speaker+text instead of id is what once deleted the
    # second "No." out of a scene.
    graph = {
        "cast": {"cast_1": {"name": "Kaelin"}},
        "frame_order": ["frame_a", "frame_b"],
        "frames": {
            "frame_a": {
                "dialogue": [{"text": "No.", "cast_id": "cast_1", "dialogue_id": "dlg_1"}],
            },
            "frame_b": {
                "dialogue": [{"text": "No.", "cast_id": "cast_1", "dialogue_id": "dlg_2"}],
            },
        },
        "dialogue": {},
    }

    rows = _graph_dialogue_lines(graph)

    assert [row["dialogueId"] for row in rows] == ["dlg_1", "dlg_2"]


def test_the_render_boundary_collapses_a_repeated_id_from_any_source(tmp_path: Path) -> None:
    """`dialogue.json` is a third source, and it was never deduped either.

    `_build_dialogue_blocks` reads the script socket, then `dialogue.json`, then
    the graph. `dedupe_dialogue_records` names Script and timeline in its own
    docstring but was not called on any of the three.
    """
    (tmp_path / "dialogue.json").write_text(
        json.dumps(
            {
                "dialogue": [
                    {"dialogueId": "dlg_1", "line": "Hold the line.", "speaker": "Kaelin"},
                    {"dialogueId": "dlg_1", "line": "Hold the line.", "speaker": "Kaelin"},
                    {"dialogueId": "dlg_2", "line": "It is already gone.", "speaker": "Veyra"},
                ]
            }
        ),
        encoding="utf-8",
    )
    storyboard_frames = [
        {"id": "frame_a", "sequence": 1, "dialogueIds": ["dlg_1"]},
        {"id": "frame_b", "sequence": 2, "dialogueIds": ["dlg_2"]},
    ]

    blocks = _build_dialogue_blocks(tmp_path, [], storyboard_frames)

    assert [block["id"] for block in blocks] == ["dlg_1", "dlg_2"]


def test_the_dedupe_helper_keys_on_id_alone() -> None:
    # Guarding the property the two fixes depend on, since a speaker+text key
    # here would silently start deleting real repeated lines again.
    records = [
        {"dialogueId": "dlg_1", "line": "No."},
        {"dialogueId": "dlg_2", "line": "No."},
        {"dialogueId": "dlg_1", "line": "No."},
    ]

    assert [row["dialogueId"] for row in dedupe_dialogue_records(records)] == ["dlg_1", "dlg_2"]
