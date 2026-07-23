import asyncio
import json
import os
import shutil
import threading
from pathlib import Path

from jsonschema import Draft202012Validator

import pipeline.graph.phase2_node_rep as phase2_node_rep

from pipeline.graph.parser import (
    extract_cast_tags,
    extract_location_tags,
    extract_prop_tags,
    parse_cc_output,
)
from pipeline.graph.phase2_node_rep import (
    _apply_dialogue_plan_to_stagers,
    _dialogue_policy_from_onboarding,
    _estimate_dialogue_required_duration,
    _enforce_camera_movement,
    _frame_id_for,
    _frame_contract_schema,
    _checkpoint_io_path,
    _checkpoint_path,
    _checkpoint_safe_key,
    _normalize_frame_writer_bundles,
    _normalize_frame_contract,
    _read_checkpoint_payload,
    _parse_scene_blocks,
    _run_scene_stager,
    _run_prose_writer,
    _run_checkpointed_jobs,
    _run_rep_coordination_wave,
    _write_checkpoint_payload,
    _write_scene_drafts,
    assemble_creative_output,
    derive_spawn_manifest,
)
from pipeline.graph.schema import CastFrameRole, ProjectNode, PropFrameRole


def test_frame_contract_normalization_backfills_spatial_camera_intent() -> None:
    contract = _normalize_frame_contract({"frame_id": "frame_01"})

    assert contract["camera_intent"] == {
        "mode": "global",
        "x": 0.0,
        "z": 0.0,
        "facing": "north",
        "targets": [],
        "position": "",
        "on": "",
        "also": [],
        "ots": "",
        "angle": "",
        "dist": 0.0,
        "pos_dist": None,
    }


def test_frame_contract_normalization_canonicalizes_ambiguous_rig_camera() -> None:
    contract = {
        "camera_intent": {
            "mode": "rig", "x": 0.0, "z": -1.0, "facing": "north",
            "targets": ["cast_courier", "prop_brass_key"],
            "position": "cast_courier:behind:1.2",
        },
        "cast_bundles": [{"cast_id": "cast_courier", "fields": {}}],
        "prop_bundles": [{"prop_id": "prop_brass_key", "fields": {}}],
    }

    camera = _normalize_frame_contract(contract)["camera_intent"]

    assert camera == {
        "mode": "focus", "x": 0.0, "z": 0.0, "facing": "north",
        "targets": [], "position": "", "on": "cast_courier", "also": [],
        "ots": "", "angle": "", "dist": 0.0, "pos_dist": None,
    }


def test_stub_frame_contract_has_spatial_camera_intent() -> None:
    contract = phase2_node_rep._stub_frame_contract(
        {"scene_id": "scene_01", "location": "loc_observatory", "mood": [], "pacing": "measured"},
        {"local_frame": 1, "cam_direction": "west", "cast_in_frame": ["cast_courier"]},
        "frame_01",
    )

    assert contract["camera_intent"] == {
        "mode": "rig",
        "x": 0.0,
        "z": 0.0,
        "facing": "west",
        "targets": ["cast_courier"],
        "position": "",
    }


def test_checkpoint_publish_uses_unique_temp_files_for_overlapping_workers(
    tmp_path: Path,
    monkeypatch,
) -> None:
    target = tmp_path / "checkpoints" / "scene__spatial.json"
    barrier = threading.Barrier(2)
    real_replace = os.replace
    thread_state = threading.local()

    def coordinated_replace(source: str | bytes, destination: str | bytes) -> None:
        if not getattr(thread_state, "coordinated", False):
            thread_state.coordinated = True
            barrier.wait(timeout=5)
        real_replace(source, destination)

    monkeypatch.setattr(phase2_node_rep.os, "replace", coordinated_replace)
    errors: list[BaseException] = []

    def publish(value: int) -> None:
        try:
            _write_checkpoint_payload(
                target,
                tier="t0_scene_construction",
                key="scene__spatial",
                label="spatial",
                payload={"value": value},
            )
        except BaseException as exc:  # pragma: no cover - asserted below
            errors.append(exc)

    workers = [threading.Thread(target=publish, args=(value,)) for value in (1, 2)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(timeout=10)

    assert not errors
    assert all(not worker.is_alive() for worker in workers)
    saved = json.loads(target.read_text(encoding="utf-8"))
    assert saved["payload"]["value"] in {1, 2}
    assert list(target.parent.glob("*.tmp")) == []


def test_checkpoint_layout_stays_below_failed_live_windows_path_length() -> None:
    project = Path(
        r"C:\Users\Nikoles\.morpheuswire-local-data\projects"
        r"\9835f239-5a5d-4797-a1b2-b3f8915e6e44"
        r"\tesdt_1783748883869_01kx7vfxcx041hajxr9w291fp6"
    )
    target = _checkpoint_path(
        project,
        "76800cc3fe0e6554",
        "t0_scene_construction",
        "scene_beat_03_petey_evening__spatial",
    )

    # The failed implementation produced a 268-char temp source and a
    # 259-char destination.  Leave additional headroom for the short mkstemp
    # suffix and for slightly longer future scene ids.
    assert len(str(target)) < 220
    assert target.parts[-3] == "76800cc3fe0e6554"
    assert len(target.parts[-2]) <= 18
    assert len(target.stem) <= 20


def test_checkpoint_safe_key_hashes_long_colliding_prefixes() -> None:
    first = _checkpoint_safe_key("scene_" + "a" * 80 + "_first")
    second = _checkpoint_safe_key("scene_" + "a" * 80 + "_second")

    assert len(first) <= 24
    assert len(second) <= 24
    assert first != second


def test_checkpoint_publish_recreates_a_vanished_temp_source(
    tmp_path: Path,
    monkeypatch,
) -> None:
    target = tmp_path / "checkpoints" / "scene__spatial.json"
    real_replace = os.replace
    calls = 0

    def vanish_once(source: str | bytes, destination: str | bytes) -> None:
        nonlocal calls
        calls += 1
        if calls == 1:
            os.unlink(source)
        real_replace(source, destination)

    monkeypatch.setattr(phase2_node_rep.os, "replace", vanish_once)
    _write_checkpoint_payload(
        target,
        tier="t0_scene_construction",
        key="scene__spatial",
        label="spatial",
        payload={"value": 7},
    )

    assert calls == 2
    assert _read_checkpoint_payload(target) == {"value": 7}
    assert list(target.parent.glob("*.tmp")) == []


def test_checkpoint_publish_supports_extended_length_windows_roots(tmp_path: Path) -> None:
    if os.name != "nt":
        return

    project = (
        tmp_path
        / ("owner_" + "x" * 90)
        / ("project_" + "y" * 90)
    )
    target = _checkpoint_path(
        project,
        "namespace_" + "n" * 80,
        "tier_" + "t" * 80,
        "scene_" + "s" * 120,
    )
    assert len(str(target)) > 260

    try:
        _write_checkpoint_payload(
            target,
            tier="tier",
            key="key",
            label="label",
            payload={"ok": True},
        )
        assert _read_checkpoint_payload(target) == {"ok": True}
    finally:
        shutil.rmtree(_checkpoint_io_path(project), ignore_errors=True)


def test_checkpointed_jobs_repush_missing_nodes(tmp_path: Path, capsys) -> None:
    attempts = {"node_a": 0, "node_b": 0}

    async def node_a() -> dict:
        attempts["node_a"] += 1
        return {"id": "node_a", "value": 1}

    async def node_b() -> dict:
        attempts["node_b"] += 1
        if attempts["node_b"] == 1:
            return {"id": "wrong"}
        return {"id": "node_b", "value": 2}

    jobs = [
        ("node_a", "node_a", node_a, lambda payload: payload.get("id") == "node_a"),
        ("node_b", "node_b", node_b, lambda payload: payload.get("id") == "node_b"),
    ]

    results, metadata = asyncio.run(
        _run_checkpointed_jobs(
            tmp_path,
            namespace="test_namespace",
            tier="test_tier",
            jobs=jobs,
            progress_kind="stage2_node",
            progress_action="test_node",
        )
    )
    progress_output = capsys.readouterr().out

    assert [result["id"] for result in results] == ["node_a", "node_b"]
    assert attempts == {"node_a": 1, "node_b": 2}
    assert metadata["waves"][0]["completed"] == 1
    assert metadata["waves"][0]["failed_or_rejected"] == 1
    assert metadata["waves"][1]["completed"] == 1
    assert metadata["missing"] == 0
    assert "[ACTIVITY] kind=stage2_node id=node_a action=test_node" in progress_output
    assert "detail=retry_after_bad_shape" in progress_output
    assert "[CHECKPOINT] kind=stage2_node id=node_a status=succeeded" in progress_output
    assert "[CHECKPOINT] kind=stage2_node id=node_b status=failed" not in progress_output
    assert "[CHECKPOINT] kind=stage2_node id=node_b status=succeeded" in progress_output

    async def should_not_run() -> dict:
        raise AssertionError("checkpointed node should have been reused")

    resumed_jobs = [
        ("node_a", "node_a", should_not_run, lambda payload: payload.get("id") == "node_a"),
        ("node_b", "node_b", should_not_run, lambda payload: payload.get("id") == "node_b"),
    ]
    resumed_results, resumed_metadata = asyncio.run(
        _run_checkpointed_jobs(
            tmp_path,
            namespace="test_namespace",
            tier="test_tier",
            jobs=resumed_jobs,
            progress_kind="stage2_node",
            progress_action="test_node",
        )
    )
    resumed_progress_output = capsys.readouterr().out

    assert [result["id"] for result in resumed_results] == ["node_a", "node_b"]
    assert resumed_metadata["reused"] == 2
    assert resumed_metadata["waves"] == []
    assert "detail=reused_checkpoint" in resumed_progress_output


def test_checkpointed_jobs_emit_failed_only_for_terminal_missing(tmp_path: Path, capsys) -> None:
    async def bad_node() -> dict:
        return {"id": "wrong"}

    results, metadata = asyncio.run(
        _run_checkpointed_jobs(
            tmp_path,
            namespace="missing_namespace",
            tier="missing_tier",
            jobs=[("node_a", "node_a", bad_node, lambda payload: payload.get("id") == "node_a")],
            max_waves=1,
            progress_kind="stage2_node",
            progress_action="test_node",
        )
    )
    progress_output = capsys.readouterr().out

    assert isinstance(results[0], RuntimeError)
    assert metadata["missing"] == 1
    assert "detail=retry_after_bad_shape" in progress_output
    assert "[CHECKPOINT] kind=stage2_node id=node_a status=failed" in progress_output
    assert "error_type=MissingAfterCheckpointWaves" in progress_output


def _contract(scene_id: str, local_frame: int, *, has_dialogue: bool = False) -> dict:
    frame_id = _frame_id_for(scene_id, local_frame)
    return {
        "frame_id": frame_id,
        "scene_id": scene_id,
        "local_frame": local_frame,
        "action_summary": f"Frame {local_frame} action",
        "video_optimized_prompt_block": "medium character, ambient light, tense rooftop",
        "suggested_duration": 4,
        "visual_flow_element": "dialogue" if has_dialogue else "motion",
        "emotional_arc": "static",
        "composition": {
            "shot": "medium",
            "angle": "eye_level",
            "movement": "static",
            "focus": "character",
            "placement": "centered",
            "grouping": "solo",
            "blocking": "natural staging",
            "depth_of_field": "medium",
        },
        "environment": {
            "lighting": {
                "direction": "ambient",
                "quality": "soft",
                "color_temp": "neutral",
                "motivated_source": "sky",
            },
            "atmosphere": {"weather": "clear", "ambient_motion": "wind"},
            "materials_present": ["concrete"],
            "foreground_objects": "low parapet",
            "midground_detail": "rooftop center",
            "background_depth": "city distance",
        },
        "background": {
            "visible_description": "city roofline",
            "background_action": "distant traffic",
            "background_sound": "wind",
            "background_music": "none",
            "depth_layers": "parapet, cast, skyline",
        },
        "directing": {
            "dramatic_purpose": "pressure",
            "beat_turn": "the warning lands",
            "pov_owner": "cast_lyra",
            "viewer_knowledge_delta": "the signal matters",
            "power_dynamic": "Lyra holds focus",
            "tension_source": "incoming warning",
            "camera_motivation": "hold on Lyra as she chooses",
            "movement_motivation": "wind keeps the frame alive",
            "background_life": "traffic flickers below",
            "movement_path": "static - subject and camera held",
            "reaction_target": "the warning",
        },
        "dialogue": {
            "coverage": "primary" if has_dialogue else "none",
            "coverage_anchor": "nearest" if has_dialogue else "action_only",
        },
        "shot_variation": {
            "shot_type": "medium_single",
            "prior_frame_relation": "new_setup" if local_frame == 1 else "coverage_break",
            "variation_reason": "test frame should vary from the prior setup",
            "target_focus": "cast",
            "partial_subjects": [],
        },
        "shot_type_sensitivities": [],
        "cast_bundles": [],
        "prop_bundles": [],
        "field_sensitivities": [],
    }


def test_frame_contract_writer_schema_accepts_manifest_state_contract_fields() -> None:
    schema = _frame_contract_schema()
    cast_fields = schema["properties"]["cast_bundles"]["items"]["properties"]["fields"]
    prop_fields = schema["properties"]["prop_bundles"]["items"]["properties"]["fields"]

    assert "active_state_tag" in cast_fields["required"]
    assert "active_age" in cast_fields["required"]
    assert "active_state_tag" in prop_fields["required"]
    assert "state" in prop_fields["required"]
    assert "condition_or_action" in prop_fields["required"]
    assert "spatial_position" in prop_fields["required"]


def test_frame_contract_writer_schema_allows_depth_blocking_and_empty_reaction() -> None:
    schema = _frame_contract_schema()
    composition = schema["properties"]["composition"]["properties"]
    reaction_target = schema["properties"]["directing"]["properties"][
        "reaction_target"
    ]

    assert composition["blocking"]["maxLength"] == 240
    assert "minLength" not in reaction_target
    assert list(Draft202012Validator(reaction_target).iter_errors("")) == []


def test_node_rep_assembly_places_text_after_marker_and_binds_dialogue(tmp_path: Path) -> None:
    spawn = {
        "scenes": [
            {
                "scene_id": "scene_01",
                "title": "Signal",
                "location": "loc_roof",
                "time_of_day": "night",
                "int_ext": "EXT",
                "mood": ["tense"],
                "pacing": "measured",
                "cast_in_scene": ["cast_lyra", "cast_kael"],
                "cast_states": {"cast_lyra": "base", "cast_kael": "base"},
                "prop_in_scene": ["prop_coin"],
            }
        ],
        "cast_seeds": {
            "cast_lyra": {"name": "Lyra", "role": "protagonist"},
            "cast_kael": {"name": "Kael", "role": "ally"},
        },
        "prop_seeds": {"prop_coin": {"name": "Coin"}},
    }
    prose_results = [
        {
            "scene_id": "scene_01",
            "entry_conditions": "The roof is already under pressure.",
            "prose_paragraphs": [
                "Lyra steadies herself against the parapet as the city light trembles below.",
                "Kael watches the signal coin flash in Lyra's palm while the wind cuts across them.",
            ],
            "dialogue_lines": [
                {
                    "local_frame": 2,
                    "cast_id": "cast_lyra",
                    "speaker": "Lyra",
                    "line": "Hold the wire.",
                    "performance_note": "low and certain",
                }
            ],
            "exit_conditions": "The warning remains active.",
            "continuity_carries_forward": "Lyra keeps the coin.",
        }
    ]
    stager_results = [
        {
            "scene_id": "scene_01",
            "markers": [
                {
                    "local_frame": 1,
                    "cast_in_frame": ["cast_kael"],
                    "prop_in_frame": ["prop_coin"],
                    "cam_direction": "east",
                    "looking_at_map": {"cast_kael": "prop_coin"},
                    "facing_towards_map": {"cast_kael": "profile_right"},
                    "eye_direction_map": {"cast_kael": "at_target"},
                    "has_dialogue": False,
                },
                {
                    "local_frame": 2,
                    "cast_in_frame": ["cast_kael"],
                    "prop_in_frame": ["prop_coin"],
                    "cam_direction": "west",
                    "looking_at_map": {"cast_kael": "cast_lyra"},
                    "facing_towards_map": {"cast_kael": "profile_left"},
                    "eye_direction_map": {"cast_kael": "at_target"},
                    "has_dialogue": False,
                },
            ],
        }
    ]

    assert _apply_dialogue_plan_to_stagers(spawn, prose_results, stager_results) == 1
    assert stager_results[0]["markers"][1]["has_dialogue"] is True
    assert stager_results[0]["markers"][1]["cast_in_frame"][0] == "cast_lyra"

    text = assemble_creative_output(
        spawn,
        prose_results,
        stager_results,
        [_contract("scene_01", 1), _contract("scene_01", 2, has_dialogue=True)],
        [
            {
                "frame_id": _frame_id_for("scene_01", 2),
                "cast_id": "cast_lyra",
                "fields": {
                    "screen_position": "frame_center",
                    "facing_direction": "forward",
                    "eye_direction": "forward",
                    "looking_at": "camera",
                    "posture": "standing",
                    "frame_role": "subject",
                    "emotion": "focused",
                    "emotion_intensity": 0.7,
                    "action": "holds the wire",
                    "movement": "keeps the wire steady",
                    "acting_cue": "hold fear under control",
                    "voice_quality": "low and certain",
                },
            }
        ],
        [
            {
                "frame_id": _frame_id_for("scene_01", 1),
                "prop_id": "prop_coin",
                "fields": {
                    "frame_role": "passive_present",
                    "screen_position": "frame_center",
                    "holder_cast_id": "",
                    "condition": "intact",
                    "interacting_cast": [],
                },
            }
        ],
    )

    assert "/// cast:cast_lyra,cast_kael" in text
    assert "///FRAME_CONTRACT: beat_id=scene_01 | local_frame=1" in text
    assert "LYRA\n(low and certain)\n    Hold the wire." in text
    assert "| shot_description:" in text
    assert "| shot_variation.shot_type:" in text
    assert "hold on Lyra as she chooses" in text
    assert "| dialogue.coverage: primary" in text
    assert "primary_focus" not in text
    assert "focal_object" not in text

    co_dir = tmp_path / "creative_output"
    co_dir.mkdir()
    (co_dir / "outline_skeleton.md").write_text(
        "\n".join(
            [
                "///CAST: id=cast_lyra | name=Lyra | role=protagonist",
                "///CAST: id=cast_kael | name=Kael | role=ally",
                "///LOCATION: id=loc_roof | name=Roof | description=high city roof | atmosphere=wind",
                "///PROP: id=prop_coin | name=Signal Coin | description=small flashing coin",
                "///SCENE: id=scene_01 | title=Signal | location=loc_roof | time_of_day=night | int_ext=EXT | cast=cast_lyra,cast_kael | props=prop_coin | mood=tense | pacing=measured",
            ]
        ),
        encoding="utf-8",
    )
    (co_dir / "creative_output.md").write_text(text, encoding="utf-8")

    graph = parse_cc_output(tmp_path, ProjectNode(project_id="proj_test", title="Test"))
    assert graph.frames["f_001"].source_text.startswith("Lyra steadies herself")
    assert graph.frames["f_002"].is_dialogue is True
    assert graph.dialogue == {}
    assert graph.frames["f_002"].dialogue[0].text == "Hold the wire."
    assert graph.frames["f_002"].dialogue[0].text_coordinate == "dlg_f_002_01"
    assert "shot type" in graph.frames["f_002"].shot_description
    assert graph.frames["f_002"].sensitivity_hints is not None
    lyra_state = next(item for item in graph.frames["f_002"].cast_visible if item.cast_id == "cast_lyra")
    prop_state = next(item for item in graph.frames["f_001"].prop_visible if item.prop_id == "prop_coin")
    assert lyra_state.frame_role == CastFrameRole.SUBJECT
    assert lyra_state.movement == "keeps the wire steady"
    assert lyra_state.acting_cue == "hold fear under control"
    assert lyra_state.voice_quality == "low and certain"
    assert prop_state.frame_role == PropFrameRole.PASSIVE_PRESENT
    assert _write_scene_drafts(tmp_path, text) == 1
    assert (tmp_path / "creative_output" / "scenes" / "scene_01_draft.md").exists()


def test_rep_coordination_wave_repairs_neighbor_sensitivities(monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_PHASE2_REP_OVERWRITE_OCCUPIED_FIELDS", "1")
    scene = {
        "scene_id": "scene_01",
        "title": "Signal",
        "cast_in_scene": ["cast_lyra", "cast_kael"],
        "prop_in_scene": ["prop_coin"],
    }
    frame_spawn = [
        (scene, {"local_frame": 1, "cast_in_frame": [], "prop_in_frame": [], "has_dialogue": False}, _frame_id_for("scene_01", 1)),
        (
            scene,
            {
                "local_frame": 2,
                "cast_in_frame": ["cast_lyra", "cast_kael"],
                "prop_in_frame": ["prop_coin"],
                "looking_at_map": {"cast_lyra": "cast_kael"},
                "has_dialogue": True,
            },
            _frame_id_for("scene_01", 2),
        ),
        (scene, {"local_frame": 3, "cast_in_frame": [], "prop_in_frame": [], "has_dialogue": False}, _frame_id_for("scene_01", 3)),
    ]
    contracts = [_contract("scene_01", 1), _contract("scene_01", 2), _contract("scene_01", 3)]
    contracts[1]["dialogue"]["coverage"] = "none"
    contracts[1]["visual_flow_element"] = "motion"
    contracts[1]["composition"]["focus"] = "prop"
    contracts[1]["directing"]["camera_motivation"] = ""
    contracts[1]["directing"]["movement_motivation"] = ""

    cast_bundles = [
        {
            "frame_id": _frame_id_for("scene_01", 2),
            "cast_id": "cast_lyra",
            "fields": {
                "screen_position": "frame_left_third",
                "facing_direction": "forward",
                "eye_direction": "forward",
                "looking_at": "cast_kael",
                "posture": "standing",
                "frame_role": "background",
                "emotion": "focused",
                "emotion_intensity": 0.6,
                "action": "speaks the warning",
            },
        },
        {
            "frame_id": _frame_id_for("scene_01", 2),
            "cast_id": "cast_kael",
            "fields": {
                "screen_position": "frame_left_quarter",
                "facing_direction": "forward",
                "eye_direction": "forward",
                "looking_at": "cast_lyra",
                "posture": "standing",
                "frame_role": "subject",
                "emotion": "alert",
                "emotion_intensity": 0.5,
                "action": "listens",
            },
        },
    ]
    prop_bundles = [
        {
            "frame_id": _frame_id_for("scene_01", 2),
            "prop_id": "prop_coin",
            "fields": {
                "frame_role": "active_held",
                "screen_position": "frame_center",
                "holder_cast_id": "cast_missing",
                "condition": "intact",
                "interacting_cast": ["cast_missing"],
            },
        }
    ]

    wave = _run_rep_coordination_wave(
        {"scenes": [scene]},
        frame_spawn,
        contracts,
        cast_bundles,
        prop_bundles,
    )

    assert wave["adjustments_applied"] >= 8
    assert contracts[1]["dialogue"]["coverage"] == "primary"
    assert contracts[1]["suggested_duration"] == 7
    assert contracts[1]["visual_flow_element"] == "dialogue"
    assert contracts[1]["composition"]["focus"] == "character"
    assert contracts[1]["directing"]["camera_motivation"]
    assert contracts[1]["directing"]["movement_motivation"]
    assert contracts[0]["dialogue"]["coverage"] == "reaction"
    assert contracts[2]["dialogue"]["coverage"] == "reaction"
    assert contracts[2]["composition"]["shot"] == "close_up"

    lyra = cast_bundles[0]["fields"]
    kael = cast_bundles[1]["fields"]
    assert lyra["frame_role"] == "subject"
    assert lyra["facing_direction"] == "profile_right"
    assert lyra["eye_direction"] == "at_target"
    assert kael["frame_role"] == "object"
    assert kael["screen_position"] == "frame_right_third"

    coin = prop_bundles[0]["fields"]
    assert coin["holder_cast_id"] == ""
    assert coin["frame_role"] == "passive_present"
    assert coin["interacting_cast"] == []
    assert {"dialogue_binding", "eyeline_geometry", "pacing_variation", "holder_visibility"} <= {
        sensitivity["kind"] for sensitivity in wave["sensitivities"]
    }


def test_rep_coordination_wave_breaks_adjacent_repeated_shot_signatures(monkeypatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_PHASE2_REP_OVERWRITE_OCCUPIED_FIELDS", raising=False)
    scene = {
        "scene_id": "scene_01",
        "title": "Quiet Exchange",
        "cast_in_scene": ["cast_lyra"],
        "prop_in_scene": [],
        "mood": ["measured"],
        "pacing": "slow-burn",
    }
    frame_spawn = [
        (
            scene,
            {"local_frame": i, "cast_in_frame": ["cast_lyra"], "prop_in_frame": [], "has_dialogue": False},
            _frame_id_for("scene_01", i),
        )
        for i in range(1, 4)
    ]
    contracts = [_contract("scene_01", i) for i in range(1, 4)]

    wave = _run_rep_coordination_wave(
        {"scenes": [scene]},
        frame_spawn,
        contracts,
        [],
        [],
    )

    assert contracts[1]["composition"]["angle"] != contracts[0]["composition"]["angle"]
    assert contracts[1]["shot_variation"]["prior_frame_relation"] in {"angle_change", "movement_break"}
    assert contracts[1]["shot_type_sensitivities"]
    assert "shot_type_variation" in {sensitivity["kind"] for sensitivity in wave["sensitivities"]}


def test_rep_coordination_wave_reconciles_match_cut_camera_after_enforced_rotation() -> None:
    scene = {
        "scene_id": "scene_01",
        "title": "Held Setup",
        "location": "loc_room",
        "cast_in_scene": ["cast_lyra"],
        "prop_in_scene": [],
        "mood": ["measured"],
        "pacing": "slow-burn",
        "location_seeds": {
            "loc_room": {
                "northfacing": "north wall with the blue door",
                "southfacing": "south wall with the red window",
            }
        },
    }
    markers = [
        {
            "local_frame": 1,
            "cast_in_frame": ["cast_lyra"],
            "prop_in_frame": [],
            "cam_direction": "north",
            "screen_position_map": {"cast_lyra": "frame_left_third"},
            "has_dialogue": False,
        },
        {
            "local_frame": 2,
            "cast_in_frame": ["cast_lyra"],
            "prop_in_frame": [],
            "cam_direction": "north",
            "screen_position_map": {"cast_lyra": "frame_left_third"},
            "has_dialogue": False,
        },
    ]
    originals = {
        ("scene_01", 2): {
            "cam_direction": markers[1]["cam_direction"],
            "screen_position_map": dict(markers[1]["screen_position_map"]),
        }
    }
    assert _enforce_camera_movement(markers) == 1
    assert markers[1]["cam_direction"] == "south"
    assert markers[1]["screen_position_map"] == {}

    frame_spawn = [
        (scene, markers[0], _frame_id_for("scene_01", 1)),
        (scene, markers[1], _frame_id_for("scene_01", 2)),
    ]
    contracts = [_contract("scene_01", 1), _contract("scene_01", 2)]
    contracts[1]["shot_variation"]["prior_frame_relation"] = "match_cut"
    contracts[1]["camera_intent"] = {
        "mode": "global",
        "x": 0.0,
        "z": -0.8,
        "facing": "south",
        "look_at": "cast_lyra",
    }
    contracts[1]["background"]["visible_description"] = "south wall with the red window"
    contracts[1]["background_visual_description"] = "south wall with the red window"

    wave = _run_rep_coordination_wave(
        {"scenes": [scene]},
        frame_spawn,
        contracts,
        [],
        [],
        camera_enforcement_originals=originals,
    )

    assert markers[1]["cam_direction"] == "north"
    assert markers[1]["screen_position_map"] == {"cast_lyra": "frame_left_third"}
    assert contracts[1]["camera_intent"]["facing"] == "north"
    assert contracts[1]["background"]["visible_description"] == "north wall with the blue door"
    assert contracts[1]["background_visual_description"].startswith("north wall with the blue door")
    assert wave["match_cut_camera_reconciliations"] >= 4
    assert "match_cut_camera_reconciliation" in {sensitivity["kind"] for sensitivity in wave["sensitivities"]}

    text = assemble_creative_output(
        {"scenes": [scene]},
        [{"scene_id": "scene_01", "prose_paragraphs": ["Lyra holds.", "Lyra still holds."]}],
        [{"scene_id": "scene_01", "markers": markers}],
        contracts,
        [],
        [],
    )

    assert text.count("cam:north") == 2
    assert "camera_setup: placed master camera" in text
    assert "looking north" in text
    assert "| background_visual_description: north wall with the blue door" in text


def test_frame_writer_bundles_replace_t3_agent_calls() -> None:
    scene = {
        "scene_id": "scene_01",
        "title": "Signal",
        "cast_states": {"cast_lyra": "base"},
    }
    frame_id = _frame_id_for("scene_01", 1)
    marker = {
        "local_frame": 1,
        "cast_in_frame": ["cast_lyra"],
        "prop_in_frame": ["prop_coin"],
        "has_dialogue": False,
    }
    contract = _contract("scene_01", 1)
    contract["cast_bundles"] = [
        {
            "frame_id": frame_id,
            "cast_id": "cast_lyra",
            "fields": {
                "screen_position": "frame_center",
                "facing_direction": "forward",
                "eye_direction": "at_target",
                "looking_at": "prop_coin",
                "posture": "standing",
                "frame_role": "subject",
                "emotion": "focused",
                "emotion_intensity": 0.7,
                "action": "holds the signal",
                "movement": "keeps the signal steady",
                "acting_cue": "stay exact",
                "voice_quality": "silent",
            },
        }
    ]
    contract["prop_bundles"] = [
        {
            "frame_id": frame_id,
            "prop_id": "prop_coin",
            "fields": {
                "frame_role": "active_held",
                "screen_position": "foreground",
                "holder_cast_id": "cast_lyra",
                "condition": "lit",
                "interacting_cast": ["cast_lyra"],
            },
        }
    ]
    summary = {"errors": []}

    cast_bundles, prop_bundles, cast_stubs, prop_stubs = _normalize_frame_writer_bundles(
        frame_spawn=[(scene, marker, frame_id)],
        contract_by_frame={frame_id: contract},
        summary=summary,
    )

    assert cast_stubs == 0
    assert prop_stubs == 0
    assert summary["errors"] == []
    assert cast_bundles[0]["source"] == "frame_contract_writer"
    assert cast_bundles[0]["fields"]["looking_at"] == "prop_coin"
    assert prop_bundles[0]["source"] == "frame_contract_writer"
    assert prop_bundles[0]["fields"]["holder_cast_id"] == "cast_lyra"


def test_frame_writer_missing_bundles_backfill_stubs() -> None:
    scene = {
        "scene_id": "scene_01",
        "title": "Signal",
        "cast_states": {"cast_lyra": "base"},
    }
    frame_id = _frame_id_for("scene_01", 1)
    marker = {
        "local_frame": 1,
        "cast_in_frame": ["cast_lyra"],
        "prop_in_frame": ["prop_coin"],
        "has_dialogue": False,
    }
    contract = _contract("scene_01", 1)
    summary = {"errors": []}

    cast_bundles, prop_bundles, cast_stubs, prop_stubs = _normalize_frame_writer_bundles(
        frame_spawn=[(scene, marker, frame_id)],
        contract_by_frame={frame_id: contract},
        summary=summary,
    )

    assert cast_stubs == 1
    assert prop_stubs == 1
    assert cast_bundles[0]["fields"]["frame_role"] == "subject"
    assert prop_bundles[0]["fields"]["frame_role"] == "passive_present"
    assert {error["error"] for error in summary["errors"]} == {
        "FrameContractMissingCastBundle",
        "FrameContractMissingPropBundle",
    }


def test_rep_coordination_wave_publishes_frame_writer_shared_sensitivities(monkeypatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_PHASE2_REP_OVERWRITE_OCCUPIED_FIELDS", raising=False)
    scene = {
        "scene_id": "scene_01",
        "title": "Signal",
        "cast_in_scene": [],
        "prop_in_scene": [],
        "mood": ["calm"],
    }
    frame_id = _frame_id_for("scene_01", 1)
    frame_spawn = [
        (
            scene,
            {"local_frame": 1, "cast_in_frame": [], "prop_in_frame": [], "has_dialogue": False},
            frame_id,
        )
    ]
    contract = _contract("scene_01", 1)
    contract["field_sensitivities"] = [
        {
            "field_path": "cast_lyra.screen_position",
            "relation_axis": "cast_to_action",
            "rhythm_role": "beat_1_setup",
            "counterfactual": "Repeating the same angle would flatten the next beat.",
            "predicted_delta": "next frame should change angle or distance",
            "communication_target": "next_frame",
            "confidence": 0.81,
        }
    ]
    contract["shot_type_sensitivities"] = [
        {
            "prior_frame_id": "",
            "repeated_signature": "medium_single / medium / eye_level / static / cast",
            "proposed_break": "use an environmental insert before returning to cast",
            "affected_fields": ["shot_variation.shot_type", "composition.focus"],
            "confidence": 0.72,
        }
    ]

    wave = _run_rep_coordination_wave(
        {"scenes": [scene]},
        frame_spawn,
        [contract],
        [],
        [],
    )

    assert wave["adjustments_applied"] == 0
    assert wave["sensitivities_reported"] == 2
    published = {sensitivity["kind"]: sensitivity for sensitivity in wave["sensitivities"]}
    assert published["frame_writer_field_sensitivity"]["applied"] is False
    assert published["frame_writer_field_sensitivity"]["field"] == "cast.cast_lyra.screen_position"
    assert published["frame_writer_field_sensitivity"]["communication_target"] == "next_frame"
    assert published["frame_writer_field_sensitivity"]["relation_axis"] == "cast_to_action"
    assert published["frame_writer_field_sensitivity"]["rhythm_role"] == "beat_1_setup"
    assert published["shot_type_sensitivity"]["proposed_value"] == "use an environmental insert before returning to cast"
    assert published["shot_type_sensitivity"]["relation_axis"] == "subject_to_shot"
    assert published["shot_type_sensitivity"]["rhythm_role"] == "expressive_insert"


def test_rep_coordination_wave_preserves_occupied_fields_by_default(monkeypatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_PHASE2_REP_OVERWRITE_OCCUPIED_FIELDS", raising=False)
    scene = {
        "scene_id": "scene_01",
        "title": "Signal",
        "cast_in_scene": ["cast_lyra"],
        "prop_in_scene": [],
        "mood": ["calm"],
    }
    frame_id = _frame_id_for("scene_01", 1)
    frame_spawn = [
        (
            scene,
            {"local_frame": 1, "cast_in_frame": ["cast_lyra"], "prop_in_frame": [], "has_dialogue": True},
            frame_id,
        )
    ]
    contracts = [_contract("scene_01", 1, has_dialogue=True)]
    contracts[0]["dialogue"]["coverage"] = "none"
    contracts[0]["dialogue"]["coverage_anchor"] = "action_only"
    contracts[0]["visual_flow_element"] = "motion"
    contracts[0]["composition"]["focus"] = "prop"
    contracts[0]["suggested_duration"] = 4
    cast_bundles = [
        {
            "frame_id": frame_id,
            "cast_id": "cast_lyra",
            "fields": {
                "screen_position": "frame_left_third",
                "facing_direction": "forward",
                "eye_direction": "forward",
                "looking_at": "camera",
                "posture": "standing",
                "frame_role": "background",
                "emotion": "focused",
                "emotion_intensity": 0.6,
                "action": "watches the signal",
                "movement": "holds position",
                "acting_cue": "stay guarded",
                "voice_quality": "silent",
            },
        }
    ]

    wave = _run_rep_coordination_wave(
        {"scenes": [scene]},
        frame_spawn,
        contracts,
        cast_bundles,
        [],
    )

    assert wave["adjustments_applied"] == 0
    assert contracts[0]["dialogue"]["coverage"] == "none"
    assert contracts[0]["dialogue"]["coverage_anchor"] == "action_only"
    assert contracts[0]["visual_flow_element"] == "motion"
    assert contracts[0]["composition"]["focus"] == "prop"
    assert contracts[0]["suggested_duration"] == 4
    assert cast_bundles[0]["fields"]["frame_role"] == "background"


def test_rep_coordination_wave_restores_stage1_cast_hints_by_default(monkeypatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_PHASE2_REP_OVERWRITE_OCCUPIED_FIELDS", raising=False)
    scene = {
        "scene_id": "scene_01",
        "title": "Signal",
        "cast_in_scene": ["cast_lyra"],
        "prop_in_scene": [],
        "mood": ["calm"],
    }
    frame_id = _frame_id_for("scene_01", 1)
    frame_spawn = [
        (
            scene,
            {
                "local_frame": 1,
                "cast_in_frame": ["cast_lyra"],
                "prop_in_frame": [],
                "has_dialogue": False,
                "cast_frame_state_maps": {
                    "movement": {"cast_lyra": "keeps the wire steady"},
                    "acting_cue": {"cast_lyra": "hold fear under control"},
                    "voice_quality": {"cast_lyra": "low and certain"},
                },
            },
            frame_id,
        )
    ]
    cast_bundles = [
        {
            "frame_id": frame_id,
            "cast_id": "cast_lyra",
            "fields": {
                "screen_position": "frame_center",
                "facing_direction": "forward",
                "eye_direction": "forward",
                "looking_at": "camera",
                "posture": "standing",
                "frame_role": "subject",
                "emotion": "focused",
                "emotion_intensity": 0.6,
                "action": "watches the signal",
                "movement": "Stage 2 changed this",
                "acting_cue": "Stage 2 changed this too",
                "voice_quality": "silent",
            },
        }
    ]

    wave = _run_rep_coordination_wave(
        {"scenes": [scene]},
        frame_spawn,
        [_contract("scene_01", 1)],
        cast_bundles,
        [],
    )

    fields = cast_bundles[0]["fields"]
    assert fields["movement"] == "keeps the wire steady"
    assert fields["acting_cue"] == "hold fear under control"
    assert fields["voice_quality"] == "low and certain"
    assert "stage1_preservation" in {sensitivity["kind"] for sensitivity in wave["sensitivities"]}


def test_rep_coordination_wave_uses_dialogue_text_for_duration(monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_PHASE2_REP_OVERWRITE_OCCUPIED_FIELDS", "1")
    line = "We were Power Rangers, and some responsibilities run in families when the world needs us again."
    required_duration = _estimate_dialogue_required_duration([line])
    scene = {
        "scene_id": "scene_01",
        "title": "Family",
        "cast_in_scene": ["cast_ava", "cast_zak"],
        "prop_in_scene": [],
    }
    frame_spawn = [
        (
            scene,
            {"local_frame": 1, "cast_in_frame": ["cast_ava", "cast_zak"], "has_dialogue": False},
            _frame_id_for("scene_01", 1),
        ),
        (
            scene,
            {
                "local_frame": 2,
                "cast_in_frame": ["cast_zak", "cast_ava"],
                "has_dialogue": True,
                "_dialogue_line_text": line,
                "_dialogue_required_duration": required_duration,
            },
            _frame_id_for("scene_01", 2),
        ),
    ]
    contracts = [_contract("scene_01", 1), _contract("scene_01", 2, has_dialogue=True)]

    _run_rep_coordination_wave({"scenes": [scene]}, frame_spawn, contracts, [], [])

    assert contracts[1]["suggested_duration"] == required_duration
    assert contracts[0]["dialogue"]["coverage"] == "listener"
    assert contracts[0]["suggested_duration"] == required_duration


def test_rep_coordination_wave_fills_frame_soundscape() -> None:
    scene = {
        "scene_id": "scene_01",
        "title": "Command Center",
        "location": "loc_command_center",
        "int_ext": "INT",
        "cast_in_scene": ["cast_ava"],
        "prop_in_scene": [],
    }
    frame_spawn = [
        (
            scene,
            {"local_frame": 1, "cast_in_frame": ["cast_ava"], "has_dialogue": False},
            _frame_id_for("scene_01", 1),
        )
    ]
    contracts = [_contract("scene_01", 1)]
    contracts[0]["background"]["background_sound"] = ""
    contracts[0]["environment"]["atmosphere"]["ambient_motion"] = ""

    wave = _run_rep_coordination_wave({"scenes": [scene]}, frame_spawn, contracts, [], [])

    assert "electrical hum" in contracts[0]["background"]["background_sound"]
    assert "console flicker" in contracts[0]["environment"]["atmosphere"]["ambient_motion"]
    assert "soundscape_completeness" in {sensitivity["kind"] for sensitivity in wave["sensitivities"]}


def test_parse_scene_blocks_accepts_auto_frame_budget() -> None:
    skeleton = "\n".join(
        [
            "///SCENE: id=scene_01 | title=One | location=loc_one | cast=cast_a | props=prop_a",
            "///SCENE: id=scene_02 | title=Two | location=loc_two | cast=cast_b | props=",
        ]
    )

    scenes = _parse_scene_blocks(
        skeleton,
        manifest={},
        onboarding={"frameBudget": "auto"},
        scene_map={},
    )

    assert [scene["frame_count"] for scene in scenes] == [5, 5]


def test_parse_scene_blocks_accepts_beat_tags() -> None:
    skeleton = "\n".join(
        [
            "///BEAT: id=beat_01 | title=One | location=loc_one | cast=cast_a | props=prop_a",
            "///BEAT: id=beat_02 | title=Two | location=loc_two | cast=cast_b | props=",
        ]
    )

    scenes = _parse_scene_blocks(
        skeleton,
        manifest={},
        onboarding={"frameBudget": "auto"},
        scene_map={},
    )

    assert [scene["scene_id"] for scene in scenes] == ["beat_01", "beat_02"]
    assert [scene["frame_count"] for scene in scenes] == [5, 5]


def test_parse_scene_blocks_accepts_beat_frame_binding() -> None:
    skeleton = "\n".join(
        [
            "///BEAT: id=beat_01 | title=Signal | location=loc_command | cast=cast_ava | props=",
            "///FRAME: beat=beat_01 | local_frame=1 | camera=north | cast=cast_ava | description=Ava watches the signal.",
        ]
    )

    scenes = _parse_scene_blocks(
        skeleton,
        manifest={},
        onboarding={"frameBudget": 12},
        scene_map={},
    )

    assert scenes[0]["scene_id"] == "beat_01"
    assert scenes[0]["frame_count"] == 1
    assert scenes[0]["frame_blueprints"][0]["scene_id"] == "beat_01"


def test_parse_scene_blocks_uses_stage1_frame_blueprints_as_exact_budget() -> None:
    skeleton = "\n".join(
        [
            "///CAST: id=cast_ava | name=Ava | role=lead",
            "///CAST: id=cast_zane | name=Zane | role=support",
            "///LOCATION: id=loc_command | name=Command Center",
            "///PROP: id=prop_morpher | name=Morpher",
            "///SCENE: id=scene_01 | title=Signal | location=loc_command | cast=cast_ava | props=prop_morpher",
            "**Beats",
            "///FRAME: scene=scene_01 | local_frame=1 | camera=south | shot_type_tag=wide | location=loc_command | cast=cast_ava:base | props=prop_morpher | screen_position=cast_ava=frame_center | looking_at=cast_ava=prop_morpher | facing_towards=cast_ava=forward | eye_direction=cast_ava=glancing_down | frame_role=cast_ava=subject | posture=cast_ava=standing | emotion=cast_ava=curious | emotion_intensity=cast_ava=0.52 | action=cast_ava=finds the morpher | movement=cast_ava=reaches toward the console | acting_cue=cast_ava=let recognition build | voice_quality=cast_ava=silent | background_sound=low command room hum | background_action=consoles blink | ambient_motion=console light flicker | has_dialogue=false | dialogue=none | description=Ava finds the morpher",
            "///FRAME: scene=scene_01 | local_frame=2 | camera=north | shot_type_tag=medium_two_shot | location=loc_command | cast=cast_ava:base,cast_zane:base | props=prop_morpher | screen_position=cast_ava=frame_left_third,cast_zane=frame_right_third | looking_at=cast_ava=cast_zane,cast_zane=cast_ava | facing_towards=cast_ava=profile_right,cast_zane=profile_left | eye_direction=cast_ava=at_target,cast_zane=at_target | frame_role=cast_ava=object,cast_zane=subject | posture=cast_ava=standing,cast_zane=standing | emotion=cast_ava=alert,cast_zane=urgent | emotion_intensity=cast_ava=0.61,cast_zane=0.78 | action=cast_ava=listens to Zane,cast_zane=steps beside Ava | movement=cast_ava=holds position,cast_zane=enters frame right | acting_cue=cast_ava=absorb the warning,cast_zane=deliver it quickly | voice_quality=cast_ava=silent,cast_zane=urgent and clear | background_sound=low command room hum | background_action=warning lights pulse | ambient_motion=red alert light sweep | has_dialogue=true | dialogue=Zane tells Ava the signal is live | description=Zane steps into the frame beside Ava",
            "///DIALOGUE: speaker=Zane | cast_id=cast_zane | line=The signal is live. | performance_note=urgent",
        ]
    )

    scenes = _parse_scene_blocks(
        skeleton,
        manifest={},
        onboarding={"frameBudget": 24},
        scene_map={},
    )

    assert scenes[0]["frame_count"] == 2
    assert scenes[0]["cast_in_scene"] == ["cast_ava", "cast_zane"]
    assert scenes[0]["cast_states"] == {"cast_ava": "base", "cast_zane": "base"}
    assert scenes[0]["frame_blueprints"][1]["has_dialogue"] is True
    assert scenes[0]["frame_blueprints"][1]["dialogue"] == "Zane: The signal is live."
    assert scenes[0]["frame_blueprints"][1]["dialogue_lines"][0]["line"] == "The signal is live."
    assert scenes[0]["frame_blueprints"][1]["screen_position_map"] == {
        "cast_ava": "frame_left_third",
        "cast_zane": "frame_right_third",
    }
    assert scenes[0]["frame_blueprints"][1]["facing_towards_map"] == {
        "cast_ava": "profile_right",
        "cast_zane": "profile_left",
    }
    assert scenes[0]["frame_blueprints"][1]["eye_direction_map"] == {
        "cast_ava": "at_target",
        "cast_zane": "at_target",
    }
    assert scenes[0]["frame_blueprints"][1]["cast_frame_state_maps"]["movement"] == {
        "cast_ava": "holds position",
        "cast_zane": "enters frame right",
    }
    assert scenes[0]["frame_blueprints"][1]["cast_frame_state_maps"]["acting_cue"]["cast_zane"] == "deliver it quickly"
    assert scenes[0]["frame_blueprints"][1]["cast_frame_state_maps"]["voice_quality"]["cast_zane"] == "urgent and clear"
    assert scenes[0]["frame_blueprints"][1]["background_sound"] == "low command room hum"


def test_manifest_projection_preserves_cast_prop_state_tags_into_stage2_contract(tmp_path: Path) -> None:
    projection = "\n".join(
        [
            "///BEAT: id=scene_01 | title=Signal | location=loc_kiosk | time_of_day=night | int_ext=INT | cast=cast_nova | props=prop_prism",
            "/// cast:cast_nova | cam:north | loc:loc_kiosk | cast_states:cast_nova=courier_utility_jacket | active_age:cast_nova=default | screen_position:cast_nova=frame_center | looking_at:cast_nova=prop_prism | facing_towards:cast_nova=forward | eye_direction:cast_nova=at_target | frame_role:cast_nova=subject | posture:cast_nova=standing | emotion:cast_nova=focused | emotion_intensity:cast_nova=0.7 | action:cast_nova=raises the prism | movement:cast_nova=lifts the prism toward eye line | acting_cue:cast_nova=notice the signal | voice_quality:cast_nova=silent | background_sound:soft electrical hum | background_action:kiosk light flickers | ambient_motion:cyan light pulse | suggested_duration:2",
            "Nova raises the prism into the kiosk light.",
            "///FRAME_CONTRACT: beat_id=scene_01 | local_frame=1",
            "| action_summary: cast_nova raises the prism",
            "| suggested_duration: 2",
            "| visual_flow_element: action",
            "| cast.cast_nova.active_state_tag: courier_utility_jacket",
            "| cast.cast_nova.active_age: default",
            "| prop.prop_prism.active_state_tag: projecting_map",
            "| prop.prop_prism.state: projecting_map",
            "| prop.prop_prism.frame_role: active_held",
            "| prop.prop_prism.holder_cast_id: cast_nova",
            "| prop.prop_prism.screen_position: foreground",
            "| prop.prop_prism.condition: projecting cyan map",
            "| prop.prop_prism.condition_or_action: projecting cyan map",
            "| prop.prop_prism.spatial_position: in Nova's hand",
            "| location.loc_kiosk.atmosphere_override: kiosk glass throws cyan reflections",
            "| location.loc_kiosk.lighting_override: cyan side light from the prism",
        ]
    )

    scenes = _parse_scene_blocks(
        projection,
        manifest={},
        onboarding={"frameBudget": 1},
        scene_map={},
    )
    scene = scenes[0]
    blueprint = scene["frame_blueprints"][0]
    assert blueprint["cast_states_map"] == {"cast_nova": "courier_utility_jacket"}
    assert blueprint["cast_frame_state_maps"]["active_age"] == {"cast_nova": "default"}
    assert blueprint["prop_frame_state_maps"]["prop_active_state_tag"] == {"prop_prism": "projecting_map"}
    assert blueprint["prop_frame_state_maps"]["prop_state"] == {"prop_prism": "projecting_map"}
    assert blueprint["prop_frame_state_maps"]["prop_condition"] == {"prop_prism": "projecting cyan map"}
    assert blueprint["location_frame_state"]["atmosphere_override"] == "kiosk glass throws cyan reflections"
    assert blueprint["location_frame_state"]["lighting_override"] == "cyan side light from the prism"

    class FailingLLM:
        async def generate_json(self, **_kwargs):
            raise AssertionError("stage1 parser markers should skip stager LLM")

    stager = asyncio.run(
        _run_scene_stager(
            FailingLLM(),
            scene,
            ["cast_nova"],
            ["prop_prism"],
            {},
            asyncio.Semaphore(1),
            "system",
        )
    )
    marker = stager["markers"][0]
    frame_id = _frame_id_for("scene_01", 1)
    contract = _contract("scene_01", 1)
    contract["cast_bundles"] = [
        {
            "frame_id": frame_id,
            "cast_id": "cast_nova",
            "fields": {
                "screen_position": "frame_center",
                "facing_direction": "forward",
                "eye_direction": "at_target",
                "looking_at": "prop_prism",
                "posture": "standing",
                "frame_role": "subject",
                "emotion": "focused",
                "emotion_intensity": 0.7,
                "action": "raises the prism",
                "movement": "Stage 2 drifted movement",
                "acting_cue": "notice the signal",
                "voice_quality": "silent",
            },
        }
    ]
    contract["prop_bundles"] = [
        {
            "frame_id": frame_id,
            "prop_id": "prop_prism",
            "fields": {
                "frame_role": "passive_present",
                "screen_position": "midground",
                "holder_cast_id": "",
                "condition": "generic glow",
                "interacting_cast": [],
            },
        }
    ]
    summary = {"errors": []}
    cast_bundles, prop_bundles, _cast_stubs, _prop_stubs = _normalize_frame_writer_bundles(
        frame_spawn=[(scene, marker, frame_id)],
        contract_by_frame={frame_id: contract},
        summary=summary,
    )

    _run_rep_coordination_wave(
        {"scenes": [scene]},
        [(scene, marker, frame_id)],
        [contract],
        cast_bundles,
        prop_bundles,
    )

    assert cast_bundles[0]["fields"]["active_state_tag"] == "courier_utility_jacket"
    assert cast_bundles[0]["fields"]["active_age"] == "default"
    assert prop_bundles[0]["fields"]["active_state_tag"] == "projecting_map"
    assert prop_bundles[0]["fields"]["state"] == "projecting_map"
    assert prop_bundles[0]["fields"]["condition"] == "projecting cyan map"

    text = assemble_creative_output(
        {"scenes": [scene]},
        [
            {
                "scene_id": "scene_01",
                "entry_conditions": "The kiosk is active.",
                "prose_paragraphs": ["Nova raises the prism into the kiosk light."],
                "dialogue_lines": [],
                "exit_conditions": "The map remains visible.",
                "continuity_carries_forward": "prism map",
            }
        ],
        [stager],
        [contract],
        cast_bundles,
        prop_bundles,
    )
    assert "cast_states:cast_nova=courier_utility_jacket" in text
    assert "active_age:cast_nova=default" in text
    assert "| cast.cast_nova.active_state_tag: courier_utility_jacket" in text
    assert "| prop.prop_prism.active_state_tag: projecting_map" in text
    assert "| prop.prop_prism.state: projecting_map" in text
    assert "| location.loc_kiosk.atmosphere_override: kiosk glass throws cyan reflections" in text
    assert "| location.loc_kiosk.lighting_override: cyan side light from the prism" in text

    co_dir = tmp_path / "creative_output"
    co_dir.mkdir()
    (co_dir / "outline_skeleton.md").write_text(
        "\n".join(
            [
                "///CAST: id=cast_nova | name=Nova | role=courier | state_tags=base,courier_utility_jacket",
                "///LOCATION: id=loc_kiosk | name=Kiosk | description=signal kiosk",
                "///PROP: id=prop_prism | name=Signal Prism | description=glass prism",
                "[//:variants /:state_tag=projecting_map /:name=Projecting Map /:description=cyan map projection]",
            ]
        ),
        encoding="utf-8",
    )
    (co_dir / "creative_output.md").write_text(text, encoding="utf-8")
    graph = parse_cc_output(tmp_path, ProjectNode(project_id="proj_test", title="Test"))
    assert graph.frames["f_001"].cast_visible[0].active_state_tag == "courier_utility_jacket"
    assert graph.frames["f_001"].cast_visible[0].active_age == "default"
    assert graph.frames["f_001"].prop_visible[0].active_state_tag == "projecting_map"
    assert graph.frames["f_001"].prop_visible[0].state == "projecting_map"
    assert graph.frames["f_001"].location_atmosphere_override == "kiosk glass throws cyan reflections"
    assert graph.frames["f_001"].location_lighting_override == "cyan side light from the prism"


def test_stage2_context_files_are_user_prompt_context_not_system_prompt() -> None:
    captured: dict[str, str] = {}

    class CapturingLLM:
        async def generate_json(self, **kwargs):
            captured["prompt"] = kwargs.get("prompt") or ""
            captured["system_prompt"] = kwargs.get("system_prompt") or ""
            return {
                "scene_id": "scene_01",
                "entry_conditions": "The scene is ready.",
                "prose_paragraphs": ["Nova holds the frame while the signal wakes."],
                "dialogue_lines": [],
                "exit_conditions": "The signal remains active.",
                "continuity_carries_forward": "signal",
            }

    asyncio.run(
        _run_prose_writer(
            CapturingLLM(),
            {
                "scene_id": "scene_01",
                "title": "Signal",
                "location": "loc_kiosk",
                "frame_count": 1,
                "cast_in_scene": ["cast_nova"],
                "mood": ["focused"],
            },
            {"cast_nova": {"name": "Nova", "role": "courier"}},
            {},
            asyncio.Semaphore(1),
            "SYSTEM ROLE ONLY",
            {},
            [
                {
                    "path": "creative_output/manifest.md",
                    "source": "stage1_manifest",
                    "text": "///Frames\n/:Cast_Visible:Nova::courier_utility_jacket::default",
                },
                {
                    "path": "creative_output/derived_outline_from_manifest.md",
                    "source": "derived_from_manifest",
                    "text": "/// cast:cast_nova | cast_states:cast_nova=courier_utility_jacket",
                },
            ],
        )
    )

    assert "### context_file: creative_output/manifest.md" in captured["prompt"]
    assert "### context_file: creative_output/derived_outline_from_manifest.md" in captured["prompt"]
    assert "courier_utility_jacket" in captured["prompt"]
    assert captured["system_prompt"] == "SYSTEM ROLE ONLY"


def test_dialogue_policy_prevents_strict_gist_synthesis_but_accepts_frame_lines() -> None:
    spawn = {
        "dialogue_policy": {"can_create_dialogue": False},
        "scenes": [
            {
                "scene_id": "scene_01",
                "cast_in_scene": ["cast_mei", "cast_min"],
            }
        ],
        "cast_seeds": {
            "cast_mei": {"name": "Mei"},
            "cast_min": {"name": "Min"},
        },
    }
    prose_results = [{"scene_id": "scene_01", "dialogue_lines": []}]
    stager_results = [
        {
            "scene_id": "scene_01",
            "markers": [
                {
                    "local_frame": 1,
                    "cast_in_frame": ["cast_mei", "cast_min"],
                    "has_dialogue": True,
                    "dialogue": "Mei challenges Min",
                }
            ],
        }
    ]

    assert _apply_dialogue_plan_to_stagers(spawn, prose_results, stager_results) == 0
    assert prose_results[0]["dialogue_lines"] == []
    assert stager_results[0]["markers"][0]["has_dialogue"] is False

    stager_results[0]["markers"][0]["dialogue_lines"] = [
        {
            "speaker": "Mei",
            "cast_id": "cast_mei",
            "line": "I choose my own price.",
            "performance_note": "quietly resolute",
        }
    ]

    assert _apply_dialogue_plan_to_stagers(spawn, prose_results, stager_results) == 1
    assert prose_results[0]["dialogue_lines"][0]["line"] == "I choose my own price."
    assert stager_results[0]["markers"][0]["has_dialogue"] is True


def test_dialogue_policy_unbound_alias_allows_direct_generation_without_gist_fallback() -> None:
    policy = _dialogue_policy_from_onboarding({"creativeFreedom": "unbound"})
    assert policy["creative_freedom"] == "unbounded"
    assert policy["can_create_dialogue"] is True
    assert "Do not rely on source-line coordinates or gist handoff" in policy["rule"]

    spawn = {
        "dialogue_policy": policy,
        "scenes": [{"scene_id": "scene_01", "cast_in_scene": ["cast_mei"]}],
        "cast_seeds": {"cast_mei": {"name": "Mei"}},
    }
    prose_results = [{"scene_id": "scene_01", "dialogue_lines": []}]
    stager_results = [
        {
            "scene_id": "scene_01",
            "markers": [
                {
                    "local_frame": 1,
                    "cast_in_frame": ["cast_mei"],
                    "has_dialogue": True,
                    "dialogue": "Mei admits she wants freedom",
                }
            ],
        }
    ]

    assert _apply_dialogue_plan_to_stagers(spawn, prose_results, stager_results) == 0
    assert prose_results[0]["dialogue_lines"] == []
    assert stager_results[0]["markers"][0]["has_dialogue"] is False


def test_slash_outline_fields_and_embedded_records_parse_to_graph_nodes() -> None:
    skeleton = "\n".join(
        [
            "///CAST:",
            "/:id=cast_zane",
            "/:name=Zane",
            "/:role=supporting",
            "/:gender=male",
            "/:age=teen",
            "/:build=lean",
            "/:hair=short,straight,black",
            "/:eye=brown",
            "/:skin=medium",
            "/:clothing=red jacket,dark jeans",
            "/:personality=brave,guarded",
            "/:wardrobe=red jacket over dark jeans",
            "/:state_tags=base,transformed",
            "[//:variants",
            "/:name=transformed",
            "/:age=teen",
            "/:appearance=armored ranger suit with helmet clipped to belt",
            "/:hair=short,straight,black",
            "/:eye=brown",
            "/:build=lean athletic",
            "]",
            "///LOCATION:",
            "/:id=loc_command_center",
            "/:name=Command Center",
            "/:type=interior",
            "/:atmosphere=charged technical air",
            "/:description=underground command chamber",
            "[//:sublocations",
            "/:name=Viewing Alcove",
            "/:description=raised console nook with glowing wall display",
            "/:directional_views=north: display wall; south: main floor",
            "]",
            "///PROP:",
            "/:id=prop_morpher",
            "/:name=Morpher",
            "/:description=compact wrist device",
            "/:significance=activates transformation",
            "[//:variants",
            "/:name=active",
            "/:appearance=lit faceplate with red energy",
            "/:operation=ready to transform",
            "]",
        ]
    )
    warnings: list[str] = []

    cast_nodes = extract_cast_tags(skeleton, warnings)
    location_nodes, sublocation_nodes = extract_location_tags(skeleton, warnings)
    prop_nodes = extract_prop_tags(skeleton, warnings)

    zane = cast_nodes[0]
    assert zane.cast_id == "cast_zane"
    assert "transformed" in zane.state_variants
    assert "armored ranger suit" in zane.state_variants["transformed"].description

    locations = {loc.location_id: loc for loc in location_nodes}
    sublocations = {loc.location_id: loc for loc in sublocation_nodes}
    sublocation_id = "loc_command_center_viewing_alcove"
    assert sublocation_id not in locations
    assert sublocation_id in sublocations
    assert sublocations[sublocation_id].parent_location_id == "loc_command_center"
    assert sublocations[sublocation_id].description.startswith("raised console nook")

    prop = prop_nodes[0]
    assert prop.prop_id == "prop_morpher"
    assert "active" in prop.story_summary
    assert "lit faceplate" in prop.story_summary
    assert warnings == []


def test_scene_stager_preserves_stage1_frame_blueprints_without_llm() -> None:
    class FailingLLM:
        async def generate_json(self, **_kwargs):
            raise AssertionError("stage1 frame blueprints should skip stager LLM")

    scene = {
        "scene_id": "scene_01",
        "cast_in_scene": ["cast_ava", "cast_zane"],
        "prop_in_scene": ["prop_morpher"],
        "frame_count": 2,
        "frame_blueprints": [
            {
                "local_frame": 1,
                "cam_direction": "south",
                "cast_in_frame": ["cast_ava"],
                "prop_in_frame": ["prop_morpher"],
                "cast_states_map": {"cast_ava": "base"},
                "has_dialogue": False,
                "description": "Ava finds the morpher",
            },
            {
                "local_frame": 2,
                "cam_direction": "north",
                "cast_in_frame": ["cast_zane", "cast_ava"],
                "prop_in_frame": ["prop_morpher"],
                "cast_states_map": {"cast_zane": "base"},
                "has_dialogue": True,
                "dialogue": "The signal is live.",
                "description": "Zane steps into the frame",
            },
        ],
    }

    result = asyncio.run(
        _run_scene_stager(
            FailingLLM(),
            scene,
            ["cast_ava", "cast_zane"],
            ["prop_morpher"],
            {},
            asyncio.Semaphore(1),
            "system",
        )
    )

    assert result["_stage1_frame_blueprints"] is True
    assert [marker["local_frame"] for marker in result["markers"]] == [1, 2]
    assert result["markers"][1]["cast_in_frame"] == ["cast_zane", "cast_ava"]
    assert result["markers"][1]["has_dialogue"] is True
    assert result["markers"][1]["description"] == "Zane steps into the frame"


def test_derive_spawn_manifest_repairs_missing_individual_cast_and_drops_aggregates(tmp_path: Path) -> None:
    creative_dir = tmp_path / "creative_output"
    source_dir = tmp_path / "source_files"
    creative_dir.mkdir()
    source_dir.mkdir()
    (creative_dir / "outline_skeleton.md").write_text(
        "\n".join(
            [
                "## B. Character Roster",
                "///CAST: id=cast_lyra | name=Lyra | role=protagonist | gender=female | age=adult | build=athletic | hair=long,braided,black | skin=medium | clothing=jacket | personality=focused | wardrobe=dark field jacket | state_tags=base",
                "## C. Location Roster",
                "///LOCATION: id=loc_roof | name=Roof | type=exterior | atmosphere=wind | description=roof",
                "## D. Prop Roster",
                "///PROP: id=prop_coin | name=Coin | description=signal coin",
                "///SCENE: id=scene_01 | title=Signal | location=loc_roof | cast=cast_lyra,cast_zane,cast_reporters | cast_states=cast_all:base,cast_zane:base | props=prop_coin",
                "///SCENE_STAGING: id=scene_01 | location=loc_roof",
                "| start: cast_lyra=frame_left,cast_zane,profile_right,forward | cast_zane=frame_right,cast_lyra,profile_left,forward | cast_reporters=background,camera,forward,forward",
            ]
        ),
        encoding="utf-8",
    )
    (source_dir / "onboarding_config.json").write_text('{"frameBudget": 5}', encoding="utf-8")
    (source_dir / "scene_map.json").write_text("{}", encoding="utf-8")
    (tmp_path / "project_manifest.json").write_text("{}", encoding="utf-8")

    spawn = derive_spawn_manifest(tmp_path)

    assert "cast_zane" in spawn["cast_roster"]
    assert "cast_reporters" not in spawn["cast_roster"]
    assert spawn["scenes"][0]["cast_in_scene"] == ["cast_lyra", "cast_zane"]
    assert spawn["scenes"][0]["cast_states"] == {"cast_zane": "base"}
    assert spawn["cast_roster_repairs"]["added_missing_individuals"] == ["cast_zane"]
    assert {"cast_all", "cast_reporters"} <= set(spawn["cast_roster_repairs"]["ignored_aggregates"])
    assert "///CAST: id=cast_zane" in (creative_dir / "outline_skeleton.md").read_text(encoding="utf-8")
