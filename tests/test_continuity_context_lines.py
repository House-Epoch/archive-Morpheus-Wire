from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.graph.prompt_assembler.core import _frame_continuity_context_lines
from pipeline.graph.schema import NarrativeGraph

GRAPH_FIXTURE = Path("/tmp/t33_graph2.json")


def _mini_graph() -> NarrativeGraph:
    def frame(fid, seq, scene, cast, beat):
        return {
            "frame_id": fid, "sequence_index": seq, "scene_id": scene,
            "narrative_beat": beat,
            "cast_visible": [{"cast_id": c} for c in cast],
            "provenance": {"source_prose_chunk": f"chunk_{fid}"},
        }
    return NarrativeGraph.model_validate({
        "project": {"project_id": "continuity_ctx_test"},
        "frames": {
            "f_001": frame("f_001", 1, "s1", ["cast_mei"], "Mei watches alone."),
            "f_002": frame("f_002", 2, "s1", ["cast_mei", "cast_aqiao"], "A-Qiao joins her."),
            "f_003": frame("f_003", 3, "s2", ["cast_lin"], "Lin at his counter."),
        },
        "frame_order": ["f_001", "f_002", "f_003"],
    })


def test_first_frame_and_beats() -> None:
    g = _mini_graph()
    lines = _frame_continuity_context_lines(g, g.frames["f_001"], "f_001")
    text = "\n".join(lines)
    assert "FIRST frame of the film" in text
    assert "Current beat: Mei watches alone." in text
    assert "Next beat (do not depict yet): A-Qiao joins her." in text


def test_entering_cast_delta() -> None:
    g = _mini_graph()
    text = "\n".join(_frame_continuity_context_lines(g, g.frames["f_002"], "f_002"))
    assert "Previous beat: Mei watches alone." in text
    assert "Cast ENTERING frame this shot" in text and "cast_aqiao" in text
    assert "LEAVING" not in text
    # next frame is a different scene -> no next-beat leak across the boundary
    assert "Lin at his counter" not in text


def test_scene_boundary_announced() -> None:
    g = _mini_graph()
    text = "\n".join(_frame_continuity_context_lines(g, g.frames["f_003"], "f_003"))
    assert "OPENS a new scene" in text
    assert "Previous beat" not in text
    assert "ENTERING" not in text and "LEAVING" not in text


# ── POSE LOCK trail (restored May-16 capability) ───────────────────────────────
def _pose_graph() -> NarrativeGraph:
    def frame(fid, seq, scene, cast_poses, beat=""):
        return {
            "frame_id": fid, "sequence_index": seq, "scene_id": scene,
            "narrative_beat": beat,
            "cast_visible": [
                {"cast_id": c, "posture": p, "action": a}
                for c, p, a in cast_poses
            ],
            "provenance": {"source_prose_chunk": f"chunk_{fid}"},
        }
    return NarrativeGraph.model_validate({
        "project": {"project_id": "pose_trail_test"},
        "frames": {
            "f_001": frame("f_001", 1, "s1", [("cast_mei", "kneeling", "kneeling at railing")]),
            "f_002": frame("f_002", 2, "s1", [("cast_mei", "standing", "standing at the door")]),
            "f_003": frame("f_003", 3, "s1", [("cast_mei", "leaning", "leaning on lattice"),
                                              ("cast_lin", "standing", "arrives with basket")]),
            "f_004": frame("f_004", 4, "s2", [("cast_mei", "sitting", "sitting at table")]),
        },
        "frame_order": ["f_001", "f_002", "f_003", "f_004"],
    })


def test_pose_trail_tracks_same_scene_history() -> None:
    from pipeline.graph.prompt_assembler.core import _frame_pose_trail_lines

    g = _pose_graph()
    lines = _frame_pose_trail_lines(g, g.frames["f_003"], "f_003")
    text = "\n".join(lines)
    assert "cast_mei pose trail:" in text
    assert "kneeling" in text and "standing" in text
    assert "NOW: leaning" in text
    assert "do not reset" in text
    # cast_lin has no prior same-scene appearances -> no trail line for them.
    assert "cast_lin pose trail" not in text


def test_pose_trail_empty_on_scene_open_and_first_frame() -> None:
    from pipeline.graph.prompt_assembler.core import _frame_pose_trail_lines

    g = _pose_graph()
    assert _frame_pose_trail_lines(g, g.frames["f_001"], "f_001") == []
    # f_004 opens scene s2 — no same-scene history, no trail.
    assert _frame_pose_trail_lines(g, g.frames["f_004"], "f_004") == []
