"""STEP 2 — deterministic cold item placement → FrameSceneIntent.

Verifies pipeline/graph/scene_construction.py:
  * cold_place_items collapses synthetic spatial + set sensitivities + a
    Floorplan into a VALID FrameSceneIntent (placements + camera),
  * that intent is accepted by directional_bridge.build_engine_inputs /
    solve_frame_geometry and yields a camera_facing + per-entity blocking,
  * camera AND cast positions DIFFER across two distinct skeleton frames
    (the per-frame movement / camera-variety contract),
  * it is deterministic (same frame -> same placement) and fail-safe
    (empty inputs -> empty placements, no raise),
  * build_scene_intents_for_graph loops a graph's frames into a sidecar map.

Plus a Node smoke test (skipif node missing) that the SVG render output honors
a stamped e.label name and e.color hex on a solved entity.
"""

from __future__ import annotations

import shutil
from types import SimpleNamespace

import pytest

from pipeline.graph.directional_bridge import build_engine_inputs, solve_frame_geometry
from pipeline.graph.scene_construction import (
    build_scene_intents_for_graph,
    cold_place_items,
)
from pipeline.graph.schema_support import (
    Floorplan,
    FloorplanClaimedProp,
    FloorplanObject,
    FloorplanWall,
    FrameSceneIntent,
)


# ── shared fixtures ────────────────────────────────────────────────────────────
def _teahouse_floorplan() -> Floorplan:
    return Floorplan(
        grid_width=8.0,
        grid_depth=8.0,
        walls=[
            FloorplanWall(side="north", desc="a shoji screen wall", openings=["a paper window"]),
            FloorplanWall(side="south", desc="a hanging scroll wall"),
            FloorplanWall(side="east", desc="an alcove"),
            FloorplanWall(side="west", desc="a sliding corridor door", openings=["a sliding door"]),
        ],
        objects=[
            FloorplanObject(object_id="obj_table", name="tea table", desc="a low lacquered table",
                            x=0.0, z=0.0, landmark=True),
        ],
    )


def _skeleton(frame_id: str, *, camera_facing: str = "") -> dict:
    skel: dict = {
        "id": frame_id,
        "cast_visible": [{"id": "cast_nova"}, {"id": "cast_kenji"}],
        "props": [{"id": "prop_cup"}],
    }
    if camera_facing:
        skel["camera_intent"] = {"mode": "global", "facing": camera_facing}
    return skel


# Synthetic advisory inputs (loose shapes the function must tolerate).
# Both principals pinned COHERENTLY astride the centre table (spread 0.6 <= the
# co-framing incoherence threshold ~0.66, each within 0.6 of the surface) so the
# deterministic co-framing floor leaves these healthy advisory pins UNTOUCHED —
# i.e. coherent advisory placements still win. (A lone far pin + ring fallback
# would now be re-flanked; see test_two_principals_coframed_around_table.)
SPATIAL = [
    {"agent_id": "scene_stager", "node_id": "cast_nova", "kind": "spatial_position",
     "severity": "info", "field": "spatial_position",
     "current_value": None, "proposed_value": {"x": -0.3, "z": 0.0},
     "reason": "nova at the west side of the table"},
    {"agent_id": "scene_stager", "node_id": "cast_kenji", "kind": "spatial_position",
     "severity": "info", "field": "spatial_position",
     "current_value": None, "proposed_value": {"x": 0.3, "z": 0.0},
     "reason": "kenji at the east side of the table"},
]
SET_DESIGN = {
    "prop_cup": {"x": 0.1, "z": 0.0, "facing": ""},
}


def _frame_with_intent(intent_json: dict, location_id: str = "loc_teahouse") -> SimpleNamespace:
    return SimpleNamespace(
        frame_id="frame_001",
        location_id=location_id,
        scene_intent=FrameSceneIntent(**intent_json),
    )


def _location_with_floorplan(location_id: str = "loc_teahouse") -> SimpleNamespace:
    return SimpleNamespace(location_id=location_id, floorplan=_teahouse_floorplan())


# ── cold_place_items: shape + validity ─────────────────────────────────────────
def test_cold_place_items_returns_valid_scene_intent() -> None:
    intent = cold_place_items(_skeleton("frame_001"), _teahouse_floorplan(), SPATIAL, SET_DESIGN)
    # Shape contract.
    assert set(intent) == {"placements", "camera"}
    assert isinstance(intent["placements"], list) and intent["placements"]
    cam = intent["camera"]
    assert cam["mode"] in ("global", "focus")
    assert cam["facing"] in {"north", "south", "east", "west", "above", "low"}
    # Every placement is clamped to -1..1 and carries the schema fields.
    ids = set()
    for p in intent["placements"]:
        assert set(p) >= {"entity_id", "x", "z", "facing", "looking_at"}
        assert -1.0 <= p["x"] <= 1.0 and -1.0 <= p["z"] <= 1.0
        ids.add(p["entity_id"])
    assert {"cast_nova", "cast_kenji", "prop_cup"} <= ids
    # It hydrates into the canonical FrameSceneIntent model.
    model = FrameSceneIntent(**intent)
    assert len(model.placements) == len(intent["placements"])


def test_authored_and_advisory_placements_win() -> None:
    intent = cold_place_items(_skeleton("frame_001"), _teahouse_floorplan(), SPATIAL, SET_DESIGN)
    by_id = {p["entity_id"]: p for p in intent["placements"]}
    # Coherent spatial sensitivities pin the cast astride the table; the
    # co-framing floor leaves them untouched (spread 0.6 <= the ~0.66 threshold,
    # each within 0.6 of the surface) so the advisory pins pass through EXACTLY.
    assert by_id["cast_nova"]["x"] == pytest.approx(-0.3)
    assert by_id["cast_nova"]["z"] == pytest.approx(0.0)
    assert by_id["cast_kenji"]["x"] == pytest.approx(0.3)
    assert by_id["cast_kenji"]["z"] == pytest.approx(0.0)
    # Set design pinned the cup (props are never re-flanked by the co-framing floor).
    assert by_id["prop_cup"]["x"] == pytest.approx(0.1)


def test_cold_place_items_is_deterministic() -> None:
    a = cold_place_items(_skeleton("frame_007"), _teahouse_floorplan(), [], {})
    b = cold_place_items(_skeleton("frame_007"), _teahouse_floorplan(), [], {})
    assert a == b


# ── (A) deterministic two-principal co-framing floor ───────────────────────────
def _coframe_floorplan() -> Floorplan:
    """A teahouse with a landmark table at centre + two corner cushions (the
    teahouse-run shape: the set designer dropped the seats in far corners)."""
    return Floorplan(
        grid_width=8.0,
        grid_depth=8.0,
        walls=[
            FloorplanWall(side="north", desc="a shoji screen wall"),
            FloorplanWall(side="south", desc="a hanging scroll wall"),
            FloorplanWall(side="east", desc="an alcove"),
            FloorplanWall(side="west", desc="a sliding corridor door"),
        ],
        objects=[
            FloorplanObject(object_id="obj_table", name="tea table",
                            desc="a low lacquered table", x=0.0, z=0.0,
                            landmark=True, shape="low_box", size="large"),
            FloorplanObject(object_id="obj_cushion_nova", name="cushion",
                            desc="a kneeling cushion", x=-1.0, z=-1.0),
            FloorplanObject(object_id="obj_cushion_kenji", name="cushion",
                            desc="a kneeling cushion", x=1.0, z=-1.0),
        ],
    )


# The exact failing inputs from the teahouse run: the spatial agent flung the two
# principals to opposite corners (-1,-1)/(1,1) (~2.83 units apart) despite
# kneeling at the shared centre table.
_COFRAME_SPATIAL = [
    {"node_id": "cast_nova", "kind": "spatial_distance", "field": "spatial_position",
     "proposed_value": {"x": -1.0, "z": -1.0},
     "relationship": "across the table from cast_kenji",
     "reason": "nova kneels at the table"},
    {"node_id": "cast_kenji", "kind": "spatial_distance", "field": "spatial_position",
     "proposed_value": {"x": 1.0, "z": 1.0},
     "relationship": "across the table from cast_nova",
     "reason": "kenji kneels at the table"},
]


def test_two_principals_coframed_around_table() -> None:
    skel = _skeleton("scene_co__f001")
    # No props -> just the two principals; corner spatial pins.
    skel = {"id": "scene_co__f001",
            "cast_visible": [{"id": "cast_nova"}, {"id": "cast_kenji"}]}
    intent = cold_place_items(skel, _coframe_floorplan(), _COFRAME_SPATIAL, {})
    by_id = {p["entity_id"]: p for p in intent["placements"]}
    nova, kenji = by_id["cast_nova"], by_id["cast_kenji"]

    # The corner-fling (~2.83 apart) is re-flanked tight around the table.
    dist = ((nova["x"] - kenji["x"]) ** 2 + (nova["z"] - kenji["z"]) ** 2) ** 0.5
    assert dist <= 1.6, f"co-framed cast should be near (was ~2.83); got {dist}"

    # Each principal lands near the centre table (NOT in a far corner).
    for p in (nova, kenji):
        assert abs(p["x"]) <= 0.8 and abs(p["z"]) <= 0.8

    # The two are not collapsed onto the same point.
    assert (nova["x"], nova["z"]) != (kenji["x"], kenji["z"])

    # They straddle the surface centre: opposite signs on one axis OR both within
    # 0.8 of x=0 (a z-straddle two-shot). Assert on position (x/z), never
    # screen_position (Field(exclude=True) -> None on the persisted node).
    opp_x = (nova["x"] < 0 < kenji["x"]) or (kenji["x"] < 0 < nova["x"])
    near_x0 = abs(nova["x"]) <= 0.8 and abs(kenji["x"]) <= 0.8
    assert opp_x or near_x0

    # The kneel token (A2) inferred a HALF posture, snapped onto the table top.
    assert nova["posture"] == "kneeling" and kenji["posture"] == "kneeling"
    assert nova["surface"] == "obj_table" and kenji["surface"] == "obj_table"

    # Determinism: byte-identical across re-runs.
    again = cold_place_items(skel, _coframe_floorplan(), _COFRAME_SPATIAL, {})
    assert intent == again


def test_authored_placement_overrides_coframing() -> None:
    # Explicit authored cast_placements are sacrosanct — the co-framing floor only
    # touches advisory tiers (authored_xz exclusion). Author the principals in
    # opposite corners and assert they pass through EXACTLY (no re-flank).
    skel = {
        "id": "scene_co__f001",
        "cast_visible": [{"id": "cast_nova"}, {"id": "cast_kenji"}],
        "cast_placements": [
            {"entity_id": "cast_nova", "x": -0.9, "z": 0.9},
            {"entity_id": "cast_kenji", "x": 0.9, "z": -0.9},
        ],
    }
    intent = cold_place_items(skel, _coframe_floorplan(), _COFRAME_SPATIAL, {})
    by_id = {p["entity_id"]: p for p in intent["placements"]}
    assert by_id["cast_nova"]["x"] == pytest.approx(-0.9)
    assert by_id["cast_nova"]["z"] == pytest.approx(0.9)
    assert by_id["cast_kenji"]["x"] == pytest.approx(0.9)
    assert by_id["cast_kenji"]["z"] == pytest.approx(-0.9)


# ── Phase B PR 3: the cold placer cooperates with the stable layer ─────────────
def _floorplan_claiming_cup() -> Floorplan:
    """A teahouse whose table CLAIMS prop_cup (so it's pinned by the bridge)."""
    fp = _teahouse_floorplan()
    fp.objects[0].claimed_props = [FloorplanClaimedProp(prop_id="prop_cup")]
    return fp


def test_cold_place_items_skips_claimed_prop(monkeypatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_STABLE_LAYER", raising=False)  # default ON
    intent = cold_place_items(_skeleton("frame_001"), _floorplan_claiming_cup(), [], {})
    ids = {p["entity_id"] for p in intent["placements"]}
    assert "prop_cup" not in ids, "a claimed prop is pinned by the bridge, not cold-placed"
    assert {"cast_nova", "cast_kenji"} <= ids, "non-claimed entities still placed"


def test_claimed_prop_does_not_perturb_other_entities(monkeypatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_STABLE_LAYER", raising=False)
    # Skipping the claimed prop must leave the SAME spread as if it were never a
    # visible entity — it no longer takes a ring slot that shifts the cast.
    with_claim = cold_place_items(_skeleton("frame_001"), _floorplan_claiming_cup(), [], {})
    cast_only = {"id": "frame_001", "cast_visible": [{"id": "cast_nova"}, {"id": "cast_kenji"}]}
    without_prop = cold_place_items(cast_only, _teahouse_floorplan(), [], {})
    cast_with = {p["entity_id"]: (p["x"], p["z"]) for p in with_claim["placements"]
                 if p["entity_id"].startswith("cast_")}
    cast_without = {p["entity_id"]: (p["x"], p["z"]) for p in without_prop["placements"]
                    if p["entity_id"].startswith("cast_")}
    assert cast_with == cast_without

    # Contrast: with the prop UNCLAIMED it occupies a ring slot (n=3 vs 2), shifting a
    # NON-leading cast (cast_kenji at i=1; cast_nova at i=0 is fixed since its ring
    # angle 2*pi*0/n == 0) — confirming the skip is what removes the perturbation.
    with_prop = cold_place_items(_skeleton("frame_001"), _teahouse_floorplan(), [], {})
    cast_unclaimed = {p["entity_id"]: (p["x"], p["z"]) for p in with_prop["placements"]
                      if p["entity_id"].startswith("cast_")}
    assert "prop_cup" in {p["entity_id"] for p in with_prop["placements"]}
    assert cast_unclaimed != cast_with, "an unclaimed prop perturbs the spread; a claimed one must not"


def test_gate_off_keeps_claimed_prop_in_placements(monkeypatch) -> None:
    # With the stable layer OFF the bridge won't pin the prop, so the cold placer
    # MUST keep it (else it vanishes from the scene entirely).
    monkeypatch.setenv("MORPHEUSWIRE_STABLE_LAYER", "0")
    intent = cold_place_items(_skeleton("frame_001"), _floorplan_claiming_cup(), [], {})
    ids = {p["entity_id"] for p in intent["placements"]}
    assert "prop_cup" in ids, "gate off -> legacy: claimed prop still cold-placed"


def test_claim_on_cast_id_does_not_skip_cast(monkeypatch) -> None:
    # An author-error claim on a cast id must NOT remove the cast member from the
    # deterministic spread (claimed_props are for props only).
    monkeypatch.delenv("MORPHEUSWIRE_STABLE_LAYER", raising=False)
    fp = _teahouse_floorplan()
    fp.objects[0].claimed_props = [FloorplanClaimedProp(prop_id="cast_nova")]
    intent = cold_place_items(_skeleton("frame_001"), fp, [], {})
    ids = {p["entity_id"] for p in intent["placements"]}
    assert "cast_nova" in ids, "a cast id claimed by error must still be placed"


def test_cold_skip_then_bridge_pin_yields_claimed_prop_exactly_once(monkeypatch) -> None:
    # The PR-3 handshake end-to-end: the cold placer DROPS the claimed prop, and the
    # directional bridge RE-INTRODUCES it pinned — net exactly one, no loss, no dup.
    monkeypatch.delenv("MORPHEUSWIRE_STABLE_LAYER", raising=False)
    fp = _floorplan_claiming_cup()
    intent = cold_place_items(_skeleton("frame_001"), fp, [], {})
    assert "prop_cup" not in {p["entity_id"] for p in intent["placements"]}, "cold placer skips it"

    location = SimpleNamespace(location_id="loc_teahouse", floorplan=fp)
    frame = SimpleNamespace(
        frame_id="frame_001", location_id="loc_teahouse",
        scene_intent=FrameSceneIntent(**intent),
    )
    _env, entities, _camera = build_engine_inputs(location, frame)
    cups = [e for e in entities if e["id"] == "prop_cup"]
    assert len(cups) == 1, "claimed prop pinned exactly once by the bridge"
    # obj_table (the claiming host) is at floorplan (0,0) -> world (0,0).
    assert cups[0]["pos"] == {"x": 0.0, "z": 0.0}
    assert "anchor" not in cups[0]


def test_cold_place_items_fail_safe_on_empty() -> None:
    # No cast/props visible -> empty placements, no raise; legacy path applies.
    intent = cold_place_items({"id": "frame_x"}, None, [], {})
    assert intent["placements"] == []
    assert intent["camera"]["mode"] == "global"


# ── per-frame movement + camera variety ────────────────────────────────────────
def test_camera_and_cast_positions_differ_across_frames() -> None:
    # No authored camera/placement -> deterministic spread + cardinal rotation.
    f1 = cold_place_items(_skeleton("frame_001"), _teahouse_floorplan(), [], {})
    f2 = cold_place_items(_skeleton("frame_002"), _teahouse_floorplan(), [], {})

    # Camera changes between shots.
    assert (f1["camera"]["facing"], f1["camera"]["x"], f1["camera"]["z"]) != (
        f2["camera"]["facing"], f2["camera"]["x"], f2["camera"]["z"]
    ), "camera must change between two different frames"

    # Cast members move between shots (at least one cast position differs).
    p1 = {p["entity_id"]: (p["x"], p["z"]) for p in f1["placements"]}
    p2 = {p["entity_id"]: (p["x"], p["z"]) for p in f2["placements"]}
    moved = [eid for eid in p1 if eid.startswith("cast_") and p1[eid] != p2.get(eid)]
    assert moved, "at least one cast member must move between two different frames"


# ── engine acceptance: intent -> camera_facing + per-entity blocking ───────────
@pytest.mark.skipif(shutil.which("node") is None, reason="node not available")
def test_intent_drives_engine_solve(directional_engine) -> None:
    intent = cold_place_items(
        _skeleton("frame_001", camera_facing="north"),
        _teahouse_floorplan(), SPATIAL, SET_DESIGN,
    )
    location = _location_with_floorplan()
    frame = _frame_with_intent(intent)

    # build_engine_inputs accepts the cold intent.
    inputs = build_engine_inputs(location, frame)
    assert inputs is not None
    env, entities, camera = inputs
    assert {e["id"] for e in entities} >= {"cast_nova", "cast_kenji", "prop_cup"}

    # solve_frame_geometry returns a camera_facing + per-entity blocking.
    solve = solve_frame_geometry(location, frame)
    assert solve is not None
    assert solve["camera_facing"] == "north"
    solved_ids = {e["id"] for e in solve["entities"]}
    assert {"cast_nova", "cast_kenji"} <= solved_ids
    nova = next(e for e in solve["entities"] if e["id"] == "cast_nova")
    # The blocking fields the bridge projects onto FrameCastVisible exist.
    for field in ("screen_position", "depth", "head_facing", "body_facing", "eye_direction"):
        assert field in nova


@pytest.mark.skipif(shutil.which("node") is None, reason="node not available")
def test_registry_stamps_color_and_label_onto_solve(directional_engine) -> None:
    from pipeline.graph.color_index import build_identity_registry

    registry = build_identity_registry(["cast_nova", "cast_kenji"], ["prop_cup"], ["obj_table"])
    intent = cold_place_items(
        _skeleton("frame_001", camera_facing="north"),
        _teahouse_floorplan(), SPATIAL, SET_DESIGN,
    )
    location = _location_with_floorplan()
    frame = _frame_with_intent(intent)

    solve = solve_frame_geometry(location, frame, registry=registry)
    assert solve is not None
    nova = next(e for e in solve["entities"] if e["id"] == "cast_nova")
    # Color hex + label propagated through the solve for the renderer.
    assert nova.get("color") == registry["cast_nova"]["color"]["hex"]
    assert nova.get("label") == registry["cast_nova"]["name"]


# ── build_scene_intents_for_graph ──────────────────────────────────────────────
def test_build_scene_intents_for_graph_loops_frames() -> None:
    floorplan = _teahouse_floorplan()
    location = SimpleNamespace(location_id="loc_teahouse", floorplan=floorplan)

    def _frame(fid: str) -> SimpleNamespace:
        return SimpleNamespace(
            frame_id=fid,
            location_id="loc_teahouse",
            scene_id="scene_1",
            cast_visible=[SimpleNamespace(cast_id="cast_nova"),
                          SimpleNamespace(cast_id="cast_kenji")],
            cast_ids=["cast_nova", "cast_kenji"],
            prop_visible=[SimpleNamespace(prop_id="prop_cup")],
            prop_ids=["prop_cup"],
            scene_intent=None,
        )

    graph = SimpleNamespace(
        frames={"frame_001": _frame("frame_001"), "frame_002": _frame("frame_002")},
        locations={"loc_teahouse": location},
        sublocations={},
        project=SimpleNamespace(project_id="p1"),
    )

    intents = build_scene_intents_for_graph(
        graph,
        spatial_by_scene={"scene_1": SPATIAL},
        setdesign_by_scene={"scene_1": SET_DESIGN},
    )
    assert set(intents) == {"frame_001", "frame_002"}
    # Each intent hydrates into the canonical model.
    for fid, payload in intents.items():
        model = FrameSceneIntent(**payload)
        assert model.camera is not None
        assert {p.entity_id for p in model.placements} >= {"cast_nova", "cast_kenji"}
    # Movement holds at the graph level too: cameras differ frame-to-frame.
    assert intents["frame_001"]["camera"] != intents["frame_002"]["camera"]


# ── renderer Node smoke test: e.label name + e.color hex ───────────────────────
@pytest.mark.skipif(shutil.which("node") is None, reason="node not available")
def test_render_svg_honors_stamped_color_and_label() -> None:
    from pipeline.directional import get_provider

    env = {
        "id": "teahouse",
        "grid": {"width": 8, "depth": 8},
        "walls": [{"side": "north", "desc": "a shoji screen"}],
        "structures": [{"id": "obj_table", "pos": {"x": 0, "z": 0}, "desc": "a tea table"}],
    }
    entities = [
        {"id": "cast_nova", "kind": "cast", "pos": {"x": -1.5, "z": 0},
         "color": "#3b82f6", "label": "Nova"},
    ]
    camera = {"mode": "global", "pos": {"x": 0, "z": 4}, "facing": "north"}
    out = get_provider().render_svg(env, entities, camera)
    svg = out["svg"]
    # The stamped NAME appears (not the bare id) and the stamped HEX is the fill.
    assert "Nova" in svg
    assert "#3b82f6" in svg
