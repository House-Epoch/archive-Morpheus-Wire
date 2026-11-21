"""Rehydration must add display fields — never overwrite machine ids."""

from __future__ import annotations

from pipeline.storyatom.v15_graph import merge_raw_and_rehydrated_fields


def test_rehydration_adds_speaker_display_without_clobbering_cast_id() -> None:
    raw = {
        "cid": "dlg_0001",
        "speaker": "cast_madame_chou",
        "line": "You are not a girl.",
    }
    rehyd = {
        "cid": "Madame Chou",  # poisoned identity — must be ignored
        "speaker": "Madame Chou",
        "line": "You are not a girl.",
        "tone": "firm",
    }
    merged = merge_raw_and_rehydrated_fields(raw, rehyd, machine_cid="dlg_0001")
    assert merged["cid"] == "dlg_0001"
    assert merged["id"] == "dlg_0001"
    assert merged["speaker"] == "cast_madame_chou"
    assert merged["speaker_display"] == "Madame Chou"
    assert merged["line"] == "You are not a girl."
    assert merged["tone"] == "firm"  # additive new field


def test_rehydration_scene_id_keeps_machine_id_and_display() -> None:
    raw = {"cid": "beat_scene_0001_0001", "scene_id": "scene_0001", "intent": "open"}
    rehyd = {"scene_id": "the upper window", "intent": "open"}
    merged = merge_raw_and_rehydrated_fields(raw, rehyd, machine_cid="beat_scene_0001_0001")
    assert merged["scene_id"] == "scene_0001"
    assert merged["scene_name_display"] == "the upper window"


def test_rehydration_does_not_overwrite_nonempty_prose() -> None:
    raw = {"name": "A-Qiao", "station": "servant girl"}
    rehyd = {"name": "A-Qiao (display)", "station": "should not win", "role": "witness"}
    merged = merge_raw_and_rehydrated_fields(raw, rehyd, machine_cid="cast_a_qiao")
    assert merged["name"] == "A-Qiao"
    assert merged["display_name"] == "A-Qiao (display)"
    assert merged["station"] == "servant girl"
    assert merged["role"] == "witness"  # raw empty → additive


def test_rehydration_fills_empty_nonstructural_only() -> None:
    raw = {"name": "Lin"}
    rehyd = {"description": "florist across the lane", "name": "Lin"}
    merged = merge_raw_and_rehydrated_fields(raw, rehyd, machine_cid="cast_lin")
    assert merged["name"] == "Lin"
    assert merged["description"] == "florist across the lane"
