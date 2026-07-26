"""Clips condition on the beat's SUBLOCATION TOUR GRID.

Spec clip_handler input images: "cast, sublocation grid, and props".

_refs read graph.locations only -- never graph.sublocations -- and then extended
with individual camera_view cell crops instead of the grid plate. Once main
locations stopped rendering a redundant grid of their own (northstar
location_reference_handler: a root's deliverable is its base plate), roots carry
no camera_views, so the clip lane shipped NO location reference at all.
"""

from __future__ import annotations

from pipeline.ensemble.media_plan import _beat_location_refs


class _Spatial:
    def __init__(self, grids):
        self.grid_artifact_ids = list(grids)


class _Node:
    def __init__(self, location_id, grids=(), parent="", identity=""):
        self.location_id = location_id
        self.parent_location_id = parent
        self.spatial = _Spatial(grids)
        self.uploaded_base_identity = identity


class _Beat:
    def __init__(self, location_id="", sublocation_id=""):
        self.location_id = location_id
        self.sublocation_id = sublocation_id


class _Graph:
    def __init__(self, locations, sublocations):
        self.locations = list(locations)
        self.sublocations = list(sublocations)


def _graph():
    return _Graph(
        locations=[
            _Node("loc_001", identity="locations/primary/loc_001.png"),
        ],
        sublocations=[
            _Node("subloc_001a", grids=["locations/subloc_001a_grid.png"], parent="loc_001"),
            _Node("subloc_001b", grids=["locations/subloc_001b_grid.png"], parent="loc_001"),
        ],
    )


def test_uses_the_pinned_sublocation_grid() -> None:
    refs = _beat_location_refs(_graph(), _Beat("loc_001", "subloc_001b"))
    assert refs == ["locations/subloc_001b_grid.png"]


def test_falls_back_to_a_child_grid_when_the_beat_pins_only_the_main_location() -> None:
    refs = _beat_location_refs(_graph(), _Beat("loc_001", ""))
    assert refs == ["locations/subloc_001a_grid.png"]


def test_falls_back_to_the_root_base_plate_when_no_sublocation_exists() -> None:
    graph = _Graph(
        locations=[_Node("loc_001", identity="locations/primary/loc_001.png")],
        sublocations=[],
    )
    refs = _beat_location_refs(graph, _Beat("loc_001", ""))
    assert refs == ["locations/primary/loc_001.png"]


def test_never_returns_individual_cell_crops() -> None:
    """The grid is the coherent multi-angle reference; single cells lose it."""
    refs = _beat_location_refs(_graph(), _Beat("loc_001", "subloc_001a"))
    assert all("locations/variants/" not in ref for ref in refs)
    assert all(ref.endswith("_grid.png") for ref in refs)


def test_unknown_location_yields_no_refs_rather_than_raising() -> None:
    assert _beat_location_refs(_graph(), _Beat("loc_missing", "")) == []
