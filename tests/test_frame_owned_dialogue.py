from __future__ import annotations

import json

from graph.api import build_shot_packet, check_dialogue_ordering, get_frame_context, query_graph
from graph.materializer import materialize_dialogue
from graph.prompt_assembler import _build_dialogue_coverage, _resolve_video_duration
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

    dialogue = context["dialogue"][0]
    assert dialogue["dialogue_id"] == "dlg_f_001_01"
    assert dialogue["beat_id"] == "beat_1"
    assert dialogue["speaker"] == "Nova"
    assert dialogue["cast_id"] == "cast_nova"
    assert dialogue["primary_visual_frame"] == "f_001"
    assert dialogue["line"] == "They're early."
    assert dialogue["performance_direction"] == "hushed"
    assert dialogue["env_medium"] == "radio"
    assert dialogue["env_intensity"] == "quiet"
    assert dialogue["env_atmosphere"] == ["static"]
    assert dialogue["estimated_duration_sec"] == 5.0
    assert dialogue["video_extension_prompts"] == ["Continue: They're early."]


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


def test_query_graph_reads_frame_owned_dialogue() -> None:
    graph = _frame_dialogue_graph()

    results = query_graph(graph, "dialogue", {"dialogue_id": "dlg_f_001_01"})

    assert len(results) == 1
    assert results[0]["line"] == "They're early."
    assert results[0]["primary_visual_frame"] == "f_001"


def test_frame_owned_dialogue_records_use_global_order() -> None:
    graph = _frame_dialogue_graph()
    graph.frames["f_002"] = FrameNode(
        frame_id="f_002",
        scene_id="beat_1",
        parent_beat_id="beat_1",
        sequence_index=1,
        is_dialogue=True,
        dialogue=[
            FrameDialogueTurn(
                speaker_tag="Ilya",
                cast_id="cast_ilya",
                text="Hold position.",
                text_coordinate="dlg_f_002_01",
            )
        ],
        provenance=Provenance(source_prose_chunk="second line", generated_by="test"),
    )
    graph.frame_order.append("f_002")

    results = query_graph(graph, "dialogue")

    assert [record["dialogue_id"] for record in results] == ["dlg_f_001_01", "dlg_f_002_01"]
    assert [record["order"] for record in results] == [0, 1]


def test_get_frame_context_resolves_dialogue_id_reaction_link() -> None:
    graph = _frame_dialogue_graph()
    graph.frames["f_002"] = FrameNode(
        frame_id="f_002",
        scene_id="beat_1",
        parent_beat_id="beat_1",
        sequence_index=1,
        dialogue_ids=["dlg_f_001_01"],
        provenance=Provenance(source_prose_chunk="reaction", generated_by="test"),
    )
    graph.frame_order.append("f_002")

    context = get_frame_context(graph, "f_002")

    assert context["dialogue"][0]["dialogue_id"] == "dlg_f_001_01"
    assert context["dialogue"][0]["primary_visual_frame"] == "f_001"


def test_prompt_assembler_reads_frame_owned_dialogue_extension_plan() -> None:
    graph = _frame_dialogue_graph()
    context = get_frame_context(graph, "f_001")
    packet = build_shot_packet(graph, "f_001")

    coverage = _build_dialogue_coverage(graph, "f_001", context, packet)
    duration = _resolve_video_duration(
        graph,
        "f_001",
        context["frame"],
        packet,
        coverage,
        primary_voice_tempo="",
    )

    assert coverage[0]["dialogue_id"] == "dlg_f_001_01"
    assert coverage[0]["video_extension_required"] is True
    assert duration["dialogue_extension_required"] is True
    assert duration["dialogue_extension_plans"][0]["dialogue_text"] == "They're early."
    assert duration["dialogue_extension_plans"][0]["extension_count"] == 1


def test_dialogue_ordering_accepts_frame_owned_dialogue() -> None:
    graph = _frame_dialogue_graph()

    assert check_dialogue_ordering(graph) == []


def test_video_bundle_planner_carries_frame_owned_dialogue_ids(tmp_path) -> None:
    graph = _frame_dialogue_graph()

    bundles = plan_video_prompt_bundles(graph, tmp_path, dry_run=True)

    assert bundles[0]["dialogue_ids"] == ["dlg_f_001_01"]
    assert bundles[0]["compiled_context"]["dialogue_turns"][0]["dialogue_id"] == "dlg_f_001_01"
