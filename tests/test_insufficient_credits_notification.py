"""A job blocked on wallet balance must leave a visible trace.

`economy_preflight_gate` denial raises 402 and creates NO queue row, so the
Studio's workers panel has nothing to render. Worse, `_ensure_pipeline_catchup`
spawns auto-chained jobs with no HTTP caller waiting, so a project could simply
stop advancing with no error anywhere the user could see.
"""
from __future__ import annotations

import asyncio
import logging
from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import HTTPException

import web.sidecar_app as server
from core.event_registry import KNOWN_EVENT_NAMES


BLOCKED_EVENT = "pipeline_job_blocked_insufficient_credits"
QUOTA_EVENT = "pipeline_job_blocked_team_quota"
PREFLIGHT_EVENT = "pipeline_job_blocked_economy_preflight"


def test_blocked_events_are_registered() -> None:
    """core.logging drops unregistered event names, so these must be declared."""
    assert BLOCKED_EVENT in KNOWN_EVENT_NAMES
    assert QUOTA_EVENT in KNOWN_EVENT_NAMES
    assert PREFLIGHT_EVENT in KNOWN_EVENT_NAMES


class _DeniedPreflight:
    allowed = False
    reason = "insufficient_credits"
    hold_id = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "allowed": False,
            "reason": "insufficient_credits",
            "estimated_cost_credits": 40,
            # What the gate actually compares against: estimate + 20% buffer.
            "required_hold_credits": 48,
            "balance_credits": 12,
        }


@pytest.fixture()
def _denied_economy(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    """Force the preflight to deny and capture what gets evented."""
    import core.economy as economy

    async def _deny(*_args: Any, **_kwargs: Any) -> _DeniedPreflight:
        return _DeniedPreflight()

    monkeypatch.setattr(economy, "economy_preflight_gate", _deny)
    monkeypatch.setattr(economy, "estimate_base_cost_for_phases", lambda _phases: 1.0)
    monkeypatch.setattr(economy, "min_hold_credits_for_phases", lambda _phases: 1)

    captured: list[dict[str, Any]] = []
    real_log_event = server.log_event

    def _capture(logger: Any, level: int, event: str, **fields: Any) -> Any:
        captured.append({"level": level, "event": event, **fields})
        return real_log_event(logger, level, event, **fields)

    monkeypatch.setattr(server, "log_event", _capture)
    return captured


def _blocked_events(captured: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [row for row in captured if row.get("event") == BLOCKED_EVENT]


def test_insufficient_credits_is_evented_with_the_shortfall(
    monkeypatch: pytest.MonkeyPatch, _denied_economy: list[dict[str, Any]]
) -> None:
    monkeypatch.setattr(
        server, "current_request_user_ctx", lambda: {"id": "user-1", "email": "u@example.com"}
    )

    with pytest.raises(HTTPException) as excinfo:
        asyncio.run(server._spawn_pipeline_phase_job("frame_generation", 5))

    assert excinfo.value.status_code == 402
    detail = excinfo.value.detail
    assert detail["error"] == "insufficient_credits"
    # The shortfall must be measured against the buffered hold the gate
    # enforces (48), not the raw estimate (40). Quoting 28 here sent a blocked
    # user to top up an amount that still would not clear the gate.
    assert detail["shortCredits"] == 36

    blocked = _blocked_events(_denied_economy)
    assert blocked, "the block must be persisted, not only raised"
    row = blocked[0]
    # ERROR so core.logging persists it to morpheuswire_pipeline_events, which
    # the Studio reads via /api/projects/{id}/events.
    assert row["level"] == logging.ERROR
    assert row["short_credits"] == 36
    assert row["balance_credits"] == 12
    assert row["estimated_cost_credits"] == 40
    assert row["job_key"] == "frame_generation"
    assert row["required_hold_credits"] == 48
    assert "Top up 36 more" in row["message"]


def test_catchup_absorbs_only_recognised_spend_blocks() -> None:
    """Status code alone is not enough to classify a 402.

    `_spawn_pipeline_phase_job` raises 402 for the wallet refusal AND for
    `team_quota_exceeded`. Treating every 402 as insufficient credits logged the
    wrong cause for a quota stall. Anything unrecognised must keep propagating.
    """
    wallet = HTTPException(status_code=402, detail={"error": "insufficient_credits"})
    quota = HTTPException(status_code=402, detail={"error": "team_quota_exceeded"})

    assert server._spend_block_reason(wallet) == "insufficient_credits"
    assert server._spend_block_reason(quota) == "team_quota_exceeded"

    # A 402 we do not recognise is NOT absorbed -- it could be anything.
    preflight = HTTPException(status_code=402, detail={"error": "economy_preflight_blocked"})
    assert server._spend_block_reason(preflight) == "economy_preflight_blocked"

    assert server._spend_block_reason(HTTPException(status_code=402, detail={"error": "wat"})) is None
    assert server._spend_block_reason(HTTPException(status_code=402, detail="opaque")) is None
    # And non-payment failures always propagate.
    assert server._spend_block_reason(HTTPException(status_code=503, detail="queue down")) is None
    assert server._spend_block_reason(HTTPException(status_code=500, detail="bug")) is None
    assert (
        server._spend_block_reason(
            HTTPException(
                status_code=409,
                detail="Cannot price the complete frame_generation plan from Story Atom",
            )
        )
        == "storyatom_plan_unpriceable"
    )
    assert (
        server._spend_block_reason(
            HTTPException(
                status_code=409,
                detail={"error": "authoring_spend_binding_unavailable"},
            )
        )
        == "storyatom_plan_unpriceable"
    )


def test_a_hold_failure_is_not_reported_as_a_credit_shortfall(
    monkeypatch: pytest.MonkeyPatch, _denied_economy: list[dict[str, Any]]
) -> None:
    """`economy_preflight_gate` also denies with `hold_failed` -- a persistence
    fault, not a balance problem. Reporting that as "insufficient credits" sends
    a user with a healthy wallet off to buy credits they already have."""

    class _HoldFailed(_DeniedPreflight):
        reason = "hold_failed"

        def as_dict(self) -> dict[str, Any]:
            return {
                "allowed": False,
                "reason": "hold_failed",
                "estimated_cost_credits": 40,
                "required_hold_credits": 48,
                "balance_credits": 9000,
            }

    import core.economy as economy

    async def _deny(*_args: Any, **_kwargs: Any) -> _HoldFailed:
        return _HoldFailed()

    monkeypatch.setattr(economy, "economy_preflight_gate", _deny)
    monkeypatch.setattr(
        server, "current_request_user_ctx", lambda: {"id": "user-1", "email": "u@example.com"}
    )

    with pytest.raises(HTTPException) as excinfo:
        asyncio.run(server._spawn_pipeline_phase_job("frame_generation", 5))

    assert excinfo.value.status_code == 402
    assert excinfo.value.detail["error"] == "economy_preflight_blocked"
    # No shortfall is quoted, because there is no shortfall.
    assert excinfo.value.detail["shortCredits"] == 0
    assert "not a balance problem" in excinfo.value.detail["message"]
    assert excinfo.value.detail["displayMessage"] == excinfo.value.detail["message"]

    assert not _blocked_events(_denied_economy), "must not claim a credit shortfall"
    preflight = [r for r in _denied_economy if r.get("event") == PREFLIGHT_EVENT]
    assert preflight and "not a balance problem" in preflight[0]["message"]


def test_concurrent_queue_job_releases_new_hold_before_return(
    tmp_path: Any,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    project_dir = tmp_path / "project-a"
    project_dir.mkdir()
    events: list[str] = []

    class QueuePersistence:
        async def get_pipeline_job(self, _project_id: str, _job_name: str) -> None:
            return None

    active_reads = [
        [],
        [
            {
                "job_key": "preproduction_build",
                "status": "queued",
                "progress": 12,
                "message": "Queued elsewhere",
                "target_phase": 3,
                "created_at": "2026-08-17T00:00:00+00:00",
            }
        ],
    ]

    async def active_queue_jobs(_project_id: str) -> list[dict[str, Any]]:
        events.append(f"queue_read_{len(events)}")
        return active_reads.pop(0)

    monkeypatch.setattr(server, "_current_project_id", lambda: "project-a")
    monkeypatch.setattr(server, "_assert_project", lambda _project_id: project_dir)
    monkeypatch.setattr(server, "_queue_execution_enabled", lambda: True)
    monkeypatch.setattr(server, "_active_queue_jobs", active_queue_jobs)
    monkeypatch.setattr(
        server,
        "get_pipeline_jobs_persistence",
        lambda _client: QueuePersistence(),
    )
    monkeypatch.setattr(
        server,
        "current_request_user_ctx",
        lambda: {"id": "user-1", "email": "owner@example.test"},
    )

    import core.economy as economy
    import core.economy_settlement as settlement
    import core.quotas as quotas
    import pipeline.storyatom.legacy_v5 as legacy_v5

    async def resolve_team(_project_id: str) -> None:
        return None

    async def allow_quota(*_args: Any, **_kwargs: Any) -> Any:
        return SimpleNamespace(allowed=True)

    async def place_hold(*_args: Any, **_kwargs: Any) -> Any:
        events.append("hold_created")
        return SimpleNamespace(
            allowed=True,
            reason="hold_placed",
            hold_id="hold-race",
        )

    released: list[tuple[str, str, dict[str, Any]]] = []

    async def release_hold(
        hold_id: str,
        pipeline_job_id: str,
        **kwargs: Any,
    ) -> dict[str, Any]:
        events.append("hold_released")
        released.append((hold_id, pipeline_job_id, kwargs))
        return {"hold_id": hold_id}

    monkeypatch.setattr(quotas, "resolve_team_id_for_project", resolve_team)
    monkeypatch.setattr(quotas, "check_team_quota", allow_quota)
    monkeypatch.setattr(
        economy,
        "job_preflight_cost_for_phases",
        lambda *_args, **_kwargs: (1.0, 1),
    )
    monkeypatch.setattr(economy, "economy_preflight_gate", place_hold)
    monkeypatch.setattr(settlement, "release_hold", release_hold)
    monkeypatch.setattr(legacy_v5, "is_legacy_takeover_job", lambda *_args: False)

    result = asyncio.run(
        server._spawn_pipeline_phase_job("preproduction_build", 3)
    )

    assert result["status"] == "queued"
    assert result["message"] == "Queued elsewhere"
    assert released == [
        ("hold-race", "project-a:preproduction_build", {}),
    ]
    assert events == [
        "queue_read_0",
        "hold_created",
        "queue_read_2",
        "hold_released",
    ]
