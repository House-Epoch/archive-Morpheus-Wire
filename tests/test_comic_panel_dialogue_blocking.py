"""Comic panels receive dialogue lettering + cast blocking like film frames."""

from __future__ import annotations

from pipeline.storyatom.v15_graph import project_frames


def test_project_panel_carries_dialogue_and_cast_age_state() -> None:
    graph = {
        "nodes": [
            {
                "cid": "panel_page_0001_0001",
                "type": "panel",
                "page_id": "page_0001",
                "delivery_order": 1,
                "description": "Ren at the counter",
                "cast_age_state": [
                    "cast_ren at age_ren_grown in state_ren_coat",
                ],
                "prop_state": ["prop_ledger in mode_ledger_shut"],
                "dialogue": [{"id": "dlg_ren_01", "lettering": "whisper"}],
                "scene_id": "scene_0001",
                "beat_id": "beat_scene_0001_0001",
            }
        ]
    }
    frames = project_frames(graph)
    assert len(frames) == 1
    panel = frames[0]
    assert panel["dialogue"] == [{"id": "dlg_ren_01", "lettering": "whisper"}]
    assert panel["visible"]["cast_age_state"][0]["cast_id"] == "cast_ren"
    assert panel["visible"]["cast_age_state"][0]["age_id"] == "age_ren_grown"
    assert panel["visible"]["cast_age_state"][0]["state_id"] == "state_ren_coat"
    assert panel["props_visible"][0]["prop_id"] == "prop_ledger"


