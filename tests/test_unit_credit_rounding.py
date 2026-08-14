"""Credits are whole units settled from aggregate canonical provider cost."""
from __future__ import annotations

import pytest

from core.financials import (
    USD_PER_CREDIT_PAYG,
    job_credits_billed,
    unit_credits_billed,
)


def test_credit_price_anchor_is_ten_cents():
    assert USD_PER_CREDIT_PAYG == 0.10


@pytest.mark.parametrize(
    "model, raw_usd",
    [
        ("prunaai/p-image", 0.005),
        ("prunaai/p-image-upscale", 0.005),
        ("google/nano-banana-2-lite", 0.034),
    ],
)
def test_low_cost_generations_bill_one_credit(model, raw_usd):
    assert unit_credits_billed(raw_usd) == 1, model


def test_credits_are_always_whole_numbers():
    for raw_usd in (0.005, 0.0062, 0.022, 0.039, 0.04, 0.15, 0.25, 1.0):
        credits = unit_credits_billed(raw_usd)
        assert isinstance(credits, int), raw_usd
        assert credits == int(credits), raw_usd


def test_zero_and_negative_cost_bill_nothing():
    assert unit_credits_billed(0) == 0
    assert unit_credits_billed(-1.0) == 0


def test_units_follow_the_margin_ratio():
    assert unit_credits_billed(0.039) == 2
    # 0.15 * 2.8571 / 0.10 = 4.286 -> 5
    assert unit_credits_billed(0.15) == 5


def test_aggregate_conversion_is_less_distorted_than_per_request_rounding():
    unit_costs = [0.005] * 10
    per_generation = sum(unit_credits_billed(c) for c in unit_costs)
    aggregate = job_credits_billed(sum(unit_costs))

    assert per_generation == 10
    assert aggregate == 2
    assert per_generation > aggregate


# ---------------------------------------------------------------------------
# Request kind remains useful reporting metadata, but does not alter billing.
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

    # ceil(0.039746 * 2.8571 / 0.10) = 2
    assert credits == 2
    # The bug this replaced would have charged one credit per call.
    assert credits != len(units)


def test_image_batch_settles_from_aggregate_canonical_cost():
    units = [{"cost_usd": 0.039, "request_kind": "image"} for _ in range(10)]
    assert settle_credits_for_units(units) == 12


def test_mixed_job_bills_all_provider_cost_in_aggregate():
    """A frame batch that also ran some Grok calls."""
    units = [{"cost_usd": 0.039, "request_kind": "image"} for _ in range(30)]
    units += [{"cost_usd": 0.005, "request_kind": "image"} for _ in range(10)]
    units += [{"cost_usd": 0.003, "request_kind": "chat"} for _ in range(12)]

    # ceil((30*.039 + 10*.005 + 12*.003) * 2.8571 / .10) = 36
    assert settle_credits_for_units(units) == 36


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
