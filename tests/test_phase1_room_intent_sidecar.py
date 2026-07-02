"""G1 — Phase-1 room intent must survive the JSON→marker projection.

The frame-batch schema carries `camera_intent` / `cast_placements`, the marker
serializer drops them, and (before this fix) nothing persisted them — the
schema's "carried out-of-band to frame_intent.json" promise was unimplemented
for Phase 1. These tests pin the extraction and the final-id keying.
"""

from __future__ import annotations

from pipeline.manifest_language import (
    manifest_frame_batch_room_intents,
    manifest_frame_intent_sidecar,
)


def _batch() -> dict:
    return {
        "frames": [
            {
                "id": "frame_001",
                "location": "loc_a_sub",
                "camera_intent": {"mode": "focus", "on": "cast_a", "facing": "west", "x": 0.0, "z": 0.0},
                "cast_placements": [
                    {"entity_id": "cast_a", "x": 0.1, "z": -0.2, "facing": "cast_b", "looking_at": "cast_b"},
                    {"entity_id": "cast_b", "x": -0.1, "z": -0.2, "facing": "cast_a", "looking_at": "cast_a"},
                ],
            },
            {
                "id": "frame_002",
                "location": "loc_a_sub",
                # no camera mode -> no camera payload; empty placements -> {}
                "camera_intent": {"mode": "", "facing": "north"},
                "cast_placements": [],
            },
            {
                "id": "frame_003",
                "location": "loc_a_sub",
                "cast_placements": [
                    {"entity_id": "cast_a", "x": 0.4, "z": 0.4, "looking_at": "horizon"},
                    {"entity_id": "", "x": 0.0, "z": 0.0},  # dropped: no entity id
                ],
            },
        ]
    }


def test_room_intents_extracted_in_batch_order() -> None:
    intents = manifest_frame_batch_room_intents(_batch())
    assert len(intents) == 3
    assert intents[0]["camera"] == {"mode": "focus", "on": "cast_a", "facing": "west", "x": 0.0, "z": 0.0}
    assert [p["entity_id"] for p in intents[0]["placements"]] == ["cast_a", "cast_b"]
    assert intents[1] == {}
    assert intents[2]["placements"] == [
        {"entity_id": "cast_a", "x": 0.4, "z": 0.4, "looking_at": "horizon"}
    ]
    assert "camera" not in intents[2]


def test_sidecar_keys_follow_global_document_order() -> None:
    beat_order = ["beat_a", "beat_b", "beat_c"]
    counts = {"beat_a": 2, "beat_b": 3, "beat_c": 1}
    intents = {
        "beat_a": [{"camera": {"mode": "global", "facing": "north"}}, {}],
        # beat_b misaligned (2 intents for 3 blocks) -> contributes nothing but
        # its frames still consume global indices 3-5.
        "beat_b": [{"camera": {"mode": "focus", "on": "cast_x"}}, {}],
        "beat_c": [{"placements": [{"entity_id": "cast_y", "x": 0.0, "z": 0.0}]}],
    }
    sidecar = manifest_frame_intent_sidecar(beat_order, counts, intents)
    assert set(sidecar.keys()) == {"f_001", "f_006"}
    assert sidecar["f_001"]["camera"]["facing"] == "north"
    assert sidecar["f_006"]["placements"][0]["entity_id"] == "cast_y"


def test_sidecar_none_intents_and_zero_counts() -> None:
    sidecar = manifest_frame_intent_sidecar(
        ["beat_a", "beat_b"],
        {"beat_a": 0, "beat_b": 2},
        {"beat_a": None, "beat_b": None},
    )
    assert sidecar == {}


def test_sidecar_payloads_construct_frame_scene_intent() -> None:
    from pipeline.graph.schema_support import FrameSceneIntent

    intents = manifest_frame_batch_room_intents(_batch())
    sidecar = manifest_frame_intent_sidecar(["b"], {"b": 3}, {"b": intents})
    for payload in sidecar.values():
        intent = FrameSceneIntent(**payload)
        assert intent.camera is not None or intent.placements
