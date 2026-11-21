"""Comic panels project as frames with page/beat parents for page render."""

from __future__ import annotations

from pipeline.storyatom.v15_graph import project_frames


def test_panel_nodes_project_as_frames_with_page_layout() -> None:
    graph = {
        "nodes": [
            {
                "cid": "panel_page_0003_0001",
                "type": "panel",
                "delivery_order": 1,
                "composition": "Wide establishing panel of the dock at night",
                "focus": "crane silhouette",
                "subjects": [{"cast_id": "cast_mei"}],
                "dialogue": ["dlg_1"],
                "scene_id": "scene_0001",
                "beat_id": "beat_scene_0001_0002",
            },
            {
                "cid": "panel_page_0003_0002",
                "type": "panel",
                "delivery_order": 2,
                "composition": "Close on hands tying the line",
                "of": "page_0003",
            },
        ]
    }
    frames = project_frames(graph)
    assert len(frames) == 2
    first = frames[0]
    assert first["id"] == "panel_page_0003_0001"
    assert first["parent_page_id"] == "page_0003"
    assert first["layout"].get("page") == 3
    assert first["parent_scene_id"] == "scene_0001"
    assert first["parent_beat_id"] == "beat_scene_0001_0002"
    assert "dock" in (first.get("shot_description") or first.get("composition") or "")
    second = frames[1]
    assert second["parent_page_id"] == "page_0003"
    assert second["layout"].get("page") == 3


def test_film_frames_not_replaced_by_panels() -> None:
    graph = {
        "nodes": [
            {
                "cid": "frame_scene_0001_0001",
                "type": "frame",
                "evt_id": "evt_beat_scene_0001_0001_0001",
                "composition": "Film still",
            },
            {
                "cid": "panel_page_0001_0001",
                "type": "panel",
                "composition": "Should not appear when frames exist",
            },
        ]
    }
    frames = project_frames(graph)
    assert len(frames) == 1
    assert frames[0]["id"] == "frame_scene_0001_0001"
