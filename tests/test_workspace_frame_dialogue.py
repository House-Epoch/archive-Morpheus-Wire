from __future__ import annotations

import json

import web.workspace_api as workspace_api
from web.workspace_dialogue import (
    _build_dialogue_blocks,
    _frame_dialogue_records_from_graph,
    _graph_dialogue_lines,
)


def _write_graph(project_dir, graph: dict) -> None:
    graph_path = project_dir / "graph" / "narrative_graph.json"
    graph_path.parent.mkdir(parents=True, exist_ok=True)
    graph_path.write_text(json.dumps(graph), encoding="utf-8")


def _frame_owned_graph() -> dict:
    return {
        "frames": {
            "f_001": {
                "frame_id": "f_001",
                "scene_id": "beat_1",
                "parent_beat_id": "beat_1",
                "sequence_index": 0,
                "is_dialogue": True,
                "dialogue": [
                    {
                        "speaker_tag": "Nova",
                        "cast_id": "cast_nova",
                        "tone_delivery": "hushed",
                        "text": "They're early.",
                        "text_coordinate": "dlg_f_001_01",
                    }
                ],
                "dialogue_environment": {
                    "medium": "radio",
                    "intensity": "quiet",
                    "atmosphere": ["static"],
                },
                "estimated_dialogue_duration_sec": 5.0,
                "primary_clip_duration_sec": 4.0,
                "video_extension_required": True,
                "video_extension_count": 1,
                "video_extension_total_duration_sec": 7.0,
                "video_extension_paths": ["video/extensions/f_001_ext_001.mp4"],
                "video_extension_prompts": ["Continue: They're early."],
            },
            "f_002": {
                "frame_id": "f_002",
                "scene_id": "beat_1",
                "parent_beat_id": "beat_1",
                "sequence_index": 1,
                "dialogue_ids": ["dlg_f_001_01"],
            },
        },
        "frame_order": ["f_001", "f_002"],
        "dialogue": {},
        "dialogue_order": [],
    }


def test_workspace_dialogue_lines_read_frame_owned_dialogue() -> None:
    graph = _frame_owned_graph()

    lines = _graph_dialogue_lines(graph)

    assert len(lines) == 1
    assert lines[0]["dialogueId"] == "dlg_f_001_01"
    assert lines[0]["line"] == "They're early."
    assert lines[0]["castId"] == "cast_nova"
    assert lines[0]["primaryVisualFrame"] == "f_001"
    assert lines[0]["reactionFrameIds"] == ["f_002"]
    assert lines[0]["videoExtensionRequired"] is True
    assert lines[0]["videoExtensionPrompt"] == "Continue: They're early."


def test_workspace_dialogue_blocks_fallback_to_frame_owned_graph(tmp_path) -> None:
    _write_graph(tmp_path, _frame_owned_graph())
    timeline_frames = [
        {"id": "f_001", "sequence": 1, "duration": 4.0, "dialogueId": "dlg_f_001_01"},
        {"id": "f_002", "sequence": 2, "duration": 4.0, "dialogueId": "dlg_f_001_01"},
    ]

    blocks = _build_dialogue_blocks(tmp_path, timeline_frames)

    assert len(blocks) == 1
    assert blocks[0]["id"] == "dlg_f_001_01"
    assert blocks[0]["text"] == "They're early."
    assert blocks[0]["linkedFrameIds"] == ["f_001", "f_002"]
    assert blocks[0]["reactionFrameIds"] == ["f_002"]
    assert blocks[0]["videoExtensionRequired"] is True


def _v5_shaped_graph() -> dict:
    """The registries the workspace projects out of a graph-v5 project.

    Field names taken from `pipeline.graph.v5.models`: a DialogueLine carries
    `text`/`speaker_id`/`delivery` and no frame pointer at all, and the
    placement lives on `FrameNode.dialogue_ids` — "Story Atom places every
    spoken line on the moment that speaks it".
    """
    return {
        "frames": {
            "f_001": {
                "frame_id": "f_001",
                "scene_id": "scene_1",
                "parent_beat_id": "beat_1",
                "sequence_index": 0,
                "dialogue_ids": ["dlg_001"],
            },
            "f_002": {
                "frame_id": "f_002",
                "scene_id": "scene_1",
                "parent_beat_id": "beat_1",
                "sequence_index": 1,
                "dialogue_ids": ["dlg_001", "dlg_002"],
            },
        },
        "frame_order": ["f_001", "f_002"],
        "dialogue": {
            "dlg_001": {
                "dialogue_id": "dlg_001",
                "speaker_id": "cast_kaelin",
                "text": "The bridges are dying and nobody wants to hear it.",
                "delivery": "flat",
            },
            "dlg_002": {
                "dialogue_id": "dlg_002",
                "speaker_id": "cast_veyra",
                "text": "We have listened to those bridges for six hundred years.",
                "delivery": "measured",
            },
        },
        "dialogue_order": ["dlg_001", "dlg_002"],
    }


def test_v5_dialogue_survives_its_own_field_names(tmp_path) -> None:
    """A v5 line has `text`, not `line`.

    This reader was written against the legacy shape and never read `text`,
    `speaker_id` or `delivery`, so every row came out with an empty line and
    was dropped by the filter at the end of `_graph_dialogue_lines`. Live on
    2026-08-05 that was zero dialogue blocks on every v5 project of every
    scope, while the graph held the lines the whole time.
    """
    _write_graph(tmp_path, _v5_shaped_graph())

    lines = {row["dialogueId"]: row for row in _graph_dialogue_lines(_v5_shaped_graph())}

    assert set(lines) == {"dlg_001", "dlg_002"}
    assert lines["dlg_001"]["line"] == "The bridges are dying and nobody wants to hear it."
    assert lines["dlg_001"]["castId"] == "cast_kaelin"
    assert lines["dlg_001"]["performanceDirection"] == "flat"


def test_v5_placement_comes_from_the_frame_that_speaks_it(tmp_path) -> None:
    # A v5 DialogueLine carries no frame pointer; `frame.dialogue_ids` is the
    # assignment, and it is the only thing that says which picture speaks.
    lines = {row["dialogueId"]: row for row in _graph_dialogue_lines(_v5_shaped_graph())}

    assert lines["dlg_001"]["primaryVisualFrame"] == "f_001"
    assert lines["dlg_001"]["startFrameId"] == "f_001"
    # Spoken across both frames, so the span ends on the last one that holds it.
    assert lines["dlg_001"]["endFrameId"] == "f_002"
    # Placed on one frame only.
    assert lines["dlg_002"]["primaryVisualFrame"] == "f_002"
    assert lines["dlg_002"]["endFrameId"] == "f_002"


def test_v5_lines_reach_the_blocks_a_comic_renders(tmp_path) -> None:
    # End to end for the comic case: v5 field names, placement off the frames,
    # and panels rather than timeline frames as the index.
    _write_graph(tmp_path, _v5_shaped_graph())
    storyboard_frames = [
        {"id": "f_001", "sequence": 1, "dialogueIds": ["dlg_001"]},
        {"id": "f_002", "sequence": 2, "dialogueIds": ["dlg_001", "dlg_002"]},
    ]

    blocks = {block["id"]: block for block in _build_dialogue_blocks(tmp_path, [], storyboard_frames)}

    assert set(blocks) == {"dlg_001", "dlg_002"}
    assert blocks["dlg_001"]["text"] == "The bridges are dying and nobody wants to hear it."
    assert blocks["dlg_001"]["character"] == "cast_kaelin"
    assert blocks["dlg_001"]["linkedFrameIds"] == ["f_001", "f_002"]
    assert blocks["dlg_002"]["linkedFrameIds"] == ["f_002"]


def test_a_comic_keeps_its_dialogue_though_it_renders_no_timeline_frames(tmp_path) -> None:
    """The comic case: panels exist, clips never will.

    A comic draws pages and renders no clips, so `timelineFrames` is empty for
    the life of the project. Indexing only that list left every line with no
    frame to hang on and the `not linked_frame_ids` guard dropped all of them —
    live on 2026-08-05 a comic with four authored lines and drawn speech
    balloons reported zero dialogue blocks. Its panels are storyboard frames,
    and those carry the same `dialogue_ids` linkage.
    """
    _write_graph(tmp_path, _frame_owned_graph())
    storyboard_frames = [
        # No `duration`: a drawn panel has none, and this used to KeyError.
        {"id": "f_001", "sequence": 1, "dialogueIds": ["dlg_f_001_01"]},
        {"id": "f_002", "sequence": 2, "dialogueIds": ["dlg_f_001_01"]},
    ]

    blocks = _build_dialogue_blocks(tmp_path, [], storyboard_frames)

    assert len(blocks) == 1
    assert blocks[0]["id"] == "dlg_f_001_01"
    assert blocks[0]["text"] == "They're early."
    assert blocks[0]["linkedFrameIds"] == ["f_001", "f_002"]
    # A panel carries no duration, so the block falls back rather than
    # reporting a zero-length line.
    assert blocks[0]["duration"] > 0


def test_a_timeline_frame_still_wins_the_index_when_both_lists_hold_it(tmp_path) -> None:
    # Film and trailer emit the same frame on both lists; the timeline entry is
    # the one with a real duration, so it must be the one that lands.
    _write_graph(tmp_path, _frame_owned_graph())
    timeline_frames = [
        {"id": "f_001", "sequence": 1, "duration": 4.0, "dialogueId": "dlg_f_001_01"},
        {"id": "f_002", "sequence": 2, "duration": 4.0, "dialogueId": "dlg_f_001_01"},
    ]
    storyboard_frames = [
        {"id": "f_001", "sequence": 1, "dialogueIds": ["dlg_f_001_01"]},
        {"id": "f_002", "sequence": 2, "dialogueIds": ["dlg_f_001_01"]},
    ]

    blocks = _build_dialogue_blocks(tmp_path, timeline_frames, storyboard_frames)

    assert len(blocks) == 1
    assert blocks[0]["duration"] == 8.0


def test_omitting_storyboard_frames_keeps_the_old_behaviour(tmp_path) -> None:
    # The argument is optional so every other caller is unchanged.
    _write_graph(tmp_path, _frame_owned_graph())
    timeline_frames = [
        {"id": "f_001", "sequence": 1, "duration": 4.0, "dialogueId": "dlg_f_001_01"},
    ]

    assert _build_dialogue_blocks(tmp_path, timeline_frames)[0]["id"] == "dlg_f_001_01"


def test_workspace_reaction_frame_context_resolves_frame_owned_dialogue() -> None:
    graph = _frame_owned_graph()

    records = _frame_dialogue_records_from_graph(graph["frames"]["f_002"], graph)

    # dialogueId rides along on every record resolved through frame.dialogue_ids
    # (174f0b2) so the Outline and Script surfaces can collapse re-linked copies
    # of the same line by id instead of by speaker+text.
    assert records == [
        {
            "speaker": "Nova",
            "castId": "cast_nova",
            "line": "They're early.",
            "performanceNote": "hushed",
            "dialogueId": "dlg_f_001_01",
        }
    ]


def test_workspace_api_reexports_workspace_dialogue_helpers() -> None:
    assert workspace_api._build_dialogue_blocks is _build_dialogue_blocks
    assert workspace_api._frame_dialogue_records_from_graph is _frame_dialogue_records_from_graph
    assert workspace_api._graph_dialogue_lines is _graph_dialogue_lines
