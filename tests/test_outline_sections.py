from workspace_api import _build_outline_sections


def test_outline_sections_keep_summary_entry_exit_only_and_flatten_frames() -> None:
    markdown = "\n".join(
        [
            "///SCENE: id=scene_01 | title=Platform Delay",
            "**Summary",
            "Entry: Danny is alone, mildly frustrated by delay, observant of surroundings.",
            "Exit: Danny still waiting, aware of isolation and the platform's theater.",
            "**Beats",
            "///FRAME: scene=scene_01 | local_frame=1 | camera=north | shot_type_tag=wide | location=loc_platform | cast=cast_danny:base | props=prop_duffel | has_dialogue=false | dialogue=none | description=Danny checks his watch",
        ]
    )
    scenes = [
        {
            "id": "scene_01",
            "number": 1,
            "title": "Platform Delay",
            "heading": "Platform Delay",
            "description": "This should not render inside Summary.",
            "frames": [
                {
                    "localFrame": 1,
                    "description": "Danny checks his watch",
                    "camera": "north",
                    "shotTypeTag": "wide",
                    "locationId": "loc_platform",
                    "cast": ["cast_danny"],
                    "props": ["prop_duffel"],
                    "hasDialogue": False,
                    "dialogue": "none",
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
                "Outline Summary for Platform Delay. Entry: Danny is alone, mildly frustrated by delay, "
                "observant of surroundings. Exit: Danny still waiting, aware of isolation and the platform's theater."
            ),
        }
    ]
    assert len(beats["items"]) == 1
    assert beats["items"][0]["id"] == "scene_01:frame_1"
    assert beats["items"][0]["focusType"] == "outline_frame"
    assert beats["items"][0]["editSectionType"] == "scene_spec"
