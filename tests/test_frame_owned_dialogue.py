from __future__ import annotations

import json

from graph.api import get_frame_context
from graph.materializer import materialize_dialogue
from graph.schema import (
    BeatNode,
    FrameDialogueEnvironment,
    FrameDialogueTurn,
    FrameNode,
    NarrativeGraph,
    ProjectNode,
    Provenance,
)
from graph.video_bundle_planner import plan_video_prompt_bundles


def _frame_dialogue_graph() -> NarrativeGraph:
    return NarrativeGraph(
        project=ProjectNode(project_id="frame-dialogue", title="Frame Dialogue"),
        beats={
            "beat_1": BeatNode(
                beat_id="beat_1",
                provenance=Provenance(source_prose_chunk="beat", generated_by="test"),
            )
        },
        frames={
            "f_001": FrameNode(
                frame_id="f_001",
                scene_id="beat_1",
                parent_beat_id="beat_1",
                sequence_index=0,
                is_dialogue=True,
                dialogue=[
                    FrameDialogueTurn(
                        speaker_tag="Nova",
                        cast_id="cast_nova",
                        tone_delivery="hushed",
                        text="They're early.",
                        text_coordinate="dlg_f_001_01",
                    )
                ],
                dialogue_environment=FrameDialogueEnvironment(
                    medium="radio",
                    intensity="quiet",
                    atmosphere=["static"],
                ),
                estimated_dialogue_duration_sec=5.0,
                primary_clip_duration_sec=4.0,
                video_extension_required=True,
                video_extension_count=1,
                video_extension_total_duration_sec=7.0,
                video_extension_paths=["video/extensions/f_001_ext_001.mp4"],
                video_extension_prompts=["Continue: They're early."],
                provenance=Provenance(source_prose_chunk="frame", generated_by="test"),
            )
        },
        frame_order=["f_001"],
        beat_order=["beat_1"],
    )


def test_get_frame_context_reads_frame_owned_dialogue() -> None:
    graph = _frame_dialogue_graph()

    context = get_frame_context(graph, "f_001")

    assert context["dialogue"] == [
        {
            "dialogue_id": "dlg_f_001_01",
            "beat_id": "beat_1",
            "scene_id": "beat_1",
            "order": 0,
            "speaker": "Nova",
            "cast_id": "cast_nova",
            "start_frame": "f_001",
            "end_frame": "f_001",
            "primary_visual_frame": "f_001",
            "reaction_frame_ids": [],
            "line": "They're early.",
            "raw_line": "They're early.",
            "performance_direction": "hushed",
            "env_medium": "radio",
            "env_intensity": "quiet",
            "env_atmosphere": ["static"],
            "estimated_duration_sec": 5.0,
            "primary_clip_duration_sec": 4.0,
            "video_extension_required": True,
            "video_extension_count": 1,
            "video_extension_total_duration_sec": 7.0,
            "video_extension_paths": ["video/extensions/f_001_ext_001.mp4"],
            "video_extension_prompts": ["Continue: They're early."],
        }
    ]


def test_materialize_dialogue_uses_frame_owned_dialogue(tmp_path) -> None:
    graph = _frame_dialogue_graph()
    output_path = tmp_path / "dialogue.json"

    count = materialize_dialogue(graph, output_path)
    payload = json.loads(output_path.read_text(encoding="utf-8"))

    assert count == 1
    assert payload["dialogue"][0]["dialogueId"] == "dlg_f_001_01"
    assert payload["dialogue"][0]["frameId"] == "f_001"
    assert payload["dialogue"][0]["envMedium"] == "radio"
    assert payload["dialogue"][0]["videoExtensionPrompts"] == ["Continue: They're early."]


def test_video_bundle_planner_carries_frame_owned_dialogue_ids(tmp_path) -> None:
    graph = _frame_dialogue_graph()

    bundles = plan_video_prompt_bundles(graph, tmp_path, dry_run=True)

    assert bundles[0]["dialogue_ids"] == ["dlg_f_001_01"]
    assert bundles[0]["compiled_context"]["dialogue_turns"][0]["dialogue_id"] == "dlg_f_001_01"
