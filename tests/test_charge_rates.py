"""Charge-rate table math matches today's Python constants."""

from __future__ import annotations

from core.charge_rates import (
    CHARGE_SLOTS,
    code_defaults,
    credits_for_units,
    credits_for_usd,
    default_overdraft_floors,
)
from core.financials import job_credits_billed, restyle_credits


def test_catalog_covers_the_ratified_slots() -> None:
    slots = {item["slot"] for item in CHARGE_SLOTS}
    assert "_default" in slots
    assert "restyle_image" in slots
    assert "export" in slots
    assert "video_clip" in slots


def test_derived_markup_matches_job_credits_billed() -> None:
    house = code_defaults()["_default"]
    for usd in (0.034, 0.05, 0.25, 0.30, 0.40):
        assert credits_for_usd(house, usd) == job_credits_billed(usd)


def test_restyle_fixed_rate_matches_constant() -> None:
    rate = code_defaults()["restyle_image"]
    assert rate.rate_kind == "fixed_credits_per_unit"
    assert rate.below_cost_ack is True
    assert credits_for_units(rate, 20) == restyle_credits(20)
    assert credits_for_units(rate, 20) == 1


def test_export_is_zero_rated() -> None:
    rate = code_defaults()["export"]
    assert rate.rate_kind == "zero_rated"
    assert credits_for_usd(rate, 9.99) == 0


def test_trial_overdraft_floor_is_zero() -> None:
    floors = default_overdraft_floors()
    assert floors["trial"] == 0
    assert floors["payg"] == 20
