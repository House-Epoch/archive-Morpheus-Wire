"""Opening a project is a balance check, not a transaction.

It used to be a reserve: debit 5 credits, write a hold row, then give them back
once real usage started settling. Four moving parts — a debit, a hold, a refund
path for failed creation, and a settlement hook to trigger the release — all to
answer a question a comparison answers. Every one of them was a way to strand a
user's balance, and holds stranded at 'held' is exactly what happened.

Now: compare the balance to the minimum, allow or refuse, touch nothing. What
the user owes is their actual LLM and media usage, billed by the per-job
hold/settle path.

`release_project_open_reserve` stays covered below because projects opened
before this change still hold real credits and must still be able to get them
back.
"""
from __future__ import annotations

import asyncio

import pytest

from core import economy
from core.financials import USD_PER_CREDIT_PAYG


class FakeOpenFeePersistence:
    def __init__(self, *, balance: float) -> None:
        self.balance = balance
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


def _check(monkeypatch, persistence, *, enabled="true", audit="false"):
    monkeypatch.setenv("MORPHEUSWIRE_ECONOMY_ENABLED", enabled)
    monkeypatch.setenv("MORPHEUSWIRE_ECONOMY_AUDIT_MODE", audit)
    monkeypatch.setattr(economy, "get_economy_persistence", lambda: persistence)
    return asyncio.run(economy.require_project_open_balance("user-1", "proj-1"))


# ---------------------------------------------------------------------------
# The minimum itself
# ---------------------------------------------------------------------------


def test_the_minimum_is_five_credits():
    assert economy.project_open_minimum_credits() == 5.0


def test_the_minimum_is_always_whole_credits(monkeypatch):
    """Wallets are compared in whole credits — a fractional override ceils."""
    monkeypatch.setenv("MORPHEUSWIRE_PROJECT_OPEN_FEE_CREDITS", "4.2")
    minimum = economy.project_open_minimum_credits()
    assert minimum == float(int(minimum))
    assert minimum == 5.0


def test_the_minimum_can_be_overridden_or_switched_off(monkeypatch):
    monkeypatch.setenv("MORPHEUSWIRE_PROJECT_OPEN_FEE_CREDITS", "12")
    assert economy.project_open_minimum_credits() == 12.0
    monkeypatch.setenv("MORPHEUSWIRE_PROJECT_OPEN_FEE_CREDITS", "0")
    assert economy.project_open_minimum_credits() == 0.0


# ---------------------------------------------------------------------------
# The check moves nothing
# ---------------------------------------------------------------------------


def test_a_funded_wallet_opens_a_project_and_keeps_every_credit(monkeypatch):
    persistence = FakeOpenFeePersistence(balance=100.0)

    result = _check(monkeypatch, persistence)

    assert result["allowed"] is True
    assert result["charged"] is False
    assert result["balance_credits"] == pytest.approx(100.0), "the balance moved"
    assert persistence.debits == [], "a credit was taken to open a project"
    assert persistence.holds == [], "a reserve hold was written"


def test_exactly_the_minimum_is_enough(monkeypatch):
    """`>= minimum`, not `> minimum` — 5 credits must open a project."""
    persistence = FakeOpenFeePersistence(balance=5.0)

    result = _check(monkeypatch, persistence)

    assert result["allowed"] is True
    assert persistence.debits == []


def test_a_balance_under_the_minimum_is_refused(monkeypatch):
    persistence = FakeOpenFeePersistence(balance=4.0)

    result = _check(monkeypatch, persistence)

    assert result["allowed"] is False
    assert result["reason"] == "insufficient_credits"
    assert result["required_credits"] == 5.0
    assert persistence.debits == []


def test_a_refused_open_leaves_no_ledger_trace(monkeypatch):
    persistence = FakeOpenFeePersistence(balance=0.0)

    _check(monkeypatch, persistence)

    assert persistence.debits == []
    assert persistence.credits == []
    assert persistence.holds == []


def test_audit_mode_allows_an_underfunded_wallet(monkeypatch):
    persistence = FakeOpenFeePersistence(balance=2.0)

    result = _check(monkeypatch, persistence, audit="true")

    assert result["allowed"] is True
    assert result["reason"] == "audit:insufficient_credits"


def test_a_disabled_economy_opens_anything(monkeypatch):
    persistence = FakeOpenFeePersistence(balance=0.0)

    result = _check(monkeypatch, persistence, enabled="false")

    assert result["allowed"] is True
    assert persistence.debits == []


def test_there_is_no_charge_path_left_to_call():
    """The reserve is gone, not merely unused.

    Leaving `charge_project_open_fee` importable invites a caller to reinstate
    the debit without reinstating the release that gives it back.
    """
    assert not hasattr(economy, "charge_project_open_fee")
    assert not hasattr(economy, "refund_project_open_fee")


# ---------------------------------------------------------------------------
# Legacy drain: reserves placed before the change must still come back.
# ---------------------------------------------------------------------------


def _legacy_reserve(persistence) -> None:
    """A reserve exactly as the old charge path wrote it."""
    persistence.holds.append({
        "id": "hold-legacy",
        "user_id": "user-1",
        "pipeline_job_id": economy.project_open_reserve_ref("proj-1"),
        "hold_credits": 5,
        "status": "held",
        "tier_id": "payg",
    })


def test_a_reserve_from_before_the_change_is_still_returned(monkeypatch):
    persistence = FakeOpenFeePersistence(balance=500)
    _legacy_reserve(persistence)
    monkeypatch.setenv("MORPHEUSWIRE_ECONOMY_ENABLED", "true")
    monkeypatch.setattr(economy, "get_economy_persistence", lambda: persistence)

    released = asyncio.run(economy.release_project_open_reserve("proj-1"))

    assert released == {"project_id": "proj-1", "user_id": "user-1", "credits": 5}
    assert persistence.credits == [(5, "hold_release", "proj-1")]
    assert persistence.holds[0]["status"] == "released"


def test_the_legacy_release_is_idempotent(monkeypatch):
    persistence = FakeOpenFeePersistence(balance=500)
    _legacy_reserve(persistence)
    monkeypatch.setenv("MORPHEUSWIRE_ECONOMY_ENABLED", "true")
    monkeypatch.setattr(economy, "get_economy_persistence", lambda: persistence)

    asyncio.run(economy.release_project_open_reserve("proj-1"))
    persistence.credits.clear()
    second = asyncio.run(economy.release_project_open_reserve("proj-1"))

    assert second is None
    assert persistence.credits == []


def test_a_project_opened_after_the_change_has_nothing_to_release(monkeypatch):
    """The normal case now: the check wrote no hold, so the drain no-ops."""
    persistence = FakeOpenFeePersistence(balance=500)
    _check(monkeypatch, persistence)

    assert asyncio.run(economy.release_project_open_reserve("proj-1")) is None
    assert persistence.credits == []


# ---------------------------------------------------------------------------
# Unchanged neighbours
# ---------------------------------------------------------------------------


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


def test_no_phase_carries_a_hold_floor():
    """The 5-credit minimum is a project-startup concept, not a per-phase one."""
    assert economy.PHASE_MIN_HOLD_CREDITS == {}
    for phases in ([1], [1, 3], [3, 4], [], None, ["x", None, 1]):
        assert economy.min_hold_credits_for_phases(phases) == 0


def test_cost_estimates_stay_honest():
    """A 4-beat outline really costs ~$0.038 in Grok, measured over four runs."""
    assert economy.PHASE_BASE_COST_ESTIMATES_USD[1] == 0.05
    assert USD_PER_CREDIT_PAYG > 0


def test_export_preflight_never_holds_credits_for_local_assembly():
    """Phase 7 packages durable files; it does not call a paid provider."""
    assert economy.estimate_base_cost_for_phases([7]) == 0.50
    assert economy.job_preflight_cost_for_phases("export", [7]) == (0.0, 0)


def test_paid_or_unknown_jobs_keep_the_protective_preflight_estimate():
    assert economy.job_preflight_cost_for_phases("script_generation", [3]) == (0.40, 0)
    assert economy.job_preflight_cost_for_phases("future_paid_job", [99]) == (0.50, 0)
