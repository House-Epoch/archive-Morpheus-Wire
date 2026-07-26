"""In-lane progress must track real work, not sit on a status constant.

STATUS_PROGRESS is a 12-step staircase; before this change `generating_frames`
reported the literal constant 70 whether 0 or 113 of 114 frames had rendered,
which is what made the ProgressButton look stuck. Counts are read off graph-v5
using the same fields the gate facts use, so the bar and the gate agree.
"""

from __future__ import annotations

from web.workspace_progress_v5 import (
    STATUS_PROGRESS,
    ensemble_stage_progress,
)


def _frames_graph(rendered: int, total: int) -> dict:
    return {
        "frames": [
            {
                "frame_id": f"frame_{index}",
                "image_artifact_id": f"frames/composed/{index}.png" if index < rendered else "",
            }
            for index in range(total)
        ]
    }


def test_frame_lane_moves_with_rendered_frames() -> None:
    base = STATUS_PROGRESS["generating_frames"]
    ceiling = STATUS_PROGRESS["timeline_review"]

    start, sub_start = ensemble_stage_progress(_frames_graph(0, 114), "generating_frames")
    mid, sub_mid = ensemble_stage_progress(_frames_graph(57, 114), "generating_frames")
    late, sub_late = ensemble_stage_progress(_frames_graph(113, 114), "generating_frames")

    assert start == base
    assert base < mid < late < ceiling, "progress must climb strictly inside the lane"
    assert sub_start == {"kind": "frames", "done": 0, "expected": 114}
    assert sub_mid == {"kind": "frames", "done": 57, "expected": 114}
    assert sub_late == {"kind": "frames", "done": 113, "expected": 114}


def test_full_lane_never_reads_as_the_review_band() -> None:
    """The gate has not opened yet, so the lane must stop short of its ceiling."""
    ceiling = STATUS_PROGRESS["timeline_review"]
    progress, _ = ensemble_stage_progress(_frames_graph(114, 114), "generating_frames")
    assert progress == ceiling - 1


def test_reference_lane_counts_cast_locations_and_props() -> None:
    graph = {
        "cast": [
            {"states": [{"reference_artifact_ids": ["cast/a.png"]}]},
            {"states": [{"reference_artifact_ids": []}]},
        ],
        "locations": [
            {"spatial": {"grid_artifact_ids": ["locations/a_grid.png"]}},
            {"camera_views": [{"asset_path": ""}]},
        ],
        "props": [
            {"states": [{"reference_artifact_ids": ["props/a.png"]}]},
            {"states": [{"reference_artifact_ids": []}]},
        ],
    }
    progress, sub = ensemble_stage_progress(graph, "generating_references")

    assert sub == {"kind": "references", "done": 3, "expected": 6}
    assert STATUS_PROGRESS["generating_references"] < progress < STATUS_PROGRESS["reference_review"]


def test_lane_without_countable_units_keeps_its_flat_band() -> None:
    progress, sub = ensemble_stage_progress({}, "generating_frames")
    assert progress == STATUS_PROGRESS["generating_frames"]
    assert sub is None


def test_terminal_statuses_are_untouched() -> None:
    for status in ("onboarding", "skeleton_review", "reference_review", "complete"):
        progress, sub = ensemble_stage_progress({}, status)
        assert progress == STATUS_PROGRESS[status]
        assert sub is None
