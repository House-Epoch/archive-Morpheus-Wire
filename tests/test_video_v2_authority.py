"""Authority-boundary regressions for Video-v2 handoff packaging."""
from __future__ import annotations

from typing import Any

from storyatom.package.speech_tags import assemble_speech_tags
from storyatom.package.handoff import compile_generation_handoff
from storyatom.package.video_prompt import frames_for_container
from storyatom.store.db import Store


def _write(store: Store, cid: str, wave: str, fields: dict[str, Any]) -> None:
    store.write_node(
        cid=cid,
        type=cid.split("_", 1)[0],
        wave=wave,
        authored_by="fixture_agent",
        run="r",
        fields=fields,
    )


def _seed_legacy_container(store: Store) -> tuple[str, str, str]:
    container = "scene_0001"
    first = "frame_scene_0001_0001"
    second = "frame_scene_0001_0002"
    _write(store, container, "4", {"number": 1})
    for order, frame_id in enumerate((first, second), start=1):
        _write(store, frame_id, "6", {
            "container_id": container,
            "delivery_order": order,
            "composition": f"Authored frame {order}.",
        })
        _write(store, f"video_{frame_id}", "8", {})
    opener = store.node(f"video_{first}")
    assert opener is not None
    store.write_node(
        cid=opener.cid,
        type=opener.type,
        wave="8",
        authored_by="video_prompt_agent",
        run="r",
        fields={
            "video_prompt_plan": {
                "format": "storyatom.clip_plan.v1",
                "clip_count": 1,
                "clips": [{
                    "clip_id": "clip_legacy_0001",
                    "container_id": container,
                    "sequence": 1,
                    "frame_ids": [first, second],
                    "duration_s": 4,
                    "timeline": [{
                        "kind": "frame_hold",
                        "start": 0.0,
                        "end": 4.0,
                        "frame_ids": [first, second],
                    }],
                    "extension": None,
                }],
            },
            "video_prompt": "Use the two authored frames.",
            "video_extension_prompts": [],
        },
    )
    return container, first, second


def _clip_ids(payload: dict[str, Any]) -> list[str]:
    return [
        str(row.get("clip_id") or "")
        for row in payload["packages"]
        if row.get("package_kind") == "clip"
    ]


def _gap_kinds(payload: dict[str, Any]) -> set[str]:
    return {str(row.get("kind") or "") for row in payload["gaps"]}


def test_non_dict_clip_plan_is_v2_intent_and_suppresses_legacy(tmp_path) -> None:
    store = Store(tmp_path / "store.sqlite", "authority")
    try:
        _container, first, _second = _seed_legacy_container(store)
        assert _clip_ids(compile_generation_handoff(store)) == ["clip_legacy_0001"]
        store.patch_field(
            f"video_{first}", "video_clip_plan_v2", "malformed",
            author="clip_planner_agent", run="r",
        )
        payload = compile_generation_handoff(store)
        assert _clip_ids(payload) == []
        assert "video_v2_clip_plan_shape" in _gap_kinds(payload)
    finally:
        store.close()


def test_acting_or_motion_without_clip_plan_cannot_fall_back_to_legacy(tmp_path) -> None:
    for field in ("video_acting_plan_v2", "video_motion_plan_v2"):
        store = Store(tmp_path / f"{field}.sqlite", field)
        try:
            _container, first, _second = _seed_legacy_container(store)
            store.patch_field(
                f"video_{first}", field, {"format": "authored-but-incomplete"},
                author="video_agent", run="r",
            )
            payload = compile_generation_handoff(store)
            assert _clip_ids(payload) == []
            assert "video_v2_clip_plan_shape" in _gap_kinds(payload)
        finally:
            store.close()


def test_v2_field_on_non_opener_or_bad_order_leaf_cannot_fall_back(tmp_path) -> None:
    store = Store(tmp_path / "store.sqlite", "authority")
    try:
        _container, _first, second = _seed_legacy_container(store)
        store.patch_field(
            f"video_{second}", "video_clip_plan_v2", {"format": "storyatom.video_clip_plan.v2"},
            author="clip_planner_agent", run="r",
        )
        frame = store.node(second)
        assert frame is not None
        store.write_node(
            cid=frame.cid,
            type=frame.type,
            wave=frame.wave,
            authored_by=frame.authored_by,
            run="r",
            fields={**dict(frame.fields or {}), "delivery_order": "2"},
        )
        payload = compile_generation_handoff(store)
        assert _clip_ids(payload) == []
        assert "video_v2_field_on_non_opener" in _gap_kinds(payload)
        assert "video_v2_clip_plan_shape" in _gap_kinds(payload)
        assert "video_v2_frame_delivery_order" in _gap_kinds(payload)
    finally:
        store.close()


def test_frame_cid_cannot_supply_missing_container_pointer(tmp_path) -> None:
    store = Store(tmp_path / "store.sqlite", "authority")
    try:
        _write(store, "scene_0001", "4", {"number": 1})
        _write(store, "frame_scene_0001_0001", "6", {
            "delivery_order": 1,
            "composition": "Authored but not owned.",
        })
        assert frames_for_container(store, "scene_0001") == []
    finally:
        store.close()


def _seed_v2_container(
    store: Store,
    *,
    container: str,
    number: int,
    clip_id: str,
    dialogue_id: str = "",
    speaker_id: str = "",
) -> None:
    frame_id = f"frame_{container}_0001"
    _write(store, container, "4", {"number": number})
    _write(store, frame_id, "6", {
        "container_id": container,
        "delivery_order": 1,
        "evt_id": f"evt_{container}_0001",
        "dialogue": [dialogue_id] if dialogue_id else [],
        "composition": f"Exact authored composition for {container}.",
    })
    _write(store, f"video_{frame_id}", "11", {
        "video_clip_plan_v2": {
            "format": "storyatom.video_clip_plan.v2",
            "container_id": container,
            "clip_count": 1,
            "clips": [{
                "clip_id": clip_id,
                "sequence": 1,
                "frames": [{
                    "frame_id": frame_id,
                    "role": "opening_anchor",
                    "order": 1,
                }],
                "references": {
                    "required": [],
                    "optional": [],
                },
                "event_ids": [f"evt_{container}_0001"],
                "movement_ids": [],
                "primary_duration_s": 4,
                "extension_budget_s": 0,
            }],
        },
        "video_acting_plan_v2": {
            "format": "storyatom.video_acting_plan.v2",
            "container_id": container,
            "dialogue_ownership": ([{
                "dialogue_id": dialogue_id,
                "clip_id": clip_id,
                "segment": "primary",
                "speaker_id": speaker_id,
                "start_s": 0.5,
                "end_s": 1.5,
            }] if dialogue_id else []),
        },
        "video_motion_plan_v2": {
            "format": "storyatom.video_motion_plan.v2",
            "container_id": container,
            "clips": [{
                "clip_id": clip_id,
                "primary": {"direction": "Hold the authored opening anchor.", "timeline": []},
                "extension": None,
            }],
        },
    })


def test_manifest_list_composes_authored_container_order_and_local_sequence(tmp_path) -> None:
    store = Store(tmp_path / "store.sqlite", "authority")
    try:
        # Store/id order disagrees with the authored container order on purpose.
        _seed_v2_container(
            store, container="scene_0001", number=2, clip_id="clip_scene_0001_0001",
        )
        _seed_v2_container(
            store, container="scene_0002", number=1, clip_id="clip_scene_0002_0001",
        )
        payload = compile_generation_handoff(store)
        clips = [row for row in payload["packages"] if row.get("package_kind") == "clip"]
        assert [row["clip_id"] for row in clips] == [
            "clip_scene_0002_0001",
            "clip_scene_0001_0001",
        ]
        assert [row["sequence"] for row in clips] == [1, 1]
        assert [row["logical_sequence"] for row in clips] == [1, 1]
        assert all(row["provider_ready"] for row in clips)
    finally:
        store.close()


def test_cross_container_dialogue_duplication_fails_every_affected_clip(tmp_path) -> None:
    store = Store(tmp_path / "store.sqlite", "authority")
    try:
        _write(store, "dlg_0001", "2.5", {
            "speaker": "xtr_flower_buyer",
            "line": "The one canonical line.",
            "mode": "spoken",
        })
        assemble_speech_tags(store)
        _seed_v2_container(
            store, container="scene_0001", number=1,
            clip_id="clip_scene_0001_0001", dialogue_id="spk_dlg_0001_0001",
            speaker_id="xtr_flower_buyer",
        )
        _seed_v2_container(
            store, container="scene_0002", number=2,
            clip_id="clip_scene_0002_0001", dialogue_id="spk_dlg_0001_0001",
            speaker_id="xtr_flower_buyer",
        )
        payload = compile_generation_handoff(store)
        clips = [row for row in payload["packages"] if row.get("package_kind") == "clip"]
        assert len(clips) == 2
        assert not any(row["provider_ready"] for row in clips)
        assert "video_v2_dialogue_cross_clip_duplicate" in _gap_kinds(payload)
    finally:
        store.close()
