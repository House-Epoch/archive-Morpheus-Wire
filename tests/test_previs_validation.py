"""Tests for the stage-2 previs double check + labeled reference legend."""

from __future__ import annotations

from pipeline.graph.directional_bridge import (
    _framing_tier_min_dist,
    validate_and_correct_solve,
)
from pipeline.graph.prompt_assembler.core import _frame_reference_legend_lines


class _FakeProvider:
    """Returns canned solves keyed by a camera signature."""

    def __init__(self, solves):
        self.solves = solves
        self.calls = []

    def solve_frame(self, env, entities, camera):
        self.calls.append(camera)
        for matcher, solve in self.solves:
            if matcher(camera):
                return dict(solve)
        raise AssertionError(f"no canned solve for camera {camera!r}")


def _solve(offscreen_ids=(), onscreen_ids=()):
    ents = [
        {"id": eid, "kind": "cast", "off_screen": True} for eid in offscreen_ids
    ] + [
        {"id": eid, "kind": "cast", "off_screen": False} for eid in onscreen_ids
    ]
    return {"entities": ents, "camera_facing": "north"}


ENV = {"grid": {"width": 8.0, "depth": 8.0}}
ENTS = [
    {"id": "cast_a", "kind": "cast", "pos": {"x": 0.0, "z": 0.0}},
    {"id": "cast_b", "kind": "cast", "pos": {"x": 2.0, "z": 0.0}},
]


def test_validation_noop_when_all_cast_onscreen():
    provider = _FakeProvider([])
    camera = {"mode": "global", "pos": {"x": 0, "z": 3}, "facing": "north"}
    solve = _solve(onscreen_ids=("cast_a", "cast_b"))
    out, cam = validate_and_correct_solve(ENV, ENTS, camera, solve, provider)
    assert out["previs_validation"]["adjusted"] is False
    assert cam is camera
    assert provider.calls == []  # no re-solve


def test_validation_repositions_global_camera_preserving_facing():
    provider = _FakeProvider([
        # The repositioned candidate (has a recomputed pos) fixes everything.
        (lambda c: c.get("facing") == "north" and c.get("pos", {}).get("z", 0) > 3,
         _solve(onscreen_ids=("cast_a", "cast_b"))),
    ])
    camera = {"mode": "global", "pos": {"x": 0, "z": -3.5}, "facing": "north"}
    solve = _solve(offscreen_ids=("cast_a", "cast_b"))
    out, cam = validate_and_correct_solve(ENV, ENTS, camera, solve, provider)
    assert out["previs_validation"]["adjusted"] is True
    assert out["previs_validation"]["offscreen_after"] == []
    assert cam["facing"] == "north"  # background contract preserved
    assert cam["pos"]["z"] > 3  # retreated behind the cast centroid


def test_validation_reaims_as_last_resort():
    provider = _FakeProvider([
        # Reposition does NOT help (still everyone off-screen)...
        (lambda c: "pos" in c and c.get("facing") == "north" and c["pos"].get("z", 0) > 3,
         _solve(offscreen_ids=("cast_a", "cast_b"))),
        # ...the re-aim candidate does.
        (lambda c: c.get("facing") in {"east", "west", "south"},
         _solve(onscreen_ids=("cast_a", "cast_b"))),
    ])
    camera = {"mode": "global", "pos": {"x": -5, "z": 0}, "facing": "north"}
    solve = _solve(offscreen_ids=("cast_a", "cast_b"))
    out, cam = validate_and_correct_solve(ENV, ENTS, camera, solve, provider)
    assert out["previs_validation"]["adjusted"] is True
    assert cam["facing"] == "east"  # centroid (x=1) is east of the camera (x=-5)


def test_validation_focus_widens_to_fit_all_cast():
    provider = _FakeProvider([
        (lambda c: c.get("also") == ["cast_b"] and c.get("dist", 0) > 3,
         _solve(onscreen_ids=("cast_a", "cast_b"))),
    ])
    camera = {"mode": "focus", "on": "cast_a", "dist": 0.0}
    solve = _solve(offscreen_ids=("cast_b",), onscreen_ids=("cast_a",))
    out, cam = validate_and_correct_solve(ENV, ENTS, camera, solve, provider)
    assert out["previs_validation"]["adjusted"] is True
    assert cam["also"] == ["cast_b"]


def test_validation_keeps_original_when_no_candidate_improves():
    provider = _FakeProvider([
        (lambda c: True, _solve(offscreen_ids=("cast_a", "cast_b"))),
    ])
    camera = {"mode": "global", "pos": {"x": 0, "z": -3}, "facing": "north"}
    solve = _solve(offscreen_ids=("cast_a", "cast_b"))
    out, cam = validate_and_correct_solve(ENV, ENTS, camera, solve, provider)
    assert out["previs_validation"]["adjusted"] is False
    assert cam is camera


def test_framing_tier_min_dist_mapping():
    class _F:
        framing_tier = "medium"

    class _Wide:
        framing_tier = "wide"

    class _CU:
        framing_tier = "close_up"

    class _None:
        framing_tier = ""

    assert _framing_tier_min_dist(_F()) == 2.4
    assert _framing_tier_min_dist(_Wide()) == 4.5
    assert _framing_tier_min_dist(_CU()) == 1.2
    assert _framing_tier_min_dist(_None()) == 2.2


def test_framing_tier_min_dist_parses_shot_description_head():
    class _ShotOnly:
        framing_tier = ""
        shot_description = "wide; eye_level; static; environment; establishing"

    class _ShotCU:
        framing_tier = None
        shot_description = "close_up; low; static; character; tight on face"

    class _ShotUnknownHead:
        framing_tier = ""
        shot_description = "two figures at a counter"

    assert _framing_tier_min_dist(_ShotOnly()) == 4.5
    assert _framing_tier_min_dist(_ShotCU()) == 1.2
    assert _framing_tier_min_dist(_ShotUnknownHead()) == 2.2


def test_reference_legend_labels_previs_first():
    refs = [
        "frames/blocking/f_001_cam.png",
        "cast/variants/cast_mei_private_robes.png",
        "locations/variants/loc_balcony_west.png",
        "props/variants/prop_letter.png",
    ]
    lines = _frame_reference_legend_lines(
        refs,
        pov_refs=[refs[0]],
        cast_refs=[refs[1]],
        location_refs=[refs[2]],
        prop_refs=[refs[3]],
        cast_names={"cast_mei": "Mei"},
    )
    assert len(lines) == 4
    assert lines[0].startswith("image 1 — CAMERA BLOCKING SCHEMATIC")
    assert "match its camera position" in lines[0]
    assert "no colors" in lines[0]
    assert lines[1].startswith("image 2 — cast identity reference (Mei)")
    assert lines[2].startswith("image 3 — LOCATION reference")
    assert lines[3].startswith("image 4 — prop reference")
