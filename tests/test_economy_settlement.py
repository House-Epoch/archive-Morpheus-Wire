"""Settlement tests — the hold ↔ token_usage join and the refund/overage paths.

Regression context (2026-07-06): holds are keyed by the composite
"{project_id}:{job_key}" (sidecar preflight), but token_usage rows carry a
usage_jobs UUID in usage_job_id. The original sum_job_cost filtered
token_usage by the composite key directly, matched nothing, and settled every
job at $0 — refunding the full hold. The fix resolves the composite key to
usage_jobs UUIDs via the (project_id, run_id=job_key) join the worker writes.
"""
from __future__ import annotations

import asyncio

import pytest

from persistence.economy import Economy


PROJECT = "proj-abc"
JOB_KEY = "phase6_video"
USAGE_JOB_UUID = "11111111-1111-1111-1111-111111111111"
CHILD_JOB_UUID = "22222222-2222-2222-2222-222222222222"


class FakeEconomy(Economy):
    """Economy mixin over a canned select_rows — no Supabase."""

    def __init__(self) -> None:  # noqa: super-init-not-called - no transport
        self.usage_jobs = [
            {"id": USAGE_JOB_UUID, "project_id": PROJECT, "run_id": JOB_KEY},
            {"id": CHILD_JOB_UUID, "project_id": PROJECT, "run_id": JOB_KEY},
        ]
        self.token_usage = [
            {"usage_job_id": USAGE_JOB_UUID, "estimated_cost_usd": 0.40},
            {"usage_job_id": CHILD_JOB_UUID, "estimated_cost_usd": 0.25},
            # Unrelated run — must not be included.
            {"usage_job_id": "33333333-3333-3333-3333-333333333333", "estimated_cost_usd": 9.99},
        ]

    async def select_rows(self, table, *, filters=None, columns=None):
        filters = filters or {}
        if table == "morpheuswire_usage_jobs":
            project = str(filters.get("project_id", "")).removeprefix("eq.")
            run_id = str(filters.get("run_id", "")).removeprefix("eq.")
            return [
                row for row in self.usage_jobs
                if row["project_id"] == project and row["run_id"] == run_id
            ]
        if table == "morpheuswire_token_usage":
            id_filter = str(filters.get("usage_job_id", ""))
            if id_filter.startswith("in.("):
                wanted = set(id_filter[4:-1].split(","))
            else:
                wanted = {id_filter.removeprefix("eq.")}
            return [row for row in self.token_usage if row["usage_job_id"] in wanted]
        return []


def test_sum_job_cost_resolves_composite_key_to_usage_job_uuids():
    persistence = FakeEconomy()
    total = asyncio.run(persistence.sum_job_cost(f"{PROJECT}:{JOB_KEY}"))
    assert total == pytest.approx(0.65)


def test_sum_job_cost_accepts_raw_usage_job_uuid():
    persistence = FakeEconomy()
    total = asyncio.run(persistence.sum_job_cost(USAGE_JOB_UUID))
    assert total == pytest.approx(0.40)


def test_sum_job_cost_unknown_job_is_zero():
    persistence = FakeEconomy()
    assert asyncio.run(persistence.sum_job_cost("other-proj:unknown_job")) == 0.0


class FakeSettlementPersistence:
    """Just enough surface for core.economy_settlement.settle_job."""

    def __init__(self, *, hold_credits: float, actual_cost: float) -> None:
        self.hold = {
            "id": "hold-1",
            "user_id": "user-1",
            "status": "held",
            "hold_credits": hold_credits,
            "tier_id": "creator",
            "api_markup_rate": 0.35,
        }
        self.actual_cost = actual_cost
        self.credits: list[tuple[float, str]] = []
        self.debits: list[tuple[float, str]] = []
        self.settled_with: dict | None = None

    async def get_hold(self, hold_id):
        return dict(self.hold)

    async def sum_job_cost(self, pipeline_job_id):
        return self.actual_cost

    async def credit_credits(self, user_id, credits, kind, **kwargs):
        self.credits.append((credits, kind))
        return {}

    async def debit_credits(self, user_id, credits, kind, **kwargs):
        self.debits.append((credits, kind))
        return {}

    async def settle_hold(self, hold_id, *, actual_cost_usd, settled_credits):
        self.settled_with = {
            "actual_cost_usd": actual_cost_usd,
            "settled_credits": settled_credits,
        }
        return [{}]


def _run_settle(monkeypatch, persistence):
    from core import economy_settlement

    monkeypatch.setenv("MORPHEUSWIRE_ECONOMY_ENABLED", "true")
    monkeypatch.setattr(
        economy_settlement, "get_economy_persistence", lambda: persistence
    )
    return asyncio.run(economy_settlement.settle_job("hold-1", f"{PROJECT}:{JOB_KEY}"))


def test_settle_refunds_excess_without_marker_debit(monkeypatch):
    # Held 1.62 credits, actual cost $0.65 → 0.8775 credits at 35% markup.
    persistence = FakeSettlementPersistence(hold_credits=1.62, actual_cost=0.65)
    result = _run_settle(monkeypatch, persistence)

    assert result["refunded"] == pytest.approx(1.62 - 0.65 * 1.35)
    assert persistence.credits == [(pytest.approx(1.62 - 0.65 * 1.35), "hold_release")]
    # The 0.01 "ledger marker" debit is gone — settlement must not charge
    # anything beyond the hold when actuals came in under it.
    assert persistence.debits == []
    assert persistence.settled_with["settled_credits"] == pytest.approx(0.65 * 1.35)


def test_settle_debits_overage(monkeypatch):
    persistence = FakeSettlementPersistence(hold_credits=0.50, actual_cost=0.65)
    result = _run_settle(monkeypatch, persistence)

    overage = 0.65 * 1.35 - 0.50
    assert result["overage"] == pytest.approx(overage)
    assert persistence.debits == [(pytest.approx(overage), "job_settle")]
    assert persistence.credits == []
