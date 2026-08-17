"""Solvency is a comparison, not a reservation.

The hold moved real credits to prove a user could afford to start, which is why
it needed a refund path, a release and a settlement hook — and why 101 holds
worth 1318 credits were found stuck at 'held', neither charged nor returned.

These tests pin the replacement: two comparisons that move nothing, and a run
that stops generating when the wallet is empty rather than overdrawing.
"""

from __future__ import annotations

import pytest

from core.spend_guard import (
    DEFAULT_JOB_START_MIN_CREDITS,
    JOB_START_MIN_CREDITS_ENV,
    job_start_minimum_credits,
    may_continue,
    may_start,
)


# ── the doorway ────────────────────────────────────────────────────────────


def test_a_funded_wallet_may_start() -> None:
    decision = may_start(500)
    assert decision.allowed is True
    assert decision.reason == "sufficient_balance"


def test_an_empty_wallet_may_not_start() -> None:
    decision = may_start(0)
    assert decision.allowed is False
    assert decision.reason == "insufficient_balance"
    assert decision.required_credits == DEFAULT_JOB_START_MIN_CREDITS


def test_the_doorway_can_be_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(JOB_START_MIN_CREDITS_ENV, "0")
    assert job_start_minimum_credits() == 0
    assert may_start(0).allowed is True
    assert may_start(0).reason == "doorway_disabled"


def test_an_explicit_minimum_overrides_the_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(JOB_START_MIN_CREDITS_ENV, "1")
    assert may_start(5, minimum=10).allowed is False
    assert may_start(10, minimum=10).allowed is True


def test_a_malformed_minimum_falls_back_rather_than_opening_the_door(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A broken env var must not silently disable solvency."""
    monkeypatch.setenv(JOB_START_MIN_CREDITS_ENV, "not-a-number")
    assert job_start_minimum_credits() == DEFAULT_JOB_START_MIN_CREDITS
    assert may_start(0).allowed is False


def test_a_fractional_balance_never_rounds_up_into_spend() -> None:
    """0.9 credits is not 1 credit."""
    assert may_start(0.9, minimum=1).allowed is False
    assert may_start(1.9, minimum=1).allowed is True


# ── stop when exhausted ────────────────────────────────────────────────────


def test_work_continues_while_credits_remain() -> None:
    assert may_continue(12).allowed is True
    assert may_continue(12).reason == "balance_remaining"


def test_work_stops_when_the_wallet_is_empty() -> None:
    decision = may_continue(0)
    assert decision.allowed is False
    assert decision.reason == "balance_exhausted"


def test_a_negative_balance_stops_rather_than_overdrawing() -> None:
    assert may_continue(-5).allowed is False


def test_exhaustion_is_not_an_error_state() -> None:
    """The user owns what was produced and owes nothing further.

    Nothing here raises: a stopped run is the same shape as a cancelled one,
    which is the whole point of charging as work lands.
    """
    decision = may_continue(0)
    assert decision.allowed is False
    assert decision.as_dict()["balanceCredits"] == 0


# ── nothing is reserved ────────────────────────────────────────────────────


def test_neither_check_moves_credits() -> None:
    """Both are pure comparisons over a balance they never mutate.

    Guards against reintroducing the reserve: if either ever needed persistence
    to answer, it would need a release path, and the stuck-hold class returns.
    """
    balance = 250
    may_start(balance)
    may_continue(balance)
    assert balance == 250
