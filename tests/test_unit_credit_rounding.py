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


# ---------------------------------------------------------------------------
# The one-credit floor is a MEDIA rule, not a universal one.
#
# A user asks for one image and gets one artifact, so one image = one credit.
# A user asks for one outline and also gets one artifact -- but that outline is
# 10-14 internal Grok calls. Measured across four live 4-beat runs: 10-14
# calls, 65-88k tokens, $0.036-$0.043 raw, every single call under the $0.04
# ceiling. Applying the floor per call billed a $0.0397 outline at 12 credits
# ($0.72, an 18x markup) instead of 2 ($0.12, the intended 1.75x).
# ---------------------------------------------------------------------------

from core.financials import is_media_unit, settle_credits_for_units


@pytest.mark.parametrize("kind", ["image", "video", "second", "frame", "upscale", "IMAGE"])
def test_media_kinds_get_the_credit_floor(kind):
    assert is_media_unit(kind) is True


@pytest.mark.parametrize("kind", ["chat", "text", "", None, "completion"])
def test_text_kinds_do_not_get_the_credit_floor(kind):
    assert is_media_unit(kind) is False


def test_an_outline_bills_two_credits_not_twelve():
    """The real measured shape of verify_comic_v2's phase 1."""
    per_call = [
        0.015539, 0.012200, 0.004100, 0.003300, 0.001900, 0.000900,
        0.000600, 0.000400, 0.000300, 0.000250, 0.000213, 0.000044,
    ]
    units = [{"cost_usd": c, "request_kind": "chat"} for c in per_call]
    assert len(units) == 12
    assert all(c < 0.04 for c in per_call)

    credits = settle_credits_for_units(units)

    # ceil(0.039746 * 1.75 / 0.06) = ceil(1.159) = 2
    assert credits == 2
    # The bug this replaced would have charged one credit per call.
    assert credits != len(units)


def test_images_still_bill_one_credit_each():
    units = [{"cost_usd": 0.039, "request_kind": "image"} for _ in range(10)]
    assert settle_credits_for_units(units) == 10


def test_mixed_job_bills_media_per_unit_and_text_in_aggregate():
    """A frame batch that also ran some Grok calls."""
    units = [{"cost_usd": 0.039, "request_kind": "image"} for _ in range(30)]
    units += [{"cost_usd": 0.005, "request_kind": "image"} for _ in range(10)]
    units += [{"cost_usd": 0.003, "request_kind": "chat"} for _ in range(12)]

    # 40 media credits + ceil(0.036 * 1.75 / 0.06) = 40 + 2
    assert settle_credits_for_units(units) == 42


def test_settle_credits_is_always_a_whole_number():
    units = [
        {"cost_usd": 0.0007, "request_kind": "chat"},
        {"cost_usd": 0.039, "request_kind": "image"},
    ]
    total = settle_credits_for_units(units)
    assert isinstance(total, int)


def test_zero_and_empty_settle_to_nothing():
    assert settle_credits_for_units([]) == 0
    assert settle_credits_for_units([{"cost_usd": 0, "request_kind": "image"}]) == 0
