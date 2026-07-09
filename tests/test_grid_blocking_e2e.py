"""STEP 5 — Offline END-TO-END verify that the GRID is the blocking medium.

This is the whole-subsystem integration: a single synthetic graph with an
authored ``Floorplan`` is driven through EVERY link of the directional chain,
with NO network and NO real LLM, asserting each hand-off:

    canned TIER-0 spatial + set-designer outputs   (the "fake LLM" stage)
        -> scene_construction.cold_place_items        (deterministic grid placement)
        -> manifest_language._persist_frame_intent_sidecar  (frame_intent.json)
        -> parser.core._attach_frame_scene_intents    (hydrate FrameNode.scene_intent)
        -> directional_bridge.apply_frame_geometry    (engine solve -> graph)
              * frame.camera_facing set, source=engine
              * per-entity blocking projected onto FrameCastVisible
        -> color_index.build_identity_registry        (distinct cast colors)
        -> color_index.color_key_line                 (the prompt legend)
        -> DirectionalProvider.render_svg              (label + hex color honored)

Each link is asserted independently so a break is localized. The render_svg
link is skipped only when the Node engine is unavailable; everything upstream
of it runs unconditionally.

Offline: no LLM, no Replicate. Observability PDFs suppressed via the
``MORPHEUSWIRE_OBSERVABILITY_REPORTS=0`` env the runner sets; the continuity
ledger is redirected to tmp so the e2e never touches a shared report dir.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

# G-C4: BeatNode registry as frame parent (v1 beat-as-scene).
pytestmark = pytest.mark.ontology_v1

import pytest

from pipeline import manifest_language as ml
from pipeline.graph.color_index import build_identity_registry, color_key_line
from pipeline.graph.directional_bridge import apply_frame_geometry
from pipeline.graph.parser.core import _attach_frame_scene_intents
from pipeline.graph.scene_construction import cold_place_items
from pipeline.graph.schema import (
    BeatNode,
    CastNode,
    FrameNode,
    LocationNode,
    NarrativeGraph,
    ProjectNode,
    PropNode,
    Provenance,
)
from pipeline.graph.schema_support import (
    Floorplan,
    FloorplanObject,
    FloorplanWall,
    FrameCastVisible,
    FrameSceneIntent,
)
from observability.continuity_report import (
    CP_BLOCKING,
    CP_CAMERA_FACING,
    SRC_ENGINE,
    read_records,
)

_LOCATION_ID = "loc_teahouse"
_SCENE_ID = "scene_01"
_FRAME_ID = "scene_01__f001"


def _engine_available() -> bool:
    try:
        from pipeline.directional import DirectionalProvider

        DirectionalProvider().ping()
        return True
    except Exception:  # noqa: BLE001
        return False


# ── canned "fake LLM" TIER-0 outputs ────────────────────────────────────────
# These mirror the shapes the spatial-distance + set-designer agents emit (see
# tests/test_phase2_tier0_scene_construction.py::_CannedLLM), but are consumed
# directly here so the e2e exercises the DETERMINISTIC placement core without
# the async agent runner. Mei WEST of the board, Lin EAST, facing off.
# Coords are top-down NORMALIZED room coords (cold_place_items clamps to -1..1;
# the directional bridge scales them by the floorplan grid extent). Mei to the
# west, Lin to the east -> an across-the-board master two-shot.
# Pinned COHERENTLY astride the board (spread 0.6 <= the co-framing incoherence
# threshold ~0.66, each within 0.6 of the surface) so the deterministic
# co-framing floor leaves these healthy advisory pins UNTOUCHED — the wiring
# chain still proves a real left/right master two-shot end-to-end. (The prior
# ±0.5 spread of 1.0 would now be re-flanked tight; that repair is covered by
# tests/test_scene_construction.py::test_two_principals_coframed_around_table.)
_CANNED_SPATIAL = [
    {"node_id": "cast_mei", "kind": "spatial_distance", "field": "spatial_position",
     "proposed_value": {"x": -0.3, "z": 0.0},
     "relationship": "across the board from cast_lin",
     "reason": "the wager is a face-off"},
    {"node_id": "cast_lin", "kind": "spatial_distance", "field": "spatial_position",
     "proposed_value": {"x": 0.3, "z": 0.0},
     "relationship": "across the board from cast_mei",
     "reason": "the wager is a face-off"},
]
_CANNED_SET_DESIGN = {
    "placements": [
        {"entity_id": "prop_go_board", "x": 0.0, "z": 0.0,
         "rationale": "the contested board sits centred between the two players"},
    ],
}


def _floorplan() -> Floorplan:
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
            FloorplanObject(object_id="prop_go_board", name="Go Board",
                            desc="a wooden Go board", x=0.0, z=0.0, landmark=True),
        ],
    )


def _skeleton_frame() -> dict:
    """The loose manifest-skeleton frame the cold-placer reads (cast + props)."""
    return {
        "id": _FRAME_ID,
        "location": _LOCATION_ID,
        "cast_visible": [{"id": "cast_mei"}, {"id": "cast_lin"}],
        "props": [{"id": "prop_go_board"}],
        # Global camera near the south edge looking north -> a master two-shot.
        # AUTHORED (agent) convention: +z = north, so the south edge is negative
        # z (the bridge flips authored z into engine space where north = -z).
        "camera_intent": {"mode": "global", "x": 0.0, "z": -4.0, "facing": "north"},
    }


def _frame_node() -> FrameNode:
    prov = Provenance(source_prose_chunk="e2e chunk", generated_by="test")
    return FrameNode(
        frame_id=_FRAME_ID,
        scene_id=_SCENE_ID,
        parent_beat_id="beat_1",
        sequence_index=0,
        location_id=_LOCATION_ID,
        shot_description=f"{_FRAME_ID} tea-house master",
        cast_ids=["cast_mei", "cast_lin"],
        # Authored blocking + camera_facing deliberately EMPTY so any populated
        # value can only have come from the engine projection downstream.
        cast_visible=[
            FrameCastVisible(cast_id="cast_mei", state="base", active_state_tag="base"),
            FrameCastVisible(cast_id="cast_lin", state="base", active_state_tag="base"),
        ],
        camera_facing="",
        provenance=prov,
    )


def _build_graph(frame: FrameNode) -> NarrativeGraph:
    prov = Provenance(source_prose_chunk="e2e chunk", generated_by="test")
    return NarrativeGraph(
        project=ProjectNode(project_id="grid_e2e", title="Grid Blocking E2E"),
        beats={"beat_1": BeatNode(beat_id="beat_1", provenance=prov)},
        cast={
            "cast_mei": CastNode(cast_id="cast_mei", name="Mei", provenance=prov),
            "cast_lin": CastNode(cast_id="cast_lin", name="Lin", provenance=prov),
        },
        props={"prop_go_board": PropNode(prop_id="prop_go_board", name="Go Board", provenance=prov)},
        locations={
            _LOCATION_ID: LocationNode(
                location_id=_LOCATION_ID,
                name="Tea House",
                floorplan=_floorplan(),
                provenance=prov,
            )
        },
        frames={frame.frame_id: frame},
        frame_order=[frame.frame_id],
    )


def test_grid_blocking_chain_end_to_end(tmp_path: Path, monkeypatch) -> None:
    report_dir = tmp_path / "continuity"
    monkeypatch.setenv("MORPHEUSWIRE_CONTINUITY_REPORT_DIR", str(report_dir))

    project_dir = tmp_path / "proj"
    (project_dir / "creative_output").mkdir(parents=True, exist_ok=True)

    floorplan = _floorplan()

    # ── LINK 1: cold_place_items collapses canned TIER-0 outputs into a
    #            FrameSceneIntent-shaped placement on THE GRID ──────────────────
    intent_json = cold_place_items(
        _skeleton_frame(),
        floorplan,
        _CANNED_SPATIAL,
        _CANNED_SET_DESIGN,
    )
    assert intent_json["placements"], "cold placement must yield grid placements"
    by_id = {p["entity_id"]: p for p in intent_json["placements"]}
    # The spatial sensitivities pinned the cast onto the authored grid x. The
    # co-framing floor leaves these coherent pins untouched (spread 0.6, each
    # within 0.6 of the board), so they pass through exactly as authored.
    assert {"cast_mei", "cast_lin", "prop_go_board"}.issubset(by_id)
    assert by_id["cast_mei"]["x"] == pytest.approx(-0.3, abs=1e-6)
    assert by_id["cast_lin"]["x"] == pytest.approx(0.3, abs=1e-6)
    # The set-designer placement pinned the prop onto the grid centre.
    assert by_id["prop_go_board"]["x"] == pytest.approx(0.0, abs=1e-6)
    # Camera honored the authored intent (north master two-shot).
    assert intent_json["camera"]["facing"] == "north"
    # It validates as the canonical schema model (no drift).
    FrameSceneIntent.model_validate(intent_json)

    # ── LINK 2: persist to the frame_intent.json sidecar (NOT the DSL) ─────────
    ml._persist_frame_intent_sidecar(project_dir, {_FRAME_ID: intent_json})
    sidecar_path = project_dir / ml.FRAME_INTENT_SIDECAR_REL
    assert sidecar_path.exists(), "frame_intent.json sidecar must be written"
    raw = json.loads(sidecar_path.read_text(encoding="utf-8"))
    assert _FRAME_ID in raw
    assert raw[_FRAME_ID]["camera"]["facing"] == "north"
    assert ml.load_frame_intent_sidecar(project_dir) == raw

    # ── LINK 3: the parser re-attaches the sidecar onto FrameNode.scene_intent ──
    frame = _frame_node()
    assert frame.scene_intent is None
    warnings: list[str] = []
    _attach_frame_scene_intents(project_dir, [frame], warnings)
    assert warnings == []
    assert isinstance(frame.scene_intent, FrameSceneIntent), \
        "parser must hydrate scene_intent from the sidecar"
    assert frame.scene_intent.camera is not None
    assert frame.scene_intent.camera.facing == "north"
    placed_ids = {p.entity_id for p in frame.scene_intent.placements}
    assert {"cast_mei", "cast_lin", "prop_go_board"}.issubset(placed_ids)

    # ── LINK 4: apply_frame_geometry solves on the engine + PROJECTS onto the
    #            graph — camera_facing source=engine + per-entity blocking. ──────
    graph = _build_graph(frame)
    if not _engine_available():
        # Engine missing -> apply_frame_geometry no-ops (legacy path). The wiring
        # is still proven reachable; downstream non-engine links continue below.
        assert apply_frame_geometry(graph, _FRAME_ID) is None
    else:
        solve = apply_frame_geometry(graph, _FRAME_ID)
        assert solve is not None, "engine must solve when scene_intent + floorplan present"

        # camera_facing resolved by the deterministic engine (was empty).
        assert graph.frames[_FRAME_ID].camera_facing == "north"

        # Per-entity blocking projected onto the (initially empty) cast records.
        # mei WEST / lin EAST of the board => a left/right master two-shot, each
        # turned toward the other. The tighter coherent ±0.3 pins (world ±1.2 in
        # an 8-wide room) read as left/right QUARTER rather than the old ±0.5
        # (world ±2.0) thirds — same composition, narrower spread.
        cv_by_id = {cv.cast_id: cv for cv in graph.frames[_FRAME_ID].cast_visible}
        mei, lin = cv_by_id["cast_mei"], cv_by_id["cast_lin"]
        assert mei.position == "frame_left_quarter"
        assert lin.position == "frame_right_quarter"
        assert mei.body_facing == "profile_right"
        assert lin.body_facing == "profile_left"

        # The contact ledger recorded the camera + blocking as ENGINE-sourced
        # (the load-bearing "no silent LLM/fallback" signal).
        records = read_records(report_dir)

        def _sources(cp: str) -> set[str]:
            return {str(r.get("source")) for r in records if r.get("contact_point") == cp}

        assert _sources(CP_CAMERA_FACING) == {SRC_ENGINE}
        assert _sources(CP_BLOCKING) == {SRC_ENGINE}
        # One blocking record per cast member (2).
        blocking_records = [r for r in records if r.get("contact_point") == CP_BLOCKING]
        assert len(blocking_records) == 2

    # ── LINK 5: build_identity_registry gives DISTINCT cast colors ─────────────
    registry = build_identity_registry(
        cast_ids=["cast_mei", "cast_lin"],
        prop_ids=["prop_go_board"],
        names={"cast_mei": "Mei", "cast_lin": "Lin", "prop_go_board": "Go Board"},
    )
    assert "cast_mei" in registry and "cast_lin" in registry
    mei_hex = registry["cast_mei"]["color"]["hex"]
    lin_hex = registry["cast_lin"]["color"]["hex"]
    assert mei_hex != lin_hex, "cast members must get distinct colors"
    # The prop draws from the OBJECT palette family (visually separable from cast).
    prop_hex = registry["prop_go_board"]["color"]["hex"]
    assert prop_hex not in (mei_hex, lin_hex)

    # ── LINK 6: the color-key legend line is built for the visible roster ───────
    key = color_key_line(registry, ["cast_mei", "cast_lin", "prop_go_board"])
    assert "Blocking color key" in key
    assert "Mei = blue" in key
    assert "Lin = crimson" in key
    assert "Go Board = sage" in key

    # ── LINK 7: render_svg honors the stamped label + hex color (engine only) ───
    if not _engine_available():
        pytest.skip("Node directional engine unavailable for the render link")

    from pipeline.directional import DirectionalProvider
    from pipeline.graph.directional_bridge import build_engine_inputs

    location = graph.locations[_LOCATION_ID]
    inputs = build_engine_inputs(location, graph.frames[_FRAME_ID], registry=registry)
    assert inputs is not None, "engine inputs must build from floorplan + scene_intent"
    env, entities, camera = inputs
    # Each engine entity carries the registry color + label (stamped by the bridge).
    ent_by_id = {e["id"]: e for e in entities}
    assert ent_by_id["cast_mei"]["color"] == mei_hex
    assert ent_by_id["cast_mei"]["label"] == "Mei"
    assert ent_by_id["cast_lin"]["color"] == lin_hex
    assert ent_by_id["cast_lin"]["label"] == "Lin"

    res = DirectionalProvider().render_svg(env, entities, camera)
    svg = res.get("svg") or ""
    assert svg.startswith("<svg")
    # Labels appear as the colored shapes' text (name, not bare id).
    assert ">Mei<" in svg
    assert ">Lin<" in svg
    # The registry hex colors fill the shapes (not the legacy hardcoded defaults).
    assert mei_hex in svg
    assert lin_hex in svg
