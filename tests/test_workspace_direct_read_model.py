"""Direct v0.2.1 projects: workspace read surfaces render graph-v5 data."""
from __future__ import annotations

from typing import Any

from web.workspace_graph_v5 import (
    direct_outline_scenes,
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
    assert location["direction_variants"] == ["variants/loc_rooftop_close_eye.png"]


def test_direct_outline_scenes_are_scene_cards_not_beats() -> None:
    items = direct_outline_scenes(_direct_graph())

    assert [item["id"] for item in items] == ["scene_rooftop_prep", "scene_boathouse"]
    first = items[0]
    assert first["number"] == 1
    assert first["heading"] == "Rooftop Launch"
    assert first["synopsis"] == "Juno prepares the kite while the storm closes in."
    assert first["location"] == "Rooftop Garden"
    assert first["characters"] == ["cast_juno"]
    assert first["propsPresent"] == ["prop_red_kite"]
    assert first["estimatedFrames"] == 12  # two beats x six deterministic cameras
    assert first["start"] == "Juno tightens the kite struts."
    assert first["end"] == "The kite is aloft."
    assert first["events"] == ["Juno tightens struts.", "Both brace at the edge."]
    assert first["dialogueExcerpt"] == {
        "speaker": "Juno",
        "text": "You brought the storm jars,",
    }
    # One flow entry per beat feeds the Script tab's scene-carded beat list.
    assert [frame["localFrame"] for frame in first["frames"]] == [1, 2]
    assert first["frames"][0]["dialogueLines"] == [
        {"speaker": "Juno", "line": "You brought the storm jars,"}
    ]
    assert first["frames"][0]["blocking"] == "A @t=0 Juno pose=idle"


def test_direct_outline_scenes_empty_for_legacy_graph() -> None:
    assert direct_outline_scenes({}) == []
    assert direct_outline_scenes({"project": {"pipeline_engine": "legacy_v2"}}) == []
