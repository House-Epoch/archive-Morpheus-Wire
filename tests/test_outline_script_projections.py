"""Outline stays chronicle; Script stays frames. They never morph into each other."""

from __future__ import annotations

from web.workspace_graph_v5 import direct_outline_scenes, direct_script_scenes


def _graph() -> dict:
    return {
        "schema_version": 5,
        "project": {"pipeline_engine": "ensemble_v0_2_1"},
        "cast": [{"cast_id": "cast_bowen", "name": "Bowen"}],
        "locations": [{"location_id": "loc_studio", "name": "United Western Recorders"}],
        "scenes": [
            {
                "scene_id": "scene_0003",
                "ordinal": 3,
                "title": "United Western Recorders",
                "location_ids": ["loc_studio"],
                "cast_ids": ["cast_bowen"],
                "event_ids": ["evt_chr_0001", "evt_chr_0002", "evt_chr_0003"],
            }
        ],
        "events": [
            {
                "event_id": "evt_chr_0001",
                "summary": "Bowen arrives at the studio early the next morning.",
            },
            {
                "event_id": "evt_chr_0002",
                "summary": "Bowen warns Sinatra that another recording already exists.",
                "dialogue_ids": ["spk_dlg_0001_0001"],
            },
            {
                "event_id": "evt_chr_0003",
                "summary": "Sinatra refuses to abandon the recording.",
                "dialogue_ids": ["dlgx_0001"],
            },
        ],
        "dialogue": [
            {
                "dialogue_id": "spk_dlg_0001_0001",
                "speaker_id": "cast_bowen",
                "speaker_name": "Bowen",
                "text": "Jack Jones already cut it.",
                "delivery": "tight",
            },
            {
                "dialogue_id": "dlgx_0001",
                "speaker_id": "cast_sinatra",
                "speaker_name": "Sinatra",
                "text": "Then we'd better make ours better.",
                "delivery": "even",
            },
        ],
        "beats": [
            {
                "beat_id": "beat_1",
                "scene_id": "scene_0003",
                "ordinal": 1,
                "initial_action": "Madame Chou raises her fan.",
                "dialogue_ids": ["spk_dlg_0001_0001"],
            }
        ],
        "frames": [
            {
                "frame_id": "frame_001",
                "scene_id": "scene_0003",
                "delivery_order": 1,
                "action_summary": "Bowen enters the control room.",
                "evt_id": "evt_chr_0001",
            },
            {
                "frame_id": "frame_002",
                "scene_id": "scene_0003",
                "delivery_order": 2,
                "action_summary": "Bowen stops across from Sinatra.",
                "evt_id": "evt_chr_0002",
                "dialogue_ids": ["spk_dlg_0001_0001"],
            },
            {
                "frame_id": "frame_003",
                "scene_id": "scene_0003",
                "delivery_order": 3,
                "action_summary": "Sinatra looks up from the chart.",
                "evt_id": "evt_chr_0003",
                "dialogue_ids": ["dlgx_0001"],
            },
        ],
    }


def test_outline_stays_chronicle_after_beats_and_frames_exist() -> None:
    outline = direct_outline_scenes(_graph())
    assert len(outline) == 1
    scene = outline[0]
    assert scene["events"] == [
        "Bowen arrives at the studio early the next morning.",
        "Bowen warns Sinatra that another recording already exists.",
        "Sinatra refuses to abandon the recording.",
    ]
    assert "Madame Chou raises her fan." not in scene["events"]
    assert scene["frames"] == []
    assert [item["chrId"] for item in scene["eventItems"]] == [
        "chr_0001",
        "chr_0002",
        "chr_0003",
    ]
    assert scene["eventItems"][0]["dialogue"] == []
    assert scene["eventItems"][1]["dialogue"][0]["dialogueId"] == "spk_dlg_0001_0001"
    assert scene["eventItems"][1]["dialogue"][0]["text"] == "Jack Jones already cut it."
    assert scene["eventItems"][2]["dialogue"][0]["dialogueId"] == "dlgx_0001"


def test_script_is_ordered_frames_with_authored_dialogue() -> None:
    script = direct_script_scenes(_graph())
    frames = script[0]["frames"]
    assert [frame["frameId"] for frame in frames] == [
        "frame_001",
        "frame_002",
        "frame_003",
    ]
    assert frames[0]["description"] == "Bowen enters the control room."
    assert frames[0]["dialogueLines"] == []
    assert frames[1]["dialogueLines"][0]["text"] == "Jack Jones already cut it."
    assert frames[2]["dialogueLines"][0]["text"] == "Then we'd better make ours better."
    assert frames[1]["evtId"] == "evt_chr_0002"
    assert frames[1]["chrId"] == "chr_0002"


def test_outline_and_script_remain_different_views() -> None:
    graph = _graph()
    outline = direct_outline_scenes(graph)
    script = direct_script_scenes(graph)
    assert outline[0]["frames"] == []
    assert [item["text"] for item in outline[0]["eventItems"]] != [
        frame["description"] for frame in script[0]["frames"]
    ]
    assert {item["chrId"] for item in outline[0]["eventItems"]} == {
        "chr_0001",
        "chr_0002",
        "chr_0003",
    }
    assert [frame["frameId"] for frame in script[0]["frames"]] == [
        "frame_001",
        "frame_002",
        "frame_003",
    ]
