"""Round-trip: frame-intent sidecar -> FrameNode.scene_intent -> engine geometry.

Verifies STEP 1(b)/(d): the per-frame cast/camera placement (the room-intent the
LLM authors as structured coords) is carried as JSON (NOT through the text manifest
DSL, which drops coords), persisted to a per-frame sidecar at
creative_output/frame_intent.json, and re-attached onto the canonical FrameNode by
the parser path. With a location floorplan present, apply_frame_geometry then
resolves camera_facing (source=engine) and projects the engine blocking onto the
matching FrameCastVisible records. Additive + fail-safe: no sidecar -> scene_intent
stays None and the legacy LLM screen-space path applies.
"""

from __future__ import annotations

import json

import pytest

from pipeline import manifest_language as ml
from pipeline.graph.directional_bridge import apply_frame_geometry
from pipeline.graph.parser.core import _attach_frame_scene_intents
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
    Floorplan,
    FloorplanObject,
    FloorplanWall,
    FrameCastVisible,
    FrameSceneIntent,
)

_LOCATION_ID = "loc_teahouse"


def _engine_available() -> bool:
    try:
        from pipeline.directional import DirectionalProvider

        DirectionalProvider().ping()
        return True
    except Exception:  # noqa: BLE001
        return False


def _frame_intent_payload() -> dict:
    # Nova WEST of the table, Kenji EAST, facing each other; global camera near the
    # south edge looking north (mirrors the e2e wiring fixture). Coords are NORMALIZED
    # -1..1 in the AUTHORING convention (+z = NORTH; _to_world_z flips into engine
    # space), so the south-edge camera sits at z=-0.9 like the e2e wiring fixture;
    # -0.4 lands ~1.6 world units off-center in an 8-wide room.
    return {
        "f_001": {
            "placements": [
                {"entity_id": "cast_nova", "x": -0.4, "z": 0.0, "facing": "cast_kenji", "looking_at": "cast_kenji"},
                {"entity_id": "cast_kenji", "x": 0.4, "z": 0.0, "facing": "cast_nova", "looking_at": "cast_nova"},
            ],
            "camera": {"mode": "global", "x": 0.0, "z": -0.9, "facing": "north"},
        }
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
        objects=[FloorplanObject(object_id="prop_table", name="tea table", desc="a low tea table", x=0.0, z=0.0, landmark=True)],
    )


def _frame() -> FrameNode:
    prov = Provenance(source_prose_chunk="frame-intent chunk", generated_by="test")
    return FrameNode(
        frame_id="f_001",
        scene_id="beat_1",
        parent_beat_id="beat_1",
        sequence_index=0,
        location_id=_LOCATION_ID,
        shot_description="f_001 tea-house master",
        cast_ids=["cast_nova", "cast_kenji"],
        # Authored blocking deliberately EMPTY so any populated blocking field can
        # only have come from the engine projection.
        cast_visible=[
            FrameCastVisible(cast_id="cast_nova", state="base", active_state_tag="base"),
            FrameCastVisible(cast_id="cast_kenji", state="base", active_state_tag="base"),
        ],
        # Authored camera_facing left empty -> only the engine can populate it.
        camera_facing="",
        provenance=prov,
    )


def _build_graph(frame: FrameNode, *, with_floorplan: bool) -> NarrativeGraph:
    prov = Provenance(source_prose_chunk="frame-intent chunk", generated_by="test")
    return NarrativeGraph(
        project=ProjectNode(project_id="step1", title="Step 1 sidecar"),
        beats={"beat_1": BeatNode(beat_id="beat_1", provenance=prov)},
        cast={
            "cast_nova": CastNode(cast_id="cast_nova", name="Nova", provenance=prov),
            "cast_kenji": CastNode(cast_id="cast_kenji", name="Kenji", provenance=prov),
        },
        locations={
            _LOCATION_ID: LocationNode(
                location_id=_LOCATION_ID,
                name="Tea House",
                floorplan=_floorplan() if with_floorplan else None,
                provenance=prov,
            )
        },
        frames={frame.frame_id: frame},
        frame_order=[frame.frame_id],
    )


def test_frame_intent_sidecar_persist_and_load_roundtrip(tmp_path) -> None:
    project_dir = tmp_path
    (project_dir / "creative_output").mkdir(parents=True, exist_ok=True)

    ml._persist_frame_intent_sidecar(project_dir, _frame_intent_payload())
    sidecar_path = project_dir / ml.FRAME_INTENT_SIDECAR_REL
    assert sidecar_path.exists(), "frame_intent.json sidecar should be written"

    raw = json.loads(sidecar_path.read_text(encoding="utf-8"))
    assert set(raw.keys()) == {"f_001"}
    assert raw["f_001"]["camera"]["facing"] == "north"

    loaded = ml.load_frame_intent_sidecar(project_dir)
    assert loaded == raw


def test_frame_intent_hydrates_scene_intent(tmp_path) -> None:
    project_dir = tmp_path
    (project_dir / "creative_output").mkdir(parents=True, exist_ok=True)
    ml._persist_frame_intent_sidecar(project_dir, _frame_intent_payload())

    frame = _frame()
    assert frame.scene_intent is None
    warnings: list[str] = []
    _attach_frame_scene_intents(project_dir, [frame], warnings)

    assert isinstance(frame.scene_intent, FrameSceneIntent)
    assert frame.scene_intent.camera is not None
    assert frame.scene_intent.camera.facing == "north"
    assert [p.entity_id for p in frame.scene_intent.placements] == ["cast_nova", "cast_kenji"]
    assert warnings == []


@pytest.mark.skipif(not _engine_available(), reason="Node directional engine unavailable")
def test_frame_intent_drives_engine_geometry(tmp_path) -> None:
    project_dir = tmp_path
    (project_dir / "creative_output").mkdir(parents=True, exist_ok=True)
    ml._persist_frame_intent_sidecar(project_dir, _frame_intent_payload())

    frame = _frame()
    warnings: list[str] = []
    _attach_frame_scene_intents(project_dir, [frame], warnings)
    assert frame.scene_intent is not None

    graph = _build_graph(frame, with_floorplan=True)
    solve = apply_frame_geometry(graph, "f_001")
    assert solve is not None, "engine should solve when scene_intent + floorplan present"

    # camera_facing resolved by the deterministic engine.
    assert graph.frames["f_001"].camera_facing == "north"

    # engine blocking PROJECTED onto the (initially empty) FrameCastVisible records.
    by_id = {cv.cast_id: cv for cv in graph.frames["f_001"].cast_visible}
    nova, kenji = by_id["cast_nova"], by_id["cast_kenji"]
    assert nova.position == "frame_left_third"
    assert kenji.position == "frame_right_third"
    assert nova.body_facing == "profile_right"
    assert kenji.body_facing == "profile_left"


def test_no_sidecar_leaves_scene_intent_none(tmp_path) -> None:
    """Fail-safe: no sidecar file -> attach is a no-op, scene_intent stays None."""
    frame = _frame()
    warnings: list[str] = []
    _attach_frame_scene_intents(tmp_path, [frame], warnings)
    assert frame.scene_intent is None
    assert warnings == []

    # And apply_frame_geometry no-ops without a scene_intent (legacy path).
    graph = _build_graph(frame, with_floorplan=True)
    assert apply_frame_geometry(graph, "f_001") is None
    assert graph.frames["f_001"].camera_facing == ""


def test_no_frame_intents_writes_no_sidecar(tmp_path) -> None:
    """No frame intents -> no sidecar file is written."""
    project_dir = tmp_path
    (project_dir / "creative_output").mkdir(parents=True, exist_ok=True)
    ml._persist_frame_intent_sidecar(project_dir, {})
    assert not (project_dir / ml.FRAME_INTENT_SIDECAR_REL).exists()
