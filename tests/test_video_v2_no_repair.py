"""Regression: Video v2 validates agent output but never repairs it."""
from __future__ import annotations

import tempfile
from pathlib import Path

from storyatom.package.speech_tags import assemble_speech_tags
from storyatom.package.video_v2 import compile_container_v2
from storyatom.store.db import Store


def test_wrong_acting_speaker_is_reported_but_not_replaced() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        store = Store(Path(tmp) / "store.sqlite", "video-v2-no-repair")
        try:
            store.write_node(
                cid="scene_0001", type="scene", wave="4", authored_by="scene_agent", run="r",
                fields={"number": 1, "events": ["evt_0001"]},
            )
            store.write_node(
                cid="cast_lyra", type="cast", wave="2", authored_by="cast_agent", run="r",
                fields={"pitch": "mid", "timbre": "clear", "tone": "warm", "delivery": "measured"},
            )
            store.write_node(
                cid="cast_wrong", type="cast", wave="2", authored_by="cast_agent", run="r",
                fields={"pitch": "low", "timbre": "dry", "tone": "cold", "delivery": "flat"},
            )
            store.write_node(
                cid="dlg_0001", type="dlg", wave="2.5", authored_by="dialogue_agent", run="r",
                fields={"speaker": "cast_lyra", "line": "Exact canonical words.", "mode": "spoken"},
            )
            assemble_speech_tags(store)
            frame_id = "frame_scene_0001_0001"
            store.write_node(
                cid=frame_id, type="frame", wave="6", authored_by="frame_agent", run="r",
                fields={
                    "container_id": "scene_0001",
                    "delivery_order": 1,
                    "evt_id": "evt_0001",
                    "dialogue": ["dlg_0001"],
                    "subjects": [],
                },
            )
            store.write_node(
                cid=f"video_{frame_id}", type="video", wave="10",
                authored_by="video_performance_agent", run="r",
                fields={
                    "video_clip_plan_v2": {
                        "format": "storyatom.video_clip_plan.v2",
                        "container_id": "scene_0001",
                        "clip_count": 1,
                        "clips": [{
                            "clip_id": "clip_scene_0001_0001",
                            "sequence": 1,
                            "frames": [{"frame_id": frame_id, "role": "opening_anchor", "order": 1}],
                            "references": {
                                "required": [{
                                    "reference_id": frame_id,
                                    "role": "opening_anchor",
                                    "required": True,
                                }],
                                "optional": [],
                            },
                            "event_ids": ["evt_0001"],
                            "movement_ids": [],
                            "primary_duration_s": 6,
                            "extension_budget_s": 0,
                            "tail_state": {"intent": "hold"},
                        }],
                    },
                    "video_acting_plan_v2": {
                        "format": "storyatom.video_acting_plan.v2",
                        "container_id": "scene_0001",
                        "dialogue_ownership": [{
                            "dialogue_id": "spk_dlg_0001_0001",
                            "clip_id": "clip_scene_0001_0001",
                            "segment": "primary",
                            "speaker_id": "cast_wrong",
                            "start_s": 1.0,
                            "end_s": 2.5,
                            "delivery": "quietly",
                        }],
                        "findings": [],
                    },
                    "video_motion_plan_v2": {
                        "format": "storyatom.video_motion_plan.v2",
                        "container_id": "scene_0001",
                        "clips": [{
                            "clip_id": "clip_scene_0001_0001",
                            "primary": {"direction": "Hold the opening anchor through dlg_0001.", "timeline": []},
                            "extension": None,
                        }],
                    },
                },
            )

            frame = store.node(frame_id)
            result, _ = compile_container_v2(store, "scene_0001", [frame])
            assert any(gap.kind == "video_v2_dialogue_speaker" for gap in result.gaps)
            assert len(result.packages) == 1
            package = result.packages[0]
            assert package["provider_ready"] is False
            # Validation may compare against canonical truth, but serialization
            # must preserve what Acting actually authored. No deterministic fix.
            assert package["acting"]["dialogue"][0]["speaker_id"] == "cast_wrong"
            # Exact words are still dereferenced from the canonical dialogue ID;
            # Acting never authored a second copy of them.
            assert package["acting"]["dialogue"][0]["text"] == "Exact canonical words."
        finally:
            store.close()
