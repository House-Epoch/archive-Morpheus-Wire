"""A job blocked on wallet balance must leave a visible trace.

`economy_preflight_gate` denial raises 402 and creates NO queue row, so the
Studio's workers panel has nothing to render. Worse, `_ensure_pipeline_catchup`
spawns auto-chained jobs with no HTTP caller waiting, so a project could simply
stop advancing with no error anywhere the user could see.
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

import pytest
from fastapi import HTTPException

import web.sidecar_app as server
from core.event_registry import KNOWN_EVENT_NAMES


BLOCKED_EVENT = "pipeline_job_blocked_insufficient_credits"


def test_blocked_event_is_registered() -> None:
    """core.logging drops unregistered event names, so this must be declared."""
    assert BLOCKED_EVENT in KNOWN_EVENT_NAMES


class _DeniedPreflight:
    allowed = False
    reason = "insufficient_credits"
    hold_id = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "allowed": False,
            "reason": "insufficient_credits",
            "estimated_cost_credits": 40,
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
    # The shortfall is what the user actually needs to act on.
    assert detail["shortCredits"] == 28

    blocked = _blocked_events(_denied_economy)
    assert blocked, "the block must be persisted, not only raised"
    row = blocked[0]
    # ERROR so core.logging persists it to morpheuswire_pipeline_events, which
    # the Studio reads via /api/projects/{id}/events.
    assert row["level"] == logging.ERROR
    assert row["short_credits"] == 28
    assert row["balance_credits"] == 12
    assert row["estimated_cost_credits"] == 40
    assert row["job_key"] == "frame_generation"
    assert "Top up 28 more" in row["message"]


def test_only_a_payment_block_is_absorbed_by_catchup() -> None:
    """Catch-up runs inside ordinary reads (/workers, /workspace, entity PATCH).

    Letting the spend block escape answered those with 402 -- so an unaffordable
    auto-chain broke the very panel that would have explained the stall. Only
    payment-required is absorbed; a queue outage or a bug must still propagate
    rather than masquerading as a quiet pause.
    """
    assert server._is_spend_block(HTTPException(status_code=402, detail="nope"))
    assert not server._is_spend_block(HTTPException(status_code=503, detail="queue down"))
    assert not server._is_spend_block(HTTPException(status_code=500, detail="bug"))
    assert not server._is_spend_block(HTTPException(status_code=409, detail="conflict"))
