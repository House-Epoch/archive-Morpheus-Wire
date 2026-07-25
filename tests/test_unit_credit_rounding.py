"""Credits are whole units, billed per generation.

The billing unit is one credit at $0.06 PAYG. Two rules follow:

* Any single generation under $0.04 costs exactly one credit. That covers the
  primary image lane (google/nano-banana-2-lite, $0.039) and the p-image /
  p-image-upscale pair ($0.005).
* Charging is per generation, never per job total. Converting a summed dollar
  figure once lets many cheap images settle for less than the sum of their
  individual credit values.
"""
from __future__ import annotations

import pytest

from core.financials import (
    SINGLE_CREDIT_COST_CEILING_USD,
    USD_PER_CREDIT_PAYG,
    job_credits_billed,
    unit_credits_billed,
)


def test_credit_price_anchor_is_six_cents():
    assert USD_PER_CREDIT_PAYG == 0.06


@pytest.mark.parametrize(
    "model, raw_usd",
    [
        ("prunaai/p-image", 0.005),
        ("prunaai/p-image-upscale", 0.005),
        ("google/nano-banana-2", 0.039),
        ("google/nano-banana-2-lite", 0.039),
    ],
)
def test_sub_ceiling_generations_bill_one_credit(model, raw_usd):
    assert raw_usd < SINGLE_CREDIT_COST_CEILING_USD, model
    assert unit_credits_billed(raw_usd) == 1, model


def test_credits_are_always_whole_numbers():
    for raw_usd in (0.005, 0.0062, 0.022, 0.039, 0.04, 0.15, 0.25, 1.0):
        credits = unit_credits_billed(raw_usd)
        assert isinstance(credits, int), raw_usd
        assert credits == int(credits), raw_usd


def test_zero_and_negative_cost_bill_nothing():
    assert unit_credits_billed(0) == 0
    assert unit_credits_billed(-1.0) == 0


def test_at_and_above_ceiling_falls_back_to_markup_ratio():
    """The ceiling is a floor-price rule for cheap units, not a flat rate --
    a $0.15 nano-banana-pro image must not collapse to one credit."""
    assert unit_credits_billed(SINGLE_CREDIT_COST_CEILING_USD) == job_credits_billed(
        SINGLE_CREDIT_COST_CEILING_USD
    )
    # 0.15 * 1.75 / 0.06 = 4.375 -> 5
    assert unit_credits_billed(0.15) == 5


def test_per_generation_billing_beats_summing_dollars_first():
    """Ten p-image generations are ten credits, not two.

    0.005 * 10 = $0.05; the aggregate ratio would make that ceil(1.458) = 2.
    """
    unit_costs = [0.005] * 10
    per_generation = sum(unit_credits_billed(c) for c in unit_costs)
    aggregate = job_credits_billed(sum(unit_costs))

    assert per_generation == 10
    assert aggregate == 2
    assert per_generation > aggregate


def test_mixed_lane_job_bills_each_generation_once():
    """A realistic frame batch: 30 primary images + 10 upscales."""
    unit_costs = [0.039] * 30 + [0.005] * 10
    assert sum(unit_credits_billed(c) for c in unit_costs) == 40


def test_margin_holds_at_the_ceiling_boundary():
    """One credit sells for $0.06, so the dearest unit inside the band still
    clears a positive margin -- the rule is a simplification, not a loss."""
    dearest_in_band = SINGLE_CREDIT_COST_CEILING_USD - 0.001
    assert unit_credits_billed(dearest_in_band) == 1
    assert dearest_in_band < USD_PER_CREDIT_PAYG
