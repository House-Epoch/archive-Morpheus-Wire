import json
from pathlib import Path

from workspace_api import _build_creative_concept, _build_outline_sections


def test_outline_sections_keep_summary_entry_exit_only_and_flatten_frames() -> None:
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
                "Outline Summary for Platform Delay. Entry: Danny is alone, mildly frustrated by delay, "
                "observant of surroundings. Exit: Danny still waiting, aware of isolation and the platform's theater."
            ),
        }
    ]
    assert len(beats["items"]) == 1
    assert beats["items"][0]["id"] == "scene_01:frame_1"
    assert beats["items"][0]["focusType"] == "outline_frame"
    assert beats["items"][0]["editSectionType"] == "scene_spec"
    assert beats["items"][0]["dialogue"] == "Danny: Train's still late."
    assert beats["items"][0]["dialogueLines"][0]["line"] == "Train's still late."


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
    assert concept["sourceDocuments"] == [
        {
            "name": "uploaded_story.md",
            "path": "source_files/uploaded_story.md",
            "size": len("Scene one text.\nScene two text.\n".encode("utf-8")),
            "text": "Scene one text.\nScene two text.\n",
            "truncated": False,
        }
    ]
