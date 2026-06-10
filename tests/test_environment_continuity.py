from __future__ import annotations

from types import SimpleNamespace

from pipeline.graph.runtime_state import (
    propagate_location_atmosphere_continuity,
    propagate_time_of_day_continuity,
)
from pipeline.graph.schema import FrameNode
from pipeline.graph.schema_enums import TimeOfDay


def _frame(fid: str, scene: str, idx: int, *, tod=None, atmos: str = "", light: str = "") -> FrameNode:
    return FrameNode(
        frame_id=fid,
        scene_id=scene,
        sequence_index=idx,
        time_of_day=tod,
        location_atmosphere_override=atmos,
        location_lighting_override=light,
    )


def _graph(frames: list[FrameNode], beats: dict | None = None) -> SimpleNamespace:
    return SimpleNamespace(
        frames={f.frame_id: f for f in frames},
        frame_order=[f.frame_id for f in frames],
        beats=beats or {},
    )


def test_time_of_day_forward_fills_within_scene_and_resets_at_boundary() -> None:
    frames = [
        _frame("f1", "scene_a", 0, tod=TimeOfDay.DUSK),
        _frame("f2", "scene_a", 1, tod=None),   # omitted -> inherit DUSK
        _frame("f3", "scene_b", 2, tod=None),   # new scene, seeded from beat -> NIGHT
        _frame("f4", "scene_b", 3, tod=None),   # omitted -> inherit NIGHT
    ]
    graph = _graph(frames, beats={"scene_b": SimpleNamespace(time_of_day="night")})

    changed = propagate_time_of_day_continuity(graph)

    assert frames[1].time_of_day == TimeOfDay.DUSK   # inherited within scene_a
    assert frames[2].time_of_day == TimeOfDay.NIGHT  # seeded from beat at boundary
    assert frames[3].time_of_day == TimeOfDay.NIGHT  # inherited within scene_b
    assert changed == 3
    # The scene boundary must NOT leak DUSK from scene_a into scene_b.
    assert frames[2].time_of_day != TimeOfDay.DUSK


def test_time_of_day_keeps_explicit_per_frame_override() -> None:
    frames = [
        _frame("f1", "s", 0, tod=TimeOfDay.MORNING),
        _frame("f2", "s", 1, tod=TimeOfDay.NIGHT),  # deliberate time-passage override
        _frame("f3", "s", 2, tod=None),             # inherits the override, not f1
    ]
    graph = _graph(frames)
    propagate_time_of_day_continuity(graph)
    assert frames[1].time_of_day == TimeOfDay.NIGHT
    assert frames[2].time_of_day == TimeOfDay.NIGHT


def test_atmosphere_and_lighting_forward_fill_within_scene() -> None:
    frames = [
        _frame("f1", "scene_a", 0, atmos="smoke haze", light="dim lantern"),
        _frame("f2", "scene_a", 1),                       # inherit both
        _frame("f3", "scene_b", 2),                       # boundary -> no inherit
        _frame("f4", "scene_b", 3, atmos="bright dawn"),  # new authored
        _frame("f5", "scene_b", 4),                       # inherit bright dawn
    ]
    graph = _graph(frames)

    propagate_location_atmosphere_continuity(graph)

    assert frames[1].location_atmosphere_override == "smoke haze"
    assert frames[1].location_lighting_override == "dim lantern"
    assert frames[2].location_atmosphere_override == ""   # scene boundary reset
    assert frames[4].location_atmosphere_override == "bright dawn"
