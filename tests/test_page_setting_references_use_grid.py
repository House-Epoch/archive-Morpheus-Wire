"""Comic pages take the location tour GRID. Frames keep the specific view.

A page is drawn in one call from several panels, and those panels usually
face different rad_/orb_ slices. The environment reference is therefore the
2×3 tour plate — not one cell, and not the 16:9 establishing still.

Frames already pick the facing cell via _frame_reference_images. This file
locks the complementary page contract.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from PIL import Image

from pipeline.ensemble.media_runtime import EnsembleMediaRuntime


def _img(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (32, 18), (30, 60, 90)).save(path)
    return path


def _runtime(project_dir: Path) -> EnsembleMediaRuntime:
    runtime = EnsembleMediaRuntime.__new__(EnsembleMediaRuntime)
    runtime.project_dir = project_dir
    return runtime


def _graph_and_frames(
    *,
    sublocation_id: str = "subloc_room",
    location_id: str = "loc_pavilion",
    grid_ids: list[str] | None = None,
    parent_grid_ids: list[str] | None = None,
):
    sub = SimpleNamespace(
        location_id=sublocation_id,
        parent_location_id=location_id,
        spatial=SimpleNamespace(grid_artifact_ids=list(grid_ids or [])),
        uploaded_base_identity="",
    )
    parent = SimpleNamespace(
        location_id=location_id,
        parent_location_id="",
        spatial=SimpleNamespace(grid_artifact_ids=list(parent_grid_ids or [])),
        uploaded_base_identity=f"locations/primary/{location_id}.png",
    )
    frame = SimpleNamespace(
        frame_id="panel_001",
        sublocation_id=sublocation_id,
        location_id=location_id,
        bound_states=[],
        visible_entity_ids=[],
    )
    graph = SimpleNamespace(
        frames=[frame],
        sublocations=[sub],
        locations=[parent],
        props=[],
    )
    return graph, frame


def test_page_prefers_the_sublocation_tour_grid_over_the_still(tmp_path: Path) -> None:
    graph, _frame = _graph_and_frames(
        grid_ids=["locations/subloc_room_interior_grid.png"]
    )
    grid = _img(tmp_path / "locations" / "subloc_room_interior_grid.png")
    still = _img(tmp_path / "locations" / "primary" / "loc_pavilion.png")
    cell = _img(tmp_path / "locations" / "variants" / "subloc_room_rad_240.png")

    refs = _runtime(tmp_path)._page_setting_references(graph, ("panel_001",))

    assert grid in refs
    assert still not in refs
    assert cell not in refs


def test_page_sends_interior_and_exterior_grids_when_both_exist(tmp_path: Path) -> None:
    graph, _frame = _graph_and_frames(
        grid_ids=[
            "locations/subloc_room_interior_grid.png",
            "locations/subloc_room_exterior_grid.png",
            "locations/variants/subloc_room_rad_000.png",
        ]
    )
    interior = _img(tmp_path / "locations" / "subloc_room_interior_grid.png")
    exterior = _img(tmp_path / "locations" / "subloc_room_exterior_grid.png")
    cell = _img(tmp_path / "locations" / "variants" / "subloc_room_rad_000.png")
    still = _img(tmp_path / "locations" / "primary" / "loc_pavilion.png")

    refs = _runtime(tmp_path)._page_setting_references(graph, ("panel_001",))

    assert interior in refs
    assert exterior in refs
    assert cell not in refs
    assert still not in refs


def test_page_falls_back_to_parent_grid_when_subloc_has_none(tmp_path: Path) -> None:
    graph, _frame = _graph_and_frames(
        grid_ids=[],
        parent_grid_ids=["locations/loc_pavilion_grid.png"],
    )
    parent_grid = _img(tmp_path / "locations" / "loc_pavilion_grid.png")
    still = _img(tmp_path / "locations" / "primary" / "loc_pavilion.png")

    refs = _runtime(tmp_path)._page_setting_references(graph, ("panel_001",))

    assert parent_grid in refs
    assert still not in refs


def test_page_uses_the_still_only_when_no_grid_exists(tmp_path: Path) -> None:
    graph, _frame = _graph_and_frames(grid_ids=[], parent_grid_ids=[])
    still = _img(tmp_path / "locations" / "primary" / "loc_pavilion.png")

    refs = _runtime(tmp_path)._page_setting_references(graph, ("panel_001",))

    assert refs == [still]


def test_root_only_page_takes_the_location_tour(tmp_path: Path) -> None:
    """Wren-style comic: no sublocs, the root now owns a 2×3 tour."""
    parent = SimpleNamespace(
        location_id="loc_route",
        parent_location_id="",
        spatial=SimpleNamespace(grid_artifact_ids=["locations/loc_route_grid.png"]),
        uploaded_base_identity="locations/primary/loc_route.png",
    )
    frame = SimpleNamespace(
        frame_id="panel_001",
        sublocation_id="",
        location_id="loc_route",
        bound_states=[],
        visible_entity_ids=[],
    )
    graph = SimpleNamespace(
        frames=[frame],
        sublocations=[],
        locations=[parent],
        props=[],
    )
    grid = _img(tmp_path / "locations" / "loc_route_grid.png")
    still = _img(tmp_path / "locations" / "primary" / "loc_route.png")

    refs = _runtime(tmp_path)._page_setting_references(graph, ("panel_001",))

    assert grid in refs
    assert still not in refs


def test_page_still_ships_prop_state_images(tmp_path: Path) -> None:
    graph, frame = _graph_and_frames(
        grid_ids=["locations/subloc_room_grid.png"]
    )
    grid = _img(tmp_path / "locations" / "subloc_room_grid.png")
    prop = _img(tmp_path / "props" / "variants" / "prop_letter_open.png")
    frame.visible_entity_ids = ["prop_letter"]
    frame.bound_states = [
        SimpleNamespace(entity_id="prop_letter", state_id="open")
    ]
    graph.props = [SimpleNamespace(prop_id="prop_letter")]

    refs = _runtime(tmp_path)._page_setting_references(graph, ("panel_001",))

    assert refs == [grid, prop]
