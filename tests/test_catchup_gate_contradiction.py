"""A `complete` job for the step the ladder still wants is a fault, not coverage.

``next_pipeline_target`` is ``ensemble_next_operation``, which is driven purely
by gate facts: if it names a job, that job's fact is still false. Catch-up
nevertheless treated a ``complete`` queue row for the same job as "the current
target is already covered" and returned -- every poll, forever.

That is only reachable when a job claimed success without delivering the fact it
exists to deliver, and it is a *permanent* stall: no job running, no gate open,
and -- because every recovery surface in the Studio keys on a row in ``error``
-- no RETRY button either.

Live on ``Interknotted Issue 1`` 2026-08-07: phase 5 reported complete on a
comic with 30 authored pages and zero panels, ``frames_rendered`` stayed false,
the ladder kept asking for ``frame_generation``, and this branch kept declining
to run it for twelve hours.

The row is now moved to ``error`` -- which is where the phase-5 gate contract
should have left it -- so catch-up's own ``_failed_queue_job`` branch requires an
explicit operator retry (no re-queue loop) and the Studio offers the button that
triggers it.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

import web.sidecar_app as server


class FakeJobsPersistence:
    def __init__(self, *, fail: bool = False) -> None:
        self.updates: list[dict] = []
        self.fail = fail

    async def update_pipeline_job(self, **kwargs) -> None:
        if self.fail:
            raise RuntimeError("supabase is unavailable")
        self.updates.append(kwargs)


def _row(*, age_seconds: float) -> dict:
    completed = datetime.now(timezone.utc) - timedelta(seconds=age_seconds)
    return {
        "project_id": "interknotted",
        "job_key": "frame_generation",
        "status": "complete",
        "target_phase": 5,
        "updated_at": completed.isoformat(),
        "payload": {"phaseNumbers": [5]},
    }


@pytest.fixture
def captured(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    events: list[str] = []
    monkeypatch.setattr(
        server,
        "log_event",
        lambda _logger, _level, event, **fields: events.append(event),
    )
    return events


@pytest.mark.asyncio
async def test_a_stale_completion_that_missed_its_gate_is_moved_to_error(
    monkeypatch: pytest.MonkeyPatch,
    captured: list[str],
) -> None:
    persistence = FakeJobsPersistence()
    monkeypatch.setattr(server, "get_pipeline_jobs_persistence", lambda _client: persistence)

    await server._flag_completed_job_that_missed_its_gate(
        "interknotted",
        _row(age_seconds=3600),
        job_key="frame_generation",
        target_phase=5,
    )

    assert "pipeline_completion_did_not_satisfy_gate" in captured
    assert len(persistence.updates) == 1
    update = persistence.updates[0]
    assert update["status"] == "error"
    assert update["job_key"] == "frame_generation"
    assert update["target_phase"] == 5
    assert "gate it owes is still closed" in update["message"]
    # The marker records why, and keeps the pre-existing payload.
    assert update["payload"]["gate_contradiction"]["job_key"] == "frame_generation"
    assert update["payload"]["phaseNumbers"] == [5]


@pytest.mark.asyncio
async def test_a_just_finished_job_is_left_alone(
    monkeypatch: pytest.MonkeyPatch,
    captured: list[str],
) -> None:
    """The graph sync that satisfies a gate fact lands after the row flips.

    Catch-up runs on every ``/workers`` poll, so a completion the ladder has not
    caught up with yet is a race, not a fault. Failing it here would turn a
    healthy hand-off into a red button.
    """
    persistence = FakeJobsPersistence()
    monkeypatch.setattr(server, "get_pipeline_jobs_persistence", lambda _client: persistence)

    await server._flag_completed_job_that_missed_its_gate(
        "interknotted",
        _row(age_seconds=5),
        job_key="frame_generation",
        target_phase=5,
    )

    assert persistence.updates == []
    assert captured == []


@pytest.mark.asyncio
async def test_a_row_with_no_readable_timestamp_is_left_alone(
    monkeypatch: pytest.MonkeyPatch,
    captured: list[str],
) -> None:
    """Age is the whole race guard; without it, do nothing."""
    persistence = FakeJobsPersistence()
    monkeypatch.setattr(server, "get_pipeline_jobs_persistence", lambda _client: persistence)
    row = _row(age_seconds=3600)
    row["updated_at"] = ""
    row.pop("completed_at", None)
    row.pop("created_at", None)

    await server._flag_completed_job_that_missed_its_gate(
        "interknotted", row, job_key="frame_generation", target_phase=5
    )

    assert persistence.updates == []


@pytest.mark.asyncio
async def test_a_persistence_failure_does_not_break_the_poll(
    monkeypatch: pytest.MonkeyPatch,
    captured: list[str],
) -> None:
    """This runs inside `GET /workers`. Recovery must never break the poll."""
    monkeypatch.setattr(
        server, "get_pipeline_jobs_persistence", lambda _client: FakeJobsPersistence(fail=True)
    )
    seen: list[str] = []
    monkeypatch.setattr(
        server,
        "log_exception_with_context",
        lambda _scope, event, _exc, **fields: seen.append(event),
    )

    await server._flag_completed_job_that_missed_its_gate(
        "interknotted",
        _row(age_seconds=3600),
        job_key="frame_generation",
        target_phase=5,
    )

    assert seen == ["gate_contradiction_mark_failed"]


@pytest.mark.asyncio
async def test_resolved_export_gate_contradiction_is_restored_to_complete(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    persistence = FakeJobsPersistence()
    monkeypatch.setattr(server, "get_pipeline_jobs_persistence", lambda _client: persistence)

    async def _failed(_project_id: str, job_key: str) -> dict:
        return {
            "job_key": job_key,
            "status": "error",
            "payload": {
                "gate_contradiction": {"job_key": "export", "target_phase": 7},
                "phaseNumbers": [7],
            },
            "message": "export reported complete but the gate it owes is still closed",
        }

    monkeypatch.setattr(server, "_failed_queue_job", _failed)

    await server._restore_resolved_gate_contradiction("expand_story")

    assert len(persistence.updates) == 1
    update = persistence.updates[0]
    assert update["status"] == "complete"
    assert update["job_key"] == "export"
    assert "gate_contradiction" not in update["payload"]
    assert update["payload"]["phaseNumbers"] == [7]


@pytest.mark.asyncio
async def test_ordinary_export_error_is_not_restored(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    persistence = FakeJobsPersistence()
    monkeypatch.setattr(server, "get_pipeline_jobs_persistence", lambda _client: persistence)

    async def _failed(_project_id: str, job_key: str) -> dict:
        return {
            "job_key": job_key,
            "status": "error",
            "payload": {"failure_cause": "xai_api"},
            "message": "provider failed",
        }

    monkeypatch.setattr(server, "_failed_queue_job", _failed)

    await server._restore_resolved_gate_contradiction("expand_story")

    assert persistence.updates == []
