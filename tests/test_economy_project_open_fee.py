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
        self.holds: list[dict] = []
        self.released: list[str] = []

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

    async def create_hold(self, *, user_id, pipeline_job_id, hold_credits, **kwargs):
        row = {
            "id": f"hold-{len(self.holds) + 1}",
            "user_id": user_id,
            "pipeline_job_id": pipeline_job_id,
            "hold_credits": hold_credits,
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

    async def release_hold(self, hold_id):
        for row in self.holds:
            if row["id"] == hold_id:
                row["status"] = "released"
        self.released.append(hold_id)
        return [{}]


def _charge(monkeypatch, persistence, *, enabled="true", audit="false"):
    monkeypatch.setenv("MORPHEUSWIRE_ECONOMY_ENABLED", enabled)
    monkeypatch.setenv("MORPHEUSWIRE_ECONOMY_AUDIT_MODE", audit)
    monkeypatch.setattr(economy, "get_economy_persistence", lambda: persistence)
    return asyncio.run(economy.charge_project_open_fee("user-1", "proj-1"))


def test_startup_reserve_is_five_credits():
    """A reserve is a solvency check, not a price.

    It was $3.00 / $0.06 = 50 credits, which reserved more than a whole
    4-beat outline+graph run consumes and locked users out of their own
    wallet. Now expressed directly in credits.
    """
    assert economy.project_open_fee_credits() == 5.0
    assert economy.project_open_fee_usd() == pytest.approx(5 * USD_PER_CREDIT_PAYG)


def test_startup_reserve_is_always_whole_credits(monkeypatch):
    """Wallets move in whole credits — a fractional override ceils."""
    monkeypatch.setenv("MORPHEUSWIRE_PROJECT_OPEN_FEE_CREDITS", "4.2")
    fee = economy.project_open_fee_credits()
    assert fee == float(int(fee))
    assert fee == 5.0


def test_startup_reserve_override_and_disable(monkeypatch):
    monkeypatch.setenv("MORPHEUSWIRE_PROJECT_OPEN_FEE_CREDITS", "12")
    assert economy.project_open_fee_credits() == 12.0
    monkeypatch.setenv("MORPHEUSWIRE_PROJECT_OPEN_FEE_CREDITS", "0")
    assert economy.project_open_fee_credits() == 0.0


def test_open_fee_charges_wallet(monkeypatch):
    persistence = FakeOpenFeePersistence(balance=100.0)
    result = _charge(monkeypatch, persistence)
    assert result["allowed"] is True
    assert result["charged"] is True
    assert result["balance_credits"] == pytest.approx(95.0)
    assert persistence.debits == [(pytest.approx(5.0), "project_open", "proj-1")]


def test_open_fee_blocks_when_insufficient(monkeypatch):
    persistence = FakeOpenFeePersistence(balance=2.0)
    result = _charge(monkeypatch, persistence)
    assert result["allowed"] is False
    assert result["reason"] == "insufficient_credits"
    assert persistence.debits == []


def test_open_fee_audit_mode_allows_without_charge(monkeypatch):
    persistence = FakeOpenFeePersistence(balance=2.0)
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
    asyncio.run(economy.refund_project_open_fee("user-1", "proj-1", 5.0))
    assert persistence.credits == [(pytest.approx(5.0), "refund", "proj-1")]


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


# ---------------------------------------------------------------------------
# The open fee is a RESERVE, not a sale.
#
# It exists so a project cannot be opened against a wallet that could never
# fund it. What the user actually owes is their real LLM/media usage, billed
# per generation with markup. So the 50 credits must come back once real spend
# starts being billed -- otherwise the user pays the open fee AND their usage.
# ---------------------------------------------------------------------------


def test_open_fee_records_a_releasable_hold(monkeypatch):
    persistence = FakeOpenFeePersistence(balance=500)
    result = _charge(monkeypatch, persistence)

    assert result["charged"] is True
    assert len(persistence.holds) == 1
    hold = persistence.holds[0]
    assert hold["pipeline_job_id"] == economy.project_open_reserve_ref("proj-1")
    assert hold["hold_credits"] == economy.project_open_fee_credits()
    assert hold["status"] == "held"


def test_open_reserve_is_returned_when_usage_starts_billing(monkeypatch):
    persistence = FakeOpenFeePersistence(balance=500)
    _charge(monkeypatch, persistence)
    persistence.credits.clear()

    monkeypatch.setattr(economy, "get_economy_persistence", lambda: persistence)
    released = asyncio.run(economy.release_project_open_reserve("proj-1"))

    assert released == {"project_id": "proj-1", "user_id": "user-1", "credits": 5}
    assert persistence.credits == [(5, "hold_release", "proj-1")]
    assert persistence.holds[0]["status"] == "released"


def test_open_reserve_release_is_idempotent(monkeypatch):
    persistence = FakeOpenFeePersistence(balance=500)
    _charge(monkeypatch, persistence)
    monkeypatch.setattr(economy, "get_economy_persistence", lambda: persistence)

    asyncio.run(economy.release_project_open_reserve("proj-1"))
    persistence.credits.clear()
    second = asyncio.run(economy.release_project_open_reserve("proj-1"))

    # A second settle on the same project must not refund the reserve twice.
    assert second is None
    assert persistence.credits == []


def test_open_reserve_release_noops_for_unknown_project(monkeypatch):
    persistence = FakeOpenFeePersistence(balance=500)
    monkeypatch.setenv("MORPHEUSWIRE_ECONOMY_ENABLED", "true")
    monkeypatch.setattr(economy, "get_economy_persistence", lambda: persistence)

    assert asyncio.run(economy.release_project_open_reserve("never-opened")) is None
    assert persistence.credits == []


def test_open_reserve_release_is_whole_credits(monkeypatch):
    persistence = FakeOpenFeePersistence(balance=500)
    _charge(monkeypatch, persistence)
    monkeypatch.setattr(economy, "get_economy_persistence", lambda: persistence)

    released = asyncio.run(economy.release_project_open_reserve("proj-1"))

    assert isinstance(released["credits"], int)


# ---------------------------------------------------------------------------
# Per-phase reserve floors (PHASE_MIN_HOLD_CREDITS).
# ---------------------------------------------------------------------------


def test_no_phase_carries_a_hold_floor():
    """The 5-credit reserve is a project-startup concept, not a per-phase one.

    Phase holds come from the cost estimate plus buffer and settle back down.
    """
    assert economy.PHASE_MIN_HOLD_CREDITS == {}
    for phases in ([1], [1, 3], [3, 4], [], None, ["x", None, 1]):
        assert economy.min_hold_credits_for_phases(phases) == 0


def test_cost_estimates_stay_honest():
    """The floor is expressed in credits, not by inflating the USD estimate.

    A 4-beat outline really costs ~$0.038 in Grok (measured over four live
    runs); the phase-1 estimate must keep reflecting that.
    """
    assert economy.PHASE_BASE_COST_ESTIMATES_USD[1] == 0.05
