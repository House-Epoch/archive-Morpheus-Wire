"""End-to-end verification of authored room intent through native previs.

Proves the per-frame Phase-5 prep path
(``_assemble_image_prompt_from_frame_prompt_node`` via the public
``frame_prompt_node_to_handler_prompt``) is wired end-to-end on JSON
room-intent — NO DSL, NO costly Replicate run:

  (1) ``frame.camera_facing`` is resolved by the DETERMINISTIC directional
      engine (source=engine) and VARIES across shots that swap the camera
      (master -> OTS-left -> OTS-right flips the cardinal axis).
  (2) the location reference is the cardinal POINTER (STEP 4): each shot
      resolves to the tagged cardinal image
      ``locations/variants/{loc}_{engine_facing}.png`` matching its solved
      facing — proven by a distinct quadrant color per cardinal.
  (3) the engine blocking is PROJECTED onto the matching ``FrameCastVisible``
      (position/depth/head_facing/body_facing/eye_direction) and surfaces in
      the assembled VISIBLE CAST prompt block.

Also asserts the contact-ledger sources: CP_DIRECTIONAL_SOLVE,
CP_CAMERA_FACING, CP_BLOCKING are all SRC_ENGINE; CP_CARDINAL_LOCATION is
selected + SRC_ENGINE.

The packaged native engine is imported and executed in-process.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from observability.continuity_report import (
    CP_BLOCKING,
    CP_CAMERA_FACING,
    CP_CARDINAL_LOCATION,
    CP_DIRECTIONAL_SOLVE,
    SRC_ENGINE,
    read_records,
)
from pipeline.graph.prompt_assembler import frame_prompt_node_to_handler_prompt
from pipeline.graph.schema import (
    BeatNode,
    CastNode,
    FrameNode,
    LocationNode,
    NarrativeGraph,
    ProjectNode,
    Provenance,
)
from pipeline.graph.schema_support import (
    CameraIntent,
    EntityPlacement,
    Floorplan,
    FloorplanObject,
    FloorplanWall,
    FrameCastVisible,
    FrameSceneIntent,
)

_LOCATION_ID = "loc_teahouse"
_VARIANT_COLOR: dict[str, tuple[int, int, int]] = {
    "north": (200, 30, 30),
    "east": (30, 200, 30),
    "west": (30, 30, 200),
    "south": (200, 200, 30),
}


def _engine_available() -> bool:
    try:
        from pipeline.directional import DirectionalProvider

        DirectionalProvider().ping()
        return True
    except Exception:  # noqa: BLE001
        return False


def _write_tagged_variants(project_dir: Path) -> None:
    variants = project_dir / "locations" / "variants"
    variants.mkdir(parents=True, exist_ok=True)
    for facing, color in _VARIANT_COLOR.items():
        Image.new("RGB", (32, 32), color).save(variants / f"{_LOCATION_ID}_{facing}.png")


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
        objects=[FloorplanObject(object_id="prop_table", desc="a low tea table", x=0.0, z=0.0, landmark=True)],
    )


# Nova WEST of the table, Kenji EAST, facing each other (mirrors the engine
# node-conformance fixture). Coords are NORMALIZED -1..1 (what cold_place_items
# emits + build_engine_inputs scales by the room half-extents); -0.4 lands ~1.6
# world units off-center in an 8-wide room.
def _placements() -> list[EntityPlacement]:
    return [
        EntityPlacement(entity_id="cast_nova", x=-0.4, z=0.0, facing="cast_kenji", looking_at="cast_kenji"),
        EntityPlacement(entity_id="cast_kenji", x=0.4, z=0.0, facing="cast_nova", looking_at="cast_nova"),
    ]


def _cast_visible() -> list[FrameCastVisible]:
    # Authored blocking deliberately EMPTY so any populated blocking field can
    # only have come from the engine projection (STEP 5 part 3).
    return [
        FrameCastVisible(cast_id="cast_nova", state="base", active_state_tag="base"),
        FrameCastVisible(cast_id="cast_kenji", state="base", active_state_tag="base"),
    ]


def _frame(frame_id: str, seq: int, camera: CameraIntent) -> FrameNode:
    prov = Provenance(source_prose_chunk="step5 chunk", generated_by="test")
    return FrameNode(
        frame_id=frame_id,
        scene_id="beat_1",
        parent_beat_id="beat_1",
        sequence_index=seq,
        location_id=_LOCATION_ID,
        shot_description=f"{frame_id} tea-house shot",
        cast_ids=["cast_nova", "cast_kenji"],
        cast_visible=_cast_visible(),
        # Authored camera_facing left empty -> only the engine can populate it.
        camera_facing="",
        scene_intent=FrameSceneIntent(placements=_placements(), camera=camera),
        provenance=prov,
    )


def _build_graph() -> NarrativeGraph:
    prov = Provenance(source_prose_chunk="step5 chunk", generated_by="test")
    return NarrativeGraph(
        project=ProjectNode(project_id="step5", title="Step 5 E2E"),
        beats={"beat_1": BeatNode(beat_id="beat_1", provenance=prov)},
        cast={
            "cast_nova": CastNode(cast_id="cast_nova", name="Nova", provenance=prov),
            "cast_kenji": CastNode(cast_id="cast_kenji", name="Kenji", provenance=prov),
        },
        locations={
            _LOCATION_ID: LocationNode(
                location_id=_LOCATION_ID,
                name="Tea House",
                floorplan=_floorplan(),
                provenance=prov,
            )
        },
        frames={
            # Master: global camera near the south edge looking north.
            # AUTHORED (agent) convention: +z = north, so the south edge is
            # NEGATIVE z — the bridge flips authored z into engine space.
            "f_001": _frame(
                "f_001", 0,
                CameraIntent(mode="global", x=0.0, z=-0.9, facing="north"),
            ),
            # OTS onto Nova (over Kenji's shoulder) -> engine reverses to west.
            "f_002": _frame(
                "f_002", 1,
                CameraIntent(mode="focus", on="cast_nova", ots="cast_kenji"),
            ),
            # OTS onto Kenji (over Nova's shoulder) -> engine reverses to east.
            "f_003": _frame(
                "f_003", 2,
                CameraIntent(mode="focus", on="cast_kenji", ots="cast_nova"),
            ),
        },
        frame_order=["f_001", "f_002", "f_003"],
    )


def test_room_intent_drives_camera_swap_pointer_and_blocking_e2e(tmp_path: Path, monkeypatch) -> None:
    # The geometry solver is the 3D spatial path and is opt-in. A default run
    # keeps the Story Atom camera facing and staging blocking untouched, so a
    # test asserting engine-projected values must enable it explicitly.
    monkeypatch.setenv("MORPHEUSWIRE_PREFERRED_SPATIAL", "1")
    report_dir = tmp_path / "continuity"
    monkeypatch.setenv("MORPHEUSWIRE_CONTINUITY_REPORT_DIR", str(report_dir))

    project_dir = tmp_path / "proj"
    project_dir.mkdir(parents=True, exist_ok=True)
    _write_tagged_variants(project_dir)

    graph = _build_graph()

    # Drive the REAL Phase-5 per-frame prep path for each shot.
    prompts = {
        fid: frame_prompt_node_to_handler_prompt(graph, fid, project_dir=project_dir)
        for fid in graph.frame_order
    }

    # The exact native camera plate is the first Phase-5 reference, and the
    # graph now carries the persisted solve rather than discarding the intent.
    for fid in graph.frame_order:
        refs = [str(item).replace("\\", "/") for item in prompts[fid]["reference_images"]]
        assert refs and refs[0].endswith(f"frames/grounding/{fid}_cam.png")
        assert graph.frames[fid].act_frame is not None
        assert graph.frames[fid].spatial_grounding

    # (1) camera_facing engine-resolved + VARIES across the shots (the swap).
    facings = {fid: graph.frames[fid].camera_facing for fid in graph.frame_order}
    assert facings["f_001"] == "north"
    assert facings["f_002"] == "west"   # OTS onto Nova reverses the axis
    assert facings["f_003"] == "east"   # OTS onto Kenji reverses the other way
    assert len({facings["f_001"], facings["f_002"], facings["f_003"]}) == 3

    # (2) the location pointer resolves to the tagged cardinal image matching
    #     each shot's ENGINE facing (proven by the per-cardinal quadrant color).
    for fid, expected_facing in (("f_001", "north"), ("f_002", "west"), ("f_003", "east")):
        loc_refs = [
            r for r in prompts[fid]["reference_images"]
            if "locations/variants/" in str(r).replace("\\", "/")
        ]
        assert loc_refs, f"{fid}: expected a tagged cardinal location reference"
        ref_path = Path(loc_refs[0])
        if not ref_path.is_absolute():
            ref_path = project_dir / ref_path
        assert ref_path.name == f"{_LOCATION_ID}_{expected_facing}.png"
        with Image.open(ref_path) as img:
            assert img.convert("RGB").getpixel((16, 16)) == _VARIANT_COLOR[expected_facing]

    # (3) engine blocking PROJECTED onto the FrameCastVisible records (the
    #     authored blocking was empty, so any value is engine-sourced) and it
    #     surfaces in the assembled VISIBLE CAST prompt block.
    master = graph.frames["f_001"]
    by_id = {cv.cast_id: cv for cv in master.cast_visible}
    nova, kenji = by_id["cast_nova"], by_id["cast_kenji"]
    # Master places Nova frame-left, Kenji frame-right (across-the-table profiles).
    assert nova.position == "frame_left_third"
    assert kenji.position == "frame_right_third"
    assert nova.body_facing == "profile_right"
    assert kenji.body_facing == "profile_left"
    assert "frame_left_third" in prompts["f_001"]["prompt"]
    assert "frame_right_third" in prompts["f_001"]["prompt"]

    # OTS onto Nova: focal subject faces camera, shoulder subject occludes.
    ots = graph.frames["f_002"]
    ots_by_id = {cv.cast_id: cv for cv in ots.cast_visible}
    assert ots_by_id["cast_nova"].body_facing == "forward"
    assert ots_by_id["cast_kenji"].depth == "foreground"

    # ── contact-ledger sources ──────────────────────────────────────────────
    records = read_records(report_dir)

    def _sources(cp: str) -> set[str]:
        return {str(r.get("source")) for r in records if r.get("contact_point") == cp}

    # The directional solve, the camera_facing, and the per-entity blocking are
    # all engine-driven (the load-bearing "no silent LLM/fallback" signal).
    assert _sources(CP_DIRECTIONAL_SOLVE) == {SRC_ENGINE}
    assert _sources(CP_CAMERA_FACING) == {SRC_ENGINE}
    assert _sources(CP_BLOCKING) == {SRC_ENGINE}

    # The cardinal-location pointer was recorded as engine-driven + selected.
    selected_cardinals = [
        r for r in records
        if r.get("contact_point") == CP_CARDINAL_LOCATION and r.get("payload", {}).get("selected")
    ]
    assert selected_cardinals, "expected selected CP_CARDINAL_LOCATION records"
    assert {r["source"] for r in selected_cardinals} == {SRC_ENGINE}
    selected_facings = {r["payload"]["facing"] for r in selected_cardinals}
    assert {"north", "west", "east"} <= selected_facings

    # One blocking record per visible entity per shot (2 cast x 3 shots).
    blocking_records = [r for r in records if r.get("contact_point") == CP_BLOCKING]
    assert len(blocking_records) == 6


def test_persisted_native_act_precedes_and_survives_prompt_materialization(
    tmp_path: Path, monkeypatch
) -> None:
    """Guard the benchmark seam: saved native acts must reach saved prompts."""
    from pipeline.graph.prompt_assembler import assemble_all_prompts
    from pipeline.phases.phase_3_graph import (
        _assert_native_prompt_handoff,
        _run_native_spatial_handoff,
    )

    monkeypatch.setenv("MORPHEUSWIRE_SCENE_CONSTRUCTION_MODE", "full")
    monkeypatch.setenv("MORPHEUSWIRE_NATIVE3D_REQUIRED", "1")
    # The native handoff also needs the spatial path itself switched on. These
    # two were the half of the declaration that was missing, so the test only
    # passed under CI's spatial-on job -- never in the shipped configuration.
    monkeypatch.setenv("MORPHEUSWIRE_PREFERRED_SPATIAL", "1")
    monkeypatch.setenv("MORPHEUSWIRE_SPATIAL_BACKEND", "native3d")
    project_dir = tmp_path / "persisted_native_handoff"
    project_dir.mkdir(parents=True)
    _write_tagged_variants(project_dir)
    graph = _build_graph()

    native = _run_native_spatial_handoff(project_dir, graph=graph)
    assert native["ok"] is True
    assert native["nativeGrounding"]["written"] == len(graph.frame_order)

    counts = assemble_all_prompts(graph, project_dir)
    assert counts["image_prompts"] == len(graph.frame_order)

    report = _assert_native_prompt_handoff(project_dir)
    assert report["ready"] is True
    assert report["frames"]["with_act_frame"] == len(graph.frame_order)
    assert report["frames"]["with_spatial_grounding"] == len(graph.frame_order)
    assert report["image_prompts"]["with_native_previs"] == len(graph.frame_order)
    assert report["camera_facing"]["mismatch_count"] == 0
    assert report["lineage_errors"] == []
