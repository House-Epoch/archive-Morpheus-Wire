from __future__ import annotations

from workers.supabase_pipeline_worker import (
    _media_job_empty_progress_contract_issues,
    _merge_artifact_progress_evidence,
)
from pipeline.media.workflow import WorkflowReport


def test_partial_media_report_exposes_exact_automatic_retry_scope() -> None:
    report = WorkflowReport(kind="clip_generation", stage="clips")
    report.rendered.extend(["clip_a", "clip_b"])
    report.fail("clip_c", "ReadTimeout: signed artifact download timed out")

    payload = report.to_dict()

    assert payload["failure_cause"] == "media_partial_failure"
    assert payload["failedItemIds"] == ["clip_c"]
    assert payload["retryTargets"] == ["clip_c"]
    assert payload["resolutionAction"] == "retry_failed_media"


def test_scoped_video_empty_complete_is_rejected() -> None:
    issues = _media_job_empty_progress_contract_issues(
        "video_generation",
        {
            "retryTargets": ["clip_a", "clip_b"],
            "completedCount": 0,
            "failedCount": 0,
        },
    )
    assert issues
    assert "retryTargets=2" in issues[0]


def test_forced_video_empty_complete_is_rejected() -> None:
    issues = _media_job_empty_progress_contract_issues(
        "video_generation",
        {
            "forcePhase6Regeneration": True,
            "completedCount": 0,
            "failedCount": 0,
        },
    )
    assert issues
    assert "forcePhase6Regeneration" in issues[0]


def test_video_with_progress_passes_empty_contract() -> None:
    assert (
        _media_job_empty_progress_contract_issues(
            "video_generation",
            {
                "retryTargets": ["clip_a"],
                "completedCount": 1,
                "failedCount": 0,
            },
        )
        == []
    )


def test_unscoped_video_without_force_allows_noop_complete() -> None:
    # Full-lane success with nothing owed is still graded by deliverable_lanes.
    assert (
        _media_job_empty_progress_contract_issues(
            "video_generation",
            {"completedCount": 0, "failedCount": 0},
        )
        == []
    )


def test_durable_artifact_probe_prevents_marker_loss_false_failure() -> None:
    payload = _merge_artifact_progress_evidence(
        {
            "retryTargets": ["clip_a"],
            "completedCount": 0,
            "failedCount": 0,
        },
        {"phase": 6, "done": 25, "expected": 25},
    )
    assert payload["completedCount"] == 25
    assert payload["artifactProgress"]["done"] == 25
    assert _media_job_empty_progress_contract_issues("video_generation", payload) == []


def test_durable_artifact_probe_restores_terminal_payload_after_marker_reset() -> None:
    payload = _merge_artifact_progress_evidence(
        {"completedCount": 0, "failedCount": 0},
        {"phase": 6, "done": 25, "expected": 25, "pending": 0},
    )

    assert payload["completedCount"] == 25
    assert payload["failedCount"] == 0
    assert payload["artifactProgress"]["expected"] == 25
