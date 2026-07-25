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


def test_video_approval_routes_to_export_without_claiming_completion() -> None:
    """Approving video queues the export; it does not deliver one.

    This reported ("complete", 100) the instant the gate was signed, while
    ensemble_next_operation() was in the same breath still handing out the
    export operation. Studio and the project listing showed 100% "Production
    complete" for the whole duration of a slow export -- and permanently for a
    failed one, since a complete project is never re-driven.
    """
    approved = {
        name: "approved"
        for name in ("outline", "references", "script", "timeline", "video")
    }
    graph = _rendered(**approved)
    assert ensemble_phase_status(graph, {}) == (
        "generating_export",
        STATUS_PROGRESS["generating_export"],
    )
    assert ensemble_next_operation(graph, {}) == ("export", 7)


def test_completion_requires_a_durable_export_artifact() -> None:
    """`complete` needs a deliverable on disk, not just a signed gate."""
    approved = {
        name: "approved"
        for name in ("outline", "references", "script", "timeline", "video")
    }
    graph = _rendered(**approved)
    # An ExportNode authored by the queued job but not yet carrying output is
    # still export-pending -- an empty artifact_id is the "no file" signal.
    graph["exports"] = [
        {"export_id": "export_film", "scope": "film", "artifact_id": "", "status": "rendering"}
    ]
    assert ensemble_phase_status(graph, {})[0] == "generating_export"

    # A FAILED export must not read as done either -- it writes a node too.
    graph["exports"][0]["status"] = "failed"
    assert ensemble_phase_status(graph, {})[0] == "generating_export"
    # ...and export stays the next operation, so a retry re-runs it.
    assert ensemble_next_operation(graph, {}) == ("export", 7)

    graph["exports"][0].update(
        {"artifact_id": "exports/film/final.mp4", "status": "complete"}
    )
    assert ensemble_phase_status(graph, {}) == ("complete", STATUS_PROGRESS["complete"])
    # Nothing left to hand the worker once the deliverable exists.
    assert ensemble_next_operation(graph, {}) is None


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
