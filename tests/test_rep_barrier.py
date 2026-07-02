"""Stage-4 REP barrier: θ, seam check, sensitivity routing, consensus, snap/fills.

Spec: docs/rep_stage1_design_lock.md §1.2 (seam decision table) and §1.4
(scene-hermetic policy); docs/rep_deepseek_execution_plan.md §2 M3.
"""

from __future__ import annotations

import copy

from pipeline.graph.rep_barrier import (
    CAM_STATIC_EPS_M,
    SeamFinding,
    apply_deterministic_fills,
    check_seams,
    compute_scene_theta,
    route_sensitivities,
    run_barrier,
    serialize_theta,
    snap_coordinates,
    THETA_SERIALIZED_MAX_CHARS,
)


def _frame(
    fid: str,
    *,
    shot_type: str = "medium_single",
    relation: str = "angle_change",
    cast: tuple[str, ...] = ("cast_a",),
    cam_position: str = "",
    duration: float = 4.0,
    coverage: str = "none",
    **extra,
) -> dict:
    contract = {
        "frame_id": fid,
        "suggested_duration": duration,
        "shot_variation": {"shot_type": shot_type, "prior_frame_relation": relation},
        "camera_intent": {"position": cam_position} if cam_position else {},
        "cast_bundles": [
            {"cast_id": cid, "fields": {"x": 0.0, "z": 0.0}} for cid in cast
        ],
        "dialogue": {"coverage": coverage},
        "field_sensitivities": [],
    }
    contract.update(extra)
    return contract


BOUNDS = {"half_w": 4.0, "half_d": 4.0, "zones": {}}


# ── θ ────────────────────────────────────────────────────────────────────────


def _six_frame_scene() -> list[dict]:
    types = [
        "wide_master", "wide_master",
        "close_single",
        "over_shoulder", "over_shoulder", "over_shoulder",
    ]
    positions = ["table:north:2"] * 4 + ["table:south:1"] * 2
    return [
        _frame(f"s1__f{i:03d}", shot_type=st, cam_position=pos)
        for i, (st, pos) in enumerate(zip(types, positions), start=1)
    ]


def test_theta_cut_rhythm_runs() -> None:
    theta = compute_scene_theta(_six_frame_scene())
    cut = theta["CUT_RHYTHM"]
    assert cut["shots"] == 6
    assert cut["median_run"] == 2.0  # runs are [2, 1, 3]
    assert cut["run_histogram"] == {"1": 1, "2": 1, "3": 1}


def test_theta_axis_side_majority_per_anchor() -> None:
    theta = compute_scene_theta(_six_frame_scene())
    axis = theta["AXIS_SIDE"]
    assert axis["per_anchor"] == {"table": "north"}
    assert axis["majority"] == "north"


def test_theta_tension_curve_authored_wins() -> None:
    frames = _six_frame_scene()
    authored = ["static", "rising", "rising", "peak", "falling", "release"]
    theta = compute_scene_theta(
        frames, scene_contract={"theta": {"TENSION_CURVE": authored}}
    )
    assert theta["TENSION_CURVE"] == authored


def test_theta_tension_curve_bad_authored_falls_back_to_derived() -> None:
    frames = _six_frame_scene()
    theta = compute_scene_theta(
        frames, scene_contract={"theta": {"TENSION_CURVE": ["static"]}}  # wrong length
    )
    assert len(theta["TENSION_CURVE"]) == len(frames)


def test_theta_coverage_pattern_histogram() -> None:
    theta = compute_scene_theta(_six_frame_scene())
    assert theta["COVERAGE_PATTERN"]["shot_types"] == {
        "close_single": 1, "over_shoulder": 3, "wide_master": 2,
    }


def test_serialize_theta_compact() -> None:
    line = serialize_theta(compute_scene_theta(_six_frame_scene()))
    assert len(line) <= THETA_SERIALIZED_MAX_CHARS
    for var in ("CUT_RHYTHM", "AXIS_SIDE", "TENSION_CURVE", "COVERAGE_PATTERN"):
        assert var in line


# ── Seam check: exemptions ───────────────────────────────────────────────────


def _pair_finding(prev: dict, nxt: dict, **kwargs) -> SeamFinding:
    findings = check_seams([prev, nxt], scene_id="s1", **kwargs)
    assert len(findings) == 1
    return findings[0]


def test_seam_exempt_insert_shot() -> None:
    f = _pair_finding(_frame("f1"), _frame("f2", shot_type="prop_insert"))
    assert f.exempt and f.exemption == "insert_shot" and f.verdict == "CUT"


def test_seam_exempt_solo_single() -> None:
    nxt = _frame("f2")
    nxt["camera_intent"]["solo"] = True
    f = _pair_finding(_frame("f1"), nxt)
    assert f.exempt and f.exemption == "solo_single"


def test_seam_exempt_partial_coverage_requires_cast_subset() -> None:
    prev = _frame("f1", cast=("cast_a", "cast_b"))
    nxt = _frame("f2", cast=("cast_a",))
    nxt["shot_variation"]["partial_subjects"] = ["cast_a"]
    assert _pair_finding(prev, nxt).exemption == "partial_coverage"


def test_seam_exempt_authored_cut() -> None:
    f = _pair_finding(_frame("f1"), _frame("f2", relation="new_setup"))
    assert f.exempt and f.exemption == "authored_cut"


def test_seam_cross_scene_pair_always_exempt_cut() -> None:
    findings = check_seams(
        [_frame("f1"), _frame("f2")], next_scene_first=_frame("s2__f001"), scene_id="s1",
    )
    boundary = findings[-1]
    assert boundary.exempt and boundary.exemption == "cross_scene"
    assert boundary.verdict == "CUT" and not boundary.violation


# ── Seam check: the 5 checks in order ────────────────────────────────────────


def test_seam_check1_location_change_cuts() -> None:
    f = _pair_finding(
        _frame("f1"), _frame("f2"),
        location_by_frame={"f1": "loc_hall", "f2": "loc_garden"},
    )
    assert f.verdict == "CUT" and f.failed_check == 1 and f.check_name == "same_location"


def test_seam_check2_unexplained_entrance_cuts_and_named_entrance_passes() -> None:
    prev = _frame("f1", cast=("cast_a",))
    nxt = _frame("f2", cast=("cast_a", "cast_b"))
    f = _pair_finding(prev, nxt)
    assert f.failed_check == 2 and "cast_b" in f.detail

    named = dict(prev, video_resolve_text="Cast_b enters through the archway.")
    f2 = _pair_finding(named, nxt)
    assert f2.failed_check != 2


def test_seam_check3_cast_motion_budget() -> None:
    prev = _frame("f1")
    prev["cast_bundles"][0]["fields"]["x"] = -1.0  # -4.0 m at half_w=4
    nxt = _frame("f2")
    nxt["cast_bundles"][0]["fields"]["x"] = 1.0    # +4.0 m -> 8 m > 1.5*4 = 6 m
    f = _pair_finding(prev, nxt, scene_bounds=BOUNDS)
    assert f.verdict == "CUT" and f.failed_check == 3


def test_seam_check4_camera_motion_budget() -> None:
    prev = _frame("f1", duration=2.0)  # cam budget 2.0*2 = 4 m
    nxt = _frame("f2")
    solved = {
        "f1": {"camera": {"mode": "global", "x": -1.0, "z": 0.0, "facing": "north"}},
        "f2": {"camera": {"mode": "global", "x": 1.0, "z": 0.0, "facing": "north"}},
    }  # 8 m displacement
    f = _pair_finding(prev, nxt, scene_bounds=BOUNDS, solved_intents=solved)
    assert f.verdict == "CUT" and f.failed_check == 4


def test_seam_check4_camera_turn_budget() -> None:
    prev = _frame("f1", duration=1.0)  # turn budget 90 deg
    nxt = _frame("f2")
    solved = {
        "f1": {"camera": {"mode": "global", "x": 0.0, "z": 0.0, "facing": "north"}},
        "f2": {"camera": {"mode": "global", "x": 0.0, "z": 0.0, "facing": "south"}},
    }  # 180 deg turn
    f = _pair_finding(prev, nxt, scene_bounds=BOUNDS, solved_intents=solved)
    assert f.failed_check == 4 and "turns" in f.detail


def test_seam_check5_axis_flip_without_move_is_cut_and_violation() -> None:
    prev = _frame("f1", cam_position="table:north:2")
    nxt = _frame("f2", cam_position="table:south:2", relation="angle_change")
    f = _pair_finding(prev, nxt)
    assert f.verdict == "CUT" and f.failed_check == 5
    assert f.violation, "CUT against an authored continuity claim must flag violation"
    assert f.authored_relation == "angle_change"


def test_seam_reachable_extend_and_move() -> None:
    prev = _frame("f1")
    nxt = _frame("f2")
    assert _pair_finding(prev, nxt).verdict == "REACHABLE_EXTEND"  # no camera data

    small = (CAM_STATIC_EPS_M + 0.1) / 4.0  # normalized, just past static eps
    solved = {
        "f1": {"camera": {"mode": "global", "x": 0.0, "z": 0.0, "facing": "north"}},
        "f2": {"camera": {"mode": "global", "x": small, "z": 0.0, "facing": "north"}},
    }
    f = _pair_finding(prev, nxt, scene_bounds=BOUNDS, solved_intents=solved)
    assert f.verdict == "REACHABLE_MOVE"


# ── Sensitivity routing + consensus ──────────────────────────────────────────


def _sens(target: str, delta: str = "keep position", conf: float = 0.8) -> dict:
    return {
        "counterfactual": "if X shifts",
        "predicted_delta": delta,
        "confidence": conf,
        "communication_target": target,
    }


def test_route_next_frame_lands_in_next_inbox() -> None:
    a, b = _frame("f1"), _frame("f2")
    a["field_sensitivities"] = [_sens("next_frame")]
    theta = compute_scene_theta([a, b])
    routed, anchors = route_sensitivities("s1", [a, b], theta)
    assert routed == 1 and not anchors
    inbox = b["incoming_sensitivities"]
    assert len(inbox) == 1 and inbox[0]["from_frame"] == "f1"


def test_route_explicit_frame_id_with_section() -> None:
    a, b = _frame("f1"), _frame("f2")
    a["field_sensitivities"] = [_sens("f2.blocking")]
    routed, _ = route_sensitivities("s1", [a, b], compute_scene_theta([a, b]))
    assert routed == 1
    assert b["incoming_sensitivities"][0]["section"] == "blocking"


def test_route_next_frame_off_scene_end_goes_to_anchors() -> None:
    a, b = _frame("f1"), _frame("f2")
    b["field_sensitivities"] = [_sens("next_frame")]
    scene_contract: dict = {}
    routed, anchors = route_sensitivities(
        "s1", [a, b], compute_scene_theta([a, b]), scene_contract=scene_contract,
    )
    assert routed == 1 and len(anchors) == 1
    out = scene_contract["cross_scene_anchors"]["outgoing_sensitivities"]
    assert out[0]["from_frame"] == "f2" and out[0]["target"] == "next_scene"


def test_route_scene_var_majority_consensus_and_tie_keeps_baseline() -> None:
    frames = _six_frame_scene()  # AXIS_SIDE baseline majority: north
    frames[0]["field_sensitivities"] = [_sens("scene.AXIS_SIDE", delta="east")]
    frames[1]["field_sensitivities"] = [_sens("scene.AXIS_SIDE", delta="east")]
    frames[2]["field_sensitivities"] = [_sens("scene.AXIS_SIDE", delta="west")]
    theta = compute_scene_theta(frames)
    log: list = []
    route_sensitivities("s1", frames, theta, consensus_log=log)
    assert theta["AXIS_SIDE"]["consensus"] == "east"
    assert log and log[0]["rule"] == "majority" and not log[0]["tie"]

    # Tie: east vs west 1:1 -> keep the computed baseline.
    frames2 = _six_frame_scene()
    frames2[0]["field_sensitivities"] = [_sens("scene.AXIS_SIDE", delta="east")]
    frames2[1]["field_sensitivities"] = [_sens("scene.AXIS_SIDE", delta="west")]
    theta2 = compute_scene_theta(frames2)
    log2: list = []
    route_sensitivities("s1", frames2, theta2, consensus_log=log2)
    assert log2[0]["tie"] and theta2["AXIS_SIDE"]["consensus"] == "north"


def test_route_scene_var_numeric_median_consensus() -> None:
    frames = _six_frame_scene()
    for i, value in enumerate(("2.0", "3.0", "4.0")):
        frames[i]["field_sensitivities"] = [_sens("scene.CUT_RHYTHM", delta=value)]
    theta = compute_scene_theta(frames)
    log: list = []
    route_sensitivities("s1", frames, theta, consensus_log=log)
    assert theta["CUT_RHYTHM"]["consensus_median_run"] == 3.0
    assert log[0]["rule"] == "median"


def test_route_unknown_target_stays_in_ledger() -> None:
    a, b = _frame("f1"), _frame("f2")
    a["field_sensitivities"] = [_sens("somewhere_else")]
    routed, anchors = route_sensitivities("s1", [a, b], compute_scene_theta([a, b]))
    assert routed == 0 and not anchors and "incoming_sensitivities" not in b


# ── Wall-snap + fills ────────────────────────────────────────────────────────


def test_snap_clamps_out_of_range_and_noop_without_bounds() -> None:
    contract = _frame("f1")
    contract["cast_bundles"][0]["fields"]["x"] = 1.5
    log = snap_coordinates(contract, BOUNDS)
    assert contract["cast_bundles"][0]["fields"]["x"] == 1.0
    assert log and log[0]["kind"] == "snap"

    contract2 = _frame("f2")
    contract2["cast_bundles"][0]["fields"]["x"] = 1.5
    assert snap_coordinates(contract2, None) == []
    assert contract2["cast_bundles"][0]["fields"]["x"] == 1.5


def test_deterministic_fills_sibling_default_and_honest_blank() -> None:
    contract = _frame(
        "f1",
        frame_state="",
        image_start_text="She stands at the balcony rail, lantern light on her face.",
        transition_action="already written",
    )
    log = apply_deterministic_fills(contract)
    by_field = {entry["field"]: entry for entry in log}
    # blank fills from its first non-blank sibling in the chain
    assert contract["frame_state"].startswith("She stands at the balcony rail")
    assert by_field["frame_state"]["source"] == "image_start_text"
    # non-blank fields are never overwritten
    assert contract["transition_action"] == "already written"
    assert "transition_action" not in by_field
    # readiness-gate field fills (here via the sibling cascade)
    assert str(contract["shot_description"]).strip()
    # sound beds have no default: blank stays honestly blank
    assert "sfx_description" not in by_field and _is_blankish(contract.get("sfx_description"))

    # with NO prose anywhere, the readiness-gate fields still materialize
    # from their documented default sentences (design lock §1.1 caveat 2)
    bare = _frame("f2")
    bare_log = {e["field"]: e for e in apply_deterministic_fills(bare)}
    assert bare_log["shot_description"]["source"] == "default"
    assert bare_log["background_visual_description"]["source"] == "default"
    assert str(bare["shot_description"]).strip() and str(bare["background_visual_description"]).strip()


def _is_blankish(value) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


# ── run_barrier orchestration ────────────────────────────────────────────────


def _barrier_inputs() -> list[dict]:
    frames = _six_frame_scene()
    frames[0]["field_sensitivities"] = [_sens("next_frame")]
    frames[0]["cast_bundles"][0]["fields"]["x"] = 2.0  # out of range -> snap
    frames[1]["frame_state"] = ""  # blank -> fill
    return frames


def test_run_barrier_deterministic_and_input_pure() -> None:
    frames = _barrier_inputs()
    original = copy.deepcopy(frames)

    def _run():
        r = run_barrier("s1", copy.deepcopy(frames), scene_bounds=BOUNDS, round_index=1)
        return (
            r.contracts,
            r.theta,
            [f.to_dict() for f in r.seam_findings],
            r.consensus_log,
            r.fill_log,
            r.routed_count,
        )

    assert _run() == _run(), "same input twice must produce identical output"
    result = run_barrier("s1", frames, scene_bounds=BOUNDS, round_index=1)
    assert frames == original, "run_barrier must not mutate its inputs"
    assert result.contracts[0]["cast_bundles"][0]["fields"]["x"] == 1.0
    assert result.contracts[1].get("incoming_sensitivities"), "routing must land in copies"
    assert result.routed_count == 1
    assert len(result.seam_findings) == 5
    assert any(e["kind"] == "snap" for e in result.fill_log)
    assert any(e["kind"] == "fill" for e in result.fill_log)
