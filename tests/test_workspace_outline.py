from __future__ import annotations

from web import workspace_api, workspace_outline


def test_workspace_api_reexports_outline_helpers_for_compatibility():
    helper_names = [
        "_build_outline_bible",
        "_build_outline_scene_packs",
        "_build_outline_sections",
        "_build_skeleton_plan",
        "_camel_summary",
        "_graph_outline_frames_by_beat",
        "_legacy_outline_beat_lines",
        "_location_name_map_from_bible",
        "_merge_outline_main_fields",
        "_outline_block_after_tag",
        "_outline_bool",
        "_outline_cam",
        "_outline_csv",
        "_outline_entity_cards",
        "_outline_entity_cards_from_graph",
        "_outline_frame_child_block_after_tag",
        "_outline_frame_dialogue_line",
        "_outline_frame_dialogue_records",
        "_outline_frame_dialogue_text",
        "_outline_scene_blocks",
        "_outline_section_text",
        "_outline_summary_conditions",
        "_parse_outline_embedded_fields",
        "_parse_outline_frames",
        "_parse_outline_slash_fields",
        "_parse_outline_tag_fields",
        "_parse_scene_drafts",
        "_scene_items_from_scene_packs",
        "_unique_warnings",
    ]

    for helper_name in helper_names:
        assert getattr(workspace_api, helper_name) is getattr(workspace_outline, helper_name)


def test_outline_small_helpers_parse_fields_and_summary():
    assert workspace_outline._parse_outline_tag_fields("id=beat_01 | title=Arrival") == {
        "id": "beat_01",
        "title": "Arrival",
    }
    assert workspace_outline._parse_outline_slash_fields("/: id=beat_01 /: title: Arrival") == {
        "id": "beat_01",
        "title": "Arrival",
    }
    assert workspace_outline._outline_csv("cast_a, cast_b,, ") == ["cast_a", "cast_b"]
    assert workspace_outline._outline_bool("dialogue") is True
    assert workspace_outline._outline_cam("high angle") == "above"
    assert workspace_outline._camel_summary(
        {
            "foundation_excerpt": "Foundation",
            "scene_count": "3",
            "entity_counts": {"cast": "2", "locations": "1"},
        }
    )["entityCounts"] == {"cast": 2, "locations": 1, "props": 0}


def test_parse_scene_drafts_keeps_beat_tag_fallback(tmp_path):
    scene_dir = tmp_path / "creative_output" / "scenes"
    scene_dir.mkdir(parents=True)
    (scene_dir / "scene_001_draft.md").write_text(
        "///BEAT: id=beat_01 | title=Arrival | location=loc_station | cast=cast_nova, cast_echo | mood=tense | int_ext=INT | time_of_day=night\n",
        encoding="utf-8",
    )

    assert workspace_outline._parse_scene_drafts(tmp_path) == [
        {
            "id": "beat_01",
            "number": 1,
            "heading": "Arrival",
            "description": "tense \u2014 INT. night",
            "location": "loc_station",
            "characters": ["cast_nova", "cast_echo"],
            "estimatedFrames": 0,
        }
    ]
