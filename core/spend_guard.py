"""Solvency without reservation: the doorway check that replaces the hold.

The credit hold existed to answer one question — *can this user afford to
start?* — but it answered it by moving real credits, which is why it needed a
refund path, a hold row to find, an idempotent release and a settlement hook.
``core.economy`` already retired that pattern for the project-open fee and said
why: "four moving parts and four ways to strand a user's balance, all to answer
a question a comparison answers."

This module does the same for paid pipeline work. Under pay-as-you-go the wallet
is debited as each frame, clip and Story Atom wave lands
(:func:`core.cost_router.route_incremental`), so the live balance already
reflects everything spent. Solvency therefore needs only two comparisons:

* :func:`may_start` — a doorway. Enough balance to begin, nothing reserved.
* :func:`may_continue` — evaluated as each unit completes. When the balance is
  exhausted the run stops generating instead of overdrawing, which is the same
  mechanism as a user cancelling: work stops, and so does paying for it.

Neither moves credits. The only ledger movement is the charge for work that
actually happened.

Why a ceiling estimate is deliberately absent: the hold sized itself from the
media plan ceiling, and that ceiling was the defect. A 30-frame film reserved
823 credits to spend 14 (live `Brandon`, 2026-08-17) because clips were priced
one-per-frame when Story Atom packs several frames into one clip. Nothing here
predicts total cost, so nothing here can be wrong about it.
"""

from __future__ import annotations

import os
from dataclasses import dataclass


# Balance a wallet must show before paid pipeline work may begin. This is a
# solvency floor, NOT an estimate of the job: it exists so a wallet at zero
# cannot start work that would immediately stop, not to predict the bill.
JOB_START_MIN_CREDITS_ENV = "MORPHEUSWIRE_JOB_START_MIN_CREDITS"
DEFAULT_JOB_START_MIN_CREDITS = 1


def job_start_minimum_credits() -> int:
    """Credits required to begin paid work. ``0`` disables the doorway."""
    raw = os.getenv(JOB_START_MIN_CREDITS_ENV)
    if raw is None or not str(raw).strip():
        return DEFAULT_JOB_START_MIN_CREDITS
    try:
        return max(0, int(float(raw)))
    except (TypeError, ValueError):
        return DEFAULT_JOB_START_MIN_CREDITS


@dataclass(frozen=True)
class GuardDecision:
    """Whether paid work may proceed, and the numbers behind the answer."""

    allowed: bool
    reason: str
    balance_credits: int
    required_credits: int = 0

    def as_dict(self) -> dict[str, object]:
        return {
            "allowed": self.allowed,
            "reason": self.reason,
            "balanceCredits": self.balance_credits,
            "requiredCredits": self.required_credits,
        }


def _as_credits(value: object) -> int:
    """Whole credits, floored. A fractional balance never rounds up into spend."""
    try:
        return int(float(value or 0))
    except (TypeError, ValueError):
        return 0


def may_start(balance_credits: object, *, minimum: int | None = None) -> GuardDecision:
    """Doorway check before the first paid unit of a job.

    Nothing is reserved. A pass here is not a promise the whole job is
    affordable — :func:`may_continue` enforces that per unit as real costs land,
    which is the only point at which the real number exists.
    """
    balance = _as_credits(balance_credits)
    required = job_start_minimum_credits() if minimum is None else max(0, int(minimum))
    if required <= 0:
        return GuardDecision(True, "doorway_disabled", balance, 0)
    if balance >= required:
        return GuardDecision(True, "sufficient_balance", balance, required)
    return GuardDecision(False, "insufficient_balance", balance, required)


def may_continue(balance_credits: object) -> GuardDecision:
    """Whether the next unit may be generated, given the CURRENT balance.

    Called as each frame, clip or wave completes and its charge lands, so
    ``balance_credits`` is the post-charge balance. Exhaustion stops the run;
    it is not an error and not a failure of the job — the user simply owns
    everything produced up to that point and owes nothing further.
    """
    balance = _as_credits(balance_credits)
    if balance > 0:
        return GuardDecision(True, "balance_remaining", balance, 0)
    return GuardDecision(False, "balance_exhausted", balance, 0)


__all__ = [
    "DEFAULT_JOB_START_MIN_CREDITS",
    "JOB_START_MIN_CREDITS_ENV",
    "GuardDecision",
    "job_start_minimum_credits",
    "may_continue",
    "may_start",
]
