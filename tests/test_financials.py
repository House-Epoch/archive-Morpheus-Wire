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
    # PAYG sells credits at $0.10; the COGS behind a consumed credit is $0.035.
    assert abs(a.usd_per_credit_payg - 0.10) < 1e-9
    assert abs(fin.credit_cost_basis() - 0.035) < 1e-9
    # p-image (cheapest action) floors to exactly 1 credit.
    assert fin.job_credits_billed(fin.MODEL_COSTS["prunaai/p-image"]["usd"]) == 1


def test_nano_banana_marked_up_prices_match_spec():
    # nano-banana-2 = $0.039 raw (synced with the billing rate card,
    # usage_tracking.FALLBACK_PRICING) at the current PAYG/Pro margins.
    # tracks Pro markup.
    mc = fin.model_credit_cost("google/nano-banana-2")
    assert abs(mc["raw_usd"] - 0.039) < 1e-9
    assert abs(mc["payg_price_usd"] - round(0.039 * (1 + fin.BASE_MARKUP), 4)) < 1e-6
    assert abs(mc["pro_price_usd"] - round(0.039 * (1 + fin.TIER_MARKUPS["pro"]), 4)) < 1e-9


def test_model_costs_match_billing_rate_card():
    """financials MODEL_COSTS must not drift from the runtime billing card."""
    from core.usage_tracking import FALLBACK_PRICING

    by_model = {model: row for (_prov, model), row in FALLBACK_PRICING.items()}
    for model_id, spec in fin.MODEL_COSTS.items():
        row = by_model.get(model_id)
        if row is None:  # synthetic ids (e.g. -4k multiplier alias)
            continue
        assert abs(float(spec["usd"]) - float(row.per_call_usd)) < 1e-9, (
            f"{model_id}: financials ${spec['usd']} != rate card ${row.per_call_usd}"
        )


def test_pro_lands_at_59pct_gross_margin():
    a = fin.Assumptions()
    base = fin.representative_job_cost(a)["total"]
    assert abs(fin.job_margin("pro", base, a)["margin_pct"] - 0.59) < 1e-6


def test_creator_lands_at_60pct_gross_margin():
    a = fin.Assumptions()
    base = fin.representative_job_cost(a)["total"]
    assert abs(fin.job_margin("creator", base, a)["margin_pct"] - 0.60) < 1e-6


def test_trial_has_fixed_risk_cap():
    assert fin.TIER_MARKUPS["trial"] == fin.TIER_MARKUPS["creator"]
    assert fin.bundle_credits("trial") == 75
    assert fin.bundle_credits("trial") * fin.credit_cost_basis() <= 2.625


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
    assert "spark" not in packs
    assert min(pack["price"] for pack in packs.values()) == 9.99
    assert packs["supernova"]["credits"] == round(99.99 / payg)
    assert packs["flame"]["modeled_payment_fee_usd"] == 0.58971
    assert packs["flame"]["contribution_margin_pct"] > 0.55
    assert packs["flame"]["subscriber_quotes"]["starter"]["credits"] == 109
    assert packs["flame"]["subscriber_quotes"]["creator"]["credits"] == 114
    assert packs["flame"]["subscriber_quotes"]["pro"]["credits"] == 117
    assert (
        packs["flame"]["subscriber_quotes"]["pro"]["contribution_margin_pct"]
        > 0.50
    )


def test_pack_quote_preserves_base_pack_volume_bonus():
    quote = fin.credit_pack_quote(
        price_usd=24.99,
        base_credits=275,
        tier_id="creator",
    )
    assert quote["base_credits"] == 275
    assert quote["credits"] == 314
    assert quote["pricing_tier_id"] == "creator"


def test_payg_processor_fee_is_batched_at_pack_checkout() -> None:
    revenue = 4 * fin.PAYG_PAYMENT_BATCH_USD
    modeled = fin.payment_processing_cost_for_revenue(
        revenue,
        average_charge_usd=fin.PAYG_PAYMENT_BATCH_USD,
    )
    assert modeled == 4 * fin.payment_processing_fee(fin.PAYG_PAYMENT_BATCH_USD)
    assert modeled < 40 * fin.payment_processing_fee(revenue / 40)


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


def test_projection_revenue_is_invariant_to_credit_denomination():
    """Changing the unit size must not change the modeled economics."""
    ten_cent = fin.project_year(fin.Assumptions(usd_per_credit_payg=0.10))
    twelve_cent = fin.project_year(fin.Assumptions(usd_per_credit_payg=0.12))
    assert ten_cent[-1]["revenue"] == twelve_cent[-1]["revenue"]

    assumptions = fin.Assumptions(months=2)
    month_two = fin.project_year(assumptions)[-1]
    exact_users = (
        sum(assumptions.starting_users.values())
        * (1 + assumptions.monthly_growth_rate)
        * (1 - assumptions.monthly_churn_rate)
    )
    assert month_two["cost_per_user"] == round(month_two["cogs"] / exact_users, 2)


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
