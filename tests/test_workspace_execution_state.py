from __future__ import annotations

from web.workspace_snapshot import derive_workspace_execution_state


def _execution(state: str, reason: str) -> dict[str, object]:
    return {
        "state": state,
        "readiness": None,
        "reasonCode": reason,
        "displayMessage": f"safe {state}",
        "action": "wait",
        "retryable": False,
    }


def test_review_checkpoint_wins_over_historical_worker_rows() -> None:
    state = derive_workspace_execution_state(
        {"status": "timeline_review"},
        None,
        None,
        [{"execution": _execution("failed", "execution_failed")}],
    )

    assert state["state"] == "awaiting_user_gate"
    assert state["gate"] == "timeline"
    assert state["action"] == "review_gate"


def test_completed_worker_does_not_hide_current_pipeline_block() -> None:
    blocked = {
        "execution": {
            **_execution("blocked", "required_reference_missing"),
            "displayMessage": "Waiting for required reference media.",
        }
    }
    state = derive_workspace_execution_state(
        {"status": "generating_frames"},
        None,
        blocked,
        [{"execution": _execution("complete", "complete")}],
    )

    assert state["state"] == "blocked"
    assert state["reasonCode"] == "required_reference_missing"
    assert state["source"] == "pipeline_blocked"


def test_recovery_transport_keeps_queued_distinct_from_generating() -> None:
    queued = {
        **_execution("queued", "already_queued"),
        "readiness": "queued",
        "retryTargets": [],
    }
    state = derive_workspace_execution_state(
        {"status": "generating_video"},
        {"clips": queued},
        None,
        [],
    )

    assert state["state"] == "queued"
    assert state["lane"] == "clips"
    assert state["source"] == "storyatom_recovery"


def test_attached_revision_retry_wins_over_stale_failure_summary() -> None:
    revision_retry = {
        **_execution("replanning", "authoring_revision_mismatch"),
        "readiness": "stale",
        "displayMessage": "Story Atom is refreshing the package. Waiting to continue on the current revision.",
        "action": "wait",
        "retryable": False,
        "resolutionAction": "wait_current_revision",
    }
    state = derive_workspace_execution_state(
        {"status": "generating_video"},
        {"clips": {**_execution("failed", "execution_failed"), "retryTargets": ["clip-1"]}},
        None,
        [
            {"execution": _execution("failed", "execution_failed")},
            {"execution": revision_retry},
        ],
    )

    assert state == {**revision_retry, "source": "pipeline_job"}
