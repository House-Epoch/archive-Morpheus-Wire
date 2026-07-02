"""
Unit tests for pipeline/graph/rep_chunks.py — the REP chunk engine
(Stage 3.1 + 3.3 of docs/rep_migration_workflow.md).

Covers: tag-grammar extraction (happy path, unknown keys, malformed numerics,
truncation tolerance), the [sens]-text lint exemption, each lint
positive+negative, dialogue verbatim by tier, the mechanical assembler
(structured passthrough, prose routing, soft-wrap caps, tag→bundle/sens
mapping), and the §1.3 demand-bijection self-check.
"""

from __future__ import annotations

import pytest

from pipeline.graph.rep_chunks import (
    ABSORBED_FIELDS,
    CHUNK_CONTRACT_DESTINATIONS,
    CHUNK_KINDS,
    CamTag,
    CastTag,
    ChunkResult,
    FIELD_ROUTING,
    FRAME_STATE_CHAR_CAP,
    PropTag,
    RETIRED_FIELDS,
    SensTag,
    assemble_contract,
    authoring_format,
    chunk_model,
    extract_chunk,
    lint_blocking,
    lint_coverage,
    lint_dialogue_verbatim,
    lint_image_start,
    rep_conf_threshold,
    rep_rounds,
    soft_wrap,
)


# ─── Env flags (read at call time) ──────────────────────────────────────────


def test_env_flag_defaults(monkeypatch: pytest.MonkeyPatch):
    for name in (
        "MORPHEUSWIRE_PHASE2_AUTHORING_FORMAT",
        "MORPHEUSWIRE_PHASE2_CHUNK_MODEL",
        "MORPHEUSWIRE_PHASE2_REP_ROUNDS",
        "MORPHEUSWIRE_PHASE2_REP_CONF_THRESHOLD",
    ):
        monkeypatch.delenv(name, raising=False)
    assert authoring_format() == "json"
    assert chunk_model() == ""  # empty → DeepSeek profile
    assert rep_rounds() == 2
    assert rep_conf_threshold() == 0.75


def test_env_flags_read_at_call_time(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("MORPHEUSWIRE_PHASE2_AUTHORING_FORMAT", "hybrid")
    monkeypatch.setenv("MORPHEUSWIRE_PHASE2_CHUNK_MODEL", "deepseek-v4-flash")
    monkeypatch.setenv("MORPHEUSWIRE_PHASE2_REP_ROUNDS", "3")
    monkeypatch.setenv("MORPHEUSWIRE_PHASE2_REP_CONF_THRESHOLD", "0.5")
    assert authoring_format() == "hybrid"
    assert chunk_model() == "deepseek-v4-flash"
    assert rep_rounds() == 3
    assert rep_conf_threshold() == 0.5


def test_env_flags_invalid_values_fall_back(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("MORPHEUSWIRE_PHASE2_AUTHORING_FORMAT", "yaml")
    monkeypatch.setenv("MORPHEUSWIRE_PHASE2_REP_ROUNDS", "two")
    monkeypatch.setenv("MORPHEUSWIRE_PHASE2_REP_CONF_THRESHOLD", "high")
    assert authoring_format() == "json"
    assert rep_rounds() == 2
    assert rep_conf_threshold() == 0.75


# ─── Extraction: happy path ─────────────────────────────────────────────────


HAPPY_RAW = (
    "Zane holds the map flat against the crate lid.\n"
    "Maya crouches two metres north of him, palm on the floor.\n"
    "\n"
    "[cast id=cast_zane x=1.5 z=-2.0 face=north look=cast_maya posture=crouching]\n"
    "[cam mode=focus pos=crate:north:3 face=south h=1.6 targets=cast_zane,cast_maya]\n"
    "[prop id=prop_map at=1.4,-2.1 holder=cast_zane interact=cast_zane,cast_maya]\n"
    '[sens if="the map moves" then="reframe closer on the map" conf=0.8 to=next_frame]\n'
)


def test_extract_happy_path_prose_and_all_four_tag_kinds():
    result = extract_chunk("blocking", HAPPY_RAW)
    assert result.prose == (
        "Zane holds the map flat against the crate lid.\n"
        "Maya crouches two metres north of him, palm on the floor."
    )
    assert len(result.tags) == 4
    assert not result.lint_notes

    cast = result.cast_tags[0]
    assert isinstance(cast, CastTag)
    assert cast.id == "cast_zane"
    assert cast.x == pytest.approx(1.5)
    assert cast.z == pytest.approx(-2.0)
    assert cast.face == "north"
    assert cast.look == "cast_maya"
    assert cast.posture == "crouching"

    cam = result.cam_tags[0]
    assert isinstance(cam, CamTag)
    assert cam.mode == "focus"
    assert cam.pos == "crate:north:3"
    assert cam.face == "south"
    assert cam.h == pytest.approx(1.6)
    assert cam.targets == ["cast_zane", "cast_maya"]

    prop = result.prop_tags[0]
    assert isinstance(prop, PropTag)
    assert prop.id == "prop_map"
    assert prop.at == "1.4,-2.1"
    assert prop.holder == "cast_zane"
    assert prop.interact == ["cast_zane", "cast_maya"]

    sens = result.sens_tags[0]
    assert isinstance(sens, SensTag)
    assert sens.condition == "the map moves"
    assert sens.delta == "reframe closer on the map"
    assert sens.conf == pytest.approx(0.8)
    assert sens.to == "next_frame"


def test_extract_multiple_tags_on_one_line():
    result = extract_chunk("blocking", "Prose line.\n[cast id=cast_a x=1 z=2] [prop id=prop_k at=shelf]")
    assert result.prose == "Prose line."
    assert len(result.cast_tags) == 1
    assert len(result.prop_tags) == 1


def test_extract_unknown_keys_ignored():
    result = extract_chunk("blocking", "[cast id=cast_a x=1 z=2 vibe=chill wardrobe=coat]")
    cast = result.cast_tags[0]
    assert cast.id == "cast_a"
    assert cast.x == pytest.approx(1.0)
    assert cast.extras == {"vibe": "chill", "wardrobe": "coat"}
    assert not [n for n in result.lint_notes if n.kind != "unknown_tag"]


def test_extract_unknown_tag_kind_ignored_with_note():
    result = extract_chunk("blocking", "[zoom level=3]")
    assert result.tags == []
    assert any(n.kind == "unknown_tag" for n in result.lint_notes)


def test_extract_malformed_numeric_becomes_none_with_note():
    result = extract_chunk("blocking", "[cast id=cast_a x=abc z=2.0]")
    cast = result.cast_tags[0]
    assert cast.x is None
    assert cast.z == pytest.approx(2.0)
    notes = [n for n in result.lint_notes if n.kind == "invalid_numeric"]
    assert len(notes) == 1
    assert "x=" in notes[0].message


def test_extract_truncated_trailing_tag_dropped():
    raw = (
        "Zane braces against the crate.\n"
        "[cast id=cast_zane x=1.0 z=-2.0]\n"
        "[prop id=prop_map at=1.4,-2"
    )
    result = extract_chunk("blocking", raw)
    assert result.prose == "Zane braces against the crate."
    assert len(result.cast_tags) == 1
    assert result.prop_tags == []
    assert any(n.kind == "truncated_tag" for n in result.lint_notes)


def test_extract_truncated_tail_after_complete_tag_on_same_line():
    result = extract_chunk("blocking", "[cast id=cast_a x=1 z=2] [prop id=prop_k at=she")
    assert len(result.cast_tags) == 1
    assert result.prop_tags == []
    assert any(n.kind == "truncated_tag" for n in result.lint_notes)


def test_extract_rejects_unknown_chunk_kind():
    with pytest.raises(ValueError):
        extract_chunk("background", "text")


# ─── Lints: motion verbs + [sens] exemption ─────────────────────────────────


def test_lint_image_start_flags_motion_verbs():
    findings = lint_image_start("Zane walks to the door and reaches for the handle.")
    assert len(findings) == 1
    assert findings[0].kind == "motion_verb"
    assert "walks" in findings[0].message
    assert "reaches" in findings[0].message


def test_lint_image_start_clean_held_pose():
    assert lint_image_start("Zane stands frozen at the door, hand flat on the handle.") == []


def test_sens_text_exempt_from_motion_verb_lint():
    prose = (
        "Zane stands frozen at the door. "
        '[sens if="he walks away mid-shot" then="cut earlier" conf=0.7 to=sc01__f002]'
    )
    assert lint_image_start(prose) == []


def test_sens_text_exempt_from_screen_space_lint():
    prose = (
        "Maya stands two metres north of the crate. "
        '[sens if="she reads screen left" then="mirror the blocking" conf=0.6 to=scene.AXIS_SIDE]'
    )
    assert lint_blocking(prose) == []


# ─── Lints: world-space blocking ─────────────────────────────────────────────


@pytest.mark.parametrize("bad", [
    "Maya stands screen left of Zane.",
    "The guard drifts to frame right.",
    "He waits camera left, half in shadow.",
    "The crate sits left of frame.",
    "Dust hangs in the foreground of the shot.",
    "A silhouette waits in the background of the frame.",
])
def test_lint_blocking_flags_screen_relative_vocabulary(bad: str):
    findings = lint_blocking(bad)
    assert len(findings) == 1
    assert findings[0].kind == "screen_space"


def test_lint_blocking_world_space_is_clean():
    assert lint_blocking(
        "Maya stands two metres north of Zane, facing the east wall; "
        "the crate sits between them at the room's centre."
    ) == []


# ─── Lints: coverage checklists ─────────────────────────────────────────────


def test_lint_coverage_blocking_all_cast_named():
    work_order = {
        "cast_in_frame": ["cast_zane", "cast_m01"],
        "cast_names": {"cast_m01": "Maya"},
    }
    prose = "Zane braces against the crate while Maya circles to the north wall."
    assert lint_coverage("blocking", prose, work_order) == []


def test_lint_coverage_blocking_missing_cast_flagged():
    work_order = {
        "cast_in_frame": ["cast_zane", "cast_m01"],
        "cast_names": {"cast_m01": "Maya"},
    }
    findings = lint_coverage("blocking", "Zane braces against the crate alone.", work_order)
    assert len(findings) == 1
    assert findings[0].kind == "coverage_blocking_cast"
    assert "cast_m01" in findings[0].message


def test_lint_coverage_blocking_accepts_full_id_mention():
    work_order = {"cast_in_frame": ["cast_zane"]}
    assert lint_coverage("blocking", "cast_zane braces against the crate.", work_order) == []


def test_lint_coverage_image_start_light_and_motion():
    ok = "Lantern glow pools on the crate lid; Zane holds a frozen half-crouch."
    assert lint_coverage("image_start", ok, {}) == []

    findings = lint_coverage("image_start", "The room is dark. Zane is walking.", {})
    kinds = {f.kind for f in findings}
    assert kinds == {"coverage_image_start_light", "coverage_image_start_motion"}


def test_lint_coverage_image_start_accepts_declared_source():
    work_order = {"motivated_light_source": "bioluminescent moss"}
    prose = "Bioluminescent moss picks the wall out in pale green; Zane stays motionless."
    assert lint_coverage("image_start", prose, work_order) == []


def test_lint_coverage_video_resolve_landing_state():
    assert lint_coverage("video_resolve", "The door swings and settles shut.", {}) == []
    findings = lint_coverage("video_resolve", "The door swings wide.", {})
    assert len(findings) == 1
    assert findings[0].kind == "coverage_video_resolve_landing"


def test_lint_coverage_video_resolve_accepts_next_frame_pose():
    work_order = {"next_frame_opening_pose": "Zane stands at the threshold"}
    prose = "The push carries forward until Zane stands at the threshold."
    assert lint_coverage("video_resolve", prose, work_order) == []


def test_lint_coverage_story_has_no_demands():
    assert lint_coverage("story", "", {}) == []


# ─── Lints: dialogue verbatim by tier ───────────────────────────────────────


def test_dialogue_verbatim_strict_present_whitespace_normalized():
    prose = 'Maya lowers her voice: "We leave   at dawn." She turns away.'
    assert lint_dialogue_verbatim(prose, ["We leave at dawn."], "strict") == []


@pytest.mark.parametrize("tier", ["strict", "balanced"])
def test_dialogue_verbatim_missing_line_flagged_on_enforced_tiers(tier: str):
    findings = lint_dialogue_verbatim("Maya says they leave soon.", ["We leave at dawn."], tier)
    assert len(findings) == 1
    assert findings[0].kind == "dialogue_verbatim"


def test_dialogue_verbatim_creative_tier_not_enforced():
    assert lint_dialogue_verbatim("Maya says they leave soon.", ["We leave at dawn."], "creative") == []


# ─── Assembler ───────────────────────────────────────────────────────────────


def _work_order() -> dict:
    return {
        "frame_id": "sc01__f001",
        "scene_id": "sc01",
        "local_frame": 1,
        "suggested_duration": 4.0,
        "anchor_role": "anchor",
        "composition": {"shot": "wide_group", "angle": "high", "movement": "static", "focus": "cast_zane"},
        "shot_variation": {"shot_type": "wide_group", "prior_frame_relation": "new_setup"},
        "dialogue": {"coverage": "primary", "coverage_anchor": "nearest"},
        "camera_intent": {"mode": "focus", "on": "cast_zane"},
        "cast_bundles": [
            {"cast_id": "cast_zane", "frame_id": "sc01__f001", "fields": {"emotion": "wary"}},
        ],
        "prop_bundles": [],
    }


def _chunks() -> dict[str, ChunkResult]:
    return {
        "story": extract_chunk("story", 'Maya: "We leave at dawn."\nZane does not answer.\n'),
        "blocking": extract_chunk(
            "blocking",
            "Zane braces against the crate; Maya circles to the north wall.\n"
            "[cast id=cast_zane x=1.0 z=-2.0 face=north look=cast_maya posture=standing]\n"
            "[cam mode=focus face=south h=1.7 targets=cast_zane]\n"
            "[prop id=prop_map at=anchor_crate holder=none interact=cast_zane]\n"
            '[sens if="the crate opens" then="hold wider" conf=0.9 to=sc01__f002]',
        ),
        "image_start": extract_chunk(
            "image_start",
            "Lantern glow pools on the crate lid; Zane holds a frozen half-crouch.",
        ),
        "video_resolve": extract_chunk(
            "video_resolve",
            "Zane sweeps the map off the crate. A low rumble rolls through the hull. "
            "Distant music drifts from the bay. The map settles flat on the floor.",
        ),
    }


def test_assemble_structured_passthrough_verbatim():
    work_order = _work_order()
    contract = assemble_contract(work_order, _chunks())
    assert contract["frame_id"] == "sc01__f001"
    assert contract["suggested_duration"] == 4.0
    assert contract["anchor_role"] == "anchor"
    assert contract["composition"] == work_order["composition"]
    assert contract["shot_variation"] == work_order["shot_variation"]
    assert contract["dialogue"] == work_order["dialogue"]
    # Deep-copied: mutating the contract never leaks back into the work order.
    contract["composition"]["shot"] = "close_single"
    assert work_order["composition"]["shot"] == "wide_group"


def test_assemble_prose_lands_in_routed_fields():
    chunks = _chunks()
    contract = assemble_contract(_work_order(), chunks)

    assert contract["story_text"] == chunks["story"].prose
    assert contract["blocking_text"] == chunks["blocking"].prose
    # Readiness-gate materialization (design lock §1.1 caveat 2).
    assert contract["shot_description"] == chunks["blocking"].prose

    assert contract["image_start_text"] == chunks["image_start"].prose
    assert contract["frame_state"] == chunks["image_start"].prose
    assert contract["background_visual_description"] == chunks["image_start"].prose
    assert contract["lighting"] == chunks["image_start"].prose

    assert contract["video_resolve_text"] == chunks["video_resolve"].prose
    assert contract["transition_action"] == chunks["video_resolve"].prose
    assert contract["action_summary"] == "Zane sweeps the map off the crate."
    assert contract["video_optimized_prompt_block"] == chunks["video_resolve"].prose
    assert "rumble" in contract["sfx_description"]
    assert "settles flat" not in contract["sfx_description"]
    assert "music" in contract["atmospheric_sound_description"]
    assert "settles flat" not in contract["atmospheric_sound_description"]


def test_assemble_tags_map_to_bundles_and_camera_intent():
    contract = assemble_contract(_work_order(), _chunks())

    zane = next(b for b in contract["cast_bundles"] if b["cast_id"] == "cast_zane")
    assert zane["fields"]["x"] == pytest.approx(1.0)
    assert zane["fields"]["z"] == pytest.approx(-2.0)
    assert zane["fields"]["facing"] == "north"
    assert zane["fields"]["looking_at"] == "cast_maya"
    assert zane["fields"]["posture"] == "standing"
    assert zane["fields"]["emotion"] == "wary"  # pre-existing field preserved

    prop = next(b for b in contract["prop_bundles"] if b["prop_id"] == "prop_map")
    assert prop["fields"]["anchor"] == "anchor_crate"
    assert prop["fields"]["holder_cast_id"] == ""  # holder=none
    assert prop["fields"]["interacting_cast"] == ["cast_zane"]

    intent = contract["camera_intent"]
    assert intent["mode"] == "focus"
    assert intent["facing"] == "south"
    assert intent["elevation_m"] == pytest.approx(1.7)
    assert intent["targets"] == ["cast_zane"]
    assert intent["on"] == "cast_zane"  # work-order key preserved under merge


def test_assemble_prop_tag_numeric_at_becomes_coordinates():
    chunks = {"blocking": extract_chunk("blocking", "Prose.\n[prop id=prop_map at=1.4,-2.1]")}
    contract = assemble_contract({"frame_id": "sc01__f001"}, chunks)
    prop = contract["prop_bundles"][0]
    assert prop["fields"]["x"] == pytest.approx(1.4)
    assert prop["fields"]["z"] == pytest.approx(-2.1)
    assert "anchor" not in prop["fields"]


def test_assemble_sens_maps_to_field_sensitivities_shape():
    contract = assemble_contract(_work_order(), _chunks())
    items = contract["field_sensitivities"]
    assert len(items) == 1
    assert items[0] == {
        "counterfactual": "the crate opens",
        "predicted_delta": "hold wider",
        "confidence": pytest.approx(0.9),
        "communication_target": "sc01__f002",
    }


def test_assemble_soft_wrap_caps_at_sentence_boundary_with_note():
    long_prose = "The lantern glow pools on the crate lid in a warm ring. " * 20
    chunk = ChunkResult(kind="image_start", prose=long_prose.strip())
    contract = assemble_contract({"frame_id": "f"}, {"image_start": chunk})

    frame_state = contract["frame_state"]
    assert len(frame_state) <= FRAME_STATE_CHAR_CAP
    assert frame_state.endswith(".")  # sentence boundary, not mid-word
    assert any(n.kind == "soft_wrap" for n in chunk.lint_notes)
    # Uncapped destinations keep the full prose.
    assert contract["background_visual_description"] == chunk.prose


def test_soft_wrap_short_text_untouched():
    text, truncated = soft_wrap("Short text.", 600)
    assert text == "Short text." and truncated is False


# ─── Bijection self-check (design lock §1.3) ────────────────────────────────

EXPECTED_ABSORBED_FIELDS = {
    # demands_blocking.md
    "composition.placement": "blocking",
    "composition.grouping": "blocking",
    "composition.blocking": "blocking",
    "composition.depth_of_field": "blocking",
    "directing.dramatic_purpose": "blocking",
    "directing.beat_turn": "blocking",
    "directing.pov_owner": "blocking",
    "directing.power_dynamic": "blocking",
    "directing.camera_motivation": "blocking",
    "directing.movement_motivation": "blocking",
    "directing.movement_path": "blocking",
    "directing.reaction_target": "blocking",
    "shot_variation.variation_reason": "blocking",
    "prop.spatial_position": "blocking",
    # demands_image_start.md
    "frame_state": "image_start",
    "environment.lighting.direction": "image_start",
    "environment.lighting.quality": "image_start",
    "environment.lighting.color_temp": "image_start",
    "environment.lighting.motivated_source": "image_start",
    "environment.atmosphere.weather": "image_start",
    "environment.materials_present": "image_start",
    "environment.foreground_objects": "image_start",
    "environment.midground_detail": "image_start",
    "environment.background_depth": "image_start",
    "background.visible_description": "image_start",
    "background.background_action": "image_start",
    "background.depth_layers": "image_start",
    "directing.background_life": "image_start",
    "cast.emotion": "image_start",
    "cast.action": "image_start",
    "prop.condition_or_action": "image_start",
    # demands_video_resolve.md
    "action_summary": "video_resolve",
    "video_optimized_prompt_block": "video_resolve",
    "transition_action": "video_resolve",
    "background.background_sound": "video_resolve",
    "background.background_music": "video_resolve",
    "environment.atmosphere.ambient_motion": "video_resolve",
    "cast.movement": "video_resolve",
    "cast.acting_cue": "video_resolve",
}

EXPECTED_RETIRED_FIELDS = {
    "rationale",
    "directing.viewer_knowledge_delta",
    "directing.tension_source",
    "cast.emotion_intensity",
    "cast.voice_quality",
    "prop.screen_position",
    "emotional_arc",
}


def test_absorbed_fields_match_design_lock_1_3():
    assert ABSORBED_FIELDS == EXPECTED_ABSORBED_FIELDS


def test_retired_fields_match_design_lock_and_are_disjoint():
    assert set(RETIRED_FIELDS) == EXPECTED_RETIRED_FIELDS
    assert set(RETIRED_FIELDS) & set(ABSORBED_FIELDS) == set()


def test_routing_table_internally_consistent():
    assert set(FIELD_ROUTING) == set(ABSORBED_FIELDS)
    assert set(ABSORBED_FIELDS.values()) <= set(CHUNK_KINDS)
    assert set(CHUNK_CONTRACT_DESTINATIONS) == set(CHUNK_KINDS)
    # story is the structured pass-through block: no absorbed fields.
    assert "story" not in set(ABSORBED_FIELDS.values())
