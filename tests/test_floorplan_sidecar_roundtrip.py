"""Round-trip: skeleton-JSON floorplan -> room_intent.json sidecar -> LocationNode.floorplan.

Verifies STEP 1(b): the structured room-intent floorplan is carried as JSON (NOT
through the text manifest DSL, which drops coords), persisted to a per-location
sidecar at marker-emit time, and re-attached onto the canonical LocationNode by
the phase-3 graph builder path. Additive + fail-safe: no sidecar -> floorplan None.
"""

from __future__ import annotations

import json

from pipeline import manifest_language as ml
from pipeline.graph.parser.core import _attach_location_floorplans
from pipeline.graph.schema import LocationNode
from pipeline.graph.schema_support import Floorplan


def _skeleton_with_floorplan() -> dict:
    return {
        "world": {"era": "modern", "description": "a quiet flat"},
        "cast": [{"id": "cast_mei", "summary": "the resident"}],
        "locations": [
            {
                "id": "loc_kitchen",
                "name": "Kitchen",
                "summary": "a small galley kitchen",
                "floorplan": {
                    "grid_width": 6,
                    "grid_depth": 5,
                    "walls": [
                        {"side": "north", "desc": "window over the sink", "openings": ["window"]},
                        {"side": "south", "desc": "doorway to the hall", "openings": ["door"]},
                        {"side": "east", "desc": "tall pantry", "openings": []},
                        {"side": "west", "desc": "range and hood", "openings": []},
                    ],
                    "objects": [
                        {"object_id": "obj_table", "desc": "round table", "x": 0.0, "z": 0.0, "landmark": True},
                        {"object_id": "obj_sink", "desc": "steel sink", "x": 0.0, "z": 0.8, "landmark": False},
                    ],
                },
            },
            # A location with NO floorplan must stay absent from the sidecar.
            {"id": "loc_hall", "name": "Hall", "summary": "a connecting hallway"},
        ],
        "beats": [{"id": "beat_001", "title": "morning"}],
    }


def test_floorplan_sidecar_written_and_reattaches(tmp_path):
    project_dir = tmp_path
    (project_dir / "creative_output").mkdir(parents=True, exist_ok=True)

    # 1) Marker emission persists the floorplan to the JSON sidecar (not the DSL).
    marker = ml.manifest_skeleton_json_to_marker(_skeleton_with_floorplan(), project_dir=project_dir)
    sidecar_path = project_dir / ml.ROOM_INTENT_SIDECAR_REL
    assert sidecar_path.exists(), "room_intent.json sidecar should be written"

    raw = json.loads(sidecar_path.read_text(encoding="utf-8"))
    assert set(raw.keys()) == {"loc_kitchen"}, "only locations with a floorplan are persisted"
    assert raw["loc_kitchen"]["grid_width"] == 6
    assert raw["loc_kitchen"]["objects"][0]["x"] == 0.0

    # The structured coords must NOT have leaked into the text manifest DSL.
    assert "object_id" not in marker
    assert "grid_width" not in marker
    assert "loc_kitchen" in marker  # the location itself still emits to the manifest

    # 2) The phase-3 attach hydrates Floorplan onto the matching root LocationNode.
    nodes = [
        LocationNode(location_id="loc_kitchen", name="Kitchen"),
        LocationNode(location_id="loc_hall", name="Hall"),
    ]
    warnings: list[str] = []
    _attach_location_floorplans(project_dir, nodes, warnings)

    kitchen = nodes[0]
    assert isinstance(kitchen.floorplan, Floorplan)
    assert kitchen.floorplan.grid_width == 6
    assert kitchen.floorplan.grid_depth == 5
    assert [w.side for w in kitchen.floorplan.walls] == ["north", "south", "east", "west"]
    # Openings are now typed FloorplanOpening objects; a bare "window" string
    # coerces to type=window (inferred from the keyword), desc carrying the prose.
    opening = kitchen.floorplan.walls[0].openings[0]
    assert opening.type == "window"
    assert opening.desc == "window"
    assert opening.offset == 0.0
    assert kitchen.floorplan.objects[0].object_id == "obj_table"
    assert kitchen.floorplan.objects[0].landmark is True

    # The floorplan-less location stays on the legacy path (floorplan None).
    assert nodes[1].floorplan is None
    assert warnings == []


def test_missing_sidecar_leaves_floorplan_none(tmp_path):
    """Fail-safe: no sidecar file -> attach is a no-op, floorplan stays None."""
    nodes = [LocationNode(location_id="loc_kitchen", name="Kitchen")]
    warnings: list[str] = []
    _attach_location_floorplans(tmp_path, nodes, warnings)
    assert nodes[0].floorplan is None
    assert warnings == []


def test_no_floorplan_authored_writes_no_sidecar(tmp_path):
    """No floorplan in any location -> no sidecar file is written."""
    project_dir = tmp_path
    (project_dir / "creative_output").mkdir(parents=True, exist_ok=True)
    data = {
        "locations": [{"id": "loc_hall", "name": "Hall", "summary": "hall"}],
        "beats": [{"id": "beat_001", "title": "x"}],
    }
    ml.manifest_skeleton_json_to_marker(data, project_dir=project_dir)
    assert not (project_dir / ml.ROOM_INTENT_SIDECAR_REL).exists()
