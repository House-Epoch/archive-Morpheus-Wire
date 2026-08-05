"""Preflight must not double-debit the same pipeline_job_id hold.

Live audit (2026-07-25): retries created many held rows for one job key and
only one settlement path closed a single hold — wallet and holds table diverged.
"""
from __future__ import annotations

import asyncio

from core import economy


class FakePreflightPersistence:
    def __init__(self, *, balance: float = 1_000.0) -> None:
        self.balance = balance
        self.debits: list[tuple[float, str, str | None]] = []
        self.holds: list[dict] = []

    async def get_active_subscription(self, user_id):
        return None

    async def get_subscription_tier(self, tier_id):
        return None

    async def get_wallet(self, user_id):
        return {
            "balance_credits": self.balance,
            "lifetime_spent": 0,
            "lifetime_purchased": 0,
            "lifetime_granted": self.balance,
        }

    async def debit_credits(self, user_id, credits, kind, *, reference_id=None, **kwargs):
        self.debits.append((float(credits), kind, reference_id))
        self.balance -= float(credits)
        return {}

    async def create_hold(self, *, user_id, pipeline_job_id, hold_credits, **kwargs):
        row = {
            "id": f"hold-{len(self.holds) + 1}",
            "user_id": user_id,
            "pipeline_job_id": pipeline_job_id,
            "hold_credits": float(hold_credits),
            "status": "held",
            "tier_id": kwargs.get("tier_id", "payg"),
        }
        self.holds.append(row)
        return row

    async def get_active_hold_for_job(self, pipeline_job_id):
        for row in self.holds:
            if row["pipeline_job_id"] == pipeline_job_id and row["status"] == "held":
                return row
        return None


def _preflight(monkeypatch, persistence, job_id: str = "proj:outline"):
    monkeypatch.setenv("MORPHEUSWIRE_ECONOMY_ENABLED", "true")
    monkeypatch.setenv("MORPHEUSWIRE_ECONOMY_AUDIT_MODE", "false")
    monkeypatch.setattr(economy, "get_economy_persistence", lambda: persistence)
    return asyncio.run(
        economy.economy_preflight_gate(
            "user-1",
            job_id,
            estimated_base_cost_usd=1.0,
            min_hold_credits=5,
        )
    )


def test_second_preflight_reuses_open_hold_without_second_debit(monkeypatch):
    persistence = FakePreflightPersistence()

    first = _preflight(monkeypatch, persistence)
    assert first.allowed is True
    assert first.hold_id == "hold-1"
    assert len(persistence.debits) == 1
    assert len(persistence.holds) == 1

    second = _preflight(monkeypatch, persistence)
    assert second.allowed is True
    assert second.hold_id == "hold-1"
    assert len(persistence.debits) == 1
    assert len(persistence.holds) == 1
