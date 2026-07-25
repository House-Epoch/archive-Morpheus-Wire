"""GATE video must park before export, per the northstar ladder.

Spec stage 5: `GATE video (video_review / videoApprovedAt) -> continue: export`.
pipeline/ensemble/spec.py has always declared that contract, but the status
ladder in web/workspace_progress_v5.py had no `video_review` key in any of its
three tables and ensemble_phase_status jumped generating_video -> complete. The
fifth and final human rung therefore never opened, `videoApprovedAt` was
write-only for progression, and deliverables shipped without approval -- while
the Studio already shipped UI for a status the backend could not emit.
"""

from __future__ import annotations

from web.workspace_progress_v5 import (
    STATUS_ACTIVE_PHASE,
    STATUS_MESSAGES,
    STATUS_PROGRESS,
    ensemble_next_operation,
    ensemble_phase_status,
)

from tests.test_workspace_progress_v5 import _graph


def _rendered(**gates: str):
    return _graph(
        gates=gates,
        spatial_built=True,
        references_rendered=True,
        beats_compiled=True,
        frames_rendered=True,
        clips_done=True,
    )


def test_video_review_is_present_in_every_ladder_table() -> None:
    assert "video_review" in STATUS_PROGRESS
    assert "video_review" in STATUS_MESSAGES
    assert "video_review" in STATUS_ACTIVE_PHASE
    # Parks between the render lane and completion.
    assert (
        STATUS_PROGRESS["generating_video"]
        < STATUS_PROGRESS["video_review"]
        < STATUS_PROGRESS["complete"]
    )


def test_rendered_clips_park_at_the_video_gate() -> None:
    approved = {name: "approved" for name in ("outline", "references", "script", "timeline")}
    status, progress = ensemble_phase_status(_rendered(**approved), {})
    assert status == "video_review"
    assert progress == STATUS_PROGRESS["video_review"]


def test_video_approval_completes_and_routes_to_export() -> None:
    approved = {
        name: "approved"
        for name in ("outline", "references", "script", "timeline", "video")
    }
    graph = _rendered(**approved)
    assert ensemble_phase_status(graph, {}) == ("complete", STATUS_PROGRESS["complete"])
    assert ensemble_next_operation(graph, {}) == ("export", 7)


def test_gate_is_not_reached_while_clips_are_still_rendering() -> None:
    approved = {name: "approved" for name in ("outline", "references", "script", "timeline")}
    graph = _graph(
        gates=approved,
        spatial_built=True,
        references_rendered=True,
        beats_compiled=True,
        frames_rendered=True,
        clips_done=False,
    )
    status, _ = ensemble_phase_status(graph, {})
    assert status == "generating_video"
    assert ensemble_next_operation(graph, {}) == ("video_generation", 6)


def test_approval_ladder_still_requires_timeline_first() -> None:
    """videoApprovedAt alone must not skip the timeline gate."""
    graph = _graph(
        gates={"outline": "approved", "references": "approved", "script": "approved"},
        spatial_built=True,
        references_rendered=True,
        beats_compiled=True,
        frames_rendered=False,
    )
    status, _ = ensemble_phase_status(graph, {})
    assert status == "generating_frames"
