import asyncio
from pathlib import Path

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
    _frame_id_for,
    _parse_scene_blocks,
    _run_scene_stager,
    _run_checkpointed_jobs,
    _run_rep_coordination_wave,
    _write_scene_drafts,
    assemble_creative_output,
    derive_spawn_manifest,
)
from pipeline.graph.schema import CastFrameRole, ProjectNode, PropFrameRole


def test_checkpointed_jobs_repush_missing_nodes(tmp_path: Path) -> None:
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
        _run_checkpointed_jobs(tmp_path, namespace="test_namespace", tier="test_tier", jobs=jobs)
    )

    assert [result["id"] for result in results] == ["node_a", "node_b"]
    assert attempts == {"node_a": 1, "node_b": 2}
    assert metadata["waves"][0]["completed"] == 1
    assert metadata["waves"][0]["failed_or_rejected"] == 1
    assert metadata["waves"][1]["completed"] == 1
    assert metadata["missing"] == 0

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
        )
    )

    assert [result["id"] for result in resumed_results] == ["node_a", "node_b"]
    assert resumed_metadata["reused"] == 2
    assert resumed_metadata["waves"] == []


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
    }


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
