from __future__ import annotations

import pytest

import graph.frame_enricher
from graph.frame_enricher import apply_frame_enrichment, smooth_scene_staging
from graph.rep_coordinator import (
    FrameSensitivity,
    CastSensitivity,
    SceneCoordinationState,
    aggregate_neighbor_sensitivities,
    compute_drift,
    extract_sensitivity,
    rep_enrichment_loop,
)
from tests.live_smoke_graph import build_live_smoke_graph


def _result(frame_id: str, position: str) -> dict:
    return {
        "frame_id": frame_id,
        "scene_id": "scene_01",
        "action_summary": "Nova watches the door",
        "emotional_arc": "rising",
        "environment": {"lighting": {"direction": "side_left", "quality": "soft"}},
        "cast_states": [
            {
                "cast_id": "cast_nova",
                "screen_position": position,
                "facing_direction": "profile_right",
                "looking_at": "door",
            }
        ],
        "sensitivity": {
            "position_confidence": 0.8,
            "would_shift_if_prev_changed": "I would hold closer to the previous position.",
            "emotional_arc_reasoning": "The beat escalates.",
            "lighting_continuity_note": "Lighting matches the prior side source.",
        },
    }


def test_extract_sensitivity_reads_cast_and_lighting_signals() -> None:
    sensitivity = extract_sensitivity(_result("f_001", "frame_left"))

    assert sensitivity.frame_id == "f_001"
    assert sensitivity.cast_sensitivities["cast_nova"].screen_position == "frame_left"
    assert sensitivity.cast_sensitivities["cast_nova"].position_confidence == 0.8
    assert sensitivity.lighting_sensitivity.direction == "side_left"
    assert sensitivity.emotional_arc == "rising"


def test_aggregate_neighbor_sensitivities_returns_position_hint() -> None:
    sensitivity = extract_sensitivity(_result("f_001", "frame_left_third"))
    state = SceneCoordinationState(scene_id="scene_01")
    state.position_history["cast_nova"] = ["frame_left", "frame_left_third"]

    context = aggregate_neighbor_sensitivities("f_002", state, [sensitivity])

    assert context["neighbor_position_hints"]["cast_nova"] == "frame_left_third"
    assert context["neighbor_position_weighted_index"]["cast_nova"] == 1.0
    assert context["scene_position_trend"]["cast_nova"] == ["frame_left", "frame_left_third"]


def test_aggregate_neighbor_sensitivities_uses_weighted_ladder_average() -> None:
    left = FrameSensitivity(
        frame_id="f_001",
        cast_sensitivities={
            "cast_nova": CastSensitivity(
                cast_id="cast_nova",
                screen_position="frame_left",
                position_confidence=0.2,
            )
        },
    )
    center = FrameSensitivity(
        frame_id="f_003",
        cast_sensitivities={
            "cast_nova": CastSensitivity(
                cast_id="cast_nova",
                screen_position="frame_center",
                position_confidence=1.0,
            )
        },
    )

    context = aggregate_neighbor_sensitivities("f_002", None, [left, center])

    assert context["neighbor_position_hints"]["cast_nova"] == "frame_center"
    assert context["neighbor_position_weighted_index"]["cast_nova"] == pytest.approx(1.667)


def test_compute_drift_counts_screen_position_changes() -> None:
    assert compute_drift({"f_001": _result("f_001", "frame_left")}, {"f_001": _result("f_001", "frame_left")}) == 0
    assert compute_drift({"f_001": _result("f_001", "frame_left")}, {"f_001": _result("f_001", "frame_center")}) == 1


@pytest.mark.asyncio
async def test_rep_enrichment_loop_runs_neighbor_round_and_converges(monkeypatch) -> None:
    calls: dict[str, int] = {}

    async def fake_enrich(input_dict: dict, api_key: str) -> dict:
        del api_key
        frame_id = input_dict["frame_id"]
        calls[frame_id] = calls.get(frame_id, 0) + 1
        context = input_dict.get("coordination_context") or {}
        hint = (context.get("neighbor_position_hints") or {}).get("cast_nova")
        position = hint or ("frame_left" if frame_id == "f_001" else "frame_center")
        return _result(frame_id, position)

    monkeypatch.setattr(graph.frame_enricher, "enrich_single_frame", fake_enrich)
    inputs = [
        {"frame_id": "f_001", "sequence_index": 0, "scene_context": {"scene_id": "scene_01"}},
        {"frame_id": "f_002", "sequence_index": 1, "scene_context": {"scene_id": "scene_01"}},
    ]

    results = await rep_enrichment_loop(inputs, api_key="test", max_rounds=3, max_concurrent=2)

    assert {result["frame_id"] for result in results} == {"f_001", "f_002"}
    assert calls["f_001"] >= 2
    assert calls["f_002"] >= 2


@pytest.mark.asyncio
async def test_rep_loop_can_produce_zero_smoother_corrections(monkeypatch, tmp_path) -> None:
    smoke_graph = build_live_smoke_graph(tmp_path)

    async def fake_enrich(input_dict: dict, api_key: str) -> dict:
        del api_key
        return _result(input_dict["frame_id"], "frame_left")

    monkeypatch.setattr(graph.frame_enricher, "enrich_single_frame", fake_enrich)
    inputs = [
        {
            "frame_id": frame_id,
            "sequence_index": smoke_graph.frames[frame_id].sequence_index,
            "scene_context": {"scene_id": smoke_graph.frames[frame_id].scene_id},
        }
        for frame_id in smoke_graph.frame_order
    ]

    results = await rep_enrichment_loop(inputs, api_key="test", max_rounds=2, max_concurrent=4)
    for result in results:
        apply_frame_enrichment(smoke_graph, result)

    stats = smooth_scene_staging(smoke_graph)

    assert stats["positions_corrected"] == 0
