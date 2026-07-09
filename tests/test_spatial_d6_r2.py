"""D6 place/camera dirty resolve + R2 stamp lock on prompt assembly."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

from pipeline.spatial.dirty import (
    clear_camera_dirty,
    load_spatial_dirty,
    mark_camera_dirty,
    mark_place_dirty,
    resolve_spatial_dirty,
)
from pipeline.spatial.stamp_policy import prior_frame_may_override_geometry
from pipeline.spatial.act_frame import ActFramePayload, write_act_frame
from pipeline.graph.prompt_assembler.core import apply_spatial_stamp_lock


def test_d6_camera_dirty_resolve_does_not_export_world(tmp_path: Path) -> None:
    """Camera-only dirty must not run worlds/build."""
    # Minimal graph with one frame
    frame = MagicMock()
    frame.parent_beat_id = "beat_1"
    frame.scene_id = "scene_1"
    frame.cast_ids = ["cast_a"]
    frame.camera_facing = "south"
    frame.narrative_beat = "looks"
    frame.rank = 1
    frame.visual_flow_element = "medium"

    graph = MagicMock()
    graph.frames = {"fr_1": frame}
    graph.frame_order = ["fr_1"]
    graph.beats = {}
    graph.locations = {}
    graph.project = MagicMock(project_id=tmp_path.name)

    mark_camera_dirty(tmp_path, ["fr_1"], reason="facing_edit")
    mark_place_dirty(tmp_path, ["fr_other"], reason="should_not_clear_on_camera")
    state = load_spatial_dirty(tmp_path)
    assert "fr_1" in state["camera_dirty_frames"]

    # Force mock path (no MapCog)
    result = resolve_spatial_dirty(
        tmp_path, graph, kind="camera", frame_ids=["fr_1"]
    )
    assert result["ok"] is True
    assert result["worldExported"] is False
    assert result["kind"] == "camera"
    assert result["stepType"] == "spatial.camera_frames"
    # camera dirty cleared for fr_1
    state2 = load_spatial_dirty(tmp_path)
    assert "fr_1" not in (state2.get("camera_dirty_frames") or [])
    # place dirty for other frame untouched
    assert "fr_other" in (state2.get("place_dirty_frames") or [])
    # act_frame written
    acts = list((tmp_path / "spatial").rglob("act_frame.json"))
    assert acts, "expected act_frame after camera resolve"


def test_d6_place_dirty_resolve_limited_frames(tmp_path: Path) -> None:
    frames = {}
    for fid in ("fr_a", "fr_b"):
        fr = MagicMock()
        fr.parent_beat_id = "beat_1"
        fr.scene_id = "scene_1"
        fr.cast_ids = []
        fr.camera_facing = "east"
        fr.narrative_beat = fid
        fr.rank = 1
        fr.visual_flow_element = "medium"
        frames[fid] = fr
    graph = MagicMock()
    graph.frames = frames
    graph.frame_order = ["fr_a", "fr_b"]
    graph.beats = {}
    graph.locations = {}
    graph.project = MagicMock(project_id=tmp_path.name)

    mark_place_dirty(tmp_path, ["fr_a", "fr_b"])
    result = resolve_spatial_dirty(
        tmp_path, graph, kind="place", frame_ids=["fr_a"]
    )
    assert result["ok"] is True
    assert result["worldExported"] is False
    assert result["resolved"] == ["fr_a"]
    assert result["stepType"] == "spatial.place_frames"
    state = load_spatial_dirty(tmp_path)
    assert "fr_a" not in (state.get("place_dirty_frames") or [])
    assert "fr_b" in (state.get("place_dirty_frames") or [])


def test_r2_stamp_facing_not_overwritten_by_llm_field(tmp_path: Path) -> None:
    """Assembler stamp lock wins over prompt camera_facing from LLM/FCW."""
    frame = MagicMock()
    frame.parent_beat_id = "beat_1"
    frame.scene_id = "sc"
    payload = ActFramePayload(
        schema_version=1,
        frame_id="fr_x",
        beat_id="beat_1",
        scene_id="sc",
        world_version="2",
        act_place_ref="place:fr_x",
        camera_facing="west",
        camera={"fov": 35},
        cast_placement=[{"id": "c1"}],
        prop_placement=[],
        shot_description="",
        cast_ids=["c1"],
        source="mapcog",
    )
    write_act_frame(
        tmp_path,
        payload,
        scene_id="sc",
        beat_id="beat_1",
        frame_id="fr_x",
        project_id=tmp_path.name,
    )

    graph = MagicMock()
    graph.frames = {"fr_x": frame}

    # LLM/FCW said north; stamp says west
    prompt = {
        "prompt": "wide shot of the quay",
        "camera_facing": "north",
        "cameraFacing": "north",
    }
    apply_spatial_stamp_lock(prompt, graph, "fr_x", tmp_path)
    assert prompt["camera_facing"] == "west"
    assert prompt["stamp_geometry_locked"] is True
    assert prior_frame_may_override_geometry(prompt) is False
    # Simulated later LLM overwrite attempt: re-lock still holds when applied again
    prompt["camera_facing"] = "north"
    apply_spatial_stamp_lock(prompt, graph, "fr_x", tmp_path)
    assert prompt["camera_facing"] == "west"


def test_d6_world_requires_confirm(tmp_path: Path) -> None:
    from pipeline.spatial.dirty import mark_world_stale

    mark_world_stale(tmp_path, reason="test", world_version="1", require_confirm=True)
    graph = MagicMock()
    graph.locations = {}
    graph.world = None
    graph.project = MagicMock(project_id="p")
    graph.sublocations = {}
    result = resolve_spatial_dirty(
        tmp_path, graph, kind="world", confirm_world=False
    )
    assert result["ok"] is False
    assert result["worldExported"] is False
