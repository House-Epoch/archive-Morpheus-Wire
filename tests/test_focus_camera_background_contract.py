"""Focus-mode camera `facing` is the BACKGROUND contract.

Live-run regression (directional_local_live_001, 2026-06-09): Phase 2 authored
varied focus-mode facings (f_001 west, f_003/f_004 east) but the bridge dropped
`facing` for focus cameras and the engine's angle orbit defaulted to "front"
(camera due south of the subject), so every frame solved camera_facing=north and
pulled the same north cardinal location cell — correct mechanics, monotonous
visuals.

Contract under test:
  * the bridge passes the authored `facing` through on FOCUS cameras, and
  * the engine orbits the focus camera so it LOOKS toward that cardinal — the
    authored wall reads BEHIND the subject and keys that cardinal location cell —
  * while `angle` remains only the orbit fallback when `facing` is empty.
"""

from __future__ import annotations

import shutil
from types import SimpleNamespace

import pytest

from pipeline.graph.directional_bridge import build_engine_inputs, solve_frame_geometry
from pipeline.graph.schema_support import (
    CameraIntent,
    EntityPlacement,
    Floorplan,
    FloorplanWall,
    FrameSceneIntent,
)


def _signal_room() -> Floorplan:
    return Floorplan(
        grid_width=8.0,
        grid_depth=8.0,
        walls=[
            FloorplanWall(side="north", desc="a bank of relay switchboards"),
            FloorplanWall(side="south", desc="the heavy iron entry door"),
            FloorplanWall(side="east", desc="tall rain-streaked windows"),
            FloorplanWall(side="west", desc="a cork notice-board wall"),
        ],
    )


def _location() -> SimpleNamespace:
    return SimpleNamespace(location_id="loc_signal_room", floorplan=_signal_room())


def _focus_frame(facing: str, *, angle: str = "front", dist: float = 2.4) -> SimpleNamespace:
    # Mirrors the live run's authored shape: a focus camera on one subject who
    # faces the camera, with a boilerplate angle="front" alongside the facing.
    return SimpleNamespace(
        frame_id="f_test",
        location_id="loc_signal_room",
        scene_intent=FrameSceneIntent(
            placements=[EntityPlacement(entity_id="cast_mara", x=0.0, z=0.0, facing="camera")],
            camera=CameraIntent(mode="focus", on="cast_mara", facing=facing, angle=angle, dist=dist),
        ),
    )


def test_bridge_passes_facing_through_for_focus_camera() -> None:
    inputs = build_engine_inputs(_location(), _focus_frame("west"))
    assert inputs is not None
    _env, _entities, camera = inputs
    assert camera["mode"] == "focus"
    assert camera["facing"] == "west"
    assert camera["angle"] == "front"


def test_bridge_focus_camera_without_facing_stays_empty() -> None:
    inputs = build_engine_inputs(_location(), _focus_frame(""))
    assert inputs is not None
    _env, _entities, camera = inputs
    assert camera["facing"] == ""


@pytest.mark.skipif(shutil.which("node") is None, reason="node not available")
def test_focus_facings_solve_to_distinct_cardinal_cells(directional_engine) -> None:
    # The reproduction: the seed story stages south/north/west/east facings.
    # Each authored focus facing must solve to its own cardinal (it selects the
    # loc_*_{facing}.png cell), not collapse to north.
    location = _location()
    solved = {
        facing: solve_frame_geometry(location, _focus_frame(facing))["camera_facing"]
        for facing in ("south", "north", "west", "east")
    }
    assert solved == {"south": "south", "north": "north", "west": "west", "east": "east"}


@pytest.mark.skipif(shutil.which("node") is None, reason="node not available")
def test_focus_facing_keeps_subject_framed(directional_engine) -> None:
    solve = solve_frame_geometry(_location(), _focus_frame("west"))
    assert solve is not None
    mara = next(e for e in solve["entities"] if e["id"] == "cast_mara")
    assert mara["off_screen"] is False
    assert mara["screen_position"] == "frame_center"
    # facing="camera" still reads as facing the (re-positioned) camera.
    assert mara["body_facing"] == "forward"
