"""Sequence shots take the closest already-rendered still as the next input."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from pipeline.ensemble.media_runtime import EnsembleMediaRuntime


def _frame(frame_id: str, beat_id: str, scene_id: str, rel: str = "") -> SimpleNamespace:
    return SimpleNamespace(
        frame_id=frame_id,
        beat_id=beat_id,
        scene_id=scene_id,
        image_artifact_id=rel,
        previs_artifact_id="",
        act_frame=None,
        sublocation_id="",
        location_id="",
        authored_camera=None,
        reuse_of_frame_id="",
        reuse_same=0,
    )


def test_closest_sequence_still_prefers_same_scene(tmp_path: Path) -> None:
    earlier = tmp_path / "frames" / "composed" / "f1_gen.png"
    later = tmp_path / "frames" / "composed" / "f2_gen.png"
    earlier.parent.mkdir(parents=True)
    earlier.write_bytes(b"earlier-still" * 8)
    later.write_bytes(b"later-still" * 8)

    beat = SimpleNamespace(beat_id="beat_1")
    graph = SimpleNamespace(
        beats=[beat],
        frames=[
            _frame("f1", "beat_1", "scene_1", "frames/composed/f1_gen.png"),
            _frame("f2", "beat_1", "scene_1", "frames/composed/f2_gen.png"),
            _frame("f3", "beat_1", "scene_1"),
        ],
        sublocations=[],
        locations=[],
    )
    runtime = object.__new__(EnsembleMediaRuntime)
    runtime.project_dir = tmp_path
    closest = runtime._closest_sequence_still(graph, graph.frames[2])
    assert closest == later


def test_closest_sequence_still_skips_missing_files(tmp_path: Path) -> None:
    earlier = tmp_path / "frames" / "composed" / "f1_gen.png"
    earlier.parent.mkdir(parents=True)
    earlier.write_bytes(b"earlier-still" * 8)
    beat = SimpleNamespace(beat_id="beat_1")
    graph = SimpleNamespace(
        beats=[beat],
        frames=[
            _frame("f1", "beat_1", "scene_1", "frames/composed/f1_gen.png"),
            _frame("f2", "beat_1", "scene_1", "frames/composed/missing.png"),
            _frame("f3", "beat_1", "scene_1"),
        ],
        sublocations=[],
        locations=[],
    )
    runtime = object.__new__(EnsembleMediaRuntime)
    runtime.project_dir = tmp_path
    closest = runtime._closest_sequence_still(graph, graph.frames[2])
    assert closest == earlier
