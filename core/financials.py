"""Financial model — single source of truth for the cost/pricing/projection math.

Pure and layer-neutral (imports only from ``core``): no persistence, web, or I/O.
Consumed by:
  - scripts/build_financial_model.py  (Excel workbook + PNG visual)
  - web/team_console_api.py            (admin Financials endpoint defaults)
  - tests/test_financials.py

All figures are tunable via the ``Assumptions`` dataclass; the numbers below are
researched defaults (Replicate/xAI model pricing, the economy tier/pack seed, and
Railway/Supabase public pricing as of 2026-05). The in-app Projections view and the
Excel "Assumptions" sheet expose the same knobs.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any

from core.economy import FALLBACK_MARKUP_RATES, PAYG_OPEN_FEES

# ---------------------------------------------------------------------------
# Model unit costs (USD) — what WE pay providers per generation.
# ---------------------------------------------------------------------------

MODEL_COSTS: dict[str, dict[str, Any]] = {
    "prunaai/p-image":            {"unit": "image",  "usd": 0.005,  "use": "Cast reference image"},
    "prunaai/p-image-upscale":    {"unit": "image",  "usd": 0.0075, "use": "Live-action upscale (1-8MP)"},
    "google/nano-banana-2":       {"unit": "image",  "usd": 0.039,  "use": "Frame composition (1K)"},
    "google/nano-banana-pro":     {"unit": "image",  "usd": 0.15,   "use": "Location grid / frame (1K-2K)"},
    "google/nano-banana-pro-4k":  {"unit": "image",  "usd": 0.30,   "use": "Frame fallback (4K)"},
    "grok-imagine-image-pro":     {"unit": "image",  "usd": 0.07,   "use": "xAI image rescue"},
    "bytedance/seedream-4.5":     {"unit": "image",  "usd": 0.04,   "use": "Image (alt SKU)"},
    "xai/grok-imagine-r2v":       {"unit": "second", "usd": 0.05,   "use": "Reference-to-video"},
}

# grok-4.3 / grok-latest token pricing (USD per 1,000,000 tokens).
LLM_COST_PER_1M = {"input": 1.25, "output": 2.50, "reasoning": 2.50, "cached_input": 0.20}

# ---------------------------------------------------------------------------
# What WE charge — subscription tiers + credit packs (economy seed values).
# Markups + PAYG open fees are imported from core.economy to avoid drift.
# ---------------------------------------------------------------------------

TIERS: dict[str, dict[str, Any]] = {
    "payg":    {"name": "Pay As You Go", "price": 0.0,   "credits": 0.0,   "markup": FALLBACK_MARKUP_RATES["payg"]},
    "trial":   {"name": "Trial",         "price": 0.0,   "credits": 5.0,   "markup": FALLBACK_MARKUP_RATES["trial"]},
    "starter": {"name": "Starter",       "price": 24.99, "credits": 35.0,  "markup": FALLBACK_MARKUP_RATES["starter"]},
    "creator": {"name": "Creator",       "price": 44.99, "credits": 65.0,  "markup": FALLBACK_MARKUP_RATES["creator"]},
    "pro":     {"name": "Pro",           "price": 69.99, "credits": 100.0, "markup": FALLBACK_MARKUP_RATES["pro"]},
}

CREDIT_PACKS: dict[str, dict[str, float]] = {
    "spark":     {"price": 4.99,  "credits": 5.0},
    "flame":     {"price": 9.99,  "credits": 12.0},
    "blaze":     {"price": 24.99, "credits": 35.0},
    "inferno":   {"price": 49.99, "credits": 75.0},
    "supernova": {"price": 99.99, "credits": 175.0},
}

# Infra public rates (USD), 2026-05.
RAILWAY = {"vcpu_month": 20.11, "mem_gb_month": 10.06, "egress_gb": 0.05, "volume_gb_month": 0.15}
SUPABASE = {
    "pro_base": 25.0, "db_overage_gb": 0.125, "storage_overage_gb": 0.0213,
    "egress_overage_gb": 0.09, "mau_overage": 0.00325,
    "incl_storage_gb": 100.0, "incl_egress_gb": 250.0, "incl_mau": 100_000.0,
}


def effective_credit_price(tier_id: str) -> float:
    """USD a user effectively pays per included credit (subscription price / credits)."""
    t = TIERS.get(tier_id, {})
    credits = float(t.get("credits") or 0)
    price = float(t.get("price") or 0)
    if credits <= 0 or price <= 0:
        # Free / PAYG tiers buy credits via packs — use the mid pack rate.
        return CREDIT_PACKS["blaze"]["price"] / CREDIT_PACKS["blaze"]["credits"]
    return price / credits


def breakeven_credit_price(markup: float) -> float:
    """Credit sale price (USD) at which a job exactly breaks even.

    A job is charged ``base_usd * (1 + markup)`` credits but each credit is sold
    for ``credit_price``; revenue beats the ``base_usd`` cost only when
    ``credit_price > 1/(1+markup)``. This single line is the core audit insight.
    """
    return 1.0 / (1.0 + markup)


# ---------------------------------------------------------------------------
# Tunable assumptions (mirrors the Excel "Assumptions" sheet + in-app inputs).
# ---------------------------------------------------------------------------

@dataclass(slots=True)
class Assumptions:
    # Representative job (defaults ≈ the researched 30-frame project ≈ $5.40 base).
    frames_per_job: int = 30
    frame_image_model: str = "google/nano-banana-pro"
    images_per_frame: float = 1.0
    cast_location_images: int = 6
    video_clips_per_job: int = 3
    video_seconds_per_clip: float = 5.0
    llm_calls_per_job: int = 35
    llm_input_tokens_per_call: int = 600
    llm_output_tokens_per_call: int = 250

    # Behaviour.
    jobs_per_user_per_month: float = 4.0
    credit_utilization: float = 0.70   # fraction of included credits a sub user consumes

    # Infra footprint.
    railway_vcpu: float = 2.0           # web + worker baseline
    railway_mem_gb: float = 1.75
    railway_egress_gb_per_user: float = 1.5
    supabase_storage_gb_per_user: float = 0.6
    supabase_egress_gb_per_user: float = 2.5

    # Growth scenario (12-month projection).
    starting_users: dict[str, int] = field(default_factory=lambda: {
        "trial": 200, "payg": 60, "starter": 40, "creator": 20, "pro": 10,
    })
    monthly_growth_rate: float = 0.15   # net new top-of-funnel growth / month
    monthly_churn_rate: float = 0.05
    months: int = 12


# ---------------------------------------------------------------------------
# Cost build-up.
# ---------------------------------------------------------------------------

def llm_cost_per_job(a: Assumptions) -> float:
    inp = a.llm_calls_per_job * a.llm_input_tokens_per_call * LLM_COST_PER_1M["input"] / 1_000_000
    out = a.llm_calls_per_job * a.llm_output_tokens_per_call * LLM_COST_PER_1M["output"] / 1_000_000
    return inp + out


def representative_job_cost(a: Assumptions) -> dict[str, float]:
    """Provider cost (USD) of one representative job, broken down by component."""
    frame_unit = float(MODEL_COSTS[a.frame_image_model]["usd"])
    frames = a.frames_per_job * a.images_per_frame * frame_unit
    cast_loc = a.cast_location_images * float(MODEL_COSTS["prunaai/p-image"]["usd"])
    video = a.video_clips_per_job * a.video_seconds_per_clip * float(MODEL_COSTS["xai/grok-imagine-r2v"]["usd"])
    llm = llm_cost_per_job(a)
    total = frames + cast_loc + video + llm
    return {"frames": frames, "cast_location": cast_loc, "video": video, "llm": llm, "total": total}


def job_margin(tier_id: str, base_usd: float, a: Assumptions, profile: str = "standard") -> dict[str, float]:
    """Margin of a single job for a tier. Charges credits = base*(1+markup)+open_fee,
    values credits at the tier's effective sale price, compares to provider cost."""
    markup = float(TIERS[tier_id]["markup"])
    open_fee = PAYG_OPEN_FEES.get(profile, 0.0) if tier_id == "payg" else 0.0
    credits_charged = base_usd * (1.0 + markup)
    credit_price = effective_credit_price(tier_id)
    revenue = credits_charged * credit_price + open_fee   # open_fee already USD
    return {
        "base_cost_usd": base_usd,
        "markup": markup,
        "credits_charged": credits_charged,
        "credit_price": credit_price,
        "breakeven_credit_price": breakeven_credit_price(markup),
        "revenue_usd": revenue,
        "margin_usd": revenue - base_usd,
        "margin_pct": (revenue - base_usd) / revenue if revenue else 0.0,
    }


def infra_fixed_monthly() -> float:
    return SUPABASE["pro_base"]  # Railway has no flat base on usage-based plans


def infra_variable_per_user(a: Assumptions) -> float:
    """Marginal infra cost to serve one more active user / month."""
    egress = (a.railway_egress_gb_per_user * RAILWAY["egress_gb"]
              + a.supabase_egress_gb_per_user * SUPABASE["egress_overage_gb"])
    storage = a.supabase_storage_gb_per_user * SUPABASE["storage_overage_gb"]
    return egress + storage


def railway_compute_monthly(a: Assumptions) -> float:
    return a.railway_vcpu * RAILWAY["vcpu_month"] + a.railway_mem_gb * RAILWAY["mem_gb_month"]


def per_user_economics(tier_id: str, a: Assumptions, active_users: int = 100) -> dict[str, float]:
    """Monthly cost-to-serve vs revenue for an average user on a tier."""
    base = representative_job_cost(a)["total"]
    markup = float(TIERS[tier_id]["markup"])

    if tier_id in ("starter", "creator", "pro"):
        included = float(TIERS[tier_id]["credits"])
        credits_used = included * a.credit_utilization
        provider_cost = credits_used / (1.0 + markup)   # invert credits->base USD
        revenue = float(TIERS[tier_id]["price"])
    elif tier_id == "payg":  # cost scales with job volume; revenue = credit value + open fees
        jobs = a.jobs_per_user_per_month
        provider_cost = base * jobs
        revenue = jobs * job_margin("payg", base, a, profile="standard")["revenue_usd"]
    else:  # trial — capped at the free credit grant, no revenue
        provider_cost = float(TIERS["trial"]["credits"]) / (1.0 + float(TIERS["trial"]["markup"]))
        revenue = 0.0

    infra = infra_variable_per_user(a) + (railway_compute_monthly(a) + infra_fixed_monthly()) / max(active_users, 1)
    cost = provider_cost + infra
    return {
        "provider_cost": provider_cost,
        "infra_cost": infra,
        "total_cost": cost,
        "revenue": revenue,
        "gross_margin_usd": revenue - cost,
        "gross_margin_pct": (revenue - cost) / revenue if revenue else 0.0,
    }


def project_year(a: Assumptions) -> list[dict[str, float]]:
    """Month-by-month projection across all tiers with growth + churn."""
    paid_tiers = ("starter", "creator", "pro")
    users = {k: float(v) for k, v in a.starting_users.items()}
    base = representative_job_cost(a)["total"]
    rows: list[dict[str, float]] = []

    for month in range(1, a.months + 1):
        if month > 1:
            for tier in users:
                users[tier] = users[tier] * (1 + a.monthly_growth_rate) * (1 - a.monthly_churn_rate)

        total_users = sum(users.values())
        active = max(int(total_users), 1)

        mrr = sum(users[t] * float(TIERS[t]["price"]) for t in paid_tiers)
        payg_jobs = users.get("payg", 0.0) * a.jobs_per_user_per_month
        payg_rev = payg_jobs * job_margin("payg", base, a, profile="standard")["revenue_usd"]
        revenue = mrr + payg_rev

        # COGS: provider cost per tier + infra.
        provider = 0.0
        for t in paid_tiers:
            credits_used = float(TIERS[t]["credits"]) * a.credit_utilization
            provider += users[t] * credits_used / (1.0 + float(TIERS[t]["markup"]))
        provider += payg_jobs * base
        # Trials are capped at their one-time free credit grant.
        provider += users.get("trial", 0.0) * float(TIERS["trial"]["credits"]) / (1.0 + float(TIERS["trial"]["markup"]))

        infra = railway_compute_monthly(a) + infra_fixed_monthly() + total_users * infra_variable_per_user(a)
        cogs = provider + infra
        gross = revenue - cogs

        rows.append({
            "month": month,
            "users_total": round(total_users, 1),
            "users_paid": round(sum(users[t] for t in paid_tiers), 1),
            "mrr": round(mrr, 2),
            "payg_revenue": round(payg_rev, 2),
            "revenue": round(revenue, 2),
            "provider_cogs": round(provider, 2),
            "infra_cogs": round(infra, 2),
            "cogs": round(cogs, 2),
            "gross_profit": round(gross, 2),
            "gross_margin_pct": round(gross / revenue, 4) if revenue else 0.0,
            "cost_per_user": round(cogs / active, 2),
        })
    return rows


def model_summary(a: Assumptions | None = None) -> dict[str, Any]:
    """Bundle the headline figures for the API / defaults."""
    a = a or Assumptions()
    job = representative_job_cost(a)
    return {
        "assumptions": asdict(a),
        "representative_job_cost": job,
        "tiers": {
            t: {
                **{k: TIERS[t][k] for k in ("name", "price", "credits", "markup")},
                "effective_credit_price": round(effective_credit_price(t), 4),
                "breakeven_credit_price": round(breakeven_credit_price(float(TIERS[t]["markup"])), 4),
                "job_margin": job_margin(t, job["total"], a),
                "per_user": per_user_economics(t, a),
            }
            for t in TIERS
        },
        "model_costs": MODEL_COSTS,
        "llm_cost_per_1m": LLM_COST_PER_1M,
        "credit_packs": CREDIT_PACKS,
        "payg_open_fee_standard": PAYG_OPEN_FEES["standard"],
        "credit_sale_price": round(effective_credit_price("pro"), 4),
        "infra": {"railway": RAILWAY, "supabase": SUPABASE,
                  "railway_compute_monthly": round(railway_compute_monthly(a), 2),
                  "fixed_monthly": infra_fixed_monthly(),
                  "variable_per_user": round(infra_variable_per_user(a), 4)},
        "projection": project_year(a),
    }


__all__ = [
    "MODEL_COSTS", "LLM_COST_PER_1M", "TIERS", "CREDIT_PACKS", "RAILWAY", "SUPABASE",
    "Assumptions", "effective_credit_price", "breakeven_credit_price",
    "representative_job_cost", "job_margin", "per_user_economics", "project_year",
    "model_summary", "infra_variable_per_user", "railway_compute_monthly",
]
