"""Financial model — single source of truth for the cost/pricing/projection math.

Pure and layer-neutral (imports only from the stdlib): no persistence, web, or
I/O. Consumed by:
  - scripts/build_financial_model.py  (Excel workbook + PNG visual)
  - web/team_console_api.py            (admin Financials endpoint defaults)
  - tests/test_financials.py

Pricing model (financial tuning, 2026-07-30):

  * A **credit** is the billing unit. PAYG users buy credits at
    ``USD_PER_CREDIT_PAYG`` ($0.10). Credits embed the margin target.
  * Every job consumes a **uniform** number of credits regardless of tier —
    the markup is baked into the credit COUNT via the PAYG basis:
        job_credits = raw_api_cost * (1 + BASE_MARKUP) / USD_PER_CREDIT_PAYG
    (1-credit floor — the cheapest action, a p-image generation, = 1 credit.)
  * The **subscription discount** lives in the $/credit, not the credit count.
    Realized provider gross margin follows an explicit target ladder:
    PAYG 65% -> Starter 62% -> Creator 60% -> Pro 59%.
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
USD_PER_CREDIT_PAYG = 0.10

# The base markup baked into the (uniform) per-job credit count. A 65% gross
# margin requires cost markup = margin / (1 - margin).
BASE_MARKUP = 0.65 / 0.35

# Per-tier markup on provider cost. Realized margin = markup / (1 + markup).
_STARTER_MARKUP = 0.62 / 0.38
_CREATOR_MARKUP = 0.60 / 0.40
_PRO_MARKUP = 0.59 / 0.41
TIER_MARKUPS: dict[str, float] = {
    "payg": BASE_MARKUP,
    "trial": _CREATOR_MARKUP,
    "starter": _STARTER_MARKUP,
    "creator": _CREATOR_MARKUP,
    "pro": _PRO_MARKUP,
}
SUBSCRIBER_TIERS = frozenset({"starter", "creator", "pro"})

# The trial is deliberately capped independently from subscription bundle
# growth. At the $0.035 provider-cost basis, full consumption costs at most
# $2.625 before fixed platform costs.
TRIAL_CREDITS = 75
# Kept for workbook/backward compatibility; no longer drives the grant.
TRIAL_WEEK_FRACTION = 7.0 / 30.0

# Monthly subscription price (USD). PAYG/trial have no recurring fee.
TIER_PRICES: dict[str, float] = {
    "payg": 0.0,
    "trial": 0.0,
    "starter": 29.00,
    "creator": 59.00,
    "pro": 99.00,
}

TIER_NAMES: dict[str, str] = {
    "payg": "Pay As You Go",
    "trial": "Trial",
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
    "prunaai/p-image":            {"unit": "image",  "usd": 0.005,  "use": "Cast reference image / crowd group plate (= 1 credit floor)"},
    "prunaai/p-image-upscale":    {"unit": "image",  "usd": 0.005,  "use": "Live-action upscale (1-8MP)"},
    "prunaai/p-image-edit":       {"unit": "image",  "usd": 0.01,   "use": "Media-style restyle of an existing image"},
    "google/nano-banana-2":       {"unit": "image",  "usd": 0.039,  "use": "Frame composition (1K)"},
    "google/nano-banana-2-lite":  {"unit": "image",  "usd": 0.034,  "use": "Primary image lane (cast/frame/grid, 1K)"},
    "google/nano-banana-pro":     {"unit": "image",  "usd": 0.15,   "use": "Location grid / frame (1K-2K)"},
    "google/nano-banana-pro-4k":  {"unit": "image",  "usd": 0.30,   "use": "Frame fallback (4K = pro x2 multiplier)"},
    "grok-imagine-image-pro":     {"unit": "image",  "usd": 0.05,   "use": "xAI image rescue"},
    # Comic page route (handlers/models.py). Replicate publishes no per-image
    # number for this SKU; the rate card carries a declared ceiling.
    "openai/gpt-image-2":         {"unit": "image",  "usd": 0.25,   "use": "Comic page render (Replicate, declared ceiling)"},
    "bytedance/seedream-4.5":     {"unit": "image",  "usd": 0.04,   "use": "Image (alt SKU)"},
    "xai/grok-imagine-r2v":       {"unit": "second", "usd": 0.05,   "use": "Reference-to-video (via Replicate; 720p bills x1.4 = $0.07/s)"},
    # Native xAI video SKU (api.x.ai/v1/videos). CORRECTED 2026-08-05: this is
    # the 480p rate, not a flat all-resolution price. docs.x.ai tiers it
    # 480p $0.08 / 720p $0.14 / 1080p $0.25, so dropping to 480p is a real
    # 43% saving against 720p rather than the no-op previously recorded here.
    # Media input bills on top at $0.01/image.
    "grok-imagine-video-1.5":     {"unit": "second", "usd": 0.08,   "use": "Reference-to-video (native xAI, 480p base)"},
    "xai/grok-imagine-video-extension": {"unit": "second", "usd": 0.05, "use": "Dialogue extension loop"},
    "bytedance/seedance-2.0-fast": {"unit": "second", "usd": 0.022, "use": "Transition clips"},
    "bytedance/seedance-2.5":     {"unit": "second", "usd": 0.1028, "use": "Animation video clips (Replicate, 480p)"},
    "bytedance/seedance-2.5/image-to-video":     {"unit": "second", "usd": 0.1028, "use": "Animation video clips (Higgsfield, 480p I2V)"},
    "bytedance/seedance-2.5/reference-to-video": {"unit": "second", "usd": 0.1028, "use": "Reference video clips (Higgsfield, 480p R2V)"},
    "grok-imagine-video-1.5:image-input": {"unit": "image", "usd": 0.01, "use": "Reference image handed to a native video call (billed on top of the seconds)"},
    "vaibhavs10/incredibly-fast-whisper": {"unit": "call", "usd": 0.001, "use": "Dialogue transcription"},
}

# The text model every default surface runs on. Pinned to an explicit id
# because xAI aliases "grok-latest" to whatever is newest: the alias was
# priced as grok-4.3 while it pointed at grok-4.6, and every default call and
# assistant turn was estimated at 62% of input and 42% of output cost
# (2026-09-04 Production Audit, M-1). Change the id and LLM_COST_PER_1M
# together; tests/test_financials.py pins them to the rate card.
# docs.x.ai/developers/models/grok-4.7 (2026-09-21): model name `grok-4.7`.
DEFAULT_TEXT_MODEL = "grok-4.7"

# DEFAULT_TEXT_MODEL token pricing (USD per 1,000,000 tokens, <200k context;
# docs.x.ai grok-4.7 page verified 2026-09-21; same card as grok-4.6).
LLM_COST_PER_1M = {"input": 2.00, "output": 6.00, "reasoning": 6.00, "cached_input": 0.50}

# Infra public rates (USD), 2026-05.
RAILWAY = {
    "pro_minimum": 20.0,
    "vcpu_month": 20.11,
    "mem_gb_month": 10.06,
    "egress_gb": 0.05,
    "volume_gb_month": 0.15,
}
SUPABASE = {
    "pro_base": 25.0, "db_overage_gb": 0.125, "storage_overage_gb": 0.0213,
    "egress_overage_gb": 0.09, "mau_overage": 0.00325,
    "incl_storage_gb": 100.0, "incl_egress_gb": 250.0, "incl_mau": 100_000.0,
}
STRIPE = {"domestic_card_rate": 0.029, "fixed_fee": 0.30}
# PAYG usage consumes previously purchased credits. Model its fixed processor
# fee at the smallest active pack so contribution margin is conservative
# without incorrectly charging another $0.30 on every generated job.
PAYG_PAYMENT_BATCH_USD = 9.99


def payment_processing_fee(amount_usd: float) -> float:
    """Modeled domestic-card fee; reporting replaces it with Stripe actuals."""
    if amount_usd <= 0:
        return 0.0
    return round(amount_usd * STRIPE["domestic_card_rate"] + STRIPE["fixed_fee"], 6)


def payment_processing_cost_for_revenue(
    revenue_usd: float,
    *,
    average_charge_usd: float,
) -> float:
    """Modeled fees for revenue collected in charge-sized batches."""
    if revenue_usd <= 0 or average_charge_usd <= 0:
        return 0.0
    return revenue_usd / average_charge_usd * payment_processing_fee(average_charge_usd)


def credit_pack_quote(
    *,
    price_usd: float,
    base_credits: float,
    tier_id: str = "payg",
    payg_price: float = USD_PER_CREDIT_PAYG,
    base_markup: float = BASE_MARKUP,
) -> dict[str, float | str]:
    """Quote a pack at the viewer's modeled tier rate.

    Pack prices stay fixed so Stripe's $9.99 minimum checkout is preserved.
    Subscribers receive more credits instead: the PAYG/base pack credits are
    scaled by PAYG $/credit divided by the subscriber's tier $/credit. This
    also preserves any future volume bonus encoded in ``base_credits``.
    """
    pricing_tier_id = tier_id if tier_id in SUBSCRIBER_TIERS else "payg"
    payg_credit_price = tier_credit_price("payg", payg_price, base_markup)
    quoted_credit_price = tier_credit_price(
        pricing_tier_id,
        payg_price,
        base_markup,
    )
    multiplier = (
        payg_credit_price / quoted_credit_price
        if payg_credit_price > 0 and quoted_credit_price > 0
        else 1.0
    )
    credits = max(0, round(max(0.0, base_credits) * multiplier))
    fee = payment_processing_fee(price_usd)
    provider_cogs = credits * credit_cost_basis(payg_price, base_markup)
    provider_margin = (
        (price_usd - provider_cogs) / price_usd if price_usd > 0 else 0.0
    )
    contribution = price_usd - fee - provider_cogs
    return {
        "pricing_tier_id": pricing_tier_id,
        "base_credits": base_credits,
        "credits": credits,
        "subscriber_discount_pct": round(max(0.0, 1.0 - 1.0 / multiplier), 6),
        "effective_price_per_credit_usd": (
            round(price_usd / credits, 6) if credits > 0 else 0.0
        ),
        "modeled_payment_fee_usd": fee,
        "provider_cogs_at_full_use_usd": round(provider_cogs, 6),
        "provider_margin_pct": round(provider_margin, 6),
        "contribution_margin_pct": (
            round(contribution / price_usd, 6) if price_usd > 0 else 0.0
        ),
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


# ---------------------------------------------------------------------------
# Media-style restyle — priced OFF the standard ladder, by product decision.
# ---------------------------------------------------------------------------
#
# 0.05 credits per image, i.e. one credit per twenty images.
#
# The arithmetic is written down here so the number is never read as an
# oversight: prunaai/p-image-edit costs $0.010 per image, so twenty images cost
# us $0.200 and bill $0.100 at USD_PER_CREDIT_PAYG. **The restyle therefore
# sells at half of provider cost**, and the house formula above
# (``job_credits_exact``, 65% markup) would price the same twenty images at 6
# credits rather than 1.
#
# It is a deliberate loss-leader on the one flow that saves a user from
# abandoning a project and paying to build it again. The expensive half of a
# style change is not the stills: video cannot be restyled at all, so clips are
# re-rendered from the restyled frames and billed at the normal video rate, and
# that is where a real style change pays for itself.
RESTYLE_CREDITS_PER_IMAGE = 0.05


def restyle_credits(image_count: int) -> int:
    """Billed credits to restyle ``image_count`` images.

    One credit per twenty images, rounded up, with the usual one-credit floor
    on any non-empty job. Nothing to restyle costs nothing — a style swap on a
    project with no media is free, and must not be billed a floor credit for
    the privilege.
    """
    count = max(0, int(image_count or 0))
    if count == 0:
        return 0
    return max(1, math.ceil(count * RESTYLE_CREDITS_PER_IMAGE - 1e-9))


MEDIA_REQUEST_KINDS = frozenset({"image", "video", "second", "frame", "upscale"})


def is_media_unit(request_kind: str) -> bool:
    """True when a usage row is one user-visible artifact worth a credit floor."""
    return str(request_kind or "").strip().lower() in MEDIA_REQUEST_KINDS


def unit_credits_billed(raw_usd: float, payg_price: float = USD_PER_CREDIT_PAYG,
                        base_markup: float = BASE_MARKUP) -> int:
    """Legacy one-unit helper using the same canonical job conversion."""
    if raw_usd <= 0:
        return 0
    return job_credits_billed(raw_usd, payg_price, base_markup)


def settle_credits_for_units(units: list[dict[str, Any]]) -> int:
    """Total credits for one job's billable rows.

    Sum canonical provider cost first, then convert once. This keeps realized
    margin aligned with the model regardless of how a provider splits one job
    into requests. The job still has a one-credit floor.
    """
    total_usd = 0.0
    for unit in units or []:
        try:
            cost = float(unit.get("cost_usd") or 0)
        except (TypeError, ValueError):
            continue
        if cost <= 0:
            continue
        total_usd += cost
    return job_credits_billed(total_usd) if total_usd > 0 else 0


def bundle_credits(tier_id: str, payg_price: float = USD_PER_CREDIT_PAYG,
                   base_markup: float = BASE_MARKUP) -> int:
    """Monthly included-credit bundle = monthly price / tier credit price.

    Trial has a fixed risk cap; PAYG has no bundle.
    """
    if tier_id == "trial":
        return TRIAL_CREDITS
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
    # Parameterised like frame_image_model, and for the same reason: this was
    # pinned to "xai/grok-imagine-r2v" while the clip lane moved to xAI's
    # native SKU, which is DEARER ($0.080/sec flat vs $0.05/sec + a 720p
    # tier). A unit-economics model that keeps quoting the old row understates
    # the cost of every video job it prices.
    video_model: str = "grok-imagine-video-1.5"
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
    video = a.video_clips_per_job * a.video_seconds_per_clip * float(MODEL_COSTS[a.video_model]["usd"])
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
    # Railway's Pro minimum is enforced by railway_compute_monthly().
    return SUPABASE["pro_base"]


def infra_variable_per_user(a: Assumptions) -> float:
    """Marginal infra cost to serve one more active user / month."""
    egress = (a.railway_egress_gb_per_user * RAILWAY["egress_gb"]
              + a.supabase_egress_gb_per_user * SUPABASE["egress_overage_gb"])
    storage = a.supabase_storage_gb_per_user * SUPABASE["storage_overage_gb"]
    return egress + storage


def railway_compute_monthly(a: Assumptions) -> float:
    usage = a.railway_vcpu * RAILWAY["vcpu_month"] + a.railway_mem_gb * RAILWAY["mem_gb_month"]
    return max(RAILWAY["pro_minimum"], usage)


def per_user_economics(tier_id: str, a: Assumptions, active_users: int = 100) -> dict[str, float]:
    """Monthly cost-to-serve vs revenue for an average user on a tier."""
    base = representative_job_cost(a)["total"]
    cost_basis = credit_cost_basis(a.usd_per_credit_payg, a.base_markup)

    if tier_id in ("starter", "creator", "pro"):
        bundle = bundle_credits(tier_id, a.usd_per_credit_payg, a.base_markup)
        credits_used = bundle * a.credit_utilization
        provider_cost = credits_used * cost_basis
        revenue = TIER_PRICES[tier_id]
        payment_cost = payment_processing_fee(revenue)
    elif tier_id == "payg":
        jobs = a.jobs_per_user_per_month
        provider_cost = base * jobs
        revenue = jobs * job_margin("payg", base, a)["revenue_usd"]
        payment_cost = payment_processing_cost_for_revenue(
            revenue,
            average_charge_usd=PAYG_PAYMENT_BATCH_USD,
        )
    else:  # trial — fixed 75-credit risk cap, no revenue
        provider_cost = (bundle_credits("trial", a.usd_per_credit_payg, a.base_markup)
                         * a.credit_utilization * cost_basis)
        revenue = 0.0
        payment_cost = 0.0

    infra = infra_variable_per_user(a) + (railway_compute_monthly(a) + infra_fixed_monthly()) / max(active_users, 1)
    cost = provider_cost + infra + payment_cost
    return {
        "provider_cost": provider_cost,
        "payment_processing_cost": payment_cost,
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
    payment = payment_processing_fee(price)
    rows: list[dict[str, float]] = []
    for u in points:
        provider = bundle * u * cost_basis
        gross = price - provider - infra - payment
        rows.append({
            "utilization": u,
            "provider_cost": round(provider, 2),
            "payment_processing_cost": round(payment, 2),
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
        active = max(total_users, 1.0)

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
        payment = sum(
            users[t] * payment_processing_fee(TIER_PRICES[t]) for t in paid_tiers
        )
        payment += payment_processing_cost_for_revenue(
            payg_rev,
            average_charge_usd=PAYG_PAYMENT_BATCH_USD,
        )
        cogs = provider + infra + payment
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
            "payment_processing_cogs": round(payment, 2),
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
        "payment_processing": {
            **STRIPE,
            "payg_modeled_charge_usd": PAYG_PAYMENT_BATCH_USD,
        },
        "infra": {"railway": RAILWAY, "supabase": SUPABASE,
                  "railway_compute_monthly": round(railway_compute_monthly(a), 2),
                  "fixed_monthly": infra_fixed_monthly(),
                  "variable_per_user": round(infra_variable_per_user(a), 4)},
        "projection": project_year(a),
    }


def credit_packs(payg_price: float = USD_PER_CREDIT_PAYG) -> dict[str, dict[str, Any]]:
    """PAYG top-up packs, sized at the PAYG credit price for clean round counts."""
    prices = {"flame": 9.99, "blaze": 24.99, "inferno": 49.99, "supernova": 99.99}
    packs: dict[str, dict[str, Any]] = {}
    for pack_id, price in prices.items():
        base_credits = round(price / payg_price) if payg_price else 0
        payg_quote = credit_pack_quote(
            price_usd=price,
            base_credits=base_credits,
            tier_id="payg",
            payg_price=payg_price,
        )
        packs[pack_id] = {
            "price": price,
            **payg_quote,
            "subscriber_quotes": {
                tier_id: credit_pack_quote(
                    price_usd=price,
                    base_credits=base_credits,
                    tier_id=tier_id,
                    payg_price=payg_price,
                )
                for tier_id in sorted(SUBSCRIBER_TIERS)
            },
        }
    return packs


__all__ = [
    "MODEL_COSTS", "LLM_COST_PER_1M", "TIER_MARKUPS", "TIER_PRICES", "TIER_NAMES",
    "RAILWAY", "SUPABASE", "STRIPE", "PAYG_PAYMENT_BATCH_USD",
    "USD_PER_CREDIT_PAYG", "BASE_MARKUP", "TRIAL_CREDITS",
    "TRIAL_WEEK_FRACTION", "SUBSCRIBER_TIERS",
    "Assumptions", "credit_cost_basis", "tier_credit_price", "job_credits_exact",
    "job_credits_billed", "bundle_credits", "model_credit_cost", "credit_packs",
    "RESTYLE_CREDITS_PER_IMAGE", "restyle_credits",
    "representative_job_cost", "job_margin", "per_user_economics",
    "utilization_sensitivity", "project_year", "model_summary",
    "infra_variable_per_user", "railway_compute_monthly", "llm_cost_per_job",
    "payment_processing_fee", "payment_processing_cost_for_revenue",
    "credit_pack_quote",
]
