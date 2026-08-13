"""Sublocation degree views replace compass six-dir, and missing sockets recover.

Story Atom authors a room as rad_000…rad_300 (or orb_*). Hydrate used to skip
``subloc_`` entirely, spend never priced them, and the renderer invented
northwest/south cells instead. A socket with no plate must regenerate.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from pipeline.media.items import expected_items
from pipeline.storyatom.entity_hydrate import hydrate_entities_from_storyatom
from pipeline.storyatom.graph_handle import StoryAtomGraph
from pipeline.storyatom.location_degree_views import (
    cells_from_camera_views,
    degree_cell_prompt_clause,
    degree_cells,
    location_tour_grid_jobs,
    primary_degree_family,
)
from pipeline.handlers.location_grid import extract_equal_2x3_location_variants


def _sa_project(tmp_path: Path, nodes: list[dict]) -> Path:
    project = tmp_path / "orchid"
    graph_dir = project / "story_atom" / "sw" / "graph"
    graph_dir.mkdir(parents=True, exist_ok=True)
    (graph_dir / "project_graph.json").write_text(
        json.dumps({"schema": "storyatom.graph/v1.5", "nodes": nodes}),
        encoding="utf-8",
    )
    return project


def _place_nodes() -> list[dict]:
    return [
        {
            "cid": "loc_residence",
            "fields": {"name": "Commander residence", "description": "walled compound"},
        },
        {
            "cid": "subloc_first_courtyard",
            "fields": {
                "name": "first courtyard",
                "description": "flagstones and a dry fountain",
                "has_interior": True,
                "has_exterior": False,
                "radial": {
                    "000": "the gate you came through",
                    "060": "the east walk and lanterns",
                    "120": "the kitchen screen",
                    "180": "the inner hall doors",
                    "240": "the west colonnade",
                    "300": "the well and shade tree",
                },
                "edges": [{"to": "loc_residence", "type": "belongs_to"}],
            },
        },
        {"cid": "cast_mei", "fields": {"name": "Mei"}},
    ]


def test_hydrate_puts_sublocations_and_degree_views_on_the_graph(tmp_path: Path) -> None:
    project = _sa_project(tmp_path, _place_nodes())
    graph = SimpleNamespace(cast=[], ages=[], locations=[], sublocations=[], props=[])

    added = hydrate_entities_from_storyatom(graph, project)

    assert added["locations"] == 1
    assert added["sublocations"] == 1
    sub = graph.sublocations[0]
    assert sub.location_id == "subloc_first_courtyard"
    assert sub.parent_location_id == "loc_residence"
    assert sub.space_kind == "interior"
    view_ids = [view.view_id for view in sub.camera_views]
    assert view_ids[:6] == [
        "rad_000",
        "rad_060",
        "rad_120",
        "rad_180",
        "rad_240",
        "rad_300",
    ]
    assert "northwest" not in view_ids
    assert any("gate you came through" in view.label for view in sub.camera_views)


def test_spend_prices_sublocations(tmp_path: Path) -> None:
    sa = StoryAtomGraph.open(_sa_project(tmp_path, _place_nodes()))
    items = expected_items(sa, "references")
    assert "location:loc_residence" in items
    assert "location:subloc_first_courtyard" in items


def test_primary_family_prefers_radial_for_interior() -> None:
    row = {
        "has_interior": True,
        "has_exterior": False,
        "radial": {"000": "gate"},
        "orbital": {"000": "roof"},
    }
    assert primary_degree_family(row) == "radial"
    assert degree_cells(row)[0][0] == "rad_000"


def test_degree_prompt_names_slices_not_compass() -> None:
    clause = degree_cell_prompt_clause(
        [("rad_000", "the gate"), ("rad_060", "the lanterns")]
    )
    assert "radial 000°" in clause
    assert "the gate" in clause
    assert "northwest" not in clause


def test_extract_2x3_can_cut_degree_keys(tmp_path: Path) -> None:
    from PIL import Image

    grid = tmp_path / "locations" / "subloc_x_grid.png"
    grid.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (2100, 900), (20, 20, 20)).save(grid)
    cells = extract_equal_2x3_location_variants(
        grid,
        "subloc_x",
        cell_keys=["rad_000", "rad_060", "rad_120", "rad_180", "rad_240", "rad_300"],
    )
    assert set(cells) == {
        "rad_000",
        "rad_060",
        "rad_120",
        "rad_180",
        "rad_240",
        "rad_300",
    }
    assert "northwest" not in cells


def test_missing_reference_ids_see_a_socket_without_a_plate(tmp_path: Path) -> None:
    from pipeline.ensemble.media_runtime import EnsembleMediaRuntime

    project = _sa_project(tmp_path, _place_nodes())
    graph = SimpleNamespace(cast=[], ages=[], locations=[], sublocations=[], props=[])
    hydrate_entities_from_storyatom(graph, project)
    runtime = object.__new__(EnsembleMediaRuntime)
    runtime.project_dir = project
    runtime._graph = lambda: graph  # type: ignore[method-assign]
    missing = runtime._missing_reference_ids(graph)
    assert "loc_residence" in missing
    assert "subloc_first_courtyard" in missing
    assert "cast_mei" in missing

    (project / "locations" / "primary").mkdir(parents=True, exist_ok=True)
    (project / "locations" / "primary" / "loc_residence.png").write_bytes(b"plate")
    missing_after = runtime._missing_reference_ids(graph)
    assert "loc_residence" not in missing_after
    assert "subloc_first_courtyard" in missing_after


def test_cells_from_hydrated_views_keep_bearing_order(tmp_path: Path) -> None:
    project = _sa_project(tmp_path, _place_nodes())
    graph = SimpleNamespace(cast=[], ages=[], locations=[], sublocations=[], props=[])
    hydrate_entities_from_storyatom(graph, project)
    cells = cells_from_camera_views(graph.sublocations[0])
    assert [key for key, _ in cells] == [
        "rad_000",
        "rad_060",
        "rad_120",
        "rad_180",
        "rad_240",
        "rad_300",
    ]


def test_tour_jobs_draw_interior_and_exterior_when_both_wraps_exist() -> None:
    location = SimpleNamespace(
        space_kind="interior",
        camera_views=[
            SimpleNamespace(view_id="rad_000"),
            SimpleNamespace(view_id="orb_180"),
        ],
    )
    assert location_tour_grid_jobs(location, is_sublocation=True) == [
        ("interior", "interior"),
        ("exterior", "exterior"),
    ]


def test_root_without_degree_bags_still_gets_a_tour_job() -> None:
    location = SimpleNamespace(space_kind="", camera_views=[])
    assert location_tour_grid_jobs(location, is_sublocation=False) == [
        ("", "spatial_tour_2x3")
    ]
