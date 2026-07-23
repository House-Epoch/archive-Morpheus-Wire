from __future__ import annotations

from types import SimpleNamespace
import subprocess

from pipeline.graph.directional_bridge import spatial_grounding_lines
from pipeline.graph.scene_construction import cold_place_items
from pipeline.graph.schema_support import (
    CameraIntent,
    EntityPlacement,
    Floorplan,
    FloorplanObject,
    FrameSceneIntent,
)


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


def test_packaged_media3d_grounding_does_not_require_external_mapcog(
    tmp_path, monkeypatch
) -> None:
    from pipeline.spatial.act_frame import load_act_frame, validate_act_frame_lineage
    from pipeline.spatial.grounding_pipeline import run_native_grounding

    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *_a, **_k: (_ for _ in ()).throw(
            AssertionError("native grounding must not launch a subprocess")
        ),
    )
    frame = SimpleNamespace(
        frame_id="f_001",
        scene_id="scene_001",
        parent_beat_id="beat_001",
        location_id="loc_lab",
        camera_facing="north",
        camera_setup="wide eye-level",
        shot_description="wide eye-level room view",
        lighting="soft daylight",
        background_visual_description="simple test room",
        cast_visible=[],
        prop_visible=[],
        spatial_grounding=[],
        act_frame=None,
        scene_intent=FrameSceneIntent(
            placements=[
                EntityPlacement(
                    entity_id="cast_ada",
                    x=0.45,
                    z=-0.35,
                    facing="west",
                ),
                EntityPlacement(
                    entity_id="prop_console",
                    x=-0.3,
                    z=0.4,
                    shape="low_box",
                    size="medium",
                ),
            ],
            camera=CameraIntent(
                mode="global",
                x=0.7,
                z=-0.6,
                facing="west",
            ),
        ),
    )
    floorplan = Floorplan(
        grid_width=10.0,
        grid_depth=9.0,
        objects=[
            FloorplanObject(
                object_id="console",
                desc="central control console",
                x=-0.2,
                z=0.3,
                shape="low_box",
                size="medium",
                landmark=True,
            )
        ],
    )
    location = SimpleNamespace(
        location_id="loc_lab",
        name="Lab",
        description="A compact rectangular test lab.",
        size="8m x 8m",
        structures="table, door, window",
        floorplan=floorplan,
        spatial_construct=None,
    )
    graph = SimpleNamespace(
        frames={"f_001": frame},
        frame_order=["f_001"],
        locations={"loc_lab": location},
        sublocations={},
        spatial_world=None,
    )

    result = run_native_grounding(tmp_path, graph=graph, save_graph=False)

    assert result["health"]["ok"] is True
    assert result["health"]["backend"] == "native3d"
    assert result["health"]["in_process"] is True
    assert result["written"] == 1
    assert (tmp_path / "frames/grounding/f_001_cam.png").is_file()
    assert (tmp_path / "frames/grounding/f_001_review.png").is_file()
    assert (tmp_path / "frames/grounding/f_001_plan.png").is_file()
    assert (
        (tmp_path / "frames/grounding/f_001_cam.png").read_bytes()
        != (tmp_path / "frames/grounding/f_001_review.png").read_bytes()
    )
    assert result["frames"][0]["ok"] is True
    assert frame.camera_facing == "west"
    assert frame.act_frame is not None
    assert frame.spatial_grounding

    payload = load_act_frame(tmp_path, ref=frame.act_frame, frame_id="f_001")
    assert payload is not None
    assert validate_act_frame_lineage(tmp_path, payload, ref=frame.act_frame) == []
    assert payload.camera["authored_intent"]["x"] == 0.7
    assert payload.camera["authored_intent"]["facing"] == "west"
    assert payload.camera["eye"]["x"] != 0.0
    by_id = {
        item["entity_id"]: item
        for item in payload.cast_placement + payload.prop_placement
    }
    assert by_id["cast_ada"]["position"]["x"] != 0.0
    assert by_id["prop_console"]["position"]["z"] != 0.0


def test_native_grounding_refuses_to_infer_missing_floorplan(tmp_path) -> None:
    from pipeline.spatial.grounding_pipeline import run_native_grounding

    frame = SimpleNamespace(
        frame_id="f_missing",
        scene_id="scene_001",
        parent_beat_id="beat_001",
        location_id="loc_missing",
        scene_intent=FrameSceneIntent(
            placements=[EntityPlacement(entity_id="cast_ada", x=0.2, z=0.3)],
            camera=CameraIntent(mode="global", x=0.6, z=0.4, facing="south"),
        ),
        act_frame=None,
        spatial_grounding=[],
    )
    location = SimpleNamespace(
        location_id="loc_missing",
        description="Prose is deliberately insufficient geometry.",
        floorplan=None,
        spatial_construct=None,
    )
    graph = SimpleNamespace(
        frames={"f_missing": frame},
        frame_order=["f_missing"],
        locations={"loc_missing": location},
        sublocations={},
        spatial_world=None,
    )

    result = run_native_grounding(tmp_path, graph=graph, save_graph=False)

    assert result["ok"] is False
    assert result["written"] == 0
    assert any("no authored floorplan" in error for error in result["errors"])
    assert frame.act_frame is None
