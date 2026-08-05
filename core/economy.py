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

# Credits RESERVED (not charged) when a project is created, every tier. This
# is a startup hold: it proves the wallet can fund a start, and
# release_project_open_reserve gives it back as soon as real usage begins
# billing, so an abandoned project costs nothing.
#
# Deliberately expressed in credits, not derived from a retail USD figure.
# It used to be $3.00 / $0.06 = 50 credits, which reserved more than a whole
# 4-beat outline+graph run consumes and locked users out of their own wallet
# (live: a 32-credit balance could not open a project OR clear a 44-credit
# reference build). A reserve is a solvency check, not a price.
PROJECT_OPEN_FEE_CREDITS_ENV = "MORPHEUSWIRE_PROJECT_OPEN_FEE_CREDITS"
DEFAULT_PROJECT_OPEN_FEE_CREDITS = 5


def project_open_fee_credits() -> float:
    """Project-startup reserve in WHOLE credits."""
    raw = os.getenv(PROJECT_OPEN_FEE_CREDITS_ENV)
    if raw is None or not str(raw).strip():
        return float(DEFAULT_PROJECT_OPEN_FEE_CREDITS)
    try:
        return float(max(0, math.ceil(float(raw) - 1e-9)))
    except (TypeError, ValueError):
        return float(DEFAULT_PROJECT_OPEN_FEE_CREDITS)


def project_open_fee_usd() -> float:
    """Retail value of the startup reserve, for ledger/estimate display."""
    return project_open_fee_credits() * USD_PER_CREDIT_PAYG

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


async def economy_preflight_gate(
    user_id: str,
    pipeline_job_id: str,
    *,
    estimated_base_cost_usd: float = 0.0,
    project_profile: str | None = None,
    min_hold_credits: int = 0,
) -> EconomyPreflightResult:
    """Pre-flight credit gate: estimate cost, check balance, place hold.

    When the economy is disabled or in audit mode, the gate logs what it
    would do but does not block.
    """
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
        )

    tier_id, markup_rate = await resolve_user_tier(user_id)
    estimated_credits = estimate_job_cost(
        estimated_base_cost_usd,
        markup_rate,
        tier_id=tier_id,
        project_profile=project_profile,
    )
    buffer = hold_buffer_percent()
    # Whole credits only: the credit is the billing unit, so every wallet
    # movement is integral. The hold rounds UP (buffer absorbs the round);
    # settlement refunds land the net charge on the billed integer.
    #
    # The buffer also absorbs the gap between this estimate and per-generation
    # billing. Settlement charges each generation its own whole credit
    # (core.financials.unit_credits_billed), so a phase weighted toward $0.005
    # upscales bills more credits than converting its dollar total once would
    # suggest; at observed live model mixes that gap sits inside the 20%.
    hold_amount = math.ceil(estimated_credits * (1.0 + buffer) - 1e-9) if estimated_credits > 0 else 0
    # Per-phase reserve floor (PHASE_MIN_HOLD_CREDITS). Only ever raises the
    # hold; settlement still refunds down to what the job actually used, so a
    # floor costs the user nothing on a cheap run.
    if min_hold_credits > 0:
        hold_amount = max(hold_amount, int(min_hold_credits))

    wallet = await persistence.get_wallet(user_id)
    balance = float(wallet.get("balance_credits") or 0) if wallet else 0.0
    hold_id: str | None = None
    reservation_reason = "no_hold_needed"
    if hold_amount > 0:
        try:
            description = (
                f"Hold — {stage_label_from_job_ref(pipeline_job_id)} "
                "(refunds if unused)"
            )
            reserve_atomic = getattr(persistence, "reserve_hold_atomic", None)
            if callable(reserve_atomic):
                reservation = await reserve_atomic(
                    user_id=user_id,
                    pipeline_job_id=pipeline_job_id,
                    hold_credits=hold_amount,
                    estimated_cost_usd=estimated_base_cost_usd,
                    tier_id=tier_id,
                    api_markup_rate=markup_rate,
                    description=description,
                )
                if not isinstance(reservation, dict):
                    raise RuntimeError("invalid_hold_reservation_response")
                balance = float(reservation.get("balance_credits") or 0)
                hold_id = str(reservation.get("hold_id") or "") or None
                reservation_reason = str(reservation.get("reason") or "hold_failed")
                if not bool(reservation.get("allowed")):
                    logger.warning(
                        "economy_preflight_blocked user=%s tier=%s balance=%.4f "
                        "required=%.4f audit=%s",
                        user_id,
                        tier_id,
                        balance,
                        hold_amount,
                        audit_only,
                    )
                    return EconomyPreflightResult(
                        allowed=audit_only,
                        reason=(
                            f"audit:{reservation_reason}"
                            if audit_only
                            else reservation_reason
                        ),
                        tier_id=tier_id,
                        markup_rate=markup_rate,
                        estimated_cost_credits=estimated_credits,
                        hold_id=hold_id,
                        balance_credits=balance,
                        audit_only=audit_only,
                        required_hold_credits=hold_amount,
                    )
                if not hold_id:
                    raise RuntimeError("hold_reservation_missing_id")
            else:
                # Compatibility path for lightweight test doubles. The
                # production Economy implementation always uses the atomic RPC.
                lookup_active = getattr(persistence, "get_active_hold_for_job", None)
                existing = (
                    await lookup_active(pipeline_job_id)
                    if callable(lookup_active)
                    else None
                )
                if existing and existing.get("id"):
                    owner_id = str(existing.get("user_id") or "")
                    existing_credits = float(existing.get("hold_credits") or 0)
                    if owner_id != user_id:
                        raise RuntimeError("hold_owner_mismatch")
                    if existing_credits < hold_amount:
                        raise RuntimeError("existing_hold_below_required_amount")
                    hold_id = str(existing.get("id") or "")
                    reservation_reason = "hold_reused"
                else:
                    if balance < hold_amount:
                        logger.warning(
                            "economy_preflight_blocked user=%s tier=%s balance=%.4f "
                            "required=%.4f audit=%s",
                            user_id,
                            tier_id,
                            balance,
                            hold_amount,
                            audit_only,
                        )
                        return EconomyPreflightResult(
                            allowed=audit_only,
                            reason=(
                                "audit:insufficient_credits"
                                if audit_only
                                else "insufficient_credits"
                            ),
                            tier_id=tier_id,
                            markup_rate=markup_rate,
                            estimated_cost_credits=estimated_credits,
                            hold_id=None,
                            balance_credits=balance,
                            audit_only=audit_only,
                            required_hold_credits=hold_amount,
                        )
                    await persistence.debit_credits(
                        user_id,
                        hold_amount,
                        "job_hold",
                        reference_id=pipeline_job_id,
                        reference_kind="pipeline_job",
                        tier_id=tier_id,
                        markup_rate=markup_rate,
                        description=description,
                    )
                    hold_row = await persistence.create_hold(
                        user_id=user_id,
                        pipeline_job_id=pipeline_job_id,
                        hold_credits=hold_amount,
                        estimated_cost_usd=estimated_base_cost_usd,
                        tier_id=tier_id,
                        api_markup_rate=markup_rate,
                    )
                    hold_id = str(hold_row.get("id") or "") or None
                    if not hold_id:
                        raise RuntimeError("hold_creation_missing_id")
                    reservation_reason = "hold_placed"
                wallet = await persistence.get_wallet(user_id)
                balance = float(wallet.get("balance_credits") or 0) if wallet else 0.0

            if reservation_reason == "hold_reused":
                logger.info(
                    "economy_preflight_reuse_hold user=%s job=%s hold=%s credits=%.4f",
                    user_id,
                    pipeline_job_id,
                    hold_id,
                    hold_amount,
                )
        except Exception as exc:
            logger.warning(
                "economy_preflight_hold_failed user=%s job=%s err=%s",
                user_id, pipeline_job_id, exc,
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
                )
            reservation_reason = "audit:hold_failed"

    return EconomyPreflightResult(
        allowed=True,
        reason=reservation_reason,
        tier_id=tier_id,
        markup_rate=markup_rate,
        estimated_cost_credits=estimated_credits,
        hold_id=hold_id,
        balance_credits=balance,
        audit_only=audit_only,
        required_hold_credits=hold_amount,
    )


def project_open_reserve_ref(project_id: str) -> str:
    """Hold key for a project's open reserve.

    Mirrors the ``{project_id}:{job_key}`` convention the per-job holds use so
    the reserve reads as a normal hold row everywhere else.
    """
    return f"{str(project_id or '').strip()}:project_open"


async def charge_project_open_fee(user_id: str, project_id: str) -> dict[str, Any]:
    """Reserve the flat project-open fee (~$3 = 50 CR) at project creation.

    This is a RESERVE, not a sale. It exists so a project cannot be opened
    against a wallet that could never fund it -- the money a user actually
    owes is their real LLM/media usage, billed from canonical job cost by
    the per-job hold/settle path. The reserve is therefore recorded as a hold
    row alongside the debit and released by
    :func:`release_project_open_reserve` once real spend starts settling, so
    an abandoned project costs nothing.

    Returns {"allowed", "charged", "reason", "credits", "balance_credits",
    "tier_id"}. Follows the same enabled/audit semantics as the preflight
    gate: disabled or persistence-less environments allow without charging;
    audit mode logs a would-be block; enforcing mode returns allowed=False
    on insufficient balance (caller raises 402).
    """
    fee = project_open_fee_credits()

    def _result(*, allowed: bool, charged: bool, reason: str,
                balance: float = 0.0, tier_id: str = "payg") -> dict[str, Any]:
        return {
            "allowed": allowed,
            "charged": charged,
            "reason": reason,
            "credits": fee,
            "balance_credits": round(balance, 4),
            "tier_id": tier_id,
        }

    if fee <= 0 or not economy_enabled():
        return _result(allowed=True, charged=False, reason="economy_disabled")
    persistence = get_economy_persistence()
    if persistence is None:
        return _result(allowed=True, charged=False, reason="persistence_unavailable")

    audit_only = economy_audit_mode()
    tier_id, _markup = await resolve_user_tier(user_id)
    wallet = await persistence.get_wallet(user_id)
    balance = float(wallet.get("balance_credits") or 0) if wallet else 0.0

    if balance < fee:
        logger.warning(
            "project_open_fee_blocked user=%s project=%s balance=%.4f fee=%.4f audit=%s",
            user_id, project_id, balance, fee, audit_only,
        )
        if audit_only:
            return _result(allowed=True, charged=False,
                           reason="audit:insufficient_credits",
                           balance=balance, tier_id=tier_id)
        return _result(allowed=False, charged=False, reason="insufficient_credits",
                       balance=balance, tier_id=tier_id)

    try:
        await persistence.debit_credits(
            user_id,
            fee,
            "project_open",
            reference_id=project_id,
            reference_kind="project",
            tier_id=tier_id,
            description=f"Reserved — {fee:.0f} credits held to open the project (refunds as usage is billed)",
        )
        # Record the reserve as a hold so it can be given back. Without this
        # row the debit is indistinguishable from a sale and there is nothing
        # for release_project_open_reserve to find.
        try:
            await persistence.create_hold(
                user_id=user_id,
                pipeline_job_id=project_open_reserve_ref(project_id),
                hold_credits=fee,
                estimated_cost_usd=project_open_fee_usd(),
                tier_id=tier_id,
                api_markup_rate=_markup,
            )
        except Exception as hold_exc:
            # The debit already landed; a missing hold row means the reserve
            # can't auto-release, so surface it rather than silently keeping
            # the user's credits.
            logger.warning(
                "project_open_reserve_hold_missing user=%s project=%s err=%s",
                user_id, project_id, hold_exc,
            )
    except Exception as exc:
        logger.warning(
            "project_open_fee_debit_failed user=%s project=%s err=%s",
            user_id, project_id, exc,
        )
        if audit_only:
            return _result(allowed=True, charged=False, reason="audit:debit_failed",
                           balance=balance, tier_id=tier_id)
        return _result(allowed=False, charged=False, reason="debit_failed",
                       balance=balance, tier_id=tier_id)

    return _result(allowed=True, charged=True, reason="charged",
                   balance=balance - fee, tier_id=tier_id)


async def refund_project_open_fee(user_id: str, project_id: str, credits: float) -> None:
    """Return the open fee when project scaffolding fails after the debit."""
    if credits <= 0:
        return
    persistence = get_economy_persistence()
    if persistence is None:
        return
    try:
        await persistence.credit_credits(
            user_id,
            credits,
            "refund",
            reference_id=project_id,
            reference_kind="project",
            description=f"Refund — new project fee returned ({credits:.0f} credits, creation failed)",
        )
    except Exception as exc:
        logger.warning(
            "project_open_fee_refund_failed user=%s project=%s err=%s",
            user_id, project_id, exc,
        )


async def release_project_open_reserve(project_id: str) -> dict[str, Any] | None:
    """Give back a project's open reserve. Idempotent.

    Called once the project's first real job settles: at that point usage is
    being billed on its own merits, so the reserve has done its job (proving
    the wallet could fund a start) and holding it any longer would double-charge
    the user for opening a project they are now paying to run.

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
