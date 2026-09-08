"""Execute turns of the Morpheus assistant open a persisted usage job and settle it.

2026-09-04 Production Audit, M-4: assistant LLM usage landed with a null
usage job and no settlement path selected it, while the agreement form told
the user "Rewrites (LLM usage)" would be charged.
"""
from __future__ import annotations

from typing import Any

import pytest

from core import economy_settlement
from core import usage_tracking
from pipeline.llm.morpheus_agent import MorpheusResult
from web import sidecar_chat_runtime as runtime


class _FakeTracker:
    _loop = None

    def __init__(self) -> None:
        self.started: list[dict[str, Any]] = []
        self.completed: list[tuple[str, str]] = []
        self.drained = 0

    async def start_job(self, **kwargs: Any) -> usage_tracking.UsageJobHandle:
        self.started.append(kwargs)
        return usage_tracking.UsageJobHandle(
            id=f"job-{len(self.started)}",
            project_id=kwargs.get("project_id"),
            team_id=None,
            user_id=kwargs.get("user_id"),
            job_type=kwargs["job_type"],
        )

    async def complete_job(self, handle: usage_tracking.UsageJobHandle, *, status: str = "succeeded", **_: Any) -> None:
        self.completed.append((handle.id, status))

    async def drain_pending(self) -> int:
        self.drained += 1
        return 0


@pytest.fixture
def tracker(monkeypatch: pytest.MonkeyPatch) -> _FakeTracker:
    fake = _FakeTracker()
    monkeypatch.setattr(runtime, "get_usage_tracker", lambda: fake)
    monkeypatch.setattr(usage_tracking, "get_usage_tracker", lambda: fake)
    return fake


def test_execute_turn_attaches_usage_job_and_settles(tracker: _FakeTracker, monkeypatch: pytest.MonkeyPatch) -> None:
    settlements: list[dict[str, Any]] = []

    async def fake_settle(user_id: str, pipeline_job_id: str, *, usage_job_id: str) -> dict[str, Any]:
        settlements.append({"user_id": user_id, "pipeline_job_id": pipeline_job_id, "usage_job_id": usage_job_id})
        return {"charged_credits": 1}

    monkeypatch.setattr(economy_settlement, "settle_postpaid_usage_job", fake_settle)
    seen_context: dict[str, Any] = {}

    def run() -> MorpheusResult:
        ctx = usage_tracking.get_current_context()
        seen_context.update({"usage_job_id": ctx.usage_job_id, "user_id": ctx.user_id})
        return MorpheusResult(text="done", intent="execute", action="executed", settlement={"display": "x"})

    result = runtime.run_agent_with_usage_job(project_id="proj_1", owner_user_id="user-1", mode="execute", run=run)

    assert tracker.started[0]["job_type"] == "morpheus_execute"
    assert tracker.started[0]["metadata"]["billing_mode"] == "postpaid_usage"
    assert seen_context == {"usage_job_id": "job-1", "user_id": "user-1"}
    assert tracker.completed == [("job-1", "succeeded")]
    assert tracker.drained == 1
    assert settlements == [{"user_id": "user-1", "pipeline_job_id": "proj_1:morpheus_execute", "usage_job_id": "job-1"}]
    assert result.settlement is not None
    assert result.settlement["llm_usage"] == {"usage_job_id": "job-1", "charge": {"charged_credits": 1}}


def test_suggest_turn_is_attributed_but_never_charged(tracker: _FakeTracker, monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_settle(*_a: Any, **_k: Any) -> dict[str, Any]:
        raise AssertionError("suggest turns must not settle")

    monkeypatch.setattr(economy_settlement, "settle_postpaid_usage_job", fake_settle)

    result = runtime.run_agent_with_usage_job(
        project_id="proj_1",
        owner_user_id="user-1",
        mode="suggest",
        run=lambda: MorpheusResult(text="plan", intent="suggest", action="planned"),
    )

    assert result.text == "plan"
    assert tracker.started[0]["job_type"] == "morpheus_chat"
    assert tracker.started[0]["metadata"]["billing_mode"] == "platform_absorbed"
    assert tracker.completed == [("job-1", "succeeded")]
    assert tracker.drained == 0


def test_display_uses_cumulative_settlement_not_quote_or_retry_delta(tracker, monkeypatch):
    async def settle(*args, **kwargs):
        return {"total_credits": 6, "charged_credits": 0, "already_charged": 6}
    monkeypatch.setattr(economy_settlement, "settle_postpaid_usage_job", settle)
    old = "Job total: 1 credits used (media + LLM)"
    result = runtime.run_agent_with_usage_job(
        project_id="p", owner_user_id="u", mode="execute",
        run=lambda: MorpheusResult(text=f"Panel updated.\n\n{old}.", intent="execute",
            settlement={"display": old, "job_total": 1}),
    )
    assert result.text == "Panel updated.\n\nAgent usage: 6 credits charged."
    assert result.settlement['llm_credits'] == 6
    assert 'job_total' not in result.settlement


def test_settlement_failure_is_reported_never_raised(tracker: _FakeTracker, monkeypatch: pytest.MonkeyPatch) -> None:
    async def fake_settle(*_a: Any, **_k: Any) -> dict[str, Any]:
        raise RuntimeError("wallet unavailable")

    monkeypatch.setattr(economy_settlement, "settle_postpaid_usage_job", fake_settle)

    result = runtime.run_agent_with_usage_job(
        project_id="proj_1",
        owner_user_id="user-1",
        mode="execute",
        run=lambda: MorpheusResult(text="done", intent="execute", action="executed", settlement={}),
    )

    assert result.settlement == {"llm_usage": {"usage_job_id": "job-1", "error": "RuntimeError"}}


def test_failed_run_closes_the_job_as_failed(tracker: _FakeTracker) -> None:
    def run() -> MorpheusResult:
        raise ValueError("agent exploded")

    with pytest.raises(ValueError):
        runtime.run_agent_with_usage_job(project_id="proj_1", owner_user_id="user-1", mode="execute", run=run)

    assert tracker.completed == [("job-1", "failed")]


def test_without_a_tracker_the_turn_still_runs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(runtime, "get_usage_tracker", lambda: None)
    result = runtime.run_agent_with_usage_job(
        project_id="p", owner_user_id=None, mode="execute", run=lambda: MorpheusResult(text="ok", intent="execute", action="executed")
    )
    assert result.text == "ok"
