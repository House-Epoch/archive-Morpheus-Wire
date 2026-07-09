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

# G-C4: BeatNode registry as frame parent (v1 beat-as-scene).
pytestmark = pytest.mark.ontology_v1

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
    SubLocationNode,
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


# ── SUB-location-first cardinal cell lookup ─────────────────────────────────────

_SUB_ID = "loc_hall_alcove"
_SUB_VARIANT_COLOR: dict[str, tuple[int, int, int]] = {
    "north": (10, 10, 200),
    "east": (10, 200, 10),
    "west": (200, 10, 10),
    "south": (200, 10, 200),
}


def _write_sub_variants(project_dir: Path) -> None:
    """Sub-location OWN cardinal variants, distinct colors from the root's so a
    resolved pointer proves the SUB cell was chosen (not the root's)."""
    variants = project_dir / "locations" / "variants"
    variants.mkdir(parents=True, exist_ok=True)
    for facing, color in _SUB_VARIANT_COLOR.items():
        Image.new("RGB", (32, 32), color).save(variants / f"{_SUB_ID}_{facing}.png")


def _build_sub_graph(*, with_sub_variants: bool) -> NarrativeGraph:
    """Graph whose frame names a SUB-location. The ROOT carries the floorplan
    (geometry-bearing); the sub borrows it via parent_location_id."""
    prov = Provenance(source_prose_chunk="step4 chunk", generated_by="test")
    return NarrativeGraph(
        project=ProjectNode(project_id="step4", title="Step 4 Sub Pointer"),
        beats={"beat_1": BeatNode(beat_id="beat_1", provenance=prov)},
        locations={
            _LOCATION_ID: LocationNode(
                location_id=_LOCATION_ID,
                name="Hall",
                floorplan=_floorplan(),
                provenance=prov,
            )
        },
        sublocations={
            _SUB_ID: SubLocationNode(
                location_id=_SUB_ID,
                parent_location_id=_LOCATION_ID,
                name="Alcove",
                description="a recessed alcove off the hall",
                position_x=0.5,
                position_z=0.0,
                provenance=prov,
            )
        },
        frames={
            "f_001": FrameNode(
                frame_id="f_001",
                scene_id="beat_1",
                parent_beat_id="beat_1",
                sequence_index=0,
                # The frame names the SUB-location.
                location_id=_SUB_ID,
                # Legacy/text facing path (no scene_intent) so the re-keying is the
                # only variable under test, independent of engine geometry.
                camera_facing="south",
                provenance=prov,
            )
        },
        frame_order=["f_001"],
    )


def test_pointer_prefers_sublocation_cell_when_sub_grid_exists(tmp_path: Path, monkeypatch) -> None:
    """When the frame's location is a SUB-location whose OWN variants exist on
    disk, the cardinal cell lookup re-keys to the sub id ({sub}_{facing}.png) and
    CP_CARDINAL_LOCATION carries grid_source='sublocation'. camera_facing still
    solves from the geometry-bearing root (here via the text-state fallback)."""
    report_dir = tmp_path / "continuity"
    monkeypatch.setenv("MORPHEUSWIRE_CONTINUITY_REPORT_DIR", str(report_dir))

    project_dir = tmp_path / "proj"
    project_dir.mkdir(parents=True, exist_ok=True)
    _write_tagged_variants(project_dir)   # root cells (loc_hall_*)
    _write_sub_variants(project_dir)      # sub cells  (loc_hall_alcove_*)

    graph = _build_sub_graph(with_sub_variants=True)
    collector = ReferenceImageCollector(graph, project_dir)

    resolved = collector._resolve_location("f_001")

    # Resolved to the SUB-keyed variant, not the root's.
    assert resolved is not None
    assert resolved.name == f"{_SUB_ID}_south.png"
    assert resolved.parent == project_dir / "locations" / "variants"
    with Image.open(resolved) as img:
        assert img.convert("RGB").getpixel((16, 16)) == _SUB_VARIANT_COLOR["south"]

    cardinals = [
        r for r in read_records(report_dir)
        if r.get("contact_point") == CP_CARDINAL_LOCATION and r.get("payload", {}).get("selected")
    ]
    assert cardinals, "expected a selected CP_CARDINAL_LOCATION record"
    payload = cardinals[-1]["payload"]
    assert payload["location_id"] == _SUB_ID
    assert payload["facing"] == "south"
    assert payload["variant"] == f"{_SUB_ID}_south.png"
    assert payload["grid_source"] == "sublocation"


def test_pointer_falls_back_to_root_cell_without_sub_grid(tmp_path: Path, monkeypatch) -> None:
    """Root-only fallback: a sub-location with NO grid/variants of its own resolves
    the cardinal cell from the floorplan-bearing ROOT grid ({root}_{facing}.png)
    and CP_CARDINAL_LOCATION carries grid_source='root'."""
    report_dir = tmp_path / "continuity"
    monkeypatch.setenv("MORPHEUSWIRE_CONTINUITY_REPORT_DIR", str(report_dir))

    project_dir = tmp_path / "proj"
    project_dir.mkdir(parents=True, exist_ok=True)
    _write_tagged_variants(project_dir)   # only root cells exist (no sub cells)

    graph = _build_sub_graph(with_sub_variants=False)
    collector = ReferenceImageCollector(graph, project_dir)

    resolved = collector._resolve_location("f_001")

    # No sub grid -> the ROOT cardinal cell is used.
    assert resolved is not None
    assert resolved.name == f"{_LOCATION_ID}_south.png"
    with Image.open(resolved) as img:
        assert img.convert("RGB").getpixel((16, 16)) == _VARIANT_COLOR["south"]

    cardinals = [
        r for r in read_records(report_dir)
        if r.get("contact_point") == CP_CARDINAL_LOCATION and r.get("payload", {}).get("selected")
    ]
    assert cardinals
    payload = cardinals[-1]["payload"]
    assert payload["location_id"] == _LOCATION_ID
    assert payload["facing"] == "south"
    assert payload["variant"] == f"{_LOCATION_ID}_south.png"
    assert payload["grid_source"] == "root"


# ── Persisted canonical direction_variant route (mark + intercept) ─────────────


def test_persisted_sublocation_direction_variant_is_preferred(tmp_path: Path, monkeypatch) -> None:
    """The ADDITIVE canonical route: when a sub-location node carries a persisted
    ``direction_variants[facing]`` (written by mark_location_direction_variant_asset),
    _resolve_location returns THAT first-class pointer (note='persisted
    direction_variant'), reusing the cast/prop state-variant pattern instead of the
    ephemeral grid-cut lookup. CI-safe: authored camera_facing, no engine."""
    from media.paths import location_variant_path
    from pipeline.graph.runtime_state import mark_location_direction_variant_asset

    report_dir = tmp_path / "continuity"
    monkeypatch.setenv("MORPHEUSWIRE_CONTINUITY_REPORT_DIR", str(report_dir))
    project_dir = tmp_path / "proj"
    sub_id = "loc_sub_room"
    prov = Provenance(source_prose_chunk="c", generated_by="test")

    graph = NarrativeGraph(
        project=ProjectNode(project_id="p", title="t"),
        beats={"b": BeatNode(beat_id="b", provenance=prov)},
        locations={_LOCATION_ID: LocationNode(location_id=_LOCATION_ID, name="Hall", floorplan=_floorplan(), provenance=prov)},
        sublocations={sub_id: SubLocationNode(location_id=sub_id, name="Room", parent_location_id=_LOCATION_ID, provenance=prov)},
        frames={"f_001": FrameNode(frame_id="f_001", scene_id="b", parent_beat_id="b", sequence_index=0,
                                   location_id=sub_id, camera_facing="north", provenance=prov)},
        frame_order=["f_001"],
    )

    # mark_location_direction_variant_asset stamps the canonical pointer on the node.
    assert mark_location_direction_variant_asset(graph, sub_id, "north") is True
    rec = graph.sublocations[sub_id].direction_variants["north"]
    assert rec.media_path == location_variant_path(sub_id, "north")

    # The persisted cell file exists on disk (what Phase-4 cut would produce).
    cell = project_dir / location_variant_path(sub_id, "north")
    cell.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (32, 32), (10, 120, 200)).save(cell)

    resolved = ReferenceImageCollector(graph, project_dir)._resolve_location("f_001")
    assert resolved is not None
    assert resolved.name == f"{sub_id}_north.png"
    assert resolved == cell

    cardinals = [r for r in read_records(report_dir)
                 if r.get("contact_point") == CP_CARDINAL_LOCATION and r.get("payload", {}).get("selected")]
    assert cardinals
    assert cardinals[-1]["payload"].get("note") == "persisted direction_variant"
    assert cardinals[-1]["payload"]["location_id"] == sub_id


# ── Strict mode: degrade paths raise instead of silently shipping a fallback ───


def _build_degraded_graph() -> NarrativeGraph:
    """No scene_intent, EMPTY camera_facing — the exact shape of the audit_30f
    failure (every frame degraded to the grid composite)."""
    graph = _build_graph("west")
    graph.frames["f_001"].scene_intent = None
    graph.frames["f_001"].camera_facing = ""
    return graph


def test_strict_mode_raises_on_grid_composite_fallback(tmp_path: Path, monkeypatch) -> None:
    """STRICT: a frame about to ship the 4-panel grid composite fails loudly."""
    from pipeline.graph.reference_collector import DirectionalDegradeError

    monkeypatch.setenv("MORPHEUSWIRE_CONTINUITY_REPORT_DIR", str(tmp_path / "continuity"))
    monkeypatch.setenv("MORPHEUSWIRE_DIRECTIONAL_STRICT", "1")
    project_dir = tmp_path / "proj"
    # Grid composite exists; NO cardinal variants; no resolvable facing.
    primary = project_dir / "locations" / "primary" / f"{_LOCATION_ID}.png"
    primary.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (64, 64), (90, 90, 90)).save(primary)

    collector = ReferenceImageCollector(_build_degraded_graph(), project_dir)
    with pytest.raises(DirectionalDegradeError, match="grid composite"):
        collector._resolve_location("f_001")


def test_non_strict_grid_composite_fallback_still_returns(tmp_path: Path, monkeypatch) -> None:
    """Default (production) behavior unchanged: the composite is returned fail-safe,
    with the SRC_FALLBACK contact recorded."""
    report_dir = tmp_path / "continuity"
    monkeypatch.setenv("MORPHEUSWIRE_CONTINUITY_REPORT_DIR", str(report_dir))
    monkeypatch.delenv("MORPHEUSWIRE_DIRECTIONAL_STRICT", raising=False)
    project_dir = tmp_path / "proj"
    primary = project_dir / "locations" / "primary" / f"{_LOCATION_ID}.png"
    primary.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (64, 64), (90, 90, 90)).save(primary)

    collector = ReferenceImageCollector(_build_degraded_graph(), project_dir)
    resolved = collector._resolve_location("f_001")

    assert resolved == primary
    from observability.continuity_report import SRC_FALLBACK

    fallbacks = [
        r for r in read_records(report_dir)
        if r.get("contact_point") == CP_CARDINAL_LOCATION and r.get("source") == SRC_FALLBACK
    ]
    assert fallbacks, "expected the degrade to be recorded as SRC_FALLBACK"


def test_flat_primary_with_mismatched_sidecar_is_not_quartered(tmp_path: Path, monkeypatch) -> None:
    """PROVENANCE GUARD: an agent tool overwrote locations/primary/{id}.png with a
    FLAT (non-grid) image. The provenance sidecar still records the sha256 of the
    ORIGINAL grid, so the lazy per-frame re-cut must NOT quarter the flat primary
    into garbage cells; the frame falls through to the existing degrade chain
    (here the bare primary, since no cells exist on disk) and the guard is
    recorded as 'location_primary_not_grid_provenance'."""
    import json

    from media.paths import location_grid_provenance_path

    report_dir = tmp_path / "continuity"
    monkeypatch.setenv("MORPHEUSWIRE_CONTINUITY_REPORT_DIR", str(report_dir))
    monkeypatch.delenv("MORPHEUSWIRE_DIRECTIONAL_STRICT", raising=False)
    project_dir = tmp_path / "proj"

    # The flat overwrite: a single-view photo where the 2x2 grid used to live.
    primary = project_dir / "locations" / "primary" / f"{_LOCATION_ID}.png"
    primary.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (64, 64), (120, 60, 60)).save(primary)

    # Sidecar from the ORIGINAL grid cut — its sha256 cannot match the flat image.
    sidecar = project_dir / location_grid_provenance_path(_LOCATION_ID)
    sidecar.parent.mkdir(parents=True, exist_ok=True)
    sidecar.write_text(
        json.dumps({"location_id": _LOCATION_ID, "grid_sha256": "0" * 64}),
        encoding="utf-8",
    )

    # Legacy/text facing path: a resolvable facing so the lazy re-cut WOULD fire
    # without the guard (CI-safe: no engine).
    graph = _build_graph("west")
    graph.frames["f_001"].scene_intent = None
    graph.frames["f_001"].camera_facing = "east"

    resolved = ReferenceImageCollector(graph, project_dir)._resolve_location("f_001")

    # NOT quartered: no cardinal cell was carved from the flat primary.
    variants_dir = project_dir / "locations" / "variants"
    assert not list(variants_dir.glob(f"{_LOCATION_ID}_*.png"))
    # Degrade chain: no cells on disk -> the primary/composite fail-safe.
    assert resolved == primary

    guards = [
        r for r in read_records(report_dir)
        if r.get("contact_point") == CP_CARDINAL_LOCATION
        and r.get("payload", {}).get("note") == "location_primary_not_grid_provenance"
    ]
    assert guards, "expected the provenance-guard contact record"
    assert guards[-1]["payload"]["location_id"] == _LOCATION_ID


def test_strict_mode_raises_on_primary_failsafe(tmp_path: Path, monkeypatch) -> None:
    """STRICT: no grid, no variants, no facing — the bare-primary fail-safe raises."""
    from pipeline.graph.reference_collector import DirectionalDegradeError

    monkeypatch.setenv("MORPHEUSWIRE_CONTINUITY_REPORT_DIR", str(tmp_path / "continuity"))
    monkeypatch.setenv("MORPHEUSWIRE_DIRECTIONAL_STRICT", "1")
    project_dir = tmp_path / "proj"
    project_dir.mkdir(parents=True, exist_ok=True)  # nothing on disk at all

    collector = ReferenceImageCollector(_build_degraded_graph(), project_dir)
    with pytest.raises(DirectionalDegradeError, match="fail-safe"):
        collector._resolve_location("f_001")
