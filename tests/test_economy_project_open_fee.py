"""Project-open fee tests — the flat ~$3 = 50-credit charge at creation.

Covers the enabled/audit/disabled semantics of charge_project_open_fee and
the ratio derivation from the financial model anchor.
"""
from __future__ import annotations

import asyncio

import pytest

from core import economy
from core.financials import USD_PER_CREDIT_PAYG


class FakeOpenFeePersistence:
    def __init__(self, *, balance: float, debit_raises: Exception | None = None) -> None:
        self.balance = balance
        self.debit_raises = debit_raises
        self.debits: list[tuple[float, str, str | None]] = []
        self.credits: list[tuple[float, str, str | None]] = []

    async def get_active_subscription(self, user_id):
        return None

    async def get_subscription_tier(self, tier_id):
        return None

    async def get_wallet(self, user_id):
        return {"balance_credits": self.balance}

    async def debit_credits(self, user_id, credits, kind, *, reference_id=None, **kwargs):
        if self.debit_raises is not None:
            raise self.debit_raises
        self.debits.append((credits, kind, reference_id))
        return {}

    async def credit_credits(self, user_id, credits, kind, *, reference_id=None, **kwargs):
        self.credits.append((credits, kind, reference_id))
        return {}


def _charge(monkeypatch, persistence, *, enabled="true", audit="false"):
    monkeypatch.setenv("MORPHEUSWIRE_ECONOMY_ENABLED", enabled)
    monkeypatch.setenv("MORPHEUSWIRE_ECONOMY_AUDIT_MODE", audit)
    monkeypatch.setattr(economy, "get_economy_persistence", lambda: persistence)
    return asyncio.run(economy.charge_project_open_fee("user-1", "proj-1"))


def test_open_fee_is_3_dollars_at_payg_rate():
    # $3 / $0.06 = 50 credits.
    assert economy.project_open_fee_credits() == pytest.approx(3.0 / USD_PER_CREDIT_PAYG)
    assert economy.project_open_fee_credits() == pytest.approx(50.0)


def test_open_fee_is_always_whole_credits(monkeypatch):
    """Wallets move in whole credits — a non-round fee env ceils to an int."""
    monkeypatch.setenv("MORPHEUSWIRE_PROJECT_OPEN_FEE_USD", "2.99")
    fee = economy.project_open_fee_credits()
    assert fee == float(int(fee))
    assert fee == 50.0  # ceil(2.99 / 0.06) = ceil(49.83)


def test_open_fee_charges_wallet(monkeypatch):
    persistence = FakeOpenFeePersistence(balance=100.0)
    result = _charge(monkeypatch, persistence)
    assert result["allowed"] is True
    assert result["charged"] is True
    assert result["balance_credits"] == pytest.approx(50.0)
    assert persistence.debits == [(pytest.approx(50.0), "project_open", "proj-1")]


def test_open_fee_blocks_when_insufficient(monkeypatch):
    persistence = FakeOpenFeePersistence(balance=10.0)
    result = _charge(monkeypatch, persistence)
    assert result["allowed"] is False
    assert result["reason"] == "insufficient_credits"
    assert persistence.debits == []


def test_open_fee_audit_mode_allows_without_charge(monkeypatch):
    persistence = FakeOpenFeePersistence(balance=10.0)
    result = _charge(monkeypatch, persistence, audit="true")
    assert result["allowed"] is True
    assert result["charged"] is False
    assert result["reason"] == "audit:insufficient_credits"


def test_open_fee_disabled_economy_is_free(monkeypatch):
    persistence = FakeOpenFeePersistence(balance=0.0)
    result = _charge(monkeypatch, persistence, enabled="false")
    assert result["allowed"] is True
    assert result["charged"] is False
    assert persistence.debits == []


def test_open_fee_debit_failure_blocks_when_enforcing(monkeypatch):
    persistence = FakeOpenFeePersistence(balance=100.0, debit_raises=RuntimeError("rpc down"))
    result = _charge(monkeypatch, persistence)
    assert result["allowed"] is False
    assert result["reason"] == "debit_failed"


def test_open_fee_refund(monkeypatch):
    persistence = FakeOpenFeePersistence(balance=100.0)
    monkeypatch.setattr(economy, "get_economy_persistence", lambda: persistence)
    asyncio.run(economy.refund_project_open_fee("user-1", "proj-1", 50.0))
    assert persistence.credits == [(pytest.approx(50.0), "refund", "proj-1")]


def test_stage_labels_humanize_job_refs():
    assert economy.stage_label_from_job_ref("proj_x_01abc:video_generation") == "Video renders"
    assert economy.stage_label_from_job_ref("proj_x_01abc:reference_build") == "Reference renders"
    assert economy.stage_label_from_job_ref("proj_x_01abc:phase_6") == "Phase 6"
    assert economy.stage_label_from_job_ref("proj_x_01abc:custom_odd_key") == "Custom odd key"
    assert economy.stage_label_from_job_ref("") == "Pipeline run"
    assert economy.stage_label_from_job_ref(None) == "Pipeline run"


def test_economy_defaults_are_enforcing(monkeypatch):
    monkeypatch.delenv("MORPHEUSWIRE_ECONOMY_ENABLED", raising=False)
    monkeypatch.delenv("MORPHEUSWIRE_ECONOMY_AUDIT_MODE", raising=False)
    assert economy.economy_enabled() is True
    assert economy.economy_audit_mode() is False
