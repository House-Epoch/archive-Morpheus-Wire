"""D8 dual-approval spatial re-place / re-camera tools."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

from pipeline.spatial.tools import re_camera_frames, re_place_frames


def test_d8_requires_dual_approval(tmp_path: Path) -> None:
    graph = MagicMock()
    r = re_place_frames(tmp_path, graph, frame_ids=["f1"], approved=False)
    assert r["ok"] is False
    assert r["error"] == "dual_approval_required"
    r2 = re_camera_frames(tmp_path, graph, frame_ids=["f1"], approved=False)
    assert r2["ok"] is False
    assert r2["worldExported"] is False


def test_d8_camera_approved_no_world_export(tmp_path: Path) -> None:
    frame = MagicMock()
    frame.parent_beat_id = "b1"
    frame.scene_id = "s1"
    frame.cast_ids = []
    frame.camera_facing = "south"
    frame.narrative_beat = "x"
    frame.rank = 1
    frame.visual_flow_element = "medium"
    graph = MagicMock()
    graph.frames = {"fr_1": frame}
    graph.frame_order = ["fr_1"]
    graph.beats = {}
    graph.locations = {}
    graph.project = MagicMock(project_id=tmp_path.name)

    result = re_camera_frames(
        tmp_path, graph, frame_ids=["fr_1"], approved=True
    )
    assert result.get("worldExported") is False
    assert result.get("kind") == "camera" or result.get("ok") is True
