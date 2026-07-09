from __future__ import annotations

import json

import pytest

# G-C4: BeatNode used as scene parent for frames (v1 beat-as-scene).
pytestmark = pytest.mark.ontology_v1

from pipeline.graph.api import (
    check_dialogue_ordering,
    get_frame_context,
    prune_and_revert,
    query_graph,
    trace_provenance,
    upsert_node,
)
from pipeline.graph.frame_dialogue import frame_dialogue_records
from pipeline.graph.materializer import materialize_dialogue
from pipeline.graph.prompt_assembler import assemble_video_prompt
from pipeline.graph.schema import (
    BeatNode,
    FrameDialogueEnvironment,
    FrameDialogueTurn,
    FrameNode,
    NarrativeGraph,
    ProjectNode,
    Provenance,
)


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


def test_trace_provenance_reads_frame_owned_dialogue() -> None:
    graph = _frame_dialogue_graph()

    trace = trace_provenance(graph, "dlg_f_001_01")

    assert trace is not None
    assert trace["registry"] == "dialogue"
    assert trace["frame_id"] == "f_001"
    assert trace["provenance"]["source_prose_chunk"] == "frame"
    assert trace["provenance"]["generated_by"] == "test"


def test_upsert_node_dialogue_writes_frame_owned_turn() -> None:
    graph = _frame_dialogue_graph()
    graph.frames["f_002"] = FrameNode(
        frame_id="f_002",
        scene_id="beat_1",
        parent_beat_id="beat_1",
        sequence_index=1,
        provenance=Provenance(source_prose_chunk="second frame", generated_by="test"),
    )
    graph.frame_order.append("f_002")

    node_id = upsert_node(
        graph,
        "dialogue",
        {
            "dialogue_id": "dlg_f_002_01",
            "scene_id": "beat_1",
            "order": 1,
            "speaker": "Ilya",
            "cast_id": "cast_ilya",
            "primary_visual_frame": "f_002",
            "start_frame": "f_002",
            "end_frame": "f_002",
            "raw_line": "Hold position.",
            "performance_direction": "low",
            "env_medium": "comms",
            "env_intensity": "quiet",
            "env_atmosphere": ["static"],
            "estimated_duration_sec": 3.0,
            "video_extension_prompts": ["Continue: Hold position."],
        },
        {
            "source_prose_chunk": "dialogue source",
            "generated_by": "dialogue-writer",
            "confidence": 0.8,
        },
    )

    assert node_id == "dlg_f_002_01"
    assert graph.dialogue == {}
    assert graph.dialogue_order == ["dlg_f_002_01"]
    assert graph.frames["f_002"].dialogue_ids == ["dlg_f_002_01"]
    assert graph.frames["f_002"].dialogue[0].text == "Hold position."
    assert graph.frames["f_002"].dialogue_environment.medium == "comms"
    assert graph.frames["f_002"].estimated_dialogue_duration_sec == 3.0

    trace = trace_provenance(graph, "dlg_f_002_01")
    assert trace is not None
    assert trace["provenance"]["source_prose_chunk"] == "dialogue source"
    assert trace["provenance"]["generated_by"] == "dialogue-writer"


def test_prune_and_revert_removes_frame_owned_dialogue() -> None:
    graph = _frame_dialogue_graph()
    graph.dialogue_order.append("dlg_f_001_01")
    graph.frames["f_002"] = FrameNode(
        frame_id="f_002",
        scene_id="beat_1",
        parent_beat_id="beat_1",
        sequence_index=1,
        dialogue_ids=["dlg_f_001_01"],
        provenance=Provenance(source_prose_chunk="reaction", generated_by="test"),
    )
    graph.frame_order.append("f_002")

    removed = prune_and_revert(graph, "dlg_f_001_01")

    assert "dialogue:dlg_f_001_01" in removed["nodes"]
    assert graph.frames["f_001"].dialogue == []
    assert graph.frames["f_001"].dialogue_ids == []
    assert graph.frames["f_001"].is_dialogue is False
    assert graph.frames["f_002"].dialogue_ids == []
    assert graph.dialogue_order == []
    assert query_graph(graph, "dialogue", {"dialogue_id": "dlg_f_001_01"}) == []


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
    graph.frames["f_001"].shot_description = "close dialogue frame"

    video_prompt = assemble_video_prompt(graph, "f_001")

    assert video_prompt["dialogue_coverage_ids"] == ["dlg_f_001_01"]
    assert video_prompt["dialogue_coverage_roles"] == ["speaker_sync"]
    assert video_prompt["dialogue_extension_required"] is True
    assert video_prompt["dialogue_extension_plans"][0]["dialogue_text"] == "They're early."
    assert video_prompt["dialogue_extension_plans"][0]["extension_count"] == 1


def test_dialogue_ordering_accepts_frame_owned_dialogue() -> None:
    graph = _frame_dialogue_graph()

    assert check_dialogue_ordering(graph) == []


def _span_dialogue_graph() -> NarrativeGraph:
    """Graph with a dialogue line spanning f_001..f_003 (f_004 is outside)."""
    graph = NarrativeGraph(
        project=ProjectNode(project_id="span-dialogue", title="Span Dialogue"),
        beats={
            "beat_1": BeatNode(
                beat_id="beat_1",
                provenance=Provenance(source_prose_chunk="beat", generated_by="test"),
            )
        },
        frames={
            fid: FrameNode(
                frame_id=fid,
                scene_id="beat_1",
                parent_beat_id="beat_1",
                sequence_index=idx,
                provenance=Provenance(source_prose_chunk="frame", generated_by="test"),
            )
            for idx, fid in enumerate(["f_001", "f_002", "f_003", "f_004"])
        },
        frame_order=["f_001", "f_002", "f_003", "f_004"],
        beat_order=["beat_1"],
    )
    # Legacy-style record carrying an explicit multi-frame span. f_002 is an
    # intermediate frame with no dialogue_ids link, not the primary visual
    # frame, and not a reaction frame.
    graph.dialogue["dlg_span_01"] = {
        "dialogue_id": "dlg_span_01",
        "beat_id": "beat_1",
        "scene_id": "beat_1",
        "speaker": "Nova",
        "cast_id": "cast_nova",
        "line": "Hold the line until I say.",
        "raw_line": "Hold the line until I say.",
        "start_frame": "f_001",
        "end_frame": "f_003",
        "primary_visual_frame": "f_001",
    }
    return graph


def test_frame_dialogue_records_fill_intermediate_span_frames() -> None:
    graph = _span_dialogue_graph()

    def ids(frame_id: str) -> list[str]:
        return [r["dialogue_id"] for r in frame_dialogue_records(graph, frame_id)]

    # Start, intermediate, and end frames all carry the spanning line.
    assert "dlg_span_01" in ids("f_001")
    assert "dlg_span_01" in ids("f_002")  # regression: intermediate frame
    assert "dlg_span_01" in ids("f_003")
    # A frame outside the span must not receive it.
    assert "dlg_span_01" not in ids("f_004")


def test_frame_dialogue_records_span_survives_incomplete_frame_order() -> None:
    # Span coverage must use sequence_index, not frame_order positions, so a
    # frame present in graph.frames but missing from frame_order is still
    # covered (would otherwise silently drop dialogue).
    graph = _span_dialogue_graph()
    # Drop the intermediate frame from frame_order while keeping the node.
    graph.frame_order = ["f_001", "f_003", "f_004"]

    ids = [r["dialogue_id"] for r in frame_dialogue_records(graph, "f_002")]
    assert "dlg_span_01" in ids
