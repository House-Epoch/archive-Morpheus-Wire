import json
from pathlib import Path

from web.workspace_api import _build_creative_concept, _build_outline_sections, _build_skeleton_plan


def test_outline_sections_keep_summary_entry_exit_only_and_scene_beats() -> None:
    """Script section is Scene → narrative beats (not flattened camera frames)."""
    markdown = "\n".join(
        [
            "///SCENE: id=scene_01 | title=Platform Delay",
            "**Summary",
            "Entry: Danny is alone, mildly frustrated by delay, observant of surroundings.",
            "Exit: Danny still waiting, aware of isolation and the platform's theater.",
            "**Beats",
            "///FRAME: scene=scene_01 | local_frame=1 | camera=north | shot_type_tag=wide | location=loc_platform | cast=cast_danny:base | props=prop_duffel | has_dialogue=true | dialogue=Danny complains about the delay | description=Danny checks his watch",
            "///DIALOGUE: speaker=Danny | cast_id=cast_danny | line=Train's still late. | performance_note=under his breath",
        ]
    )
    scenes = [
        {
            "id": "scene_01",
            "number": 1,
            "title": "Platform Delay",
            "heading": "Platform Delay",
            "description": "This should not render inside Summary.",
            "whatHappens": "Danny waits and checks the board.",
            "beatIntent": "establish isolation",
            "entryState": "alone",
            "exitState": "still waiting",
            "frames": [
                {
                    "localFrame": 1,
                    "description": "Danny checks his watch",
                    "camera": "north",
                    "shotTypeTag": "wide",
                    "locationId": "loc_platform",
                    "cast": ["cast_danny"],
                    "props": ["prop_duffel"],
                    "hasDialogue": True,
                    "dialogue": "Danny: Train's still late.",
                    "dialogueLines": [
                        {
                            "speaker": "Danny",
                            "castId": "cast_danny",
                            "line": "Train's still late.",
                            "performanceNote": "under his breath",
                        }
                    ],
                }
            ],
        }
    ]

    sections = _build_outline_sections(markdown, scenes, {"summary": {}})
    summary = next(section for section in sections if section["kind"] == "summary")
    beats = next(section for section in sections if section["kind"] == "beats")

    assert summary["items"] == [
        {
            "id": "scene_01:summary",
            "sceneId": "scene_01",
            "sceneNumber": 1,
            "focusName": "Scene 1 Summary",
            "entry": "Danny is alone, mildly frustrated by delay, observant of surroundings.",
            "exit": "Danny still waiting, aware of isolation and the platform's theater.",
            "focusType": "scene",
            "editSectionType": "scene_spec",
            "editEntityId": "scene_01",
            "focusContext": (
                "Scene summary for Platform Delay. Entry: Danny is alone, mildly frustrated by delay, "
                "observant of surroundings. Exit: Danny still waiting, aware of isolation and the platform's theater."
            ),
        }
    ]
    assert len(beats["items"]) == 1
    assert beats["items"][0]["id"] == "scene_01"
    assert beats["items"][0]["focusType"] == "outline_beat"
    assert beats["items"][0]["editSectionType"] == "scene_spec"
    assert beats["items"][0]["whatHappens"] == "Danny waits and checks the board."
    assert beats["items"][0]["description"] == "Danny waits and checks the board."
    assert beats["items"][0]["dialogue"] == "Danny: Train's still late."
    assert beats["items"][0]["dialogueLines"][0]["line"] == "Train's still late."
    assert beats["items"][0]["cameraCount"] == 1


def test_creative_concept_exposes_uploaded_source_documents(tmp_path: Path) -> None:
    source_dir = tmp_path / "source_files"
    source_dir.mkdir()
    (source_dir / "pitch.md").write_text("Generated combined pitch.\n", encoding="utf-8")
    (source_dir / "uploaded_story.md").write_text("Scene one text.\nScene two text.\n", encoding="utf-8")
    onboarding = {
        "projectName": "Upload Test",
        "extraDetails": "Starting idea",
        "sourceFiles": ["source_files/pitch.md", "source_files/uploaded_story.md"],
    }
    (source_dir / "onboarding_config.json").write_text(json.dumps(onboarding), encoding="utf-8")

    concept = _build_creative_concept(tmp_path, {}, onboarding)

    assert concept["sourceText"] == "Starting idea"
    docs = concept["sourceDocuments"]
    assert len(docs) == 1
    assert docs[0]["name"] == "uploaded_story.md"
    assert docs[0]["path"].replace("\\", "/") == "source_files/uploaded_story.md"
    assert docs[0]["text"].replace("\r\n", "\n") == "Scene one text.\nScene two text.\n"
    assert docs[0]["truncated"] is False


def test_skeleton_plan_uses_simplified_graph_when_manifest_has_no_legacy_outline(tmp_path: Path) -> None:
    graph_dir = tmp_path / "graph"
    graph_dir.mkdir(parents=True)
    (graph_dir / "narrative_graph.json").write_text(
        json.dumps(
            {
                "cast": {
                    "cast_sarah": {
                        "cast_id": "cast_sarah",
                        "name": "Sarah",
                        "story_summary": "Mall employee trying to get home.",
                        "identity": {
                            "age_descriptor": "early 20s",
                            "eyes": "brown eyes",
                            "hair": "black shoulder-length hair",
                            "stature": "average height",
                        },
                        "state_variants": {
                            "footlocker_uniform": {
                                "state_tag": "footlocker_uniform",
                                "description": "Work uniform",
                                "top": "red polo",
                                "bottom": "black pants",
                            }
                        },
                    }
                },
                "locations": {
                    "loc_mall": {
                        "location_id": "loc_mall",
                        "name": "Mall",
                        "description": "Bright indoor mall",
                        "size": "large two-story interior",
                        "structures": "fountain and escalators",
                    }
                },
                "props": {
                    "prop_phone": {
                        "prop_id": "prop_phone",
                        "name": "Phone",
                        "appearance": "black smartphone",
                        "use": "active call",
                    }
                },
                "beats": {
                    "scene_01": {
                        "beat_id": "scene_01",
                        "time_of_day": "evening",
                        "cast_present": ["cast_sarah"],
                        "primary_location": "loc_mall",
                        "props_present": ["prop_phone"],
                        "frame_ids": ["f_001"],
                    }
                },
                "beat_order": ["scene_01"],
                "frames": {
                    "f_001": {
                        "frame_id": "f_001",
                        "scene_id": "scene_01",
                        "parent_beat_id": "scene_01",
                        "sequence_index": 0,
                        "location_id": "loc_mall",
                        "cast_visible": [
                            {
                                "cast_id": "cast_sarah",
                                "position": "frame_left",
                                "depth": "foreground",
                                "head_facing": "head_facing_right",
                                "body_facing": "body_facing_toward_camera",
                                "state": "footlocker_uniform",
                                "interaction_document": "holding her phone while walking through the mall",
                            }
                        ],
                        "prop_visible": [
                            {
                                "prop_id": "prop_phone",
                                "holder_cast_id": "cast_sarah",
                                "condition_or_action": "held during call",
                            }
                        ],
                        "dialogue": [
                            {
                                "speaker_tag": "Sarah",
                                "cast_id": "cast_sarah",
                                "tone_delivery": "hurried",
                                "text": "I just got off work.",
                                "text_coordinate": "dlg_001",
                            }
                        ],
                        "background_visual_description": "Crowds move around the fountain.",
                        "sfx_description": "busy mall chatter",
                        "atmospheric_sound_description": "fountain spray and footsteps",
                        "shot_description": "wide tracking shot through the mall",
                        "lighting": "window sunlight and mall overheads",
                    }
                },
                "frame_order": ["f_001"],
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    plan = _build_skeleton_plan(tmp_path)
    beats = next(section for section in plan["outlineSections"] if section["kind"] == "beats")
    cast = next(section for section in plan["outlineSections"] if section["kind"] == "cast")

    assert plan["scenes"][0]["id"] == "scene_01"
    # Script section is Scene → narrative beat shells (camera leaves stay on storyboard).
    # Body falls back to the first frame's human line when beat what_happens is empty.
    assert beats["items"][0]["focusType"] == "outline_beat"
    assert beats["items"][0]["description"] == "Crowds move around the fountain."
    assert beats["items"][0]["whatHappens"] == "Crowds move around the fountain."
    assert beats["items"][0]["cameraCount"] >= 1
    assert beats["items"][0]["beatTimeOfDay"] == "evening"
    assert beats["items"][0]["beatPrimaryLocation"] == "Mall"
    assert beats["items"][0]["dialogue"] == "Sarah: I just got off work."
    assert beats["items"][0]["cast"] == ["cast_sarah"]
    assert beats["items"][0]["props"] == ["prop_phone"]
    assert cast["items"][0]["eyes"] == "brown eyes"
    assert cast["items"][0]["variants"][0]["top"] == "red polo"


def test_skeleton_plan_reads_string_dialogue_from_graph_frame(tmp_path: Path) -> None:
    graph_dir = tmp_path / "graph"
    graph_dir.mkdir(parents=True)
    (graph_dir / "narrative_graph.json").write_text(
        json.dumps(
            {
                "beats": {
                    "beat_01": {
                        "beat_id": "beat_01",
                        "time_of_day": "dawn",
                        "cast_present": ["cast_mei"],
                        "primary_location": "loc_courtyard",
                        "props_present": [],
                        "frame_ids": ["frame_001"],
                    }
                },
                "beat_order": ["beat_01"],
                "locations": {
                    "loc_courtyard": {
                        "location_id": "loc_courtyard",
                        "name": "Courtyard",
                    }
                },
                "frames": {
                    "frame_001": {
                        "frame_id": "frame_001",
                        "scene_id": "beat_01",
                        "parent_beat_id": "beat_01",
                        "sequence_index": 0,
                        "location_id": "loc_courtyard",
                        "speaker_tag": "Mei",
                        "tone_delivery": "quiet resolve",
                        "dialogue": "I will not run from this house.",
                        "shot_description": "close profile of Mei at the courtyard threshold",
                    }
                },
                "frame_order": ["frame_001"],
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    plan = _build_skeleton_plan(tmp_path)
    beats = next(section for section in plan["outlineSections"] if section["kind"] == "beats")

    # No beat what_happens → fall back to first frame human description
    # (shot_description used when no action_summary/narrative_beat).
    assert beats["items"][0]["focusType"] == "outline_beat"
    assert beats["items"][0]["description"] == "close profile of Mei at the courtyard threshold"
    assert beats["items"][0]["dialogue"] == "Mei: I will not run from this house."
    assert beats["items"][0]["dialogueLines"][0]["performanceNote"] == "quiet resolve"
