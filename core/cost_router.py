"""The cost router: provider bills in, credits out, by one set of rules.

Every paid thing this product does ends as a bill from somebody else — xAI for
text, Replicate for images and clips. The router is the single place those
bills are turned into credits. It exists so that:

* **What a user is charged is what we were charged**, run through the credit
  rules in :mod:`core.financials` and nothing else. No estimate stands in for a
  real number once the real number exists.
* **An unpriced call is never silently free.** A row we could not price is
  counted and reported as unpriced. Treating it as $0 is how a provider charge
  becomes house loss without anyone noticing, and it is the specific failure
  that let a run make 36 xAI calls costing $0.53 and bill zero credits.
* **There is one conversion, not one per call site.** Summing provider cost
  first and converting once keeps realized margin equal to the model no matter
  how a provider splits one job into requests.

This replaces the pre-charge/hold model. Nothing is reserved before work runs;
the meter is read after, and the wallet is debited for what actually happened.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Iterable, Literal

from core.financials import (
    BASE_MARKUP,
    USD_PER_CREDIT_PAYG,
    is_media_unit,
    job_credits_billed,
    job_credits_exact,
    restyle_credits,
)

logger = logging.getLogger(__name__)

CostBasis = Literal["provider_reported", "rate_card_estimate", "mixed", "unpriced", "free"]


@dataclass(frozen=True)
class ProviderCharge:
    """One line off a provider's bill.

    ``reported_usd`` is what the provider actually charged. ``estimated_usd`` is
    our rate-card guess, used only when the provider told us nothing. A row with
    neither is *unpriced* — real work whose price we do not know — and the
    router reports it rather than pricing it at zero.
    """

    provider: str = ""
    model: str = ""
    kind: str = "text"
    reported_usd: float | None = None
    estimated_usd: float | None = None
    units: int = 1
    reference: str = ""

    @property
    def billable_usd(self) -> float | None:
        for value in (self.reported_usd, self.estimated_usd):
            if value is None:
                continue
            try:
                amount = float(value)
            except (TypeError, ValueError):
                continue
            if amount >= 0:
                return amount
        return None

    @property
    def basis(self) -> CostBasis:
        if self.reported_usd is not None:
            return "provider_reported"
        if self.estimated_usd is not None:
            return "rate_card_estimate"
        return "unpriced"


@dataclass(frozen=True)
class RoutedCharge:
    """What the wallet should be debited, and the evidence for it."""

    credits: int
    billable_usd: float
    basis: CostBasis
    rule: str
    priced_rows: int = 0
    unpriced_rows: int = 0
    media_units: int = 0
    exact_credits: float = 0.0
    detail: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "credits": self.credits,
            "billableUsd": round(self.billable_usd, 10),
            "basis": self.basis,
            "rule": self.rule,
            "pricedRows": self.priced_rows,
            "unpricedRows": self.unpriced_rows,
            "mediaUnits": self.media_units,
            "exactCredits": round(self.exact_credits, 6),
            "usdPerCredit": USD_PER_CREDIT_PAYG,
            "baseMarkup": BASE_MARKUP,
            **self.detail,
        }


def _coerce(row: Any) -> ProviderCharge:
    """Accept a ProviderCharge or the usage-row dicts the pipeline already emits."""
    if isinstance(row, ProviderCharge):
        return row
    if not isinstance(row, dict):
        return ProviderCharge()

    def _num(*keys: str) -> float | None:
        for key in keys:
            if key in row and row[key] is not None:
                try:
                    return float(row[key])
                except (TypeError, ValueError):
                    continue
        return None

    return ProviderCharge(
        provider=str(row.get("provider") or ""),
        model=str(row.get("model") or ""),
        kind=str(row.get("request_kind") or row.get("kind") or "text"),
        reported_usd=_num("provider_reported_cost_usd", "canonical_cost_usd", "charged_amount_usd"),
        estimated_usd=_num("estimated_cost_usd", "total_cost_usd", "cost_usd"),
        units=int(row.get("units") or 1),
        reference=str(row.get("reference") or row.get("role") or ""),
    )


def _basis_for(charges: list[ProviderCharge]) -> CostBasis:
    seen = {charge.basis for charge in charges}
    seen.discard("unpriced")
    if not seen:
        return "unpriced"
    if len(seen) == 1:
        return next(iter(seen))
    return "mixed"


def route(
    rows: Iterable[Any],
    *,
    rule: str = "job",
    image_count: int = 0,
) -> RoutedCharge:
    """Convert provider bills into a credit charge.

    ``rule``:
      * ``job`` — the house formula: sum provider cost, convert once, ceil with
        a one-credit floor on any non-empty job.
      * ``restyle`` — the deliberate loss-leader ladder (1 credit / 20 images),
        priced off ``image_count`` rather than provider cost.
      * ``free`` — charge nothing, and say so explicitly rather than by
        arriving at zero.
    """
    charges = [_coerce(row) for row in rows or ()]
    priced = [charge for charge in charges if charge.billable_usd is not None]
    unpriced = [charge for charge in charges if charge.billable_usd is None]
    total_usd = sum(float(charge.billable_usd or 0.0) for charge in priced)
    media_units = sum(charge.units for charge in charges if is_media_unit(charge.kind))

    if unpriced:
        # Loud on purpose: this is real work whose price we do not know, and
        # every one of these rows is margin leaving the building unmeasured.
        logger.warning(
            "cost_router_unpriced_rows rule=%s rows=%d providers=%s",
            rule,
            len(unpriced),
            sorted({charge.provider or "?" for charge in unpriced}),
        )

    if rule == "free":
        return RoutedCharge(
            credits=0,
            billable_usd=total_usd,
            basis="free",
            rule=rule,
            priced_rows=len(priced),
            unpriced_rows=len(unpriced),
            media_units=media_units,
        )

    if rule == "restyle":
        credits = restyle_credits(image_count)
        return RoutedCharge(
            credits=credits,
            billable_usd=total_usd,
            basis=_basis_for(charges),
            rule=rule,
            priced_rows=len(priced),
            unpriced_rows=len(unpriced),
            media_units=media_units,
            exact_credits=float(credits),
            detail={"imageCount": int(image_count or 0)},
        )

    if total_usd <= 0:
        # Nothing priced. A job that genuinely did no paid work bills nothing;
        # a job whose rows were all unpriced bills nothing *and* is reported,
        # so the two cannot be confused after the fact.
        return RoutedCharge(
            credits=0,
            billable_usd=0.0,
            basis="unpriced" if unpriced else "free",
            rule=rule,
            priced_rows=len(priced),
            unpriced_rows=len(unpriced),
            media_units=media_units,
        )

    return RoutedCharge(
        credits=job_credits_billed(total_usd),
        billable_usd=total_usd,
        basis=_basis_for(charges),
        rule=rule,
        priced_rows=len(priced),
        unpriced_rows=len(unpriced),
        media_units=media_units,
        exact_credits=job_credits_exact(total_usd),
    )


def route_storyatom_usage(usage: dict[str, Any] | None) -> RoutedCharge:
    """Route a ``storyatom.usage`` payload (aggregate or rebuilt rollup)."""
    calls = (usage or {}).get("calls")
    return route(calls if isinstance(calls, list) else [], rule="job")


@dataclass(frozen=True)
class IncrementalCharge:
    """What to debit *now*, having already debited ``already_charged``."""

    delta_credits: int
    total_credits: int
    already_charged: int
    routed: RoutedCharge

    def as_dict(self) -> dict[str, Any]:
        return {
            "deltaCredits": self.delta_credits,
            "totalCredits": self.total_credits,
            "alreadyCharged": self.already_charged,
            **self.routed.as_dict(),
        }


def route_incremental(
    rows_so_far: Iterable[Any],
    *,
    already_charged: int,
    rule: str = "job",
    image_count: int = 0,
) -> IncrementalCharge:
    """Charge progressively without breaking aggregate-then-convert.

    Pay-as-you-go replaces the hold: a frame, a clip or a Story Atom wave is
    charged as it completes, so cancelling simply stops paying. The naive form
    of that -- route each completed unit on its own and debit the result -- is
    wrong, and expensively so. :func:`route` sums provider cost, converts once,
    then **ceils with a one-credit floor**. Applied per unit that floor lands
    once per unit: 30 clips at 0.4 credits each bill 30 credits where the
    aggregate is 12. ``docs/AGENT_READ_HERE_FIRST/FINANCIAL_RECONCILIATION.md``
    forbids exactly this -- "Media and text settle from aggregate canonical job
    cost. Per-request rounding is forbidden because it makes realized margin
    drift from the model."

    So ``rows_so_far`` is EVERY row for the job to date, not the new one. The
    cumulative set is re-routed each time and the caller debits the difference.
    Rounding therefore happens once, against the running total, and the sum of
    the deltas equals what a single end-of-job settlement would have charged --
    which is the property :mod:`tests.test_cost_router_incremental` pins.

    The delta is clamped at zero. A later row can only add cost, but a
    re-derived or corrected total must never hand credits back mid-run: refunds
    are a settlement concern with an audit trail, not a side effect of the next
    frame landing.
    """
    routed = route(rows_so_far, rule=rule, image_count=image_count)
    charged = max(0, int(already_charged or 0))
    delta = routed.credits - charged
    return IncrementalCharge(
        delta_credits=delta if delta > 0 else 0,
        total_credits=routed.credits,
        already_charged=charged,
        routed=routed,
    )


__all__ = [
    "IncrementalCharge",
    "ProviderCharge",
    "RoutedCharge",
    "CostBasis",
    "route",
    "route_incremental",
    "route_storyatom_usage",
]
