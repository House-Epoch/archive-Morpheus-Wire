"""G-H8: locked leaf soft-fail matrix (§0 / end-state §13.5)."""

from __future__ import annotations

from pathlib import Path

from pipeline.graph.schema import FrameNode, Provenance
from pipeline.frame_media.regen_frame import build_frame_regen_plan
from pipeline.spatial.act_frame import load_act_frame_for_generation
from pipeline.spatial.gates import approve_graph_gate_b, approve_scene_gate_a
from pipeline.spatial.soft_fail import (
    SITUATION_CAMERA_FAIL,
    SITUATION_GATE_A_S0_FAIL,
    SITUATION_GATE_B_BUILD_FAIL,
    SITUATION_MAPCOG_HEALTH_DOWN,
    SITUATION_PHASE5_NO_ACT_FRAME,
    SITUATION_PLACE_FAIL,
    SITUATIONS,
    SoftAction,
    apply_stamp_failure_to_batch,
    assert_matrix_invariants,
    decide,
    mapcog_health_decision,
    phase2_allowed_after_gate_b,
    phase5_load_policy_dict,
    phase5_without_act_frame,
    place_or_camera_failure,
    soft_fail_matrix,
)


def _prov() -> Provenance:
    return Provenance(source_prose_chunk="(g-h8)", generated_by="test_g_h8")


def test_matrix_invariants_all_non_blocking() -> None:
    assert_matrix_invariants()
    matrix = soft_fail_matrix()
    assert set(SITUATIONS).issubset(set(matrix.keys()))
    for key, row in matrix.items():
        assert row["blocking"] is False, key
        assert row["continue_pipeline"] is True, key


def test_gate_b_mapcog_down_allows_phase2() -> None:
    d = phase2_allowed_after_gate_b(mapcog_down=True)
    assert d.phase2_allowed is True
    assert d.blocking is False
    assert d.action == SoftAction.SKIP_SPATIAL

    d2 = decide(SITUATION_GATE_B_BUILD_FAIL)
    assert d2.phase2_allowed is True
    assert d2.blocking is False


def test_gate_a_s0_fail_skips_draft() -> None:
    d = decide(SITUATION_GATE_A_S0_FAIL)
    assert d.action == SoftAction.SKIP_DRAFT
    assert d.blocking is False


def test_place_camera_fail_frame_continue_batch() -> None:
    place = place_or_camera_failure(kind="place", frame_id="f_01", reason="timeout")
    assert place.action == SoftAction.FAIL_FRAME_CONTINUE_BATCH
    assert place.stamp_status == "failed"
    assert place.phase5_mode == "fcw_only"
    assert "no_fake_mu" in place.notes

    cam = decide(SITUATION_CAMERA_FAIL)
    assert cam.action == SoftAction.FAIL_FRAME_CONTINUE_BATCH

    batch = apply_stamp_failure_to_batch(
        ["f_01", "f_02", "f_03"],
        failed_frame_id="f_02",
        kind="camera",
        reason="mapcog_500",
    )
    assert batch["blocking"] is False
    assert batch["continueBatch"] is True
    assert batch["noFakeMu"] is True
    by_id = {r["frameId"]: r for r in batch["results"]}
    assert by_id["f_02"]["stampStatus"] == "failed"
    assert by_id["f_02"]["phase5Mode"] == "fcw_only"
    assert by_id["f_02"]["fakeMu"] is False
    assert by_id["f_01"]["continued"] is True
    assert by_id["f_03"]["continued"] is True


def test_phase5_no_act_frame_fcw_only(tmp_path: Path) -> None:
    d = phase5_without_act_frame(frame_id="f_x")
    assert d.action == SoftAction.FCW_ONLY
    assert d.phase5_mode == "fcw_only"
    assert d.blocking is False

    policy = phase5_load_policy_dict(has_act_frame=False, frame_id="f_x")
    assert policy["mode"] == "fcw_only"
    assert policy["blocking"] is False

    frame = FrameNode(
        frame_id="f_x",
        scene_id="s1",
        sequence_index=0,
        parent_beat_id="b1",
        shot_description="fallback",
        provenance=_prov(),
    )
    load = load_act_frame_for_generation(
        tmp_path,
        frame_id="f_x",
        scene_id="s1",
        beat_id="b1",
        frame_node=frame,
    )
    assert load["mode"] == "fcw_only"
    assert load["blocking"] is False
    assert load.get("softFail") is not None
    assert load["softFail"]["situation"] == SITUATION_PHASE5_NO_ACT_FRAME


def test_mapcog_health_down_same_as_spatial_fail() -> None:
    d = mapcog_health_decision(healthy=False)
    assert d.situation == SITUATION_MAPCOG_HEALTH_DOWN
    assert d.action == SoftAction.SKIP_SPATIAL
    assert d.phase2_allowed is True
    assert d.blocking is False


def test_gate_b_approve_integration_phase2_allowed(tmp_path: Path) -> None:
    # No MapCog → skipped_spatial, Phase 2 still allowed (Confirm G-H8)
    result = approve_graph_gate_b(tmp_path)
    assert result["blocking"] is False
    assert result.get("phase2Allowed") is True
    assert result["status"] == "skipped_spatial"
    soft = result.get("softFail") or {}
    assert soft.get("phase2_allowed") is True or soft.get("phase2Allowed") is True or (
        soft.get("action") == SoftAction.SKIP_SPATIAL.value
    )


def test_gate_a_s0_soft_fail_annotated(tmp_path: Path) -> None:
    result = approve_scene_gate_a(tmp_path, "scene_01")
    assert result["blocking"] is False
    s0 = result["s0"]
    assert s0["blocking"] is False
    assert s0.get("continuePipeline") is True or s0.get("softFail")


def test_regen_fcw_only_non_blocking(tmp_path: Path) -> None:
    plan = build_frame_regen_plan(
        tmp_path,
        "f_001",
        dirty_kind="regen_image",
        graph=None,
    )
    assert plan.blocking is False
    assert plan.mode == "fcw_only"
    assert any("fcw" in n.lower() or "soft_fail" in n.lower() for n in plan.notes)


def test_place_situation_key_exists() -> None:
    assert SITUATION_PLACE_FAIL in soft_fail_matrix()
    assert soft_fail_matrix()[SITUATION_PLACE_FAIL]["stamp_status"] == "failed"
