"""Settlement tests — the hold ↔ token_usage join and the refund/overage paths.

Regression context (2026-07-06): holds are keyed by the composite
"{project_id}:{job_key}" (sidecar preflight), but token_usage rows carry a
usage_jobs UUID in usage_job_id. The original sum_job_cost filtered
token_usage by the composite key directly, matched nothing, and settled every
job at $0 — refunding the full hold. The fix resolves the composite key to
usage_jobs UUIDs via the (project_id, run_id=job_key) join the worker writes.

Policy (2026-07-11): only succeeded usage_jobs are billable. Failed /
interrupted / canceled attempts for the same run_id are platform loss and must
not be charged to the user on settle.
"""
from __future__ import annotations

import asyncio

import pytest

from persistence.economy import Economy


PROJECT = "proj-abc"
JOB_KEY = "phase6_video"
USAGE_JOB_UUID = "11111111-1111-1111-1111-111111111111"
CHILD_JOB_UUID = "22222222-2222-2222-2222-222222222222"
FAILED_ATTEMPT_UUID = "44444444-4444-4444-4444-444444444444"
INTERRUPTED_UUID = "55555555-5555-5555-5555-555555555555"


class FakeEconomy(Economy):
    """Economy mixin over a canned select_rows — no Supabase."""

    def __init__(self) -> None:  # noqa: super-init-not-called - no transport
        self.usage_jobs = [
            {
                "id": USAGE_JOB_UUID,
                "project_id": PROJECT,
                "run_id": JOB_KEY,
                "status": "succeeded",
            },
            {
                "id": CHILD_JOB_UUID,
                "project_id": PROJECT,
                "run_id": JOB_KEY,
                "status": "succeeded",
            },
            {
                "id": FAILED_ATTEMPT_UUID,
                "project_id": PROJECT,
                "run_id": JOB_KEY,
                "status": "failed",
            },
            {
                "id": INTERRUPTED_UUID,
                "project_id": PROJECT,
                "run_id": JOB_KEY,
                "status": "interrupted",
            },
        ]
        self.token_usage = [
            {"usage_job_id": USAGE_JOB_UUID, "estimated_cost_usd": 0.40},
            {"usage_job_id": CHILD_JOB_UUID, "estimated_cost_usd": 0.25},
            # Prior failed attempt + deploy interrupt — platform loss, not billable.
            {"usage_job_id": FAILED_ATTEMPT_UUID, "estimated_cost_usd": 1.10},
            {"usage_job_id": INTERRUPTED_UUID, "estimated_cost_usd": 0.55},
            # Unrelated run — must not be included.
            {"usage_job_id": "33333333-3333-3333-3333-333333333333", "estimated_cost_usd": 9.99},
        ]

    async def select_rows(self, table, *, filters=None, columns=None):
        filters = filters or {}
        if table == "morpheuswire_usage_jobs":
            if "id" in filters:
                wanted = str(filters["id"]).removeprefix("eq.")
                return [row for row in self.usage_jobs if row["id"] == wanted]
            project = str(filters.get("project_id", "")).removeprefix("eq.")
            run_id = str(filters.get("run_id", "")).removeprefix("eq.")
            rows = [
                row for row in self.usage_jobs
                if row["project_id"] == project and row["run_id"] == run_id
            ]
            # Honour the settlement window the same way PostgREST does. Without
            # this the fixture silently ignored `created_at`, so the `since`
            # cutoff was untestable and a regression that dropped the bound
            # would still have passed every test in this file.
            created_filter = str(filters.get("created_at", ""))
            if created_filter.startswith("gte."):
                cutoff = created_filter.removeprefix("gte.")
                rows = [
                    row for row in rows
                    if str(row.get("created_at") or "") >= cutoff
                ]
            return rows
        if table == "morpheuswire_token_usage":
            id_filter = str(filters.get("usage_job_id", ""))
            if id_filter.startswith("in.("):
                wanted = set(id_filter[4:-1].split(","))
            else:
                wanted = {id_filter.removeprefix("eq.")}
            return [row for row in self.token_usage if row["usage_job_id"] in wanted]
        return []


PRIOR_RUN_UUID = "66666666-6666-6666-6666-666666666666"
_RUN_2_HOLD_CREATED_AT = "2026-07-26T12:00:00+00:00"


class FakeEconomyWithPriorRun(FakeEconomy):
    """Two runs of the same stage, as a re-render produces.

    `run_id` is the job_key -- a stable per-phase string -- so both runs share
    it. Run 1 predates the second hold; run 2 follows it.
    """

    def __init__(self) -> None:
        super().__init__()
        for row in self.usage_jobs:
            row["created_at"] = "2026-07-26T13:00:00+00:00"  # after the hold
        self.usage_jobs.append(
            {
                "id": PRIOR_RUN_UUID,
                "project_id": PROJECT,
                "run_id": JOB_KEY,
                "status": "succeeded",
                "created_at": "2026-07-26T09:00:00+00:00",  # before the hold
            }
        )
        self.token_usage.append(
            {"usage_job_id": PRIOR_RUN_UUID, "estimated_cost_usd": 5.00}
        )


def test_settlement_window_excludes_a_prior_run_of_the_same_stage():
    """A re-render must not re-bill the run before it.

    Holds are keyed "{project_id}:{job_key}" and job_key is reused across
    re-runs by design, so an unbounded read matched every previous run of the
    stage and settled run N against runs 1..N. "Regenerate frames" is a core
    product action, so this overcharged paying customers, compounding with each
    regenerate.
    """
    persistence = FakeEconomyWithPriorRun()
    job_ref = f"{PROJECT}:{JOB_KEY}"

    # Bounded to this run's hold: only the two succeeded rows after the cutoff.
    bounded = asyncio.run(
        persistence.sum_job_cost(job_ref, since=_RUN_2_HOLD_CREATED_AT)
    )
    assert bounded == pytest.approx(0.65)

    # Unbounded is the old behaviour, and it drags in the prior run's $5.00.
    unbounded = asyncio.run(persistence.sum_job_cost(job_ref))
    assert unbounded == pytest.approx(5.65)
    assert unbounded > bounded, "the window must actually exclude something"


def test_settlement_window_applies_to_loss_and_unit_cost_reads_too():
    """The bound has to cover every read settlement uses, not just the sum."""
    persistence = FakeEconomyWithPriorRun()
    job_ref = f"{PROJECT}:{JOB_KEY}"

    # Loss accounting: failed + interrupted, both stamped after the cutoff.
    loss = asyncio.run(
        persistence.sum_job_loss_cost(job_ref, since=_RUN_2_HOLD_CREATED_AT)
    )
    assert loss == pytest.approx(1.65)

    # Per-unit rows drive the credit arithmetic, so they must be bounded too.
    units = asyncio.run(
        persistence.list_job_unit_costs(job_ref, since=_RUN_2_HOLD_CREATED_AT)
    )
    assert len(units) == 2
    assert PRIOR_RUN_UUID not in {str(u.get("usage_job_id")) for u in units}


def test_settlement_window_is_inclusive_of_the_hold_instant():
    """`gte`, not `gt`: usage stamped at the hold's own instant belongs to it."""
    persistence = FakeEconomyWithPriorRun()
    for row in persistence.usage_jobs:
        if row["id"] == USAGE_JOB_UUID:
            row["created_at"] = _RUN_2_HOLD_CREATED_AT
    total = asyncio.run(
        persistence.sum_job_cost(
            f"{PROJECT}:{JOB_KEY}", since=_RUN_2_HOLD_CREATED_AT
        )
    )
    assert total == pytest.approx(0.65)


def test_sum_job_cost_resolves_composite_key_to_usage_job_uuids():
    persistence = FakeEconomy()
    # Only succeeded rows: 0.40 + 0.25 — excludes failed (1.10) and interrupted (0.55).
    total = asyncio.run(persistence.sum_job_cost(f"{PROJECT}:{JOB_KEY}"))
    assert total == pytest.approx(0.65)


def test_sum_job_loss_cost_includes_failed_and_interrupted_redos():
    persistence = FakeEconomy()
    loss = asyncio.run(persistence.sum_job_loss_cost(f"{PROJECT}:{JOB_KEY}"))
    assert loss == pytest.approx(1.10 + 0.55)


def test_sum_job_total_api_cost_includes_billable_and_loss():
    persistence = FakeEconomy()
    total = asyncio.run(persistence.sum_job_total_api_cost(f"{PROJECT}:{JOB_KEY}"))
    assert total == pytest.approx(0.65 + 1.65)


def test_sum_job_cost_accepts_raw_usage_job_uuid():
    persistence = FakeEconomy()
    total = asyncio.run(persistence.sum_job_cost(USAGE_JOB_UUID))
    assert total == pytest.approx(0.40)


def test_sum_job_cost_raw_failed_uuid_is_zero_billable():
    """A failed attempt UUID must not be charged even when passed raw."""
    persistence = FakeEconomy()
    total = asyncio.run(persistence.sum_job_cost(FAILED_ATTEMPT_UUID))
    assert total == pytest.approx(0.0)
    loss = asyncio.run(persistence.sum_job_loss_cost(FAILED_ATTEMPT_UUID))
    assert loss == pytest.approx(1.10)


def test_sum_job_cost_unknown_job_is_zero():
    persistence = FakeEconomy()
    assert asyncio.run(persistence.sum_job_cost("other-proj:unknown_job")) == 0.0


class FakeSettlementPersistence:
    """Just enough surface for core.economy_settlement.settle_job."""

    def __init__(self, *, hold_credits: float, actual_cost: float, loss_cost: float = 0.0) -> None:
        self.hold = {
            "id": "hold-1",
            "user_id": "user-1",
            "status": "held",
            "hold_credits": hold_credits,
            "tier_id": "creator",
            "api_markup_rate": 0.35,
        }
        self.actual_cost = actual_cost
        self.loss_cost = loss_cost
        self.credits: list[tuple[float, str]] = []
        self.debits: list[tuple[float, str]] = []
        self.settled_with: dict | None = None

    async def get_hold(self, hold_id):
        return dict(self.hold)

    async def sum_job_cost(self, pipeline_job_id):
        return self.actual_cost

    async def sum_job_loss_cost(self, pipeline_job_id):
        return self.loss_cost

    async def sum_job_total_api_cost(self, pipeline_job_id):
        return self.actual_cost + self.loss_cost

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

    async def release_hold(self, hold_id):
        self.hold["status"] = "released"
        return [{}]


def _run_settle(monkeypatch, persistence):
    from core import economy_settlement

    monkeypatch.setenv("MORPHEUSWIRE_ECONOMY_ENABLED", "true")
    monkeypatch.setattr(
        economy_settlement, "get_economy_persistence", lambda: persistence
    )
    return asyncio.run(economy_settlement.settle_job("hold-1", f"{PROJECT}:{JOB_KEY}"))


def test_production_atomic_settlement_owns_wallet_and_ledger_delta(monkeypatch):
    class AtomicPersistence(FakeSettlementPersistence):
        def __init__(self):
            super().__init__(hold_credits=23, actual_cost=0.65)
            self.atomic_call = None

        async def settle_hold_atomic(self, hold_id, **kwargs):
            self.atomic_call = {"hold_id": hold_id, **kwargs}
            return {"transitioned": True}

        async def settle_hold(self, *args, **kwargs):  # pragma: no cover
            raise AssertionError("atomic production path must own transition")

        async def credit_credits(self, *args, **kwargs):  # pragma: no cover
            raise AssertionError("atomic production path must own refund")

        async def debit_credits(self, *args, **kwargs):  # pragma: no cover
            raise AssertionError("atomic production path must own overage")

    persistence = AtomicPersistence()
    result = _run_settle(monkeypatch, persistence)

    assert result["actual_credits"] == 19
    assert persistence.atomic_call["actual_cost_usd"] == pytest.approx(0.65)
    assert persistence.atomic_call["settled_credits"] == 19


def test_postpaid_meter_debits_only_in_atomic_completion(monkeypatch):
    class PostpaidPersistence(FakeSettlementPersistence):
        def __init__(self):
            super().__init__(hold_credits=146, actual_cost=0.65)
            self.hold["billing_mode"] = "postpaid_meter"
            self.postpaid_call = None

        async def settle_postpaid_meter_atomic(self, hold_id, **kwargs):
            self.postpaid_call = {"hold_id": hold_id, **kwargs}
            return {"transitioned": True, "charged_credits": kwargs["settled_credits"]}

        async def settle_hold_atomic(self, *args, **kwargs):  # pragma: no cover
            raise AssertionError("legacy prepaid settlement must not run")

        async def credit_credits(self, *args, **kwargs):  # pragma: no cover
            raise AssertionError("post-paid completion never refunds an estimate")

        async def debit_credits(self, *args, **kwargs):  # pragma: no cover
            raise AssertionError("the database RPC owns the only debit")

    persistence = PostpaidPersistence()
    result = _run_settle(monkeypatch, persistence)

    assert result["billing_mode"] == "postpaid_meter"
    assert result["actual_credits"] == 19
    assert result["refunded"] == 0
    assert result["overage"] == 0
    assert persistence.postpaid_call["settled_credits"] == 19


def test_settle_lost_flip_leaves_the_wallet_untouched(monkeypatch):
    """The status flip is the lock: losing it must skip refund AND overage.

    Production 2026-07-28: every settle/release upsert failed a NOT NULL
    constraint (partial INSERT half of the upsert), the error was swallowed to
    a warning, and refunds landed while holds stayed 'held' -- 101 rows /
    1318 credits stuck, and any repeat settlement would have refunded again.
    Settlement now flips the hold first via a status='held'-filtered PATCH and
    only the caller that wins the flip touches the wallet.
    """

    class LostFlipPersistence(FakeSettlementPersistence):
        async def settle_hold(self, hold_id, *, actual_cost_usd, settled_credits):
            return []  # another actor already transitioned the hold

    persistence = LostFlipPersistence(hold_credits=23, actual_cost=0.65, loss_cost=0.0)
    result = _run_settle(monkeypatch, persistence)

    assert result is None
    assert persistence.credits == []
    assert persistence.debits == []


def test_settle_failed_flip_leaves_the_wallet_untouched(monkeypatch):
    """A raising status write must not be treated as settled."""

    class BrokenFlipPersistence(FakeSettlementPersistence):
        async def settle_hold(self, hold_id, *, actual_cost_usd, settled_credits):
            raise RuntimeError("constraint violation")

    persistence = BrokenFlipPersistence(hold_credits=23, actual_cost=0.65, loss_cost=0.0)
    result = _run_settle(monkeypatch, persistence)

    assert result is None
    assert persistence.credits == []
    assert persistence.debits == []


def test_release_lost_flip_skips_the_refund(monkeypatch):
    """release_hold: same exactly-once contract as settle_job."""
    from core import economy_settlement

    class LostFlipPersistence(FakeSettlementPersistence):
        async def release_hold(self, hold_id):
            return []

    persistence = LostFlipPersistence(hold_credits=9, actual_cost=0.0, loss_cost=0.0)
    monkeypatch.setenv("MORPHEUSWIRE_ECONOMY_ENABLED", "true")
    monkeypatch.setattr(economy_settlement, "get_economy_persistence", lambda: persistence)

    result = asyncio.run(
        economy_settlement.release_hold("hold-1", f"{PROJECT}:{JOB_KEY}")
    )

    assert result is None
    assert persistence.credits == []


def test_release_hold_acknowledges_an_already_released_reservation(monkeypatch):
    from core import economy_settlement

    persistence = FakeSettlementPersistence(
        hold_credits=9,
        actual_cost=0.0,
        loss_cost=0.0,
    )
    persistence.hold["status"] = "released"
    monkeypatch.setenv("MORPHEUSWIRE_ECONOMY_ENABLED", "true")
    monkeypatch.setattr(
        economy_settlement,
        "get_economy_persistence",
        lambda: persistence,
    )

    result = asyncio.run(
        economy_settlement.release_hold("hold-1", f"{PROJECT}:{JOB_KEY}")
    )

    assert result["already_transitioned"] is True
    assert result["hold_status"] == "released"
    assert persistence.credits == []


def test_hold_transitions_are_filtered_patches_not_upserts():
    """settle_hold/release_hold must PATCH on id+status=held, never upsert.

    An upsert's INSERT half must satisfy every NOT NULL column; the partial
    payload cannot, so the old writer failed 100% of the time (23502) and no
    hold ever left 'held'. The held filter is also the optimistic lock the
    settlement helpers rely on.
    """
    from persistence.economy import Economy

    calls: list[dict] = []

    class StubEconomy(Economy):
        def __init__(self):  # bypass client construction
            pass

        async def update_rows(self, table, *args, payload=None, filters=None):
            calls.append({"table": table, "payload": payload, "filters": filters})
            return [{"id": "hold-1"}]

        async def upsert_rows(self, *args, **kwargs):  # pragma: no cover
            raise AssertionError("hold transitions must not use upsert_rows")

    econ = StubEconomy()
    asyncio.run(econ.settle_hold("hold-1", actual_cost_usd=0.5, settled_credits=9))
    asyncio.run(econ.release_hold("hold-1"))

    assert len(calls) == 2
    for call in calls:
        assert call["filters"]["id"] == "eq.hold-1"
        assert call["filters"]["status"] == "eq.held"
    assert calls[0]["payload"]["status"] == "settled"
    assert calls[1]["payload"]["status"] == "released"


def test_settle_refunds_excess_without_marker_debit(monkeypatch):
    # Actual cost $0.65 → 19 credits billed at the financial-model ratio
    # (ceil(0.65 * 2.8571 / 0.10), core/financials.job_credits_billed). Credit
    # count is uniform across tiers — the markup on the hold row is ledger
    # metadata only. Held 23 credits: the credit is the billing unit, so
    # economy_preflight_gate places whole-credit holds (ceil of the 22.75
    # estimate + 20% buffer). This persistence fake predates
    # list_job_unit_costs, so settlement takes the summed-cost fallback.
    held = 23
    billed = 19
    persistence = FakeSettlementPersistence(hold_credits=held, actual_cost=0.65, loss_cost=1.65)
    result = _run_settle(monkeypatch, persistence)

    assert result["refunded"] == held - billed
    assert result["platform_loss_usd"] == pytest.approx(1.65)
    assert persistence.credits == [(held - billed, "hold_release")]
    # The 0.01 "ledger marker" debit is gone — settlement must not charge
    # anything beyond the hold when actuals came in under it.
    assert persistence.debits == []
    # Settled figures are billable-only (loss is not charged).
    assert persistence.settled_with["actual_cost_usd"] == pytest.approx(0.65)
    assert persistence.settled_with["settled_credits"] == billed


def test_settled_credits_are_whole_numbers(monkeypatch):
    """No fractional credit ever reaches the wallet or the hold row."""
    persistence = FakeSettlementPersistence(hold_credits=23, actual_cost=0.65, loss_cost=0.0)
    result = _run_settle(monkeypatch, persistence)

    for value in (result["held_credits"], result["actual_credits"], result["refunded"]):
        assert isinstance(value, int), value
    assert isinstance(persistence.settled_with["settled_credits"], int)


def test_settle_bills_media_from_aggregate_canonical_cost(monkeypatch):
    """Ten $0.005 rows settle from their $0.05 aggregate as two credits."""

    class UnitCostPersistence(FakeSettlementPersistence):
        async def list_job_unit_costs(self, pipeline_job_id):
            return [{"cost_usd": 0.005, "request_kind": "image"} for _ in range(10)]

    persistence = UnitCostPersistence(hold_credits=2, actual_cost=0.05, loss_cost=0.0)
    result = _run_settle(monkeypatch, persistence)

    assert result["actual_credits"] == 2
    assert result["overage"] == 0
    assert persistence.debits == []


def test_media_restyle_settlement_keeps_stills_loss_leader_and_clips_normal(
    monkeypatch,
):
    """A combined style-change job must preserve both approved price rules.

    The bridge runs restyle then dirty clips in one usage/hold lifecycle.  The
    twenty converted stills cost one product credit, while the two clips are
    billed from their aggregate provider cost.  Routing all $0.52 as one job
    would charge fifteen credits; the approved mixed charge is eleven.
    """

    class MixedRestylePersistence(FakeSettlementPersistence):
        def __init__(self):
            super().__init__(hold_credits=12, actual_cost=0.52, loss_cost=0.0)
            self.hold["authoring_revision"] = "revision-b"

        async def list_usage_unit_costs(self, usage_job_id):
            assert usage_job_id == USAGE_JOB_UUID
            return [
                {
                    "cost_usd": 0.01,
                    "request_kind": "image",
                    "metadata": {
                        "handler": "restyle_image",
                        "generation_stage": "restyle",
                    },
                }
                for _ in range(20)
            ] + [
                {
                    "cost_usd": 0.16,
                    "request_kind": "video",
                    "metadata": {
                        "handler": "video_clip",
                        "generation_stage": "clips",
                    },
                },
                {
                    "cost_usd": 0.16,
                    "request_kind": "video",
                    "metadata": {
                        "handler": "video_clip",
                        "generation_stage": "clips",
                    },
                },
            ]

        async def sum_job_loss_cost(self, pipeline_job_id):
            assert pipeline_job_id == USAGE_JOB_UUID
            return 0.0

    from core import economy_settlement

    persistence = MixedRestylePersistence()
    monkeypatch.setenv("MORPHEUSWIRE_ECONOMY_ENABLED", "true")
    monkeypatch.setattr(
        economy_settlement, "get_economy_persistence", lambda: persistence
    )
    result = asyncio.run(
        economy_settlement.settle_job(
            "hold-1",
            f"{PROJECT}:media_restyle",
            usage_job_id=USAGE_JOB_UUID,
            expected_authoring_revision="revision-b",
        )
    )

    assert result["actual_base_cost_usd"] == pytest.approx(0.52)
    assert result["actual_credits"] == 11
    assert result["actual_credits"] <= persistence.hold["hold_credits"]
    assert result["overage"] == 0
    assert persistence.debits == []
    assert persistence.settled_with == {
        "actual_cost_usd": pytest.approx(0.52),
        "settled_credits": 11,
    }
    routed = result["cost_route"]
    assert routed["rule"] == "media_restyle"
    assert routed["restyleImageCount"] == 20
    assert routed["components"]["restyle"]["credits"] == 1
    assert routed["components"]["dependentMedia"]["credits"] == 10


def test_settle_bills_llm_text_in_aggregate_not_per_call(monkeypatch):
    """An outline is 12 internal Grok calls but one artifact.

    Every call is under the $0.04 media ceiling, so a per-unit floor would
    bill 12 credits ($0.72) for $0.0397 of Grok -- an 18x markup instead of
    the intended 1.75x.
    """

    class TextCostPersistence(FakeSettlementPersistence):
        async def list_job_unit_costs(self, pipeline_job_id):
            return [
                {"cost_usd": cost, "request_kind": "chat"}
                for cost in [
                    0.015539, 0.012200, 0.004100, 0.003300, 0.001900, 0.000900,
                    0.000600, 0.000400, 0.000300, 0.000250, 0.000213, 0.000044,
                ]
            ]

    persistence = TextCostPersistence(hold_credits=5, actual_cost=0.039746, loss_cost=0.0)
    result = _run_settle(monkeypatch, persistence)

    assert result["actual_credits"] == 2
    # The 5-credit phase-1 reserve refunds the unused 3.
    assert result["refunded"] == 3
    assert persistence.credits == [(3, "hold_release")]


def test_settle_debits_overage(monkeypatch):
    # $0.65 billable → 19 credits; hold of 15 leaves a 4-credit overage debit.
    persistence = FakeSettlementPersistence(hold_credits=15.0, actual_cost=0.65)
    result = _run_settle(monkeypatch, persistence)

    overage = 19.0 - 15.0
    assert result["overage"] == pytest.approx(overage)
    assert persistence.debits == [(pytest.approx(overage), "job_settle")]
    assert persistence.credits == []


def test_settle_zero_billable_charges_nothing(monkeypatch):
    """No billable spend → 0 credits (the 1-credit floor must not fire)."""
    persistence = FakeSettlementPersistence(hold_credits=5.0, actual_cost=0.0, loss_cost=0.30)
    result = _run_settle(monkeypatch, persistence)

    assert result["refunded"] == pytest.approx(5.0)
    assert persistence.settled_with["settled_credits"] == pytest.approx(0.0)
    assert persistence.debits == []


def test_settle_credit_count_matches_financial_model(monkeypatch):
    """The runtime settle ratio must equal core/financials.job_credits_billed."""
    from core.financials import job_credits_billed

    persistence = FakeSettlementPersistence(hold_credits=500.0, actual_cost=5.328125)
    result = _run_settle(monkeypatch, persistence)
    assert persistence.settled_with["settled_credits"] == pytest.approx(
        float(job_credits_billed(5.328125))
    )
    assert result["overage"] == pytest.approx(0.0)


def test_release_hold_logs_platform_loss(monkeypatch):
    from core import economy_settlement

    persistence = FakeSettlementPersistence(hold_credits=2.0, actual_cost=0.0, loss_cost=0.80)
    # sum_job_total_api_cost returns actual+loss; for a full failure the whole
    # spend is loss (billable sum is 0).
    persistence.actual_cost = 0.0

    monkeypatch.setenv("MORPHEUSWIRE_ECONOMY_ENABLED", "true")
    monkeypatch.setattr(
        economy_settlement, "get_economy_persistence", lambda: persistence
    )
    result = asyncio.run(
        economy_settlement.release_hold("hold-1", f"{PROJECT}:{JOB_KEY}")
    )
    assert result["released_credits"] == pytest.approx(2.0)
    assert result["platform_loss_usd"] == pytest.approx(0.80)
    assert persistence.credits == [(pytest.approx(2.0), "hold_release")]


def test_success_settlement_reads_only_the_exact_usage_attempt(monkeypatch):
    class ExactAttemptPersistence(FakeSettlementPersistence):
        def __init__(self):
            super().__init__(hold_credits=10, actual_cost=9.99)
            self.cost_reference = None

        async def list_job_unit_costs(self, pipeline_job_id, *, since=None):
            self.cost_reference = (pipeline_job_id, since)
            return [{"cost_usd": 0.16, "request_kind": "video"}]

        async def sum_job_loss_cost(self, pipeline_job_id, *, since=None):
            assert pipeline_job_id == USAGE_JOB_UUID
            assert since is None
            return 0.0

    persistence = ExactAttemptPersistence()
    from core import economy_settlement

    monkeypatch.setenv("MORPHEUSWIRE_ECONOMY_ENABLED", "true")
    monkeypatch.setattr(
        economy_settlement, "get_economy_persistence", lambda: persistence
    )
    result = asyncio.run(
        economy_settlement.settle_job(
            "hold-1",
            f"{PROJECT}:{JOB_KEY}",
            usage_job_id=USAGE_JOB_UUID,
        )
    )

    assert persistence.cost_reference == (USAGE_JOB_UUID, None)
    assert result["usage_job_id"] == USAGE_JOB_UUID
    assert result["actual_base_cost_usd"] == pytest.approx(0.16)
    assert result["actual_credits"] > 0


def test_failed_job_settles_durable_outputs_and_refunds_only_unused_hold(monkeypatch):
    class DurableFailurePersistence(FakeSettlementPersistence):
        def __init__(self):
            super().__init__(hold_credits=30, actual_cost=0.0)

        async def list_durable_usage_unit_costs(self, usage_job_id, project_id):
            assert usage_job_id == FAILED_ATTEMPT_UUID
            assert project_id == PROJECT
            return [
                {"cost_usd": 0.16, "request_kind": "video"},
                {"cost_usd": 0.16, "request_kind": "video"},
                {"cost_usd": 0.35, "request_kind": "video"},
            ]

        async def sum_job_total_api_cost(self, pipeline_job_id):
            assert pipeline_job_id == FAILED_ATTEMPT_UUID
            return 0.70  # $0.67 durable + $0.03 platform loss

    persistence = DurableFailurePersistence()
    from core import economy_settlement

    monkeypatch.setenv("MORPHEUSWIRE_ECONOMY_ENABLED", "true")
    monkeypatch.setattr(
        economy_settlement, "get_economy_persistence", lambda: persistence
    )
    result = asyncio.run(
        economy_settlement.settle_failed_job(
            "hold-1",
            f"{PROJECT}:{JOB_KEY}",
            usage_job_id=FAILED_ATTEMPT_UUID,
        )
    )

    assert result["durable_outputs_only"] is True
    assert result["actual_base_cost_usd"] == pytest.approx(0.67)
    assert result["actual_credits"] == 20
    assert result["refunded"] == 10
    assert result["platform_loss_usd"] == pytest.approx(0.03)
    assert persistence.credits == [(10, "hold_release")]


def test_failed_job_with_no_durable_output_releases_the_full_hold(monkeypatch):
    class NoDurableFailurePersistence(FakeSettlementPersistence):
        async def list_durable_usage_unit_costs(self, usage_job_id, project_id):
            return []

    persistence = NoDurableFailurePersistence(
        hold_credits=9,
        actual_cost=0.0,
        loss_cost=0.25,
    )
    from core import economy_settlement

    monkeypatch.setenv("MORPHEUSWIRE_ECONOMY_ENABLED", "true")
    monkeypatch.setattr(
        economy_settlement, "get_economy_persistence", lambda: persistence
    )
    result = asyncio.run(
        economy_settlement.settle_failed_job(
            "hold-1",
            f"{PROJECT}:{JOB_KEY}",
            usage_job_id=FAILED_ATTEMPT_UUID,
        )
    )

    assert result["released_credits"] == pytest.approx(9)
    assert persistence.credits == [(9, "hold_release")]
