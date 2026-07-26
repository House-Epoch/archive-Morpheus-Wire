"""Financial model — single source of truth for the cost/pricing/projection math.

Pure and layer-neutral (imports only from the stdlib): no persistence, web, or
I/O. Consumed by:
  - scripts/build_financial_model.py  (Excel workbook + PNG visual)
  - web/team_console_api.py            (admin Financials endpoint defaults)
  - tests/test_financials.py

Pricing model (confirmed with the Economy Install plan, PR #94):

  * A **credit** is the billing unit. PAYG users buy credits at
    ``USD_PER_CREDIT_PAYG`` ($0.06). Credits embed the markup.
  * Every job consumes a **uniform** number of credits regardless of tier —
    the markup is baked into the credit COUNT via the PAYG basis:
        job_credits = raw_api_cost * (1 + BASE_MARKUP) / USD_PER_CREDIT_PAYG
    (1-credit floor — the cheapest action, a p-image generation, = 1 credit.)
  * The **subscription discount** lives in the $/credit, not the credit count:
    higher tiers buy credits cheaper (Pro ~$0.0457 vs PAYG $0.06), so the same
    job costs them fewer dollars. Realized gross margin per tier therefore
    equals that tier's markup ladder: PAYG 75% -> Starter 50% -> Creator 29% ->
    Pro 25% gross margin.
  * The runtime engine (core/economy.py, core/economy_settlement.py) charges
    wallets using THESE conversions — this module is the single source of
    truth for the credit<->USD ratio.
  * Subscriptions also get a monthly **bundle** of included credits
    (= monthly price / tier credit price) and may buy more at the same reduced
    rate. Bundles are priced at the tier rate, so margin never inverts; unused
    credits are breakage upside. Utilization only moves margin UP from the
    tier-markup floor.

All figures are tunable via the ``Assumptions`` dataclass; the in-app
Projections view and the Excel "Assumptions" sheet expose the same knobs.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Any

# ---------------------------------------------------------------------------
# Pricing primitives.
# ---------------------------------------------------------------------------

# What a PAYG user pays per credit. The single anchor the rest derives from.
USD_PER_CREDIT_PAYG = 0.06

# The base markup baked into the (uniform) per-job credit count. PAYG margin.
BASE_MARKUP = 0.75

# Per-tier markup (on provider cost). Realized gross margin = markup / (1 + markup).
# Creator/Pro markups are solved so their gross margins land on round targets.
_CREATOR_MARKUP = 0.29 / 0.71   # -> 29% gross margin
_PRO_MARKUP = 0.25 / 0.75       # -> 25% gross margin
TIER_MARKUPS: dict[str, float] = {
    "payg": 0.75,
    "trial": _CREATOR_MARKUP,    # Trial = a 1-week taste of the Creator tier (same rate)
    "starter": 0.50,
    "creator": _CREATOR_MARKUP,
    "pro": _PRO_MARKUP,
}

# Trial grants ~1 week of the Creator monthly bundle at the Creator rate.
TRIAL_WEEK_FRACTION = 7.0 / 30.0

# Monthly subscription price (USD). PAYG/trial have no recurring fee.
TIER_PRICES: dict[str, float] = {
    "payg": 0.0,
    "trial": 0.0,
    "starter": 24.99,
    "creator": 44.99,
    "pro": 69.99,
}

TIER_NAMES: dict[str, str] = {
    "payg": "Pay As You Go",
    "trial": "Trial (1-wk Creator)",
    "starter": "Starter",
    "creator": "Creator",
    "pro": "Pro",
}

# ---------------------------------------------------------------------------
# Model unit costs (USD) — what WE pay providers per generation.
# Kept in sync with the billing rate card (core/usage_tracking.py
# FALLBACK_PRICING + morpheuswire_model_pricing, 2026-07-24); all tunable.
# ---------------------------------------------------------------------------

MODEL_COSTS: dict[str, dict[str, Any]] = {
    "prunaai/p-image":            {"unit": "image",  "usd": 0.005,  "use": "Cast reference image (= 1 credit floor)"},
    "prunaai/p-image-upscale":    {"unit": "image",  "usd": 0.005,  "use": "Live-action upscale (1-8MP)"},
    "google/nano-banana-2":       {"unit": "image",  "usd": 0.039,  "use": "Frame composition (1K)"},
    "google/nano-banana-2-lite":  {"unit": "image",  "usd": 0.039,  "use": "Primary image lane (cast/frame/grid, 1K)"},
    "google/nano-banana-pro":     {"unit": "image",  "usd": 0.15,   "use": "Location grid / frame (1K-2K)"},
    "google/nano-banana-pro-4k":  {"unit": "image",  "usd": 0.30,   "use": "Frame fallback (4K = pro x2 multiplier)"},
    "grok-imagine-image-pro":     {"unit": "image",  "usd": 0.05,   "use": "xAI image rescue"},
    "bytedance/seedream-4.5":     {"unit": "image",  "usd": 0.04,   "use": "Image (alt SKU)"},
    "xai/grok-imagine-r2v":       {"unit": "second", "usd": 0.05,   "use": "Reference-to-video"},
    "xai/grok-imagine-video-extension": {"unit": "second", "usd": 0.05, "use": "Dialogue extension loop"},
    "bytedance/seedance-2.0-fast": {"unit": "second", "usd": 0.022, "use": "Transition clips"},
    "vaibhavs10/incredibly-fast-whisper": {"unit": "call", "usd": 0.0062, "use": "Dialogue transcription"},
}

# grok-4.3 / grok-latest token pricing (USD per 1,000,000 tokens).
LLM_COST_PER_1M = {"input": 1.25, "output": 2.50, "reasoning": 2.50, "cached_input": 0.20}

# Infra public rates (USD), 2026-05.
RAILWAY = {"vcpu_month": 20.11, "mem_gb_month": 10.06, "egress_gb": 0.05, "volume_gb_month": 0.15}
SUPABASE = {
    "pro_base": 25.0, "db_overage_gb": 0.125, "storage_overage_gb": 0.0213,
    "egress_overage_gb": 0.09, "mau_overage": 0.00325,
    "incl_storage_gb": 100.0, "incl_egress_gb": 250.0, "incl_mau": 100_000.0,
}


# ---------------------------------------------------------------------------
# Credit economics (derived from the PAYG anchor + per-tier markups).
# ---------------------------------------------------------------------------

def credit_cost_basis(payg_price: float = USD_PER_CREDIT_PAYG, base_markup: float = BASE_MARKUP) -> float:
    """Provider COGS behind one consumed credit (USD).

    A job consuming N credits cost us N * this. = payg_price / (1 + base_markup).
    """
    return payg_price / (1.0 + base_markup)


def tier_credit_price(tier_id: str, payg_price: float = USD_PER_CREDIT_PAYG,
                      base_markup: float = BASE_MARKUP) -> float:
    """USD a user on ``tier_id`` pays per credit (bundle + top-ups).

    Scaled off the PAYG price by the markup ratio so the realized margin equals
    the tier markup. PAYG = full price; subscribers pay less = the discount.
    """
    markup = TIER_MARKUPS.get(tier_id, base_markup)
    return payg_price * (1.0 + markup) / (1.0 + base_markup)


def job_credits_exact(raw_usd: float, payg_price: float = USD_PER_CREDIT_PAYG,
                      base_markup: float = BASE_MARKUP) -> float:
    """Uniform per-job credit count (continuous), markup baked in via PAYG basis."""
    if payg_price <= 0:
        return 0.0
    return raw_usd * (1.0 + base_markup) / payg_price


def job_credits_billed(raw_usd: float, payg_price: float = USD_PER_CREDIT_PAYG,
                       base_markup: float = BASE_MARKUP) -> int:
    """Billed credit count: ceil of the exact count, with a 1-credit floor."""
    exact = job_credits_exact(raw_usd, payg_price, base_markup)
    return max(1, math.ceil(exact - 1e-9))


# A single MEDIA generation costing less than this bills as exactly one credit.
# Set at the primary image lane's rate (google/nano-banana-2-lite, $0.039) so
# every ordinary image is one whole credit. At 1 CR = $0.06 retail that still
# clears ~35% margin on the dearest image inside the band, and it keeps wallet
# arithmetic whole-numbered instead of accumulating fractional credits nobody
# can reason about.
SINGLE_CREDIT_COST_CEILING_USD = 0.04

# request_kind values that represent one user-visible artifact. The floor
# applies to these ONLY.
#
# It must not reach LLM text. A user asks for one outline and gets one
# artifact, but that outline is 10-14 internal Grok calls, each between
# $0.0002 and $0.017 -- every one under the ceiling. Charging them per call
# billed a measured $0.0397 outline at 12 credits ($0.72, an 18x markup)
# instead of 2 ($0.12, the intended 1.75x). Text aggregates and converts once.
MEDIA_REQUEST_KINDS = frozenset({"image", "video", "second", "frame", "upscale"})


def is_media_unit(request_kind: str) -> bool:
    """True when a usage row is one user-visible artifact worth a credit floor."""
    return str(request_kind or "").strip().lower() in MEDIA_REQUEST_KINDS


def unit_credits_billed(raw_usd: float, payg_price: float = USD_PER_CREDIT_PAYG,
                        base_markup: float = BASE_MARKUP) -> int:
    """Billed credits for ONE media generation. Always a whole number.

    Media is charged per generation, not per job total: summing dollars first
    and converting once would let ten $0.005 images settle as two credits while
    each is independently worth one. Bill each unit, then add the integers.

    Anything at or above the ceiling falls back to the markup ratio, so a
    $0.15 nano-banana-pro image is still 5 credits rather than 1.

    Do NOT call this for token/text rows -- see MEDIA_REQUEST_KINDS.
    """
    if raw_usd <= 0:
        return 0
    if raw_usd < SINGLE_CREDIT_COST_CEILING_USD:
        return 1
    return job_credits_billed(raw_usd, payg_price, base_markup)


def settle_credits_for_units(units: list[dict[str, Any]]) -> int:
    """Total credits for one job's billable rows.

    Media rows bill per generation with the one-credit floor; text rows are
    summed and converted once at the markup ratio. Always a whole number.
    """
    media_total = 0
    text_usd = 0.0
    for unit in units or []:
        try:
            cost = float(unit.get("cost_usd") or 0)
        except (TypeError, ValueError):
            continue
        if cost <= 0:
            continue
        if is_media_unit(unit.get("request_kind", "")):
            media_total += unit_credits_billed(cost)
        else:
            text_usd += cost
    text_total = job_credits_billed(text_usd) if text_usd > 0 else 0
    return media_total + text_total


def bundle_credits(tier_id: str, payg_price: float = USD_PER_CREDIT_PAYG,
                   base_markup: float = BASE_MARKUP) -> int:
    """Monthly included-credit bundle = monthly price / tier credit price.

    Trial gets ~1 week of the Creator bundle (Creator rate); PAYG has no bundle.
    """
    if tier_id == "trial":
        creator = bundle_credits("creator", payg_price, base_markup)
        return max(0, round(creator * TRIAL_WEEK_FRACTION))
    price = TIER_PRICES.get(tier_id, 0.0)
    if price <= 0:
        return 0
    cp = tier_credit_price(tier_id, payg_price, base_markup)
    return max(0, round(price / cp)) if cp else 0


def model_credit_cost(model_id: str, payg_price: float = USD_PER_CREDIT_PAYG,
                      base_markup: float = BASE_MARKUP) -> dict[str, float]:
    """Per-generation economics for one model, at PAYG and Pro pricing."""
    raw = float(MODEL_COSTS[model_id]["usd"])
    credits = job_credits_billed(raw, payg_price, base_markup)
    return {
        "raw_usd": raw,
        "credits": credits,
        "payg_price_usd": round(raw * (1.0 + TIER_MARKUPS["payg"]), 4),
        "pro_price_usd": round(raw * (1.0 + TIER_MARKUPS["pro"]), 4),
    }


# ---------------------------------------------------------------------------
# Tunable assumptions (mirrors the Excel "Assumptions" sheet + in-app inputs).
# ---------------------------------------------------------------------------

@dataclass(slots=True)
class Assumptions:
    # Pricing anchors (tunable).
    usd_per_credit_payg: float = USD_PER_CREDIT_PAYG
    base_markup: float = BASE_MARKUP

    # Representative job (defaults ~ a 30-frame project ~ $5.33 base).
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
    credit_utilization: float = 0.70   # fraction of the monthly bundle a sub consumes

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
    return {
        "frames": frames, "cast_location": cast_loc, "video": video, "llm": llm,
        "total": total,
        "credits": job_credits_billed(total, a.usd_per_credit_payg, a.base_markup),
    }


def job_margin(tier_id: str, base_usd: float, a: Assumptions) -> dict[str, float]:
    """Per-job economics for a tier. Uniform credit count; revenue = credits sold
    at the tier's credit price; cost = provider base. Margin = the tier markup."""
    credits = job_credits_exact(base_usd, a.usd_per_credit_payg, a.base_markup)
    price = tier_credit_price(tier_id, a.usd_per_credit_payg, a.base_markup)
    revenue = credits * price
    return {
        "base_cost_usd": base_usd,
        "markup": TIER_MARKUPS.get(tier_id, a.base_markup),
        "credits_charged": credits,
        "credit_price": price,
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
    cost_basis = credit_cost_basis(a.usd_per_credit_payg, a.base_markup)

    if tier_id in ("starter", "creator", "pro"):
        bundle = bundle_credits(tier_id, a.usd_per_credit_payg, a.base_markup)
        credits_used = bundle * a.credit_utilization
        provider_cost = credits_used * cost_basis
        revenue = TIER_PRICES[tier_id]
    elif tier_id == "payg":
        jobs = a.jobs_per_user_per_month
        provider_cost = base * jobs
        revenue = jobs * job_margin("payg", base, a)["revenue_usd"]
    else:  # trial — capped at the 1-week Creator grant, no revenue
        provider_cost = (bundle_credits("trial", a.usd_per_credit_payg, a.base_markup)
                         * a.credit_utilization * cost_basis)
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


def utilization_sensitivity(tier_id: str, a: Assumptions,
                            points: tuple[float, ...] = (0.5, 0.7, 1.0)) -> list[dict[str, float]]:
    """Sub margin as a function of bundle utilization.

    Bundles are priced at the tier rate, so margin only RISES as utilization
    falls (unused credits = breakage). The floor (100% use) = the tier markup,
    less amortized infra. Returns [] for non-subscription tiers.
    """
    if tier_id not in ("starter", "creator", "pro"):
        return []
    price = TIER_PRICES[tier_id]
    bundle = bundle_credits(tier_id, a.usd_per_credit_payg, a.base_markup)
    cost_basis = credit_cost_basis(a.usd_per_credit_payg, a.base_markup)
    infra = infra_variable_per_user(a) + (railway_compute_monthly(a) + infra_fixed_monthly()) / 100.0
    rows: list[dict[str, float]] = []
    for u in points:
        provider = bundle * u * cost_basis
        gross = price - provider - infra
        rows.append({
            "utilization": u,
            "provider_cost": round(provider, 2),
            "gross_margin_usd": round(gross, 2),
            "gross_margin_pct": round(gross / price, 4) if price else 0.0,
        })
    return rows


def project_year(a: Assumptions) -> list[dict[str, float]]:
    """Month-by-month projection across all tiers with growth + churn."""
    paid_tiers = ("starter", "creator", "pro")
    users = {k: float(v) for k, v in a.starting_users.items()}
    base = representative_job_cost(a)["total"]
    cost_basis = credit_cost_basis(a.usd_per_credit_payg, a.base_markup)
    payg_rev_per_job = job_margin("payg", base, a)["revenue_usd"]
    rows: list[dict[str, float]] = []

    for month in range(1, a.months + 1):
        if month > 1:
            for tier in users:
                users[tier] = users[tier] * (1 + a.monthly_growth_rate) * (1 - a.monthly_churn_rate)

        total_users = sum(users.values())
        active = max(int(total_users), 1)

        mrr = sum(users[t] * TIER_PRICES[t] for t in paid_tiers)
        payg_jobs = users.get("payg", 0.0) * a.jobs_per_user_per_month
        payg_rev = payg_jobs * payg_rev_per_job
        revenue = mrr + payg_rev

        # COGS: provider cost per tier + infra.
        provider = 0.0
        for t in paid_tiers:
            credits_used = bundle_credits(t, a.usd_per_credit_payg, a.base_markup) * a.credit_utilization
            provider += users[t] * credits_used * cost_basis
        provider += payg_jobs * base
        provider += (users.get("trial", 0.0) * bundle_credits("trial", a.usd_per_credit_payg, a.base_markup)
                     * a.credit_utilization * cost_basis)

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
        "usd_per_credit_payg": a.usd_per_credit_payg,
        "credit_cost_basis": round(credit_cost_basis(a.usd_per_credit_payg, a.base_markup), 4),
        "representative_job_cost": job,
        "tiers": {
            t: {
                "name": TIER_NAMES[t],
                "price": TIER_PRICES[t],
                "markup": TIER_MARKUPS[t],
                "credit_price": round(tier_credit_price(t, a.usd_per_credit_payg, a.base_markup), 4),
                "bundle_credits": bundle_credits(t, a.usd_per_credit_payg, a.base_markup),
                "job_margin": job_margin(t, job["total"], a),
                "per_user": per_user_economics(t, a),
                "utilization_sensitivity": utilization_sensitivity(t, a),
            }
            for t in TIER_MARKUPS
        },
        "model_costs": MODEL_COSTS,
        "model_credit_costs": {
            m: model_credit_cost(m, a.usd_per_credit_payg, a.base_markup) for m in MODEL_COSTS
        },
        "llm_cost_per_1m": LLM_COST_PER_1M,
        "credit_packs": credit_packs(a.usd_per_credit_payg),
        "infra": {"railway": RAILWAY, "supabase": SUPABASE,
                  "railway_compute_monthly": round(railway_compute_monthly(a), 2),
                  "fixed_monthly": infra_fixed_monthly(),
                  "variable_per_user": round(infra_variable_per_user(a), 4)},
        "projection": project_year(a),
    }


def credit_packs(payg_price: float = USD_PER_CREDIT_PAYG) -> dict[str, dict[str, float]]:
    """PAYG top-up packs, sized at the PAYG credit price for clean round counts."""
    prices = {"spark": 4.99, "flame": 9.99, "blaze": 24.99, "inferno": 49.99, "supernova": 99.99}
    return {
        pid: {"price": pr, "credits": round(pr / payg_price) if payg_price else 0}
        for pid, pr in prices.items()
    }


__all__ = [
    "MODEL_COSTS", "LLM_COST_PER_1M", "TIER_MARKUPS", "TIER_PRICES", "TIER_NAMES",
    "RAILWAY", "SUPABASE", "USD_PER_CREDIT_PAYG", "BASE_MARKUP", "TRIAL_WEEK_FRACTION",
    "Assumptions", "credit_cost_basis", "tier_credit_price", "job_credits_exact",
    "job_credits_billed", "bundle_credits", "model_credit_cost", "credit_packs",
    "representative_job_cost", "job_margin", "per_user_economics",
    "utilization_sensitivity", "project_year", "model_summary",
    "infra_variable_per_user", "railway_compute_monthly", "llm_cost_per_job",
]
