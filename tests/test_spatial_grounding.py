from __future__ import annotations

from pipeline.graph.directional_bridge import spatial_grounding_lines
from pipeline.graph.scene_construction import cold_place_items


def _solve_fixture() -> dict:
    return {
        "entities": [
            {"id": "cast_mei", "kind": "cast", "off_screen": False,
             "distance_m": 13.2, "apparent_height_frac": 0.14,
             "elevation_m": 7.0, "vertical_screen": "high"},
            {"id": "cast_lin", "kind": "cast", "off_screen": False,
             "distance_m": 3.1, "apparent_height_frac": 0.66,
             "elevation_m": 0.0, "vertical_screen": "level"},
        ],
        "spatial_pairs": [
            {"a": "cast_mei", "b": "cast_lin", "distance_m": 14.5,
             "lateral_m": 12.7, "vertical_m": 7.0, "higher": "cast_mei"},
        ],
    }


def test_grounding_lines_express_distance_scale_and_levels() -> None:
    lines = spatial_grounding_lines(_solve_fixture())
    text = "\n".join(lines)
    assert "solver-measured" in text
    assert "cast_mei: 13.2m from camera" in text
    assert "SMALL in frame" in text and "~14% of frame height" in text
    assert "7.0m above this location's floor level" in text
    assert "high in frame" in text
    assert "cast_lin: 3.1m from camera" in text and "LARGE in frame" in text
    assert "7m of VERTICAL separation" in text
    assert "cast_mei is far ABOVE cast_lin" in text
    assert "NEVER render them at the same height" in text


def test_grounding_lines_flat_scene_distance_only() -> None:
    solve = _solve_fixture()
    for e in solve["entities"]:
        e["elevation_m"] = 0.0
        e["vertical_screen"] = "level"
    solve["spatial_pairs"][0].update({"vertical_m": 0.0, "distance_m": 6.0, "higher": ""})
    text = "\n".join(spatial_grounding_lines(solve))
    assert "VERTICAL separation" not in text
    assert "6m apart" in text and "do NOT render them adjacent" in text


def test_grounding_lines_empty_solve() -> None:
    assert spatial_grounding_lines(None) == []
    assert spatial_grounding_lines({}) == []


def test_cold_place_items_carries_elevation_and_camera_level() -> None:
    skeleton = {
        "id": "f_001",
        "cast_ids": ["cast_mei", "cast_lin"],
        "cast_placements": [
            {"entity_id": "cast_mei", "x": -0.3, "z": 0.2, "elevation_m": 7.0},
            {"entity_id": "cast_lin", "x": 0.3, "z": -0.2},
        ],
    }
    intent = cold_place_items(skeleton, None, [], {})
    by_id = {p["entity_id"]: p for p in intent["placements"]}
    assert by_id["cast_mei"]["elevation_m"] == 7.0
    assert by_id["cast_lin"]["elevation_m"] == 0.0
    cam = intent["camera"]
    if cam.get("mode") == "focus" and cam.get("on") == "cast_mei":
        assert cam.get("elevation_m") == 7.0


def test_live_engine_solve_emits_spatial_metrics() -> None:
    from pipeline.directional.engine import DirectionalProvider

    env = {"id": "lane", "grid": {"width": 16, "depth": 16}, "walls": [], "structures": []}
    cast = [
        {"id": "cast_mei", "kind": "cast", "pos": {"x": 0, "z": -3}, "elevation": 7,
         "facing": "cast_lin"},
        {"id": "cast_lin", "kind": "cast", "pos": {"x": 0, "z": 3}, "facing": "cast_mei"},
    ]
    solve = DirectionalProvider().solve_frame(
        env, cast, {"mode": "global", "pos": {"x": 0, "z": 7}, "facing": "north"}
    )
    mei = next(e for e in solve["entities"] if e["id"] == "cast_mei")
    assert mei["base_y"] == 7
    assert mei["vertical_screen"] == "high"
    pair = solve["spatial_pairs"][0]
    assert pair["vertical_m"] == 7
    assert pair["higher"] == "cast_mei"
    lines = spatial_grounding_lines(solve)
    assert any("VERTICAL separation" in line for line in lines)
