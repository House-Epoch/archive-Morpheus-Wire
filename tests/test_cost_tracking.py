"""Tests for the Phase B.3 CostTracker consolidation module."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

import pytest

from core import cost_tracking


@dataclass
class _FakeContext:
    project_id: str | None = None
    team_id: str | None = None
    user_id: str | None = None
    tier: str | None = None


class _FakeTracker:
    """Captures the kwargs a record_* call was invoked with."""

    def __init__(self) -> None:
        self.flat_rate_calls: list[dict[str, Any]] = []
        self.token_usage_calls: list[dict[str, Any]] = []

    async def record_flat_rate_call(self, **kwargs: Any) -> None:
        self.flat_rate_calls.append(kwargs)

    async def record_token_usage(self, **kwargs: Any) -> None:
        self.token_usage_calls.append(kwargs)


@pytest.fixture
def fake_tracker_factory(monkeypatch: pytest.MonkeyPatch) -> _FakeTracker:
    """Replace the singleton and stub the schedule fn to await coros inline."""
    fake = _FakeTracker()
    cost_tracking.set_cost_tracker_for_testing(cost_tracking.CostTracker(tracker_factory=lambda: fake))

    captured: list[Any] = []

    def sync_schedule(coro: Any) -> None:
        captured.append(coro)
        # Drive the coroutine to completion without an event loop. The
        # _FakeTracker methods don't actually suspend so .send(None) finishes.
        try:
            coro.send(None)
        except StopIteration:
            pass

    monkeypatch.setattr(cost_tracking, "_schedule_fire_and_forget", sync_schedule)
    yield fake
    cost_tracking.set_cost_tracker_for_testing(None)


# ---------------------------------------------------------------------------
# resolve_attribution
# ---------------------------------------------------------------------------


def test_resolve_attribution_prefers_context(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("MORPHEUSWIRE_CURRENT_PROJECT_ID", raising=False)
    monkeypatch.setenv("MORPHEUSWIRE_CURRENT_PROJECT_ID", "from-env")
    ctx = _FakeContext(project_id="from-context", team_id="t1", user_id="u1", tier="pro")
    p, t, u, tier = cost_tracking.resolve_attribution(ctx)
    assert (p, t, u, tier) == ("from-context", "t1", "u1", "pro")


def test_resolve_attribution_env_fallback_when_context_blank(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_CURRENT_PROJECT_ID", "proj-42")
    monkeypatch.setenv("MORPHEUSWIRE_CURRENT_USER_ID", "user-9")
    monkeypatch.setenv("MORPHEUSWIRE_CURRENT_TEAM_ID", "team-3")
    p, t, u, tier = cost_tracking.resolve_attribution(_FakeContext())
    assert p == "proj-42"
    assert t == "team-3"
    assert u == "user-9"
    assert tier is None


def test_resolve_attribution_user_falls_through_to_owner_alias(monkeypatch: pytest.MonkeyPatch) -> None:
    for k in (
        "MORPHEUSWIRE_CURRENT_USER_ID",
        "MORPHEUSWIRE_OWNER_USER_ID",
    ):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("MORPHEUSWIRE_OWNER_USER_ID", "owner-fallback")
    _, _, u, _ = cost_tracking.resolve_attribution(None)
    assert u == "owner-fallback"


def test_resolve_attribution_uses_canonical_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_CURRENT_PROJECT_ID", "canonical")
    p, _, _, _ = cost_tracking.resolve_attribution(None)
    assert p == "canonical"


# ---------------------------------------------------------------------------
# CostTracker.record_replicate
# ---------------------------------------------------------------------------


def test_record_replicate_forwards_to_flat_rate_call(
    fake_tracker_factory: _FakeTracker,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_CURRENT_PROJECT_ID", "p")
    monkeypatch.setenv("MORPHEUSWIRE_CURRENT_TEAM_ID", "t")
    monkeypatch.setenv("MORPHEUSWIRE_CURRENT_USER_ID", "u")
    cost_tracking.get_cost_tracker().record_replicate(
        model="some-model",
        request_kind="image",
        per_call_multiplier=2.0,
        metadata={"resolution": "4K"},
    )
    assert len(fake_tracker_factory.flat_rate_calls) == 1
    call = fake_tracker_factory.flat_rate_calls[0]
    assert call["provider"] == "replicate"
    assert call["model"] == "some-model"
    assert call["project_id"] == "p"
    assert call["team_id"] == "t"
    assert call["user_id"] == "u"
    assert call["per_call_multiplier"] == 2.0
    assert call["metadata"] == {"resolution": "4K"}


def test_record_replicate_is_noop_when_tracker_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    # No tracker_factory override → real lookup → likely None in test env.
    cost_tracking.set_cost_tracker_for_testing(cost_tracking.CostTracker(tracker_factory=lambda: None))
    try:
        cost_tracking.get_cost_tracker().record_replicate(model="x", request_kind="image")
        # Should return cleanly with no exception.
    finally:
        cost_tracking.set_cost_tracker_for_testing(None)


# ---------------------------------------------------------------------------
# CostTracker.record_xai
# ---------------------------------------------------------------------------


class _FakeXaiResponse:
    """Mimics the shape extract_usage_from_response reads."""

    def __init__(self) -> None:
        self.id = "xai-req-1"
        # core.usage_tracking.extract_usage_from_response reads .usage.X
        self.usage = type(
            "Usage",
            (),
            {
                "prompt_tokens": 100,
                "completion_tokens": 200,
                "reasoning_tokens": 0,
                "cached_input_tokens": 0,
                "cost_in_usd_ticks": 123_456_789,
            },
        )()


def test_record_xai_forwards_usage(
    fake_tracker_factory: _FakeTracker,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_CURRENT_PROJECT_ID", "p")
    cost_tracking.get_cost_tracker().record_xai(
        response=_FakeXaiResponse(),
        model="grok-latest",
        request_kind="chat",
        cache_key="abc",
        metadata={"phase": "phase_2"},
    )
    assert len(fake_tracker_factory.token_usage_calls) == 1
    call = fake_tracker_factory.token_usage_calls[0]
    assert call["provider"] == "xai"
    assert call["model"] == "grok-latest"
    assert call["project_id"] == "p"
    assert call["prompt_cache_key"] == "abc"
    assert call["request_id"] == "xai-req-1"
    assert call["provider_cost_ticks"] == 123_456_789
    assert call["provider_reported_cost_usd"] == pytest.approx(0.0123456789)


def test_record_xai_accepts_deepseek_provider(
    fake_tracker_factory: _FakeTracker,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MORPHEUSWIRE_CURRENT_PROJECT_ID", "p")
    cost_tracking.get_cost_tracker().record_xai(
        response=_FakeXaiResponse(),
        model="deepseek-v4-flash",
        request_kind="chat",
        provider="deepseek",
    )
    call = fake_tracker_factory.token_usage_calls[0]
    assert call["provider"] == "deepseek"
    assert call["model"] == "deepseek-v4-flash"


def test_record_xai_skips_when_no_usage_returned(
    fake_tracker_factory: _FakeTracker,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _Empty:
        id = "x"
        usage = type("U", (), {"prompt_tokens": 0, "completion_tokens": 0, "reasoning_tokens": 0, "cached_input_tokens": 0})()
    cost_tracking.get_cost_tracker().record_xai(
        response=_Empty(),
        model="grok-latest",
        request_kind="chat",
    )
    # Zero-usage response should be skipped (no row).
    assert fake_tracker_factory.token_usage_calls == []


# ---------------------------------------------------------------------------
# Singleton
# ---------------------------------------------------------------------------


def test_singleton_is_stable() -> None:
    a = cost_tracking.get_cost_tracker()
    b = cost_tracking.get_cost_tracker()
    assert a is b


def test_set_for_testing_can_reset() -> None:
    cost_tracking.set_cost_tracker_for_testing(cost_tracking.CostTracker())
    cost_tracking.set_cost_tracker_for_testing(None)
    # Next get should reconstruct.
    fresh = cost_tracking.get_cost_tracker()
    assert isinstance(fresh, cost_tracking.CostTracker)
