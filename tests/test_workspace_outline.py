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
        # The four _manifest_* helpers that used to sit here were deleted along
        # with the manifest-only outline path in acac615 ("Align creation
        # pipeline to Morpheuswire.io northstar"), which dropped them from
        # workspace_api's re-export block. They exist nowhere in the tree now,
        # so asserting a re-export of them only tested this list against itself.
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
        "_outline_scene_projection",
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


def test_manifest_only_phase_one_projects_render_outline_cards(tmp_path):
    manifest_dir = tmp_path / "creative_output"
    manifest_dir.mkdir()
    (manifest_dir / "manifest.md").write_text(
        """///Locations
/:id=loc_archive
/:name=Archive
///Cast
/:id=cast_nova
/:name=Nova
///Props
/:id=prop_key
/:name=Key
///Beats
/:id=beat_arrival
/:title=Arrival
/:time_of_day=night
/:cast_present::cast_nova
/:primary_location::loc_archive
/:props_present::prop_key
//:Frames
/:id=frame_001
/:cast_visible::cast_nova::frame_center=opens the archive door
/:location::loc_archive
/:action_summary=Nova enters the archive and studies the key.
/:dialogue::cast_nova=This lock remembers me.
//:Frames
/:id=frame_002
/:cast_visible::cast_nova::frame_center=holds the key to the lock
/:location::loc_archive
/:action_summary=The archive lock opens.
""",
        encoding="utf-8",
    )

    plan = workspace_outline._build_skeleton_plan(tmp_path)

    assert plan["totalScenes"] == 1
    scene = plan["scenes"][0]
    assert scene["heading"] == "Arrival"
    assert scene["presentEntityIds"] == ["cast_nova", "prop_key", "loc_archive"]
    assert scene["start"] == "Nova enters the archive and studies the key."
    assert scene["events"] == [
        "Nova enters the archive and studies the key.",
        "The archive lock opens.",
    ]
    assert scene["end"] == "The archive lock opens."
    assert scene["dialogueExcerpt"] == {"speaker": "cast_nova", "text": "This lock remembers me."}


def test_comic_script_lists_panels_in_page_order(tmp_path):
    """Script tab analog of beats-in-scenes: Page 1's panels, then Page 2's."""
    import json

    sandbox = tmp_path / "story_atom" / "sw_test" / "graph"
    sandbox.mkdir(parents=True)
    (sandbox / "project_graph.json").write_text(
        json.dumps(
            {
                "schema": "storyatom.graph/v1.5",
                "nodes": [
                    {"cid": "page_0001", "fields": {"number": 1}},
                    {"cid": "page_0002", "fields": {"number": 2}},
                    {
                        "cid": "panel_page_0001_0002",
                        "fields": {
                            "page_id": "page_0001",
                            "delivery_order": 2,
                            "description": "second panel on page one",
                            "edges": [{"to": "page_0001", "type": "belongs_to"}],
                        },
                    },
                    {
                        "cid": "dlg_0001",
                        "fields": {
                            "line": "I told you the High Forest throws the best parties!",
                            "speaker": "cast_kirya",
                            "delivery": "shouted over the music",
                        },
                    },
                    {
                        "cid": "cast_kirya",
                        "fields": {"name": "Kirya"},
                    },
                    {
                        "cid": "panel_page_0001_0001",
                        "fields": {
                            "page_id": "page_0001",
                            "delivery_order": 1,
                            "description": "first panel on page one",
                            "dialogue": [{"id": "dlg_0001", "lettering": "balloon"}],
                            "edges": [{"to": "page_0001", "type": "belongs_to"}],
                        },
                    },
                    {
                        "cid": "panel_page_0002_0001",
                        "fields": {
                            "page_id": "page_0002",
                            "delivery_order": 1,
                            "description": "first panel on page two",
                            "edges": [{"to": "page_0002", "type": "belongs_to"}],
                        },
                    },
                ],
            }
        ),
        encoding="utf-8",
    )

    items = workspace_outline._comic_panel_outline_items(tmp_path)
    assert [item["name"] for item in items] == [
        "Page 1 · Panel 1",
        "Page 1 · Panel 2",
        "Page 2 · Panel 1",
    ]
    assert items[0]["isPanel"] is True
    assert items[0]["description"] == "first panel on page one"
    assert items[0]["sceneId"] == "page_0001"
    assert items[0]["hasDialogue"] is True
    assert items[0]["dialogueLines"][0]["line"] == (
        "I told you the High Forest throws the best parties!"
    )
    assert items[0]["dialogueLines"][0]["speaker"] == "Kirya"
    assert items[1]["hasDialogue"] is False
    assert items[1]["dialogueLines"] == []

    sections = workspace_outline._attach_comic_panel_beats(
        [{"title": "Beats", "kind": "beats", "items": []}],
        tmp_path,
    )
    beats = next(section for section in sections if section["kind"] == "beats")
    assert beats["title"] == "Panels"
    assert len(beats["items"]) == 3
