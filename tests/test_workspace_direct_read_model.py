"""Direct v0.2.1 projects: workspace read surfaces render graph-v5 data."""
from __future__ import annotations

from typing import Any

from web.workspace_graph_v5 import (
    direct_outline_scenes,
    direct_script_scenes,
    project_graph_v5_for_workspace,
)


def _direct_graph() -> dict[str, Any]:
    return {
        "project": {"pipeline_engine": "ensemble_v0_2_1", "gates": []},
        "cast": [
            {
                "cast_id": "cast_juno",
                "name": "Juno",
                "phenotype": {"hair_length": "long"},
                "states": [
                    {
                        "state_id": "base",
                        "reference_artifact_ids": ["cast/composites/cast_juno_ref.png"],
                    }
                ],
            }
        ],
        "props": [
            {
                "prop_id": "prop_red_kite",
                "name": "Red Kite",
                "appearance": "A hand-built red kite.",
                "states": [
                    {
                        "state_id": "base",
                        "reference_artifact_ids": ["props/generated/prop_red_kite.png"],
                    }
                ],
            }
        ],
        "locations": [
            {
                "location_id": "loc_rooftop",
                "name": "Rooftop Garden",
                "spatial": {"grid_artifact_ids": ["locations/loc_rooftop_grid.png"]},
                "camera_views": [
                    {
                        "view_id": "view_loc_rooftop_01",
                        "asset_path": "variants/loc_rooftop_close_eye.png",
                    }
                ],
            }
        ],
        "dialogue": [
            {
                "dialogue_id": "dlg_001",
                "speaker_id": "cast_juno",
                "text": "You brought the storm jars,",
            }
        ],
        "scenes": [
            {
                "scene_id": "scene_rooftop_prep",
                "ordinal": 1,
                "title": "Rooftop Launch",
                "narrative_id": "nar_rooftop_launch",
                "start": "Juno tightens the kite struts.",
                "end_fulfillment": "The kite is aloft.",
                "cast_ids": ["cast_juno"],
                "location_ids": ["loc_rooftop"],
                "prop_ids": ["prop_red_kite"],
                "dialogue_ids": ["dlg_001"],
            },
            {
                "scene_id": "scene_boathouse",
                "ordinal": 2,
                "title": "Charting the Storm",
                "start": "Casper dries the kite.",
                "end_fulfillment": "The storm's path is marked.",
                "cast_ids": ["cast_juno"],
                "location_ids": ["loc_rooftop"],
                "prop_ids": [],
                "dialogue_ids": [],
            },
        ],
        "story": {
            "narratives": [
                {
                    "narrative_id": "nar_rooftop_launch",
                    "description": "Juno prepares the kite while the storm closes in.",
                }
            ]
        },
        "beats": [
            {
                "beat_id": "beat_wait",
                "scene_id": "scene_rooftop_prep",
                "ordinal": 1,
                "time_of_day": "dusk",
                "location_id": "loc_rooftop",
                "initial_action": "Juno tightens struts.",
                "resolving_action": "Juno waits holding the kite.",
                "dialogue_ids": ["dlg_001"],
                "cast_states": [{"entity_id": "cast_juno", "state_id": "base"}],
                "prop_states": [{"entity_id": "prop_red_kite", "state_id": "base"}],
                "act": {"status": "compiled", "lines": ["A @t=0 Juno pose=idle"]},
            },
            {
                "beat_id": "beat_launch",
                "scene_id": "scene_rooftop_prep",
                "ordinal": 2,
                "time_of_day": "dusk",
                "location_id": "loc_rooftop",
                "initial_action": "Both brace at the edge.",
                "resolving_action": "The kite climbs into the storm.",
                "dialogue_ids": [],
                "cast_states": [{"entity_id": "cast_juno", "state_id": "base"}],
                "prop_states": [],
                "act": {"status": "compiled", "lines": []},
            },
        ],
        "frames": [],
    }


def test_projection_carries_v5_media_paths_into_card_fields() -> None:
    projected = project_graph_v5_for_workspace(_direct_graph())

    cast = projected["cast"]["cast_juno"]
    assert cast["composite_path"] == "cast/composites/cast_juno_ref.png"
    assert cast["composite_status"] == "complete"

    prop = projected["props"]["prop_red_kite"]
    assert prop["image_path"] == "props/generated/prop_red_kite.png"
    assert prop["image_status"] == "complete"

    location = projected["locations"]["loc_rooftop"]
    assert location["primary_image_path"] == "locations/loc_rooftop_grid.png"
    assert location["image_status"] == "complete"
    # Legacy read-model shape: dict keyed by grid-cell key with media_path
    # records, so _build_location_grid_artifact can mark cells available.
    assert location["direction_variants"] == {
        "close_eye": {"media_path": "variants/loc_rooftop_close_eye.png"}
    }
    assert location["storage_object_path"] == "locations/loc_rooftop_grid.png"
    assert cast["storage_object_path"] == "cast/composites/cast_juno_ref.png"
    assert prop["storage_object_path"] == "props/generated/prop_red_kite.png"


def test_frame_order_follows_scene_and_beat_ordinals_not_id_strings() -> None:
    """Agent-authored ids carry no numeric prefix; frame_order must follow
    scene/beat ordinals or the UI replays the alphabetical-scene-order bug."""
    graph = _direct_graph()
    graph["scenes"] = [
        {"scene_id": "scene_boathouse", "ordinal": 2},
        {"scene_id": "scene_rooftop_prep", "ordinal": 1},
    ]
    graph["beats"] = [
        {"beat_id": "beat_dry", "scene_id": "scene_boathouse", "ordinal": 1},
        {"beat_id": "beat_wait", "scene_id": "scene_rooftop_prep", "ordinal": 1},
        {"beat_id": "beat_launch", "scene_id": "scene_rooftop_prep", "ordinal": 2},
    ]
    graph["frames"] = [
        {"frame_id": "f_dry_1", "scene_id": "scene_boathouse", "beat_id": "beat_dry", "camera_ordinal": 1},
        {"frame_id": "f_launch_1", "scene_id": "scene_rooftop_prep", "beat_id": "beat_launch", "camera_ordinal": 1},
        {"frame_id": "f_wait_2", "scene_id": "scene_rooftop_prep", "beat_id": "beat_wait", "camera_ordinal": 2},
        {"frame_id": "f_wait_1", "scene_id": "scene_rooftop_prep", "beat_id": "beat_wait", "camera_ordinal": 1},
    ]

    projected = project_graph_v5_for_workspace(graph)

    assert projected["frame_order"] == ["f_wait_1", "f_wait_2", "f_launch_1", "f_dry_1"]


def test_direct_outline_scenes_are_scene_cards_not_beats() -> None:
    graph = _direct_graph()
    graph["scenes"][0]["event_ids"] = ["evt_chr_0001", "evt_chr_0002"]
    graph["events"] = [
        {
            "event_id": "evt_chr_0001",
            "summary": "Juno tightens the kite struts.",
            "dialogue_ids": ["dlg_001"],
        },
        {
            "event_id": "evt_chr_0002",
            "summary": "Both brace at the edge.",
        },
    ]
    graph["frames"] = [
        {
            "frame_id": f"frame_beat_wait_{index:02d}",
            "scene_id": "scene_rooftop_prep",
            "beat_id": "beat_wait",
            "camera_ordinal": index,
            "camera": {"role": f"camera_{index:02d}"},
            "dialogue_ids": ["dlg_001"] if index == 1 else [],
            "action_summary": "Juno waits with the kite.",
        }
        for index in range(1, 7)
    ]
    items = direct_outline_scenes(graph)

    assert [item["id"] for item in items] == ["scene_rooftop_prep", "scene_boathouse"]
    first = items[0]
    assert first["number"] == 1
    assert first["heading"] == "Rooftop Launch"
    assert first["summary"] == "Juno prepares the kite while the storm closes in."
    assert first["synopsis"] == "Juno prepares the kite while the storm closes in."
    assert first["location"] == "Rooftop Garden"
    assert first["characters"] == ["cast_juno"]
    assert first["propsPresent"] == ["prop_red_kite"]
    assert first["estimatedFrames"] == 6  # authored Story Atom frames only
    assert first["start"] == "Juno tightens the kite struts."
    assert first["end"] == "The kite is aloft."
    assert first["events"] == ["Juno tightens the kite struts.", "Both brace at the edge."]
    assert first["eventItems"][0]["chrId"] == "chr_0001"
    assert first["eventItems"][0]["dialogue"][0]["text"] == "You brought the storm jars,"
    assert first["dialogueExcerpt"]["speaker"] == "Juno"
    assert first["dialogueExcerpt"]["text"] == "You brought the storm jars,"
    assert first["dialogueExcerpt"]["dialogueId"] == "dlg_001"
    assert first["frames"] == []
    script = direct_script_scenes(graph)
    assert [frame["frameId"] for frame in script[0]["frames"]] == [
        f"frame_beat_wait_{index:02d}" for index in range(1, 7)
    ]
    assert script[0]["frames"][0]["dialogueLines"] == [
        {
            "dialogueId": "dlg_001",
            "speaker": "Juno",
            "line": "You brought the storm jars,",
            "text": "You brought the storm jars,",
            "performanceDirection": "",
        }
    ]


def test_direct_outline_scenes_empty_for_legacy_graph() -> None:
    assert direct_outline_scenes({}) == []
    assert direct_outline_scenes({"project": {"pipeline_engine": "legacy_v2"}}) == []
