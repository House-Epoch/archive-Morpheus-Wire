"""Every account starts with a wallet and a signup bonus.

A wallet row was only ever created as a side effect of a credit movement, and
the only movement that ran automatically was the trial grant in
/auth/bootstrap, gated on `role == "trial"`. Live on 2026-07-25: 21 members,
9 of whom had signed in, and exactly 1 wallet in the table. The admin console
reads that table, so 20 members were invisible and could not be granted
credits at all.

The grants are also genuinely once-per-user now. `economy_credit_credits`
ADDS to the balance -- it upserts the wallet row, it does not dedupe the grant
-- so the trial path, which ran on every bootstrap and was commented
"idempotent (upsert)", topped a returning trial user up on every sign-in.
"""
from __future__ import annotations

from typing import Any

import pytest

from core import economy


class _FakePersistence:
    """Records credit_credits calls and serves them back as ledger rows."""

    def __init__(self) -> None:
        self.transactions: list[dict[str, Any]] = []

    async def list_transactions(
        self, user_id: str, *, limit: int = 50, offset: int = 0, kind: str | None = None
    ) -> list[dict[str, Any]]:
        rows = [
            t for t in self.transactions
            if t["user_id"] == user_id and (kind is None or t["kind"] == kind)
        ]
        return rows[:limit]

    async def credit_credits(
        self, user_id: str, credits: float, kind: str, **kw: Any
    ) -> dict[str, Any]:
        row = {"user_id": user_id, "credits": credits, "kind": kind, **kw}
        self.transactions.append(row)
        return row


@pytest.fixture
def persistence(monkeypatch):
    fake = _FakePersistence()
    monkeypatch.setattr(economy, "get_economy_persistence", lambda: fake)
    return fake


def test_the_default_bonus_is_five_hundred(monkeypatch):
    monkeypatch.delenv(economy.SIGNUP_BONUS_CREDITS_ENV, raising=False)
    assert economy.signup_bonus_credits() == 500.0


def test_the_bonus_is_env_overridable(monkeypatch):
    monkeypatch.setenv(economy.SIGNUP_BONUS_CREDITS_ENV, "250")
    assert economy.signup_bonus_credits() == 250.0


def test_a_garbage_override_falls_back_to_the_default(monkeypatch):
    monkeypatch.setenv(economy.SIGNUP_BONUS_CREDITS_ENV, "lots")
    assert economy.signup_bonus_credits() == 500.0


@pytest.mark.asyncio
async def test_a_new_account_gets_the_bonus(persistence):
    granted = await economy.grant_signup_bonus("user-1")

    assert granted is not None
    assert granted["credits"] == 500.0
    assert granted["kind"] == "signup_bonus"


@pytest.mark.asyncio
async def test_the_bonus_is_granted_exactly_once(persistence):
    first = await economy.grant_signup_bonus("user-1")
    second = await economy.grant_signup_bonus("user-1")
    third = await economy.grant_signup_bonus("user-1")

    assert first is not None
    assert second is None and third is None
    bonuses = [t for t in persistence.transactions if t["kind"] == "signup_bonus"]
    assert len(bonuses) == 1


@pytest.mark.asyncio
async def test_the_bonus_is_per_user(persistence):
    await economy.grant_signup_bonus("user-1")
    await economy.grant_signup_bonus("user-2")

    assert len({t["user_id"] for t in persistence.transactions}) == 2


@pytest.mark.asyncio
async def test_trial_credits_no_longer_top_up_on_every_sign_in(persistence):
    """The bug the shared once-only path fixes."""
    for _ in range(5):
        await economy.grant_trial_credits("trial-user")

    grants = [t for t in persistence.transactions if t["kind"] == "trial_grant"]
    assert len(grants) == 1


@pytest.mark.asyncio
async def test_a_trial_user_gets_both_grants_but_each_once(persistence):
    for _ in range(3):
        await economy.grant_signup_bonus("trial-user")
        await economy.grant_trial_credits("trial-user")

    kinds = sorted(t["kind"] for t in persistence.transactions)
    assert kinds == ["signup_bonus", "trial_grant"]


@pytest.mark.asyncio
async def test_a_zero_bonus_grants_nothing(persistence, monkeypatch):
    monkeypatch.setenv(economy.SIGNUP_BONUS_CREDITS_ENV, "0")
    assert await economy.grant_signup_bonus("user-1") is None
    assert persistence.transactions == []


@pytest.mark.asyncio
async def test_a_ledger_failure_does_not_break_bootstrap(persistence, monkeypatch):
    """Bootstrap must still return a viewer if the economy backend is down."""

    async def _boom(*a: Any, **kw: Any):
        raise RuntimeError("postgrest down")

    monkeypatch.setattr(persistence, "list_transactions", _boom)
    assert await economy.grant_signup_bonus("user-1") is None


@pytest.mark.asyncio
async def test_no_economy_backend_is_a_no_op(monkeypatch):
    monkeypatch.setattr(economy, "get_economy_persistence", lambda: None)
    assert await economy.grant_signup_bonus("user-1") is None
