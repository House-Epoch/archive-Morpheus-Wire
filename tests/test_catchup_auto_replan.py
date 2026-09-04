"""Catch-up replans a revision-mismatch row instead of waiting for an operator.

Live Bauxum 2026-09-04 13:48: video attempt 1 changed the authored revision
and failed; attempt 2 refused before execution (``authoring_revision_mismatch``,
``resolutionAction: retry_current_revision``). The Studio rendered the row as
"replanning: wait" with Retry hidden, and nothing retraced the revision, so the
project sat at "produce" until the retry route was called by hand.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import HTTPException

import web.sidecar_app as server


def _mismatch_row(**payload: Any) -> dict[str, Any]:
    base = {
        "failure_cause": "authoring_revision_mismatch",
        "resolutionAction": "retry_current_revision",
        "replanRequired": True,
    }
    base.update(payload)
    return {
        "job_key": "video_generation",
        "status": "error",
        "target_phase": 6,
        "payload": base,
        "message": "Authored Story Atom revision changed before execution; replan and retry against the current revision.",
    }


@pytest.fixture(autouse=True)
def _reset_auto_replan_state(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(server, "_auto_replan_counts", {})
    monkeypatch.setattr(server, "_retry_worker_impl", None)
    yield


@pytest.mark.asyncio
async def test_mismatch_row_is_replanned_through_the_retry_implementation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[str, str]] = []

    async def fake_retry(project_id: str, job_key: str) -> dict[str, Any]:
        calls.append((project_id, job_key))
        return {"status": "queued", "revisionState": "replanned"}

    server._register_retry_worker(fake_retry)

    blocks = await server._failed_job_still_blocks_catchup("bauxum", "video_generation", _mismatch_row())

    # The replan already spawned the job; catch-up must not spawn a second one.
    assert blocks is True
    assert calls == [("bauxum", "video_generation")]


@pytest.mark.asyncio
async def test_exit_75_transition_rows_are_replanned_too() -> None:
    calls: list[str] = []

    async def fake_retry(project_id: str, job_key: str) -> dict[str, Any]:
        calls.append(job_key)
        return {"status": "queued"}

    server._register_retry_worker(fake_retry)
    row = _mismatch_row(failure_cause="authoring_revision_replan_required")
    assert await server._failed_job_still_blocks_catchup("p", "video_generation", row) is True
    assert calls == ["video_generation"]


@pytest.mark.asyncio
async def test_auto_replan_is_bounded_per_job() -> None:
    calls: list[str] = []

    async def fake_retry(project_id: str, job_key: str) -> dict[str, Any]:
        calls.append(job_key)
        return {"status": "queued"}

    server._register_retry_worker(fake_retry)
    for _ in range(server._AUTO_REPLAN_LIMIT + 3):
        assert await server._failed_job_still_blocks_catchup("p", "video_generation", _mismatch_row()) is True
    assert len(calls) == server._AUTO_REPLAN_LIMIT
    # A different job of the same project has its own budget.
    assert await server._failed_job_still_blocks_catchup("p", "frame_generation", _mismatch_row()) is True
    assert calls[-1] == "frame_generation"


@pytest.mark.asyncio
async def test_a_refused_retry_keeps_the_row_blocking_without_raising() -> None:
    async def refusing_retry(project_id: str, job_key: str) -> dict[str, Any]:
        raise HTTPException(status_code=409, detail={"error": "cancel_in_progress"})

    server._register_retry_worker(refusing_retry)
    assert await server._failed_job_still_blocks_catchup("p", "video_generation", _mismatch_row()) is True


@pytest.mark.asyncio
async def test_mismatch_without_replan_marker_is_left_to_the_operator() -> None:
    calls: list[str] = []

    async def fake_retry(project_id: str, job_key: str) -> dict[str, Any]:
        calls.append(job_key)
        return {}

    server._register_retry_worker(fake_retry)
    row = _mismatch_row(replanRequired=False, resolutionAction="")
    assert await server._failed_job_still_blocks_catchup("p", "video_generation", row) is True
    assert calls == []


@pytest.mark.asyncio
async def test_without_a_registered_retry_the_row_still_blocks() -> None:
    assert await server._failed_job_still_blocks_catchup("p", "video_generation", _mismatch_row()) is True
