"""Conformance tests for the Node-backed directional engine.

A tea-house scene with two cast across a table, plus three framings of it
(master + two reverse over-the-shoulder shots), exercises the deterministic
solve end-to-end through the Python adapter -> Node provider. Also covers the
original anchoring bug: per-cardinal location views must differ (a north-facing
camera must not describe the south wall) and the SVG renderer must run.
"""

from __future__ import annotations

import shutil

import pytest

from pipeline.directional import DirectionalProvider, get_provider, to_frame_cast_fields

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node not available")


# --- shared fixture scene --------------------------------------------------
TEAHOUSE = {
    "id": "teahouse",
    "grid": {"width": 8, "depth": 8},
    "walls": [
        {"side": "north", "desc": "a shoji screen wall",
         "openings": [{"type": "window", "offset": 0, "desc": "a paper window onto the garden"}]},
        {"side": "south", "desc": "a hanging scroll wall"},
        {"side": "east", "desc": "an alcove with a flower arrangement"},
        {"side": "west", "desc": "a sliding door to the corridor",
         "openings": [{"type": "door", "offset": 0, "desc": "a sliding corridor door"}]},
    ],
    "structures": [
        {"id": "table_central", "pos": {"x": 0, "z": 0}, "desc": "a low lacquered tea table", "landmark": True},
    ],
}

# Nova on the WEST seat, Kenji on the EAST seat, facing each other.
CAST = [
    {"id": "cast_nova", "kind": "cast", "pos": {"x": -1.5, "z": 0}, "facing": "cast_kenji", "looking_at": "cast_kenji"},
    {"id": "cast_kenji", "kind": "cast", "pos": {"x": 1.5, "z": 0}, "facing": "cast_nova", "looking_at": "cast_nova"},
]


def _by_id(solve, cid):
    return next(e for e in solve["entities"] if e["id"] == cid)


@pytest.fixture(scope="module")
def provider() -> DirectionalProvider:
    return get_provider()


def test_provider_ping(provider: DirectionalProvider) -> None:
    pong = provider.ping()
    assert pong["pong"] is True
    assert "solve_frame" in pong["ops"]


def test_master_shot_places_cast_left_and_right(provider: DirectionalProvider) -> None:
    solve = provider.solve_frame(TEAHOUSE, CAST, {"mode": "global", "pos": {"x": 0, "z": 4}, "facing": "north"})
    assert solve["camera_facing"] == "north"
    nova, kenji = _by_id(solve, "cast_nova"), _by_id(solve, "cast_kenji")
    assert nova["screen_position"] == "frame_left_third"
    assert kenji["screen_position"] == "frame_right_third"
    # Across-the-table profiles, each turned toward the other.
    assert nova["body_facing"] == "profile_right"
    assert kenji["body_facing"] == "profile_left"
    assert nova["off_screen"] is False and kenji["off_screen"] is False


def test_ots_onto_nova_reverses_camera_west(provider: DirectionalProvider) -> None:
    solve = provider.solve_frame(TEAHOUSE, CAST, {"mode": "focus", "on": "cast_nova", "ots": "cast_kenji"})
    assert solve["camera_facing"] == "west"
    nova, kenji = _by_id(solve, "cast_nova"), _by_id(solve, "cast_kenji")
    assert nova["body_facing"] == "forward"      # focal subject faces camera
    assert kenji["depth"] == "foreground"        # shoulder subject occludes
    assert kenji["body_facing"] == "backward"    # back of the shoulder to camera


def test_ots_onto_kenji_reverses_camera_east(provider: DirectionalProvider) -> None:
    solve = provider.solve_frame(TEAHOUSE, CAST, {"mode": "focus", "on": "cast_kenji", "ots": "cast_nova"})
    assert solve["camera_facing"] == "east"
    kenji = _by_id(solve, "cast_kenji")
    assert kenji["body_facing"] == "forward"


def test_focus_facing_sets_authored_background_wall(provider: DirectionalProvider) -> None:
    # The background contract: focus + facing=west means the camera LOOKS west,
    # so the west wall reads behind the subject (and keys the west location cell).
    solve = provider.solve_frame(
        TEAHOUSE, CAST,
        {"mode": "focus", "on": "cast_nova", "facing": "west", "angle": "front", "dist": 2.4},
    )
    assert solve["camera_facing"] == "west"
    nova = _by_id(solve, "cast_nova")
    assert nova["off_screen"] is False
    assert nova["screen_position"] == "frame_center"


def test_focus_facing_varies_solve_across_cardinals(provider: DirectionalProvider) -> None:
    # The live-run regression: every focus frame collapsed to north because the
    # authored facing was ignored. Each authored cardinal must solve to itself.
    for facing in ("north", "south", "east", "west"):
        solve = provider.solve_frame(
            TEAHOUSE, CAST,
            {"mode": "focus", "on": "cast_nova", "facing": facing, "angle": "front"},
        )
        assert solve["camera_facing"] == facing
        assert _by_id(solve, "cast_nova")["off_screen"] is False


def test_focus_without_facing_keeps_legacy_angle_orbit(provider: DirectionalProvider) -> None:
    # Back-compat: no authored facing -> the angle orbit applies unchanged
    # (front = camera due south of the subject, facing north).
    solve = provider.solve_frame(TEAHOUSE, CAST, {"mode": "focus", "on": "cast_nova", "angle": "front"})
    assert solve["camera_facing"] == "north"


def test_ots_wins_over_focus_facing(provider: DirectionalProvider) -> None:
    # OTS is two-subject geometry — it stays the highest-precedence focus form.
    solve = provider.solve_frame(
        TEAHOUSE, CAST,
        {"mode": "focus", "on": "cast_nova", "ots": "cast_kenji", "facing": "north"},
    )
    assert solve["camera_facing"] == "west"


def test_shot_reverse_shot_camera_axis_flips(provider: DirectionalProvider) -> None:
    master = provider.solve_frame(TEAHOUSE, CAST, {"mode": "global", "pos": {"x": 0, "z": 4}, "facing": "north"})
    ots = provider.solve_frame(TEAHOUSE, CAST, {"mode": "focus", "on": "cast_nova", "ots": "cast_kenji"})
    assert master["camera_facing"] != ots["camera_facing"]


def test_location_views_differ_by_cardinal(provider: DirectionalProvider) -> None:
    views = provider.build_location(TEAHOUSE)
    # The original bug: a north-facing camera must not get the south wall.
    assert views["northfacing"] != views["southfacing"]
    assert "window" in views["northfacing"] or "garden" in views["northfacing"]
    assert "scroll" in views["southfacing"]
    assert any(lm["id"] == "table_central" for lm in views["landmarks"])


# --- (B/C) two-shot focus framing + angle de-degeneracy -----------------------
# A 6x6 room with the two principals FLANKED tight around the centre table
# (nova WEST, kenji EAST, ~1.2 apart) — the co-framed two-shot the placer now
# produces. Camera focuses `on` nova and keeps kenji in frame via `also`.
SMALL_ENV = {
    "id": "teahouse_small",
    "grid": {"width": 6, "depth": 6},
    "walls": [
        {"side": "north", "desc": "a shoji screen wall"},
        {"side": "south", "desc": "a hanging scroll wall"},
        {"side": "east", "desc": "an alcove"},
        {"side": "west", "desc": "a sliding door"},
    ],
    "structures": [
        {"id": "obj_table", "pos": {"x": 0, "z": 0}, "desc": "a low table", "landmark": True},
    ],
}
FLANK = [
    {"id": "cast_nova", "kind": "cast", "pos": {"x": -0.6, "z": 0},
     "facing": "cast_kenji", "looking_at": "cast_kenji"},
    {"id": "cast_kenji", "kind": "cast", "pos": {"x": 0.6, "z": 0},
     "facing": "cast_nova", "looking_at": "cast_nova"},
]
_FOCUS_ANGLES = ("front", "right", "back", "left")


def test_focus_two_principals_both_on_screen(provider: DirectionalProvider) -> None:
    # With `also`, the engine aims at the {nova, kenji} centroid and widens dist
    # so BOTH principals stay framed across every cardinal orbit angle (a
    # single-subject focus camera throws the second cast off-screen).
    for angle in _FOCUS_ANGLES:
        solve = provider.solve_frame(
            SMALL_ENV, FLANK,
            {"mode": "focus", "on": "cast_nova", "also": ["cast_kenji"],
             "angle": angle, "dist": 2.4},
        )
        nova, kenji = _by_id(solve, "cast_nova"), _by_id(solve, "cast_kenji")
        assert nova["off_screen"] is False, f"nova off-screen @ {angle}"
        assert kenji["off_screen"] is False, f"kenji off-screen @ {angle}"
        assert nova["depth"] != "off_screen" and kenji["depth"] != "off_screen"


def test_focus_four_angles_yield_distinct_cast_facings(provider: DirectionalProvider) -> None:
    # Cycling the four cardinal orbit angles yields four DISTINCT per-angle cast
    # facing pairs (the C1 ray-clamp keeps angles from collapsing).
    pairs = set()
    for angle in _FOCUS_ANGLES:
        solve = provider.solve_frame(
            SMALL_ENV, FLANK,
            {"mode": "focus", "on": "cast_nova", "also": ["cast_kenji"],
             "angle": angle, "dist": 2.4},
        )
        nova, kenji = _by_id(solve, "cast_nova"), _by_id(solve, "cast_kenji")
        pairs.add((nova["body_facing"], kenji["body_facing"]))
    assert len(pairs) == 4, f"expected 4 distinct facing pairs, got {pairs}"


def test_opposite_corner_layout_drops_second_and_keeps_angles_distinct(
    provider: DirectionalProvider,
) -> None:
    # NEGATIVE / fingerprint: cast flung to opposite corners (-3,-3)/(3,3) with NO
    # `also`. The far second cast is DROPPED (off-screen) on every angle — the
    # symptom the (A) placer fix prevents end-to-end. The C1 ray-clamp still keeps
    # the FOCAL subject's per-angle facings DISTINCT (it no longer collapses
    # back/left onto the same corner point). Assert on body_facing / off_screen,
    # never screen_position.
    corners = [
        {"id": "cast_nova", "kind": "cast", "pos": {"x": -3, "z": -3},
         "facing": "cast_kenji", "looking_at": "cast_kenji"},
        {"id": "cast_kenji", "kind": "cast", "pos": {"x": 3, "z": 3},
         "facing": "cast_nova", "looking_at": "cast_nova"},
    ]
    nova_facings = set()
    for angle in _FOCUS_ANGLES:
        solve = provider.solve_frame(
            SMALL_ENV, corners,
            {"mode": "focus", "on": "cast_nova", "angle": angle, "dist": 2.4},
        )
        nova, kenji = _by_id(solve, "cast_nova"), _by_id(solve, "cast_kenji")
        # Second cast dropped (no `also` to widen for it).
        assert kenji["off_screen"] is True, f"corner kenji should drop @ {angle}"
        nova_facings.add(nova["body_facing"])
    # C1 de-degeneracy: the focal subject reads a DISTINCT facing on each angle.
    assert len(nova_facings) == 4, f"angles collapsed: {nova_facings}"


def test_to_frame_cast_fields_projects_active_schema(provider: DirectionalProvider) -> None:
    solve = provider.solve_frame(TEAHOUSE, CAST, {"mode": "global", "pos": {"x": 0, "z": 4}, "facing": "north"})
    fields = to_frame_cast_fields(_by_id(solve, "cast_nova"))
    assert set(fields) == {"position", "depth", "head_facing", "body_facing", "eye_direction"}
    assert fields["position"] == "frame_left_third"


def test_render_svg_runs(provider: DirectionalProvider) -> None:
    out = provider.render_svg(TEAHOUSE, CAST, {"mode": "global", "pos": {"x": 0, "z": 4}, "facing": "north"})
    svg = out["svg"]
    assert svg.startswith("<svg") and "cast_nova" in svg
    assert out["solve"]["camera_facing"] == "north"


def test_render_capture_produces_png(provider: DirectionalProvider, tmp_path) -> None:
    from pipeline.directional import DirectionalEngineError

    out_png = tmp_path / "frame.camera.png"
    try:
        res = provider.render_capture(
            TEAHOUSE, CAST,
            {"mode": "global", "pos": {"x": 0, "z": 4}, "facing": "north"},
            str(out_png),
        )
    except DirectionalEngineError as exc:
        if "PUPPETEER_UNAVAILABLE" in str(exc) or "puppeteer" in str(exc).lower():
            pytest.skip("puppeteer/Chromium not available for 3D capture")
        raise
    assert out_png.exists() and out_png.stat().st_size > 1000
    # PNG magic bytes.
    assert out_png.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    assert res["solve"]["camera_facing"] == "north"
