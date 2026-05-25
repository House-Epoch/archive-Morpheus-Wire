"""Unit tests for the financial model math (core.financials)."""
from __future__ import annotations

import json

from core import financials as fin


def test_representative_job_cost_is_frame_dominated():
    job = fin.representative_job_cost(fin.Assumptions())
    # Components sum to total; frames are the biggest line for a 30-frame project.
    assert abs(job["total"] - (job["frames"] + job["cast_location"] + job["video"] + job["llm"])) < 1e-9
    assert job["frames"] > job["video"] > 0
    assert 4.0 < job["total"] < 7.0  # ~$5.33 with defaults


def test_breakeven_credit_price():
    assert abs(fin.breakeven_credit_price(0.25) - 0.80) < 1e-9   # Pro
    assert abs(fin.breakeven_credit_price(0.75) - (1 / 1.75)) < 1e-9  # PAYG


def test_job_margin_sign_by_tier():
    a = fin.Assumptions()
    base = fin.representative_job_cost(a)["total"]
    # Higher tiers (lower markup) lose money per job at the ~$0.70 credit price.
    assert fin.job_margin("pro", base, a)["margin_pct"] < 0
    assert fin.job_margin("creator", base, a)["margin_pct"] < 0
    # Starter and PAYG are profitable.
    assert fin.job_margin("starter", base, a)["margin_pct"] > 0
    assert fin.job_margin("payg", base, a)["margin_pct"] > 0


def test_payg_open_fee_drives_margin():
    a = fin.Assumptions()
    base = fin.representative_job_cost(a)["total"]
    with_fee = fin.job_margin("payg", base, a, profile="standard")["revenue_usd"]
    no_fee = fin.job_margin("payg", base, a, profile="none")["revenue_usd"]
    assert abs((with_fee - no_fee) - fin.PAYG_OPEN_FEES["standard"]) < 1e-6


def test_project_year_shape_and_growth():
    a = fin.Assumptions()
    rows = fin.project_year(a)
    assert len(rows) == a.months
    # Users grow month over month at positive net growth.
    assert rows[-1]["users_total"] > rows[0]["users_total"]
    # Revenue and a sane (positive) blended margin with default mix.
    assert rows[0]["revenue"] > 0
    assert 0.2 < rows[-1]["gross_margin_pct"] < 0.8


def test_project_year_responds_to_inputs():
    base = fin.project_year(fin.Assumptions())[-1]["revenue"]
    more = fin.project_year(fin.Assumptions(monthly_growth_rate=0.30))[-1]["revenue"]
    assert more > base


def test_model_summary_is_json_serializable():
    s = fin.model_summary()
    json.dumps(s)  # raises on non-serializable
    for key in ("tiers", "projection", "representative_job_cost", "infra",
                "payg_open_fee_standard", "credit_sale_price"):
        assert key in s
    assert set(s["tiers"]) == {"payg", "trial", "starter", "creator", "pro"}
