"""Unit tests for the financial model math (core.financials)."""
from __future__ import annotations

import json

from core import financials as fin


def test_representative_job_cost_is_frame_dominated():
    job = fin.representative_job_cost(fin.Assumptions())
    assert abs(job["total"] - (job["frames"] + job["cast_location"] + job["video"] + job["llm"])) < 1e-9
    assert job["frames"] > job["video"] > 0
    assert 4.0 < job["total"] < 7.0  # ~$5.33 with defaults
    assert job["credits"] >= 1


def test_credit_unit_anchors():
    a = fin.Assumptions()
    # PAYG sells credits at $0.06; the COGS behind a consumed credit is price/(1+markup).
    assert abs(a.usd_per_credit_payg - 0.06) < 1e-9
    assert abs(fin.credit_cost_basis() - a.usd_per_credit_payg / 1.75) < 1e-9
    # p-image (cheapest action) floors to exactly 1 credit.
    assert fin.job_credits_billed(fin.MODEL_COSTS["prunaai/p-image"]["usd"]) == 1


def test_nano_banana_marked_up_prices_match_spec():
    # nano-banana-2 = $0.07 raw -> $0.13 at PAYG +75%; Pro price tracks Pro markup.
    mc = fin.model_credit_cost("google/nano-banana-2")
    assert abs(mc["raw_usd"] - 0.07) < 1e-9
    assert abs(mc["payg_price_usd"] - 0.1225) < 1e-6   # ~ $0.13
    assert abs(mc["pro_price_usd"] - round(0.07 * (1 + fin.TIER_MARKUPS["pro"]), 4)) < 1e-9


def test_pro_lands_at_25pct_gross_margin():
    a = fin.Assumptions()
    base = fin.representative_job_cost(a)["total"]
    assert abs(fin.job_margin("pro", base, a)["margin_pct"] - 0.25) < 1e-6


def test_creator_lands_at_29pct_gross_margin():
    a = fin.Assumptions()
    base = fin.representative_job_cost(a)["total"]
    assert abs(fin.job_margin("creator", base, a)["margin_pct"] - 0.29) < 1e-6


def test_trial_is_one_week_of_creator():
    # Trial uses the Creator rate and ~1 week of the Creator monthly bundle.
    assert fin.TIER_MARKUPS["trial"] == fin.TIER_MARKUPS["creator"]
    creator = fin.bundle_credits("creator")
    assert fin.bundle_credits("trial") == round(creator * fin.TRIAL_WEEK_FRACTION)
    assert 0 < fin.bundle_credits("trial") < creator


def test_tier_credit_price_is_discounted_for_subscribers():
    # PAYG pays the full anchor price; higher tiers pay strictly less per credit.
    assert abs(fin.tier_credit_price("payg") - fin.USD_PER_CREDIT_PAYG) < 1e-9
    prices = [fin.tier_credit_price(t) for t in ("payg", "starter", "creator", "pro")]
    assert prices == sorted(prices, reverse=True)  # monotonically cheaper
    assert prices[-1] < prices[0]


def test_job_margin_equals_tier_markup():
    a = fin.Assumptions()
    base = fin.representative_job_cost(a)["total"]
    for tier in ("payg", "starter", "creator", "pro"):
        jm = fin.job_margin(tier, base, a)
        # Realized per-job margin % = markup / (1 + markup); always positive.
        expected = jm["markup"] / (1.0 + jm["markup"])
        assert jm["margin_pct"] > 0
        assert abs(jm["margin_pct"] - expected) < 1e-9


def test_bundle_credits_priced_at_tier_rate():
    a = fin.Assumptions()
    # Bundle = monthly price / tier credit price, so revenue covers credits at margin.
    for tier in ("starter", "creator", "pro"):
        bundle = fin.bundle_credits(tier)
        cp = fin.tier_credit_price(tier)
        assert abs(bundle - round(fin.TIER_PRICES[tier] / cp)) < 1e-9
        assert bundle > 0


def test_utilization_sensitivity_rises_as_use_falls():
    a = fin.Assumptions()
    rows = fin.utilization_sensitivity("creator", a)
    assert len(rows) == 3
    # Lower utilization => higher margin (unused bundle = breakage).
    pcts = [r["gross_margin_pct"] for r in rows]  # ordered util 0.5, 0.7, 1.0
    assert pcts[0] > pcts[1] > pcts[2]
    # Even at full utilization the subscription is profitable.
    assert rows[-1]["gross_margin_usd"] > 0


def test_credit_packs_round_at_payg_price():
    packs = fin.credit_packs()
    payg = fin.USD_PER_CREDIT_PAYG
    assert packs["spark"]["credits"] == round(4.99 / payg)
    assert packs["supernova"]["credits"] == round(99.99 / payg)


def test_project_year_shape_and_growth():
    a = fin.Assumptions()
    rows = fin.project_year(a)
    assert len(rows) == a.months
    assert rows[-1]["users_total"] > rows[0]["users_total"]
    assert rows[0]["revenue"] > 0
    assert 0.2 < rows[-1]["gross_margin_pct"] < 0.9


def test_project_year_responds_to_inputs():
    base = fin.project_year(fin.Assumptions())[-1]["revenue"]
    more = fin.project_year(fin.Assumptions(monthly_growth_rate=0.30))[-1]["revenue"]
    assert more > base


def test_credit_price_knob_changes_credit_counts():
    cheap = fin.job_credits_billed(5.0, payg_price=0.50)
    pricey = fin.job_credits_billed(5.0, payg_price=1.00)
    assert cheap > pricey  # a cheaper credit means more credits per job


def test_model_summary_is_json_serializable():
    s = fin.model_summary()
    json.dumps(s)  # raises on non-serializable
    for key in ("tiers", "projection", "representative_job_cost", "infra",
                "usd_per_credit_payg", "credit_cost_basis", "model_credit_costs",
                "credit_packs"):
        assert key in s
    assert set(s["tiers"]) == {"payg", "trial", "starter", "creator", "pro"}
