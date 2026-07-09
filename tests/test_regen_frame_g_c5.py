"""G-C5: single-frame regen contract — act_frame/FCW only, no Stage 1."""

from __future__ import annotations

import json
from pathlib import Path

from pipeline.graph.schema import FrameNode, NarrativeGraph, ProjectNode, Provenance
from pipeline.frame_media.regen_frame import (
    DIRTY_KINDS,
    FORBIDDEN_CALLERS,
    build_frame_regen_plan,
    normalize_dirty_kind,
    plan_to_public_dict,
)
from pipeline.spatial.act_frame import ActFramePayload, write_act_frame


def _prov() -> Provenance:
    return Provenance(source_prose_chunk="(g-c5)", generated_by="test_g_c5")


def _minimal_graph(frame_id: str = "f_001") -> NarrativeGraph:
    return NarrativeGraph(
        project=ProjectNode(project_id="g-c5", title="G-C5"),
        frames={
            frame_id: FrameNode(
                frame_id=frame_id,
                scene_id="scene_01",
                sequence_index=0,
                parent_beat_id="beat_01",
                shot_description="Lin locks the safe under fog light.",
                lighting="low-key",
                emotion="tense",
                provenance=_prov(),
            )
        },
        frame_order=[frame_id],
        beats={},
        beat_order=[],
    )


def test_dirty_kinds_normalized() -> None:
    assert normalize_dirty_kind("regen_image") == "regen_image"
    assert normalize_dirty_kind("camera") == "regen_act_camera"
    assert normalize_dirty_kind("place") == "regen_act_place"
    assert set(DIRTY_KINDS) == {"regen_image", "regen_act_camera", "regen_act_place"}


def test_plan_fcw_only_when_no_act_frame(tmp_path: Path) -> None:
    graph = _minimal_graph()
    # Persist graph so optional store load works if used
    graph_dir = tmp_path / "graph"
    graph_dir.mkdir()
    (graph_dir / "narrative_graph.json").write_text(
        json.dumps(graph.model_dump(mode="json")),
        encoding="utf-8",
    )
    plan = build_frame_regen_plan(
        tmp_path,
        "f_001",
        dirty_kind="regen_image",
        graph=graph,
        project_id="g-c5",
    )
    assert plan.mode == "fcw_only"
    assert plan.blocking is False
    assert plan.forbids_stage1 is True
    assert plan.dirty_kind == "regen_image"
    assert "locks the safe" in plan.prompt.lower() or plan.prompt_seed.get("shot_description")
    assert plan.step_type == "media.regen_frame"
    # Contract: no Stage 1 callers in forbidden list check
    assert "stage1" in FORBIDDEN_CALLERS


def test_plan_prefers_act_frame(tmp_path: Path) -> None:
    write_act_frame(
        tmp_path,
        ActFramePayload(
            frame_id="f_001",
            beat_id="beat_01",
            scene_id="scene_01",
            shot_description="from act_frame stamp",
            lighting="hard",
            source="mapcog",
        ),
    )
    graph = _minimal_graph()
    plan = build_frame_regen_plan(
        tmp_path,
        "f_001",
        dirty_kind="regen_image",
        graph=graph,
    )
    assert plan.mode == "act_frame"
    assert "act_frame" in plan.prompt.lower() or "from act_frame" in plan.prompt
    assert plan.act_frame_path
    assert plan.blocking is False


def test_plan_logs_spatial_dirty_kinds(tmp_path: Path) -> None:
    graph = _minimal_graph()
    cam = build_frame_regen_plan(
        tmp_path, "f_001", dirty_kind="regen_act_camera", graph=graph
    )
    assert cam.dirty_kind == "regen_act_camera"
    assert cam.spatial_action == "camera"
    assert cam.spatial_status == "skipped_no_mapcog"
    assert cam.forbids_stage1 is True

    place = build_frame_regen_plan(
        tmp_path, "f_001", dirty_kind="regen_act_place", graph=graph
    )
    assert place.dirty_kind == "regen_act_place"
    assert place.spatial_action == "place+camera"


def test_public_dict_camel_case(tmp_path: Path) -> None:
    plan = build_frame_regen_plan(
        tmp_path, "f_001", dirty_kind="regen_image", graph=_minimal_graph()
    )
    public = plan_to_public_dict(plan)
    assert public["stepType"] == "media.regen_frame"
    assert public["dirtyKind"] == "regen_image"
    assert public["forbidsStage1"] is True
    assert public["blocking"] is False


def test_override_prompt_wins(tmp_path: Path) -> None:
    plan = build_frame_regen_plan(
        tmp_path,
        "f_001",
        graph=_minimal_graph(),
        override_prompt="Custom override prompt for regen.",
    )
    assert plan.prompt == "Custom override prompt for regen."
