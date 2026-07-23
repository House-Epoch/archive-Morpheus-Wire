from __future__ import annotations

import pytest
from pydantic import ValidationError

from pipeline.graph.v5.models import (
    BeatNode,
    CameraIntent,
    FrameNode,
    NarrativeGraphV5,
    ProjectNode,
    SceneNode,
    stamp_content_hash,
)
from pipeline.graph.v5.adapters import v3_to_v5
from pipeline.spatial.camera_ensemble import CAMERA_ROLES, solve_six_camera_ensemble


def _graph(frame_count: int = 6) -> NarrativeGraphV5:
    cameras = solve_six_camera_ensemble("beat_1", entity_ids=["cast_1"])
    return NarrativeGraphV5(
        project=ProjectNode(project_id="project_1"),
        cast=[{"cast_id": "cast_1"}],
        scenes=[SceneNode(scene_id="scene_1", ordinal=1, cast_ids=["cast_1"])],
        beats=[BeatNode(beat_id="beat_1", scene_id="scene_1", ordinal=1)],
        frames=[
            FrameNode(
                frame_id=f"frame_{camera.ordinal}",
                beat_id="beat_1",
                scene_id="scene_1",
                camera_ordinal=camera.ordinal,
                camera=CameraIntent(
                    role=camera.role,
                    shot_scale=camera.shot_scale,
                    elevation=camera.elevation,
                    azimuth_degrees=camera.azimuth_degrees,
                ),
            )
            for camera in cameras[:frame_count]
        ],
    )


def test_v5_accepts_exact_six_frame_ensemble_and_stamps_hash() -> None:
    graph = stamp_content_hash(_graph())
    assert graph.schema_version == 5
    assert len(graph.frames) == 6
    assert len(graph.content_hash) == 64
    assert stamp_content_hash(graph).content_hash == graph.content_hash


def test_v5_allows_partial_or_single_frame_cardinality() -> None:
    """Story Atom owns frame count; six-camera ensembles are optional spatial.

    A beat may carry one SA event frame or any partial set — never reject solely
    for not being exactly six mechanical cameras.
    """
    graph = stamp_content_hash(_graph(frame_count=1))
    assert len(graph.frames) == 1
    graph5 = stamp_content_hash(_graph(frame_count=5))
    assert len(graph5.frames) == 5


def test_v5_rejects_unknown_entity_reference() -> None:
    with pytest.raises(ValidationError, match="unknown ids"):
        NarrativeGraphV5(
            project=ProjectNode(project_id="project_1"),
            scenes=[SceneNode(scene_id="scene_1", ordinal=1, cast_ids=["missing"])],
        )


def test_camera_ensemble_is_stable_unique_and_2x4() -> None:
    first = solve_six_camera_ensemble("beat_42", blocked_azimuths=[0, 90])
    second = solve_six_camera_ensemble("beat_42", blocked_azimuths=[0, 90])
    assert first == second
    assert tuple(item.role for item in first) == CAMERA_ROLES
    assert {(item.grid_column, item.grid_row) for item in first} == {
        (0, 0), (1, 0), (2, 0), (3, 0), (0, 1), (1, 1)
    }
    assert len({item.azimuth_degrees for item in first}) == 6


def test_v3_adapter_turns_each_authored_frame_into_one_six_camera_beat() -> None:
    legacy = {
        "project": {"project_id": "project_1", "creative_freedom": "unbounded"},
        "world": {"era": "future"},
        "cast": {"cast_1": {"name": "Mara"}},
        "locations": {"loc_1": {"name": "Atrium"}},
        "props": {},
        "beats": {"scene_1": {"beat_id": "scene_1", "primary_location": "loc_1"}},
        "frames": {
            "f_001": {
                "frame_id": "f_001",
                "parent_beat_id": "scene_1",
                "location_id": "loc_1",
                "narrative_beat": "Mara enters.",
                "transition_action": "She stops at the window.",
                "cast_visible": [{"cast_id": "cast_1"}],
            }
        },
        "frame_order": ["f_001"],
    }
    graph = v3_to_v5(legacy)
    assert graph.project.creativity == "creative"
    assert graph.scenes[0].start == "Mara enters."
    assert graph.beats[0].resolving_action == "She stops at the window."
    assert len(graph.frames) == 6
    assert {frame.beat_id for frame in graph.frames} == {"beat__f_001"}
