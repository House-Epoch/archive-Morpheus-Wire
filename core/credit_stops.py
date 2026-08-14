"""Credit stops: the meter runs, and the work halts at a clean cut.

There is no pre-charge and no hold. Work runs, the provider bills, the cost
router converts that bill to credits, and the wallet is debited for what
actually happened. The question this module answers is the one that model
raises: *when does a project that has run out of credit stop?*

Not mid-artifact. Stopping halfway through writing an image or a clip throws
away money already spent and leaves a half-made thing on screen. So the
pipeline declares **checkpoints** — the seams where stopping is clean:

* between Story Atom waves
* between images in a reference or frame render
* between clips

At each checkpoint the runner asks this module whether to continue. Because a
checkpoint can only be reached *after* the work before it is paid for, a
project is allowed to finish the piece it is in and land slightly negative
rather than abandon it. That overdraft is the price of never producing a torn
artifact, and it is bounded.

When the answer is stop, the run **pauses** — it does not fail. The project
keeps everything it has made, the reason is recorded as needing credits, and
topping up resumes from the same seam.
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from typing import Any, Literal

logger = logging.getLogger(__name__)

OVERDRAFT_FLOOR_ENV = "MORPHEUSWIRE_CREDIT_OVERDRAFT_FLOOR"

# How far below zero a run may go before the next checkpoint stops it. This is
# the "small negative" the model deliberately tolerates: enough to finish the
# image, clip or wave in flight, not enough to fund another one.
#
# Two floors, deliberately different, and this one is the tighter of the pair:
#
#   this module (-20)   WHERE a run stops — the policy, checked at each seam.
#   the schema (-100)   HOW FAR a wallet may ever go — the hard backstop, in
#                       `morpheuswire_overdraft_floor()`
#                       (supabase/migrations/20260811120000_post_paid_economics.sql).
#
# The gap between them is the headroom the artifact in flight settles into. If
# this floor is ever raised past the schema's, the settling debit starts being
# refused by the database and the run tears exactly where it was meant not to.
DEFAULT_OVERDRAFT_FLOOR_CREDITS = 20.0

Checkpoint = Literal["wave", "image", "clip", "export"]

#: Human wording for each seam, used in the pause message a person reads.
CHECKPOINT_LABELS: dict[str, str] = {
    "wave": "between writing passes",
    "image": "between images",
    "clip": "between clips",
    "export": "before the export",
}


def overdraft_floor_credits() -> float:
    """Credits a project may go negative before the next checkpoint stops it."""
    raw = (os.getenv(OVERDRAFT_FLOOR_ENV) or "").strip()
    if not raw:
        return DEFAULT_OVERDRAFT_FLOOR_CREDITS
    try:
        value = float(raw)
    except ValueError:
        return DEFAULT_OVERDRAFT_FLOOR_CREDITS
    # A negative floor is the same intent written the other way round.
    return abs(value)


@dataclass(frozen=True)
class StopDecision:
    """Whether the run may pass this checkpoint, and what to tell the user."""

    stop: bool
    checkpoint: str
    balance_credits: float
    floor_credits: float
    reason: str = ""
    message: str = ""

    @property
    def short_credits(self) -> int:
        """Credits needed to get back to zero, rounded up to a whole credit."""
        if self.balance_credits >= 0:
            return 0
        return int(-self.balance_credits) + (1 if -self.balance_credits % 1 else 0)

    def as_dict(self) -> dict[str, Any]:
        return {
            "stop": self.stop,
            "checkpoint": self.checkpoint,
            "balanceCredits": round(self.balance_credits, 4),
            "floorCredits": self.floor_credits,
            "shortCredits": self.short_credits,
            "reason": self.reason,
            "message": self.message,
        }


def evaluate_stop(
    balance_credits: float,
    *,
    checkpoint: str,
    floor_credits: float | None = None,
) -> StopDecision:
    """Decide at one checkpoint. Pure — the caller supplies the balance.

    Continue while the wallet is at or above the overdraft floor. The floor is
    negative territory on purpose: the piece just finished has already been
    charged, so a project that tips slightly under keeps what it made and stops
    at the next seam instead of tearing.
    """
    floor = overdraft_floor_credits() if floor_credits is None else abs(floor_credits)
    balance = float(balance_credits or 0.0)

    if balance > -floor:
        return StopDecision(
            stop=False,
            checkpoint=checkpoint,
            balance_credits=balance,
            floor_credits=floor,
            reason="within_balance",
        )

    where = CHECKPOINT_LABELS.get(checkpoint, "at a safe point")
    short = int(-balance) + (1 if -balance % 1 else 0)
    return StopDecision(
        stop=True,
        checkpoint=checkpoint,
        balance_credits=balance,
        floor_credits=floor,
        reason="out_of_credits",
        message=(
            f"Paused {where}. Everything made so far is saved. "
            f"Add {max(short, 1)} credits to pick up from here."
        ),
    )


async def check_credit_stop(
    user_id: str | None,
    *,
    checkpoint: str,
    floor_credits: float | None = None,
) -> StopDecision:
    """Read the wallet and decide whether this checkpoint may be passed.

    A wallet that cannot be read does NOT stop the run. The meter is post-paid,
    so the charge is already recorded against the project and will settle when
    the wallet is reachable again; halting a paid-for run on a transient read
    error would destroy work the user has already been billed for.
    """
    from core.economy import economy_enabled

    if not economy_enabled() or not user_id:
        return StopDecision(
            stop=False,
            checkpoint=checkpoint,
            balance_credits=0.0,
            floor_credits=overdraft_floor_credits() if floor_credits is None else abs(floor_credits),
            reason="economy_disabled",
        )

    from persistence import get_economy_persistence

    persistence = get_economy_persistence()
    if persistence is None:
        return StopDecision(
            stop=False,
            checkpoint=checkpoint,
            balance_credits=0.0,
            floor_credits=overdraft_floor_credits() if floor_credits is None else abs(floor_credits),
            reason="persistence_disabled",
        )

    try:
        wallet = await persistence.get_wallet(str(user_id))
        balance = float((wallet or {}).get("balance_credits") or 0.0)
    except Exception as exc:  # noqa: BLE001 - see docstring: never halt on a read error
        logger.warning(
            "credit_stop_wallet_unreadable user=%s checkpoint=%s error=%s: %s",
            user_id,
            checkpoint,
            type(exc).__name__,
            exc,
        )
        return StopDecision(
            stop=False,
            checkpoint=checkpoint,
            balance_credits=0.0,
            floor_credits=overdraft_floor_credits() if floor_credits is None else abs(floor_credits),
            reason="wallet_unreadable",
        )

    decision = evaluate_stop(balance, checkpoint=checkpoint, floor_credits=floor_credits)
    if decision.stop:
        logger.warning(
            "credit_stop_triggered user=%s checkpoint=%s balance=%.4f floor=%.4f",
            user_id,
            checkpoint,
            decision.balance_credits,
            decision.floor_credits,
        )
    return decision


__all__ = [
    "Checkpoint",
    "CHECKPOINT_LABELS",
    "StopDecision",
    "OVERDRAFT_FLOOR_ENV",
    "DEFAULT_OVERDRAFT_FLOOR_CREDITS",
    "overdraft_floor_credits",
    "evaluate_stop",
    "check_credit_stop",
]
