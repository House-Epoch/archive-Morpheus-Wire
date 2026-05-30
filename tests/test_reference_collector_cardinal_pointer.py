"""STEP 4 — DETERMINISTIC POINTER replaces the sub-location-state selection.

Proves :meth:`ReferenceImageCollector._resolve_location` resolves the per-frame
location reference through a DETERMINISTIC pointer keyed by
``(sublocation_id || location_id, camera_facing)`` onto the tagged cardinal
image ``locations/variants/{location_id}_{facing}.png`` — NOT LLM prose.

(b) When the frame carries a ``scene_intent`` (room-intent), ``camera_facing``
    comes from the directional engine solve
    (``solve_frame_geometry(location, frame)['camera_facing']``), not the
    frame's authored text state.
(c) A ``CP_CARDINAL_LOCATION`` record is written with ``SRC_ENGINE`` when the
    facing came from the engine, recording location_id / facing / variant /
    selected.

Requires the Node directional engine (skipped when unavailable).
"""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

from observability.continuity_report import (
    CP_CARDINAL_LOCATION,
    CP_DIRECTIONAL_SOLVE,
    SRC_ENGINE,
    SRC_LLM,
    read_records,
)
from pipeline.graph.reference_collector import ReferenceImageCollector
from pipeline.graph.schema import (
    BeatNode,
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
    FrameSceneIntent,
)

_LOCATION_ID = "loc_hall"
# Distinct color per cardinal so a resolved pointer proves which tagged variant
# was selected (not merely that *a* file exists).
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
            FloorplanWall(side="north", desc="the display wall"),
            FloorplanWall(side="south", desc="the main floor"),
            FloorplanWall(side="east", desc="racks of servers"),
            FloorplanWall(side="west", desc="the spiral stairs"),
        ],
        objects=[FloorplanObject(object_id="prop_desk", desc="desk", x=0.0, z=0.0, landmark=True)],
    )


def _scene_intent(facing: str) -> FrameSceneIntent:
    """A global camera placed near the wall opposite ``facing`` so the engine
    confirms ``camera_facing == facing`` deterministically."""
    half = 8.0 / 2.0
    back = 0.85
    pos = {
        "north": (0.0, half * back),
        "south": (0.0, -half * back),
        "east": (-half * back, 0.0),
        "west": (half * back, 0.0),
    }[facing]
    return FrameSceneIntent(
        placements=[EntityPlacement(entity_id="cast_a", x=0.0, z=0.0, facing=facing)],
        camera=CameraIntent(mode="global", x=pos[0], z=pos[1], facing=facing),
    )


def _build_graph(facing: str, *, llm_camera_facing: str = "") -> NarrativeGraph:
    prov = Provenance(source_prose_chunk="step4 chunk", generated_by="test")
    return NarrativeGraph(
        project=ProjectNode(project_id="step4", title="Step 4 Pointer"),
        beats={"beat_1": BeatNode(beat_id="beat_1", provenance=prov)},
        locations={
            _LOCATION_ID: LocationNode(
                location_id=_LOCATION_ID,
                name="Hall",
                floorplan=_floorplan(),
                provenance=prov,
            )
        },
        frames={
            "f_001": FrameNode(
                frame_id="f_001",
                scene_id="beat_1",
                parent_beat_id="beat_1",
                sequence_index=0,
                location_id=_LOCATION_ID,
                # Authored text state is deliberately WRONG (or empty) to prove the
                # pointer follows the engine solve, not the LLM prose.
                camera_facing=llm_camera_facing,
                scene_intent=_scene_intent(facing),
                provenance=prov,
            )
        },
        frame_order=["f_001"],
    )


@pytest.mark.skipif(not _engine_available(), reason="Node directional engine unavailable")
@pytest.mark.parametrize("facing", ["north", "east", "west", "south"])
def test_pointer_resolves_to_engine_facing_variant(facing: str, tmp_path: Path, monkeypatch) -> None:
    report_dir = tmp_path / "continuity"
    monkeypatch.setenv("MORPHEUSWIRE_CONTINUITY_REPORT_DIR", str(report_dir))

    project_dir = tmp_path / "proj"
    project_dir.mkdir(parents=True, exist_ok=True)
    _write_tagged_variants(project_dir)

    # Author a *contradicting* LLM camera_facing so a correct result can only
    # come from the engine solve, not the text state.
    contradicting = "north" if facing != "north" else "south"
    graph = _build_graph(facing, llm_camera_facing=contradicting)
    collector = ReferenceImageCollector(graph, project_dir)

    resolved = collector._resolve_location("f_001")

    # (a) deterministic pointer -> the tagged cardinal image for the ENGINE facing.
    assert resolved is not None
    assert resolved.name == f"{_LOCATION_ID}_{facing}.png"
    assert resolved.parent == project_dir / "locations" / "variants"
    # Selected the correct quadrant color (not the contradicting LLM facing's).
    with Image.open(resolved) as img:
        assert img.convert("RGB").getpixel((16, 16)) == _VARIANT_COLOR[facing]

    records = read_records(report_dir)

    # (b) the directional engine produced the facing.
    solves = [
        r for r in records
        if r.get("contact_point") == CP_DIRECTIONAL_SOLVE and r.get("source") == SRC_ENGINE
    ]
    assert solves, "expected a CP_DIRECTIONAL_SOLVE/SRC_ENGINE record"
    assert solves[-1]["payload"]["camera_facing"] == facing

    # (c) the cardinal pointer was recorded as engine-driven and selected.
    cardinals = [
        r for r in records
        if r.get("contact_point") == CP_CARDINAL_LOCATION and r.get("payload", {}).get("selected")
    ]
    assert cardinals, "expected a selected CP_CARDINAL_LOCATION record"
    payload = cardinals[-1]["payload"]
    assert cardinals[-1]["source"] == SRC_ENGINE
    assert payload["location_id"] == _LOCATION_ID
    assert payload["facing"] == facing
    assert payload["variant"] == f"{_LOCATION_ID}_{facing}.png"


def test_pointer_falls_back_to_llm_facing_without_scene_intent(tmp_path: Path, monkeypatch) -> None:
    """Legacy path: no scene_intent -> camera_facing is the frame's text state and
    the pointer still resolves deterministically, recorded as SRC_LLM."""
    report_dir = tmp_path / "continuity"
    monkeypatch.setenv("MORPHEUSWIRE_CONTINUITY_REPORT_DIR", str(report_dir))

    project_dir = tmp_path / "proj"
    project_dir.mkdir(parents=True, exist_ok=True)
    _write_tagged_variants(project_dir)

    graph = _build_graph("west")  # build then strip scene_intent for the legacy path
    graph.frames["f_001"].scene_intent = None
    graph.frames["f_001"].camera_facing = "east"
    collector = ReferenceImageCollector(graph, project_dir)

    resolved = collector._resolve_location("f_001")

    assert resolved is not None
    assert resolved.name == f"{_LOCATION_ID}_east.png"
    with Image.open(resolved) as img:
        assert img.convert("RGB").getpixel((16, 16)) == _VARIANT_COLOR["east"]

    cardinals = [
        r for r in read_records(report_dir)
        if r.get("contact_point") == CP_CARDINAL_LOCATION and r.get("payload", {}).get("selected")
    ]
    assert cardinals
    assert cardinals[-1]["source"] == SRC_LLM
    assert cardinals[-1]["payload"]["facing"] == "east"
