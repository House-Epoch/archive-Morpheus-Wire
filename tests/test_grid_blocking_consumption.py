"""STEP 4 — Frame consumption: grid + cardinal-variant + blocking calculator.

Covers the three consumption-side guarantees added in step 4:

(i)   A floorplan-bearing location, run through the Phase-4 directional step
      (``_build_directional_location_variants``), produces the four tagged
      cardinal variant PNGs ``locations/variants/{loc}_{north|east|west|south}.png``.
      Skipped when the Node directional engine is unavailable; the wiring is
      still asserted to be reachable at unit level regardless.
(ii)  ``ReferenceImageCollector.get_flat_reference_list`` no longer includes the
      previous frame and prefers the tagged cardinal variant
      ``locations/variants/{loc}_{facing}.png`` when present.
(iii) Image + video prompt assembly, with an identity registry on disk, contains
      the blocking color-key legend string.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from PIL import Image

# G-C4: BeatNode registry as frame parent (v1 beat-as-scene).
pytestmark = pytest.mark.ontology_v1

from pipeline.graph.reference_collector import ReferenceImageCollector
from pipeline.graph.schema import (
    BeatNode,
    CastNode,
    FrameNode,
    LocationNode,
    NarrativeGraph,
    ProjectNode,
    PropNode,
    Provenance,
    SubLocationNode,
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

_LOCATION_ID = "loc_studio"
_FRAME_ID = "f_001"
_PREV_FRAME_ID = "f_000"


def _engine_available() -> bool:
    try:
        from pipeline.directional import DirectionalProvider

        DirectionalProvider().ping()
        return True
    except Exception:  # noqa: BLE001
        return False


def _floorplan() -> Floorplan:
    return Floorplan(
        grid_width=8.0,
        grid_depth=8.0,
        walls=[
            FloorplanWall(side="north", desc="a window wall"),
            FloorplanWall(side="south", desc="the entry doors"),
            FloorplanWall(side="east", desc="bookshelves"),
            FloorplanWall(side="west", desc="a fireplace"),
        ],
        objects=[
            FloorplanObject(object_id="prop_desk", name="desk", desc="a wooden desk", x=0.0, z=0.0, landmark=True),
        ],
    )


def _scene_intent(facing: str = "north") -> FrameSceneIntent:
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


def _build_graph(*, with_scene_intent: bool = True, camera_facing: str = "north") -> NarrativeGraph:
    prov = Provenance(source_prose_chunk="step4 chunk", generated_by="test")
    return NarrativeGraph(
        project=ProjectNode(project_id="step4", title="Step 4 Consumption"),
        beats={"beat_1": BeatNode(beat_id="beat_1", provenance=prov)},
        cast={"cast_a": CastNode(cast_id="cast_a", name="Mei", provenance=prov)},
        props={"prop_desk": PropNode(prop_id="prop_desk", name="Desk", provenance=prov)},
        locations={
            _LOCATION_ID: LocationNode(
                location_id=_LOCATION_ID,
                name="Studio",
                floorplan=_floorplan(),
                provenance=prov,
            )
        },
        frames={
            _PREV_FRAME_ID: FrameNode(
                frame_id=_PREV_FRAME_ID,
                scene_id="beat_1",
                parent_beat_id="beat_1",
                sequence_index=0,
                location_id=_LOCATION_ID,
                provenance=prov,
            ),
            _FRAME_ID: FrameNode(
                frame_id=_FRAME_ID,
                scene_id="beat_1",
                parent_beat_id="beat_1",
                sequence_index=1,
                location_id=_LOCATION_ID,
                camera_facing=camera_facing,
                scene_intent=_scene_intent(camera_facing) if with_scene_intent else None,
                cast_visible=[FrameCastVisible(cast_id="cast_a")],
                cast_ids=["cast_a"],
                shot_description="Mei stands at the desk by the window.",
                provenance=prov,
            ),
        },
        frame_order=[_PREV_FRAME_ID, _FRAME_ID],
    )


def _write_tagged_variants(project_dir: Path, color: tuple[int, int, int] = (40, 120, 200)) -> None:
    variants = project_dir / "locations" / "variants"
    variants.mkdir(parents=True, exist_ok=True)
    for facing in ("north", "east", "west", "south"):
        Image.new("RGB", (32, 32), color).save(variants / f"{_LOCATION_ID}_{facing}.png")


def _write_grid_primary(project_dir: Path, location_id: str = _LOCATION_ID) -> Path:
    """Write a synthetic photographic 2x2 directional grid composite as the primary.

    Mirrors what the location-grid handler publishes to locations/primary/{id}.png:
    a single image whose four quadrants are NORTH/EAST over WEST/SOUTH. The Phase-4
    step now cuts the cardinal variants from THIS, not a schematic engine render.
    """
    primary_dir = project_dir / "locations" / "primary"
    primary_dir.mkdir(parents=True, exist_ok=True)
    grid = Image.new("RGB", (512, 512), (0, 0, 0))
    blocks = {
        (0, 0): (200, 40, 40),
        (256, 0): (40, 200, 40),
        (0, 256): (40, 40, 200),
        (256, 256): (200, 200, 40),
    }
    for (x, y), color in blocks.items():
        grid.paste(Image.new("RGB", (256, 256), color), (x, y))
    abs_path = primary_dir / f"{location_id}.png"
    grid.save(abs_path)
    return abs_path


def _write_prev_frame(project_dir: Path) -> Path:
    from media.paths import frame_image_path

    rel = Path(frame_image_path(_PREV_FRAME_ID))
    abs_path = project_dir / rel
    abs_path.parent.mkdir(parents=True, exist_ok=True)
    # > 1000 bytes so the legacy ladder would have considered it usable.
    Image.new("RGB", (64, 64), (10, 10, 10)).save(abs_path)
    with abs_path.open("ab") as fh:
        fh.write(b"\0" * 2048)
    return abs_path


# ── (i) Phase-4 directional step produces the cardinal variants ─────────────────


def test_phase4_directional_step_is_reachable() -> None:
    """Unit-level: the Phase-4 wiring exists and is importable/callable."""
    from pipeline.phases.phase_4_references import _build_directional_location_variants
    from pipeline.handlers.location_grid import (
        extract_directional_location_variants,
        render_rough_floorplan_grid,
    )

    assert callable(_build_directional_location_variants)
    assert callable(render_rough_floorplan_grid)
    assert callable(extract_directional_location_variants)


def test_phase4_step_builds_four_cardinal_variants(tmp_path: Path) -> None:
    """The Phase-4 step splits the PHOTOGRAPHIC grid primary into four cardinals.

    Engine-independent: it cuts ``locations/primary/{id}.png`` (the grid composite
    the location-grid handler publishes), so the per-frame pointer resolves a real
    directional view of the place rather than a schematic crop.
    """
    from pipeline.graph.store import GraphStore
    from pipeline.phases.phase_4_references import _build_directional_location_variants

    project_dir = tmp_path / "proj"
    project_dir.mkdir(parents=True, exist_ok=True)

    graph = _build_graph()
    GraphStore(str(project_dir)).save(graph)
    _write_grid_primary(project_dir)

    produced = _build_directional_location_variants(project_dir)

    assert _LOCATION_ID in produced, "grid-primary location should produce cardinal variants"
    variants_dir = project_dir / "locations" / "variants"
    for facing in ("north", "east", "west", "south"):
        variant = variants_dir / f"{_LOCATION_ID}_{facing}.png"
        assert variant.exists(), f"missing cardinal variant {variant.name}"


def test_phase4_step_builds_variants_for_sublocations(tmp_path: Path) -> None:
    """Sub-locations are FIRST-CLASS: the Phase-4 step enumerates
    ``graph.sublocations`` alongside ``graph.locations``, so a sub-location whose
    own grid primary exists on disk yields ``locations/variants/{sub_id}_{facing}.png``.
    """
    from pipeline.graph.store import GraphStore
    from pipeline.phases.phase_4_references import _build_directional_location_variants

    project_dir = tmp_path / "proj"
    project_dir.mkdir(parents=True, exist_ok=True)

    sub_id = "loc_studio_loft"
    graph = _build_graph()
    graph.sublocations[sub_id] = SubLocationNode(
        location_id=sub_id,
        parent_location_id=_LOCATION_ID,
        name="Loft",
        description="a mezzanine above the studio floor",
        position_x=0.5,
        position_z=0.0,
    )
    GraphStore(str(project_dir)).save(graph)

    # Both the root AND the sub-location have their own 2x2 grid primary on disk.
    _write_grid_primary(project_dir, location_id=_LOCATION_ID)
    _write_grid_primary(project_dir, location_id=sub_id)

    produced = _build_directional_location_variants(project_dir)

    # The sub-location is enumerated and cut just like a root location.
    assert sub_id in produced, "sub-location with a grid primary must produce cardinals"
    assert _LOCATION_ID in produced
    variants_dir = project_dir / "locations" / "variants"
    for facing in ("north", "east", "west", "south"):
        sub_variant = variants_dir / f"{sub_id}_{facing}.png"
        assert sub_variant.exists(), f"missing sub-location cardinal variant {sub_variant.name}"


def test_phase4_step_skips_location_without_grid_primary(tmp_path: Path) -> None:
    """Fail-safe: a location with no 2x2 grid primary yields no variants."""
    from pipeline.graph.store import GraphStore
    from pipeline.phases.phase_4_references import _build_directional_location_variants

    project_dir = tmp_path / "proj"
    project_dir.mkdir(parents=True, exist_ok=True)

    graph = _build_graph()
    GraphStore(str(project_dir)).save(graph)
    # No locations/primary/{loc}.png on disk -> nothing to cut.

    produced = _build_directional_location_variants(project_dir)
    assert produced == {}
    assert not (project_dir / "locations" / "variants").exists()


# ── (ii) get_flat_reference_list drops previous_frame, prefers cardinal variant ──


def test_flat_reference_list_drops_previous_frame(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_CONTINUITY_REPORT_DIR", str(tmp_path / "continuity"))
    project_dir = tmp_path / "proj"
    project_dir.mkdir(parents=True, exist_ok=True)
    _write_tagged_variants(project_dir)
    prev_path = _write_prev_frame(project_dir)

    # Legacy-path graph (no scene_intent) so camera_facing is the text state and
    # no calculator render is attempted — isolates the previous-frame assertion.
    graph = _build_graph(with_scene_intent=False, camera_facing="east")
    collector = ReferenceImageCollector(graph, project_dir)

    flat = collector.get_flat_reference_list(_FRAME_ID)

    # previous frame must NOT appear in the flat list any longer.
    assert prev_path not in flat
    assert all(p.name != prev_path.name for p in flat)

    # the cardinal variant for the resolved facing IS present and preferred.
    expected_variant = project_dir / "locations" / "variants" / f"{_LOCATION_ID}_east.png"
    assert expected_variant in flat


@pytest.mark.skipif(not _engine_available(), reason="Node directional engine unavailable")
def test_flat_reference_list_includes_calculator_renders(tmp_path: Path, monkeypatch) -> None:
    # The calculator-render mechanism is opt-in now (MORPHEUSWIRE_FRAME_BLOCKING_
    # REFERENCE defaults OFF — background_visual_description + the location
    # reference carry the background by default). Enable it explicitly here to
    # exercise the attachment mechanism itself.
    monkeypatch.setenv("MORPHEUSWIRE_FRAME_BLOCKING_REFERENCE", "1")
    monkeypatch.setenv("MORPHEUSWIRE_CONTINUITY_REPORT_DIR", str(tmp_path / "continuity"))
    project_dir = tmp_path / "proj"
    project_dir.mkdir(parents=True, exist_ok=True)
    _write_tagged_variants(project_dir)
    _write_prev_frame(project_dir)

    graph = _build_graph(with_scene_intent=True, camera_facing="north")
    collector = ReferenceImageCollector(graph, project_dir)

    flat = collector.get_flat_reference_list(_FRAME_ID)
    names = {p.name for p in flat}

    # ONLY the camera-POV calculator render is attached as a frame reference. The
    # engine top-down schematic is intentionally DROPPED from frame references
    # (render_frame_blocking still writes _topdown.png to disk for observability,
    # but it must never reach the image model).
    assert f"{_FRAME_ID}_cam.png" in names
    assert f"{_FRAME_ID}_topdown.png" not in names
    assert all("_topdown.png" not in p.name for p in flat)
    # and still no previous-frame reference.
    assert all("f_000" not in p.name for p in flat)


# ── (iii) prompt assembly with a registry contains the color key ─────────────────


def _write_identity_registry(project_dir: Path) -> None:
    from pipeline.manifest_language import _persist_scene_identity_sidecar
    from pipeline.graph.color_index import build_identity_registry

    registry = build_identity_registry(
        cast_ids=["cast_a"],
        prop_ids=["prop_desk"],
        names={"cast_a": "Mei", "prop_desk": "Desk"},
    )
    _persist_scene_identity_sidecar(project_dir, registry)


def test_image_prompt_contains_color_key(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_CONTINUITY_REPORT_DIR", str(tmp_path / "continuity"))
    from pipeline.graph.prompt_assembler import assemble_image_prompt

    project_dir = tmp_path / "proj"
    project_dir.mkdir(parents=True, exist_ok=True)
    _write_identity_registry(project_dir)

    graph = _build_graph(with_scene_intent=True, camera_facing="north")
    prompt = assemble_image_prompt(graph, _FRAME_ID, project_dir=project_dir)

    text = str(prompt.get("prompt") or "")
    assert "Blocking color key" in text
    assert "Mei = blue" in text


def test_video_prompt_contains_color_key(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_CONTINUITY_REPORT_DIR", str(tmp_path / "continuity"))
    from pipeline.graph.prompt_assembler import assemble_video_prompt

    project_dir = tmp_path / "proj"
    project_dir.mkdir(parents=True, exist_ok=True)
    _write_identity_registry(project_dir)

    graph = _build_graph(with_scene_intent=True, camera_facing="north")
    prompt = assemble_video_prompt(graph, _FRAME_ID, project_dir=project_dir)

    text = str(prompt.get("prompt") or "")
    assert "Blocking color key" in text
    assert "Mei = blue" in text


def test_image_prompt_no_color_key_without_registry(tmp_path: Path, monkeypatch) -> None:
    """Fail-safe: no scene_identity sidecar -> legacy prompt, no color-key section."""
    monkeypatch.setenv("MORPHEUSWIRE_CONTINUITY_REPORT_DIR", str(tmp_path / "continuity"))
    from pipeline.graph.prompt_assembler import assemble_image_prompt

    project_dir = tmp_path / "proj"
    project_dir.mkdir(parents=True, exist_ok=True)

    graph = _build_graph(with_scene_intent=True, camera_facing="north")
    prompt = assemble_image_prompt(graph, _FRAME_ID, project_dir=project_dir)

    assert "Blocking color key" not in str(prompt.get("prompt") or "")
