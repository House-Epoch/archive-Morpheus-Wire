"""Economy engine — tier resolution, markup calculation, cost estimation,
and the pre-flight credit gate that wraps the existing quota system.

This module intentionally avoids FastAPI dependencies so it can be called
from the gateway, workers, and background tasks alike.
"""
from __future__ import annotations

import logging
import math
import os
from dataclasses import dataclass
from typing import Any

from persistence import get_economy_persistence
from core.financials import (
    USD_PER_CREDIT_PAYG,
    TIER_MARKUPS,
    bundle_credits,
    job_credits_exact,
)

logger = logging.getLogger("core.economy")

ECONOMY_ENABLED_ENV = "MORPHEUSWIRE_ECONOMY_ENABLED"
ECONOMY_AUDIT_MODE_ENV = "MORPHEUSWIRE_ECONOMY_AUDIT_MODE"
HOLD_BUFFER_PERCENT_ENV = "MORPHEUSWIRE_HOLD_BUFFER_PERCENT"
DEFAULT_TRIAL_CREDITS_ENV = "MORPHEUSWIRE_DEFAULT_TRIAL_CREDITS"
TRIAL_FRAME_CAP_ENV = "MORPHEUSWIRE_TRIAL_FRAME_CAP"
SIGNUP_BONUS_CREDITS_ENV = "MORPHEUSWIRE_SIGNUP_BONUS_CREDITS"

# Credits every account starts with, granted once on first authenticated
# bootstrap regardless of role. This is also what creates the wallet row: a
# wallet is account state, not something a user has to earn a credit movement
# to obtain.
DEFAULT_SIGNUP_BONUS_CREDITS = 75.0

PAYG_OPEN_FEES: dict[str, float] = {
    "micro": 3.99,
    "light": 7.99,
    "standard": 14.99,
    "heavy": 29.99,
}

# Credits a wallet must HOLD to open a project. Nothing is debited, nothing is
# reserved, nothing is given back — there is no ledger movement at creation at
# all. It is a doorway check: have this much, and you may start.
#
# This replaced a reserve (debit + hold row + later release). The reserve was
# only ever a solvency proof, but it moved real credits to prove it, so it
# needed a refund path, a hold row to find, an idempotent release, and a
# settlement hook to trigger it — four moving parts and four ways to strand a
# user's balance, all to answer a question a comparison answers. What the user
# owes is their actual LLM and media usage, billed by the per-job hold/settle
# path; opening a project is not a sale and no longer pretends to be one.
PROJECT_OPEN_MIN_CREDITS_ENV = "MORPHEUSWIRE_PROJECT_OPEN_FEE_CREDITS"
DEFAULT_PROJECT_OPEN_MIN_CREDITS = 5

# Back-compat aliases: the old names are still imported by out-of-tree tooling.
PROJECT_OPEN_FEE_CREDITS_ENV = PROJECT_OPEN_MIN_CREDITS_ENV
DEFAULT_PROJECT_OPEN_FEE_CREDITS = DEFAULT_PROJECT_OPEN_MIN_CREDITS


def project_open_minimum_credits() -> float:
    """Balance a wallet must show to open a project, in WHOLE credits.

    0 disables the check entirely.
    """
    raw = os.getenv(PROJECT_OPEN_MIN_CREDITS_ENV)
    if raw is None or not str(raw).strip():
        return float(DEFAULT_PROJECT_OPEN_MIN_CREDITS)
    try:
        return float(max(0, math.ceil(float(raw) - 1e-9)))
    except (TypeError, ValueError):
        return float(DEFAULT_PROJECT_OPEN_MIN_CREDITS)

# Per-tier markup used when the DB tier row is unavailable. Mirrors the
# financial model's ladder (core/financials.py TIER_MARKUPS) so runtime
# charges and the admin Financials view stay in the same units.
FALLBACK_MARKUP_RATES: dict[str, float] = dict(TIER_MARKUPS)

# Pre-flight base API cost estimates (USD) per pipeline phase. These size the
# credit hold only — settlement reconciles against actual token_usage rows, so
# an off estimate self-corrects (excess refunds via hold_release, overage
# debits via job_settle). Phases 1-3 are text-model passes; phase 4 fans out
# image generations per reference asset; phase 6 is per-second video billing.
# Override with MORPHEUSWIRE_PHASE_COST_ESTIMATES="1:0.05,4:2.0,6:3.5".
PHASE_COST_ESTIMATES_ENV = "MORPHEUSWIRE_PHASE_COST_ESTIMATES"
PHASE_BASE_COST_ESTIMATES_USD: dict[int, float] = {
    1: 0.05,
    2: 0.20,
    3: 0.40,
    4: 1.50,
    5: 0.25,
    6: 2.50,
}

# Per-phase credit floors. Empty: phase holds come from the cost estimate plus
# the buffer, and settlement refunds the remainder. The 5-credit reserve is a
# PROJECT-STARTUP concept (project_open_fee_credits), not a per-phase one.
PHASE_MIN_HOLD_CREDITS: dict[int, int] = {}


def min_hold_credits_for_phases(phases: Any) -> int:
    """Highest per-phase credit floor across the phases in this job."""
    floor = 0
    for phase in phases or ():
        try:
            floor = max(floor, PHASE_MIN_HOLD_CREDITS.get(int(phase), 0))
        except (TypeError, ValueError):
            continue
    return floor


# Human labels for the worker job keys that appear in hold/settle ledger
# rows (reference_id = "{project_id}:{job_key}"). Used for write-time
# descriptions and the /transactions display enrichment.
STAGE_LABELS: dict[str, str] = {
    "reference_build": "Reference renders",
    "frame_generation": "Frame renders",
    "video_generation": "Video renders",
    "script_generation": "Script generation",
    "page_generation": "Page renders",
    "skeleton_generation": "Story outline",
    "entity_generation": "Cast & locations",
}


def stage_label_from_job_ref(pipeline_job_id: str | None) -> str:
    """'proj_abc:video_generation' -> 'Video renders' (title-cased fallback)."""
    job_key = str(pipeline_job_id or "").rsplit(":", 1)[-1].strip()
    if not job_key:
        return "Pipeline run"
    if job_key in STAGE_LABELS:
        return STAGE_LABELS[job_key]
    if job_key.startswith("phase_") and job_key[6:].isdigit():
        return f"Phase {job_key[6:]}"
    return job_key.replace("_", " ").replace("-", " ").strip().capitalize() or "Pipeline run"


def _phase_cost_overrides() -> dict[int, float]:
    raw = os.getenv(PHASE_COST_ESTIMATES_ENV, "").strip()
    if not raw:
        return {}
    overrides: dict[int, float] = {}
    for pair in raw.split(","):
        phase_str, _, cost_str = pair.partition(":")
        try:
            overrides[int(phase_str.strip())] = max(0.0, float(cost_str.strip()))
        except (TypeError, ValueError):
            continue
    return overrides


def estimate_base_cost_for_phases(phases: Any, *, default: float = 0.50) -> float:
    """Sum the per-phase base cost estimates for a pipeline run's phase list.

    Falls back to `default` when the phase list is empty/unknown so the hold
    is never zero for a run that will definitely spend API dollars.
    """
    table = {**PHASE_BASE_COST_ESTIMATES_USD, **_phase_cost_overrides()}
    total = 0.0
    for phase in phases or ():
        try:
            total += table.get(int(phase), 0.0)
        except (TypeError, ValueError):
            continue
    return total if total > 0 else default


# These jobs only assemble already-durable project artifacts. They make no
# billable model or media-provider calls, so an unknown phase must not fall
# through to the protective $0.50 estimate used for potentially paid work.
NON_BILLABLE_PIPELINE_JOBS = frozenset({"export"})


def job_preflight_cost_for_phases(job_name: str, phases: Any) -> tuple[float, int]:
    """Return the base-cost estimate and credit floor for a queued job."""
    if str(job_name or "").strip().lower() in NON_BILLABLE_PIPELINE_JOBS:
        return 0.0, 0
    return estimate_base_cost_for_phases(phases), min_hold_credits_for_phases(phases)


def economy_enabled() -> bool:
    """Credit charging is ON by default — set the env var to false to opt out
    (local tooling, CI). Wallets hold on job spawn, settle on completion, and
    the project-open fee is charged at creation."""
    return os.getenv(ECONOMY_ENABLED_ENV, "true").strip().lower() in ("1", "true", "yes")


def economy_audit_mode() -> bool:
    """Audit mode logs would-be blocks without enforcing. OFF by default —
    insufficient balances genuinely block with HTTP 402."""
    return os.getenv(ECONOMY_AUDIT_MODE_ENV, "false").strip().lower() in ("1", "true", "yes")


def hold_buffer_percent() -> float:
    try:
        return max(0.0, float(os.getenv(HOLD_BUFFER_PERCENT_ENV) or 0.20))
    except (TypeError, ValueError):
        return 0.20


def default_trial_credits() -> float:
    """Trial wallet grant in CREDITS (~1 week of the Creator bundle)."""
    fallback = float(bundle_credits("trial"))
    try:
        return max(0.0, float(os.getenv(DEFAULT_TRIAL_CREDITS_ENV) or fallback))
    except (TypeError, ValueError):
        return fallback


def signup_bonus_credits() -> float:
    """Starting credit balance for a brand-new account."""
    try:
        raw = os.getenv(SIGNUP_BONUS_CREDITS_ENV)
        return max(0.0, float(raw) if raw else DEFAULT_SIGNUP_BONUS_CREDITS)
    except (TypeError, ValueError):
        return DEFAULT_SIGNUP_BONUS_CREDITS


def trial_frame_cap() -> int:
    try:
        return max(1, int(os.getenv(TRIAL_FRAME_CAP_ENV) or 30))
    except (TypeError, ValueError):
        return 30


@dataclass(slots=True)
class EconomyPreflightResult:
    allowed: bool
    reason: str
    tier_id: str
    markup_rate: float
    estimated_cost_credits: float
    hold_id: str | None
    balance_credits: float
    audit_only: bool
    # The buffered/floored hold the preflight compares the balance against.
    # Defaults to 0 so existing constructions stay valid.
    required_hold_credits: float = 0.0
    authoring_revision: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "allowed": self.allowed,
            "reason": self.reason,
            "tier_id": self.tier_id,
            "markup_rate": self.markup_rate,
            # Credits are whole units -- never surface a fractional credit to
            # the API or the studio. The estimate rounds UP so a quoted cost is
            # never less than what settlement can charge.
            "estimated_cost_credits": math.ceil(self.estimated_cost_credits - 1e-9)
            if self.estimated_cost_credits > 0
            else 0,
            "hold_id": self.hold_id,
            "balance_credits": int(self.balance_credits),
            # What the gate ACTUALLY compares the balance against: the estimate
            # plus the buffer, floored by the per-phase minimum. Quoting the
            # unbuffered estimate as the shortfall told a blocked user to top up
            # less than the gate requires, so the next attempt blocked again.
            "required_hold_credits": int(self.required_hold_credits),
            "audit_only": self.audit_only,
            "authoring_revision": self.authoring_revision,
        }


async def resolve_user_tier(user_id: str) -> tuple[str, float]:
    """Resolve the user's subscription tier and markup rate.

    Returns (tier_id, markup_rate). Falls back to the financial-model PAYG rate.
    """
    persistence = get_economy_persistence()
    if persistence is None:
        return "payg", FALLBACK_MARKUP_RATES["payg"]

    sub = await persistence.get_active_subscription(user_id)
    if sub:
        tier_id = str(sub.get("tier_id") or "payg")
        tier = await persistence.get_subscription_tier(tier_id)
        if tier:
            return tier_id, float(
                tier.get("api_markup_rate")
                or FALLBACK_MARKUP_RATES.get(tier_id, FALLBACK_MARKUP_RATES["payg"])
            )
        return tier_id, FALLBACK_MARKUP_RATES.get(tier_id, FALLBACK_MARKUP_RATES["payg"])

    return "payg", FALLBACK_MARKUP_RATES["payg"]


def estimate_job_cost(
    base_api_cost_usd: float,
    markup_rate: float,
    *,
    tier_id: str = "payg",
    project_profile: str | None = None,
) -> float:
    """Estimate job cost in CREDITS at the financial-model ratio.

    Per core/financials.py, the credit COUNT is uniform across tiers — the
    base markup is baked in via the PAYG basis (raw * (1+BASE_MARKUP) /
    USD_PER_CREDIT_PAYG). ``markup_rate`` is kept for ledger stamping only;
    the tier discount lives in the $/credit purchase price, not the count.
    PAYG project open fees (retail USD) convert at the PAYG credit price.
    """
    credits = job_credits_exact(base_api_cost_usd)
    if tier_id == "payg" and project_profile:
        open_fee_usd = PAYG_OPEN_FEES.get(project_profile.lower(), 0.0)
        if USD_PER_CREDIT_PAYG > 0:
            credits += open_fee_usd / USD_PER_CREDIT_PAYG
    return credits


def required_hold_credits_for_job(
    estimated_base_cost_usd: float,
    *,
    markup_rate: float = FALLBACK_MARKUP_RATES["payg"],
    tier_id: str = "payg",
    project_profile: str | None = None,
    min_hold_credits: int = 0,
    buffer_percent: float | None = None,
) -> int:
    """Return the exact whole-credit reservation used by preflight.

    Quote surfaces and the mutating gate must share this pure calculation;
    otherwise a user can accept a displayed price and immediately fail a
    larger hidden buffered hold. ``buffer_percent=None`` reads the configured
    runtime buffer, while tests/callers may inject a stable value.
    """
    estimated_credits = estimate_job_cost(
        estimated_base_cost_usd,
        markup_rate,
        tier_id=tier_id,
        project_profile=project_profile,
    )
    buffer = (
        hold_buffer_percent()
        if buffer_percent is None
        else max(0.0, float(buffer_percent))
    )
    buffered = (
        math.ceil(estimated_credits * (1.0 + buffer) - 1e-9)
        if estimated_credits > 0
        else 0
    )
    return max(buffered, max(0, int(min_hold_credits or 0)))


async def economy_preflight_gate(
    user_id: str,
    pipeline_job_id: str,
    *,
    estimated_base_cost_usd: float = 0.0,
    project_profile: str | None = None,
    min_hold_credits: int = 0,
    authoring_revision: str | None = None,
) -> EconomyPreflightResult:
    """Pre-flight credit gate: estimate cost, check balance, place hold.

    When the economy is disabled or in audit mode, the gate logs what it
    would do but does not block.
    """
    revision = str(authoring_revision or "").strip() or None
    if not economy_enabled():
        return EconomyPreflightResult(
            allowed=True,
            reason="economy_disabled",
            tier_id="payg",
            markup_rate=FALLBACK_MARKUP_RATES["payg"],
            estimated_cost_credits=0.0,
            hold_id=None,
            balance_credits=0.0,
            audit_only=True,
            authoring_revision=revision,
        )

    audit_only = economy_audit_mode()
    persistence = get_economy_persistence()
    if persistence is None:
        return EconomyPreflightResult(
            allowed=True,
            reason="persistence_unavailable",
            tier_id="payg",
            markup_rate=FALLBACK_MARKUP_RATES["payg"],
            estimated_cost_credits=0.0,
            hold_id=None,
            balance_credits=0.0,
            audit_only=True,
            authoring_revision=revision,
        )

    tier_id, markup_rate = await resolve_user_tier(user_id)
    estimated_credits = estimate_job_cost(
        estimated_base_cost_usd,
        markup_rate,
        tier_id=tier_id,
        project_profile=project_profile,
    )
    # Whole credits only: the credit is the billing unit, so every wallet
    # movement is integral. The hold rounds UP (buffer absorbs the round);
    # settlement refunds land the net charge on the billed integer.
    #
    # The buffer also absorbs the gap between this estimate and per-generation
    # billing. Settlement charges each generation its own whole credit
    # (core.financials.unit_credits_billed), so a phase weighted toward $0.005
    # upscales bills more credits than converting its dollar total once would
    # suggest; at observed live model mixes that gap sits inside the 20%.
    hold_amount = required_hold_credits_for_job(
        estimated_base_cost_usd,
        markup_rate=markup_rate,
        tier_id=tier_id,
        project_profile=project_profile,
        min_hold_credits=min_hold_credits,
    )

    wallet = await persistence.get_wallet(user_id)
    balance = float(wallet.get("balance_credits") or 0) if wallet else 0.0

    if hold_amount > 0 and balance < hold_amount:
        reason = "insufficient_credits"
        logger.warning(
            "economy_preflight_blocked user=%s tier=%s balance=%.4f required=%.4f audit=%s",
            user_id, tier_id, balance, hold_amount, audit_only,
        )
        if audit_only:
            return EconomyPreflightResult(
                allowed=True,
                reason=f"audit:{reason}",
                tier_id=tier_id,
                markup_rate=markup_rate,
                estimated_cost_credits=estimated_credits,
                hold_id=None,
                balance_credits=balance,
                audit_only=True,
                required_hold_credits=hold_amount,
                authoring_revision=revision,
            )
        return EconomyPreflightResult(
            allowed=False,
            reason=reason,
            tier_id=tier_id,
            markup_rate=markup_rate,
            estimated_cost_credits=estimated_credits,
            hold_id=None,
            balance_credits=balance,
            audit_only=False,
            required_hold_credits=hold_amount,
            authoring_revision=revision,
        )

    hold_id: str | None = None
    if hold_amount > 0:
        existing_hold = None
        try:
            existing_hold = await persistence.get_active_hold_for_job(
                pipeline_job_id,
                authoring_revision=revision,
            )
        except Exception as exc:
            logger.warning(
                "economy_preflight_hold_lookup_failed user=%s job=%s err=%s",
                user_id, pipeline_job_id, exc,
            )
        if existing_hold and float(existing_hold.get("hold_credits") or 0) >= hold_amount:
            hold_id = str(existing_hold.get("id") or "") or None
            if hold_id:
                return EconomyPreflightResult(
                    allowed=True,
                    reason="hold_reused",
                    tier_id=tier_id,
                    markup_rate=markup_rate,
                    estimated_cost_credits=estimated_credits,
                    hold_id=hold_id,
                    balance_credits=balance,
                    audit_only=audit_only,
                    required_hold_credits=hold_amount,
                    authoring_revision=revision,
                )

        debit_applied = False
        try:
            await persistence.debit_credits(
                user_id,
                hold_amount,
                "job_hold",
                reference_id=pipeline_job_id,
                reference_kind="pipeline_job",
                tier_id=tier_id,
                markup_rate=markup_rate,
                description=f"Hold — {stage_label_from_job_ref(pipeline_job_id)} (refunds if unused)",
                metadata={"authoring_revision": revision} if revision else None,
            )
            debit_applied = True
            hold_row = await persistence.create_hold(
                user_id=user_id,
                pipeline_job_id=pipeline_job_id,
                hold_credits=hold_amount,
                estimated_cost_usd=estimated_base_cost_usd,
                tier_id=tier_id,
                api_markup_rate=markup_rate,
                authoring_revision=revision,
            )
            hold_id = str(hold_row.get("id") or "")
            wallet = await persistence.get_wallet(user_id)
            balance = float(wallet.get("balance_credits") or 0) if wallet else 0.0
        except Exception as exc:
            logger.warning(
                "economy_preflight_hold_failed user=%s job=%s err=%s",
                user_id, pipeline_job_id, exc,
            )
            if debit_applied and not audit_only:
                try:
                    await persistence.credit_credits(
                        user_id,
                        hold_amount,
                        "hold_release",
                        reference_id=pipeline_job_id,
                        reference_kind="pipeline_job",
                        tier_id=tier_id,
                        description=(
                            f"Refund — hold row failed for "
                            f"{stage_label_from_job_ref(pipeline_job_id)}"
                        ),
                    )
                    wallet = await persistence.get_wallet(user_id)
                    balance = float(wallet.get("balance_credits") or 0) if wallet else balance
                except Exception as refund_exc:
                    logger.error(
                        "economy_preflight_hold_refund_failed user=%s job=%s err=%s",
                        user_id, pipeline_job_id, refund_exc,
                    )
            if not audit_only:
                return EconomyPreflightResult(
                    allowed=False,
                    reason="hold_failed",
                    tier_id=tier_id,
                    markup_rate=markup_rate,
                    estimated_cost_credits=estimated_credits,
                    hold_id=None,
                    balance_credits=balance,
                    audit_only=False,
                    required_hold_credits=hold_amount,
                    authoring_revision=revision,
                )

    return EconomyPreflightResult(
        allowed=True,
        reason="hold_placed" if hold_id else "no_hold_needed",
        tier_id=tier_id,
        markup_rate=markup_rate,
        estimated_cost_credits=estimated_credits,
        hold_id=hold_id,
        balance_credits=balance,
        audit_only=audit_only,
        required_hold_credits=hold_amount,
        authoring_revision=revision,
    )


def project_open_reserve_ref(project_id: str) -> str:
    """Hold key for a project's open reserve.

    Mirrors the ``{project_id}:{job_key}`` convention the per-job holds use so
    the reserve reads as a normal hold row everywhere else.
    """
    return f"{str(project_id or '').strip()}:project_open"


async def require_project_open_balance(user_id: str, project_id: str) -> dict[str, Any]:
    """Can this wallet open a project? A read, and nothing else.

    Opening a project moves no credits. This compares the balance against
    :func:`project_open_minimum_credits` and answers yes or no — there is no
    debit, no hold row, no refund path and nothing to release later, so there
    is no state to strand if creation fails, if the process dies midway, or if
    the user never returns to the project.

    What the user owes is their real LLM and media usage, billed from canonical
    job cost by the per-job hold/settle path. This gate only stops a start that
    could never be funded.

    Returns {"allowed", "charged", "reason", "credits", "balance_credits",
    "tier_id"}. ``charged`` is always False and is kept so existing callers and
    the 402 payload shape keep working; ``credits`` is the REQUIRED balance,
    not an amount taken. Disabled or persistence-less environments allow;
    audit mode logs a would-be block but allows; enforcing mode returns
    allowed=False on insufficient balance (caller raises 402).
    """
    required = project_open_minimum_credits()

    def _result(*, allowed: bool, reason: str,
                balance: float = 0.0, tier_id: str = "payg") -> dict[str, Any]:
        return {
            "allowed": allowed,
            # Nothing is ever charged to open a project. Kept for payload shape.
            "charged": False,
            "reason": reason,
            "credits": required,
            "required_credits": required,
            "balance_credits": round(balance, 4),
            "tier_id": tier_id,
        }

    if required <= 0 or not economy_enabled():
        return _result(allowed=True, reason="economy_disabled")
    persistence = get_economy_persistence()
    if persistence is None:
        return _result(allowed=True, reason="persistence_unavailable")

    audit_only = economy_audit_mode()
    tier_id, _markup = await resolve_user_tier(user_id)
    wallet = await persistence.get_wallet(user_id)
    balance = float(wallet.get("balance_credits") or 0) if wallet else 0.0

    if balance < required:
        logger.warning(
            "project_open_balance_blocked user=%s project=%s balance=%.4f required=%.4f audit=%s",
            user_id, project_id, balance, required, audit_only,
        )
        if audit_only:
            return _result(allowed=True, reason="audit:insufficient_credits",
                           balance=balance, tier_id=tier_id)
        return _result(allowed=False, reason="insufficient_credits",
                       balance=balance, tier_id=tier_id)

    # Balance untouched: the same number goes back out that came in.
    return _result(allowed=True, reason="balance_sufficient",
                   balance=balance, tier_id=tier_id)


async def release_project_open_reserve(project_id: str) -> dict[str, Any] | None:
    """Give back a project's open reserve. Idempotent.

    LEGACY DRAIN. Opening a project no longer reserves anything — see
    :func:`require_project_open_balance` — so no new reserve can be created.
    This stays wired into settlement because projects opened before that change
    still hold real credits, and deleting the release would strand them at
    'held' forever. It no-ops for every project created since.

    Returns None when there is nothing held -- no reserve, already released,
    or the economy is off.
    """
    if not economy_enabled():
        return None
    persistence = get_economy_persistence()
    if persistence is None:
        return None

    ref = project_open_reserve_ref(project_id)
    try:
        hold = await persistence.get_active_hold_for_job(ref)
    except Exception as exc:
        logger.warning("project_open_reserve_lookup_failed project=%s err=%s", project_id, exc)
        return None
    if not hold:
        return None

    credits = int(hold.get("hold_credits") or 0)
    user_id = str(hold.get("user_id") or "")
    if credits <= 0 or not user_id:
        return None

    try:
        await persistence.credit_credits(
            user_id,
            credits,
            "hold_release",
            reference_id=project_id,
            reference_kind="project",
            tier_id=str(hold.get("tier_id") or "payg"),
            description=f"Released — project open reserve returned ({credits} credits); usage is billed directly",
        )
        await persistence.release_hold(str(hold.get("id")))
    except Exception as exc:
        logger.warning(
            "project_open_reserve_release_failed project=%s user=%s err=%s",
            project_id, user_id, exc,
        )
        return None

    logger.info(
        "project_open_reserve_released project=%s user=%s credits=%d",
        project_id, user_id, credits,
    )
    return {"project_id": project_id, "user_id": user_id, "credits": credits}


async def _already_granted(persistence: Any, user_id: str, kind: str) -> bool:
    """Whether this user has ever received a credit of this ledger kind."""
    rows = await persistence.list_transactions(user_id, limit=1, kind=kind)
    return bool(rows)


async def _grant_once(
    user_id: str,
    credits: float,
    kind: str,
    *,
    tier_id: str | None,
    description: str,
) -> dict[str, Any] | None:
    """Credit a one-time grant, skipping if the ledger already shows one.

    ``economy_credit_credits`` ADDS to the balance -- it is an upsert on the
    wallet row, not an idempotent grant -- so a caller that runs on every
    bootstrap must check the ledger itself. Concurrent bootstraps can still
    race past this read, which is why signup_bonus also carries a partial
    unique index; the insert then fails and we treat it as already granted.
    """
    persistence = get_economy_persistence()
    if persistence is None or credits <= 0 or not user_id:
        return None
    try:
        if await _already_granted(persistence, user_id, kind):
            return None
        return await persistence.credit_credits(
            user_id,
            credits,
            kind,
            tier_id=tier_id,
            description=description,
        )
    except Exception as exc:
        logger.warning("grant_%s_failed user=%s err=%s", kind, user_id, exc)
        return None


async def grant_signup_bonus(user_id: str) -> dict[str, Any] | None:
    """Give a new account its starting credits, once, and with it a wallet.

    Runs for every role on every bootstrap. The wallet row is created by this
    grant, so until an account receives it, it has no wallet at all and cannot
    be seen or credited from the admin console.
    """
    persistence = get_economy_persistence()
    try:
        if persistence is not None and await _already_granted(
            persistence, user_id, "trial_grant"
        ):
            return None
    except Exception as exc:
        logger.warning("grant_signup_bonus_failed user=%s err=%s", user_id, exc)
        return None
    credits = signup_bonus_credits()
    granted = await _grant_once(
        user_id,
        credits,
        "signup_bonus",
        tier_id=None,
        description=f"Welcome bonus ({credits:.0f} credits)",
    )
    if granted is not None:
        logger.info("signup_bonus_granted user=%s credits=%s", user_id, credits)
    return granted


async def grant_trial_credits(user_id: str) -> dict[str, Any] | None:
    """Grant default trial credits to a user's wallet, once.

    This used to call credit_credits unconditionally on every bootstrap,
    commented as "idempotent via upsert". The upsert is on the wallet row and
    ADDS the credits, so a returning trial user was topped up on every single
    sign-in.
    """
    persistence = get_economy_persistence()
    try:
        if persistence is not None and await _already_granted(
            persistence, user_id, "signup_bonus"
        ):
            return None
    except Exception as exc:
        logger.warning("grant_trial_grant_failed user=%s err=%s", user_id, exc)
        return None
    credits = default_trial_credits()
    return await _grant_once(
        user_id,
        credits,
        "trial_grant",
        tier_id="trial",
        description=f"Welcome trial credits ({credits:.0f})",
    )
