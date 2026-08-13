"""Operator charge rates: what a user is billed, not what a call cost.

The table is the intended authority. Until the cost router is flipped,
``job_credits_billed`` in :mod:`core.financials` still bills. This module
resolves and previews so the Admin Console can edit without changing a bill.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping

from core.financials import (
    BASE_MARKUP,
    RESTYLE_CREDITS_PER_IMAGE,
    USD_PER_CREDIT_PAYG,
    job_credits_billed,
    restyle_credits,
)

# Stable business identities. Not model ids — the model behind a frame
# has changed; the slot has not.
CHARGE_SLOTS: tuple[dict[str, str], ...] = (
    {"slot": "_default", "label": "House formula (default)", "unit": "job"},
    {"slot": "llm_text", "label": "Agent / wave text", "unit": "token"},
    {"slot": "image_cast", "label": "Cast reference", "unit": "image"},
    {"slot": "image_cast_state", "label": "Cast/prop state variant", "unit": "image"},
    {"slot": "image_crowd", "label": "Crowd plate", "unit": "image"},
    {"slot": "image_location_grid", "label": "Location grid", "unit": "image"},
    {"slot": "image_frame", "label": "Frame still", "unit": "image"},
    {"slot": "image_comic_page", "label": "Comic page", "unit": "image"},
    {"slot": "image_rescue", "label": "xAI image rescue", "unit": "image"},
    {"slot": "image_upscale", "label": "Live-action upscale", "unit": "image"},
    {"slot": "video_clip", "label": "Video clip", "unit": "second"},
    {"slot": "video_extension", "label": "Dialogue extension", "unit": "second"},
    {"slot": "video_transition", "label": "Transition clip", "unit": "second"},
    {"slot": "restyle_image", "label": "Media-style restyle", "unit": "image"},
    {"slot": "transcription", "label": "Transcription", "unit": "call"},
    {"slot": "export", "label": "Export (reserved, free)", "unit": "job"},
)

OVERDRAFT_TIERS: tuple[str, ...] = ("trial", "payg", "starter", "creator", "pro")

RATE_KINDS = frozenset({"derived_markup", "fixed_credits_per_unit", "zero_rated"})
ROUNDING = frozenset({"ceil", "round", "floor", "none"})


@dataclass(frozen=True)
class ChargeRate:
    slot: str
    rate_kind: str
    unit: str
    usd_per_credit: float | None
    markup: float | None
    credits_per_unit: float | None
    min_credits: float
    rounding: str
    below_cost_ack: bool
    tier_id: str | None = None
    status: str = "active"
    id: str = ""
    reason: str = ""
    source: str = "table"

    def knobs(self) -> tuple[float, float]:
        payg = self.usd_per_credit if self.usd_per_credit not in (None, 0) else USD_PER_CREDIT_PAYG
        markup = self.markup if self.markup not in (None, 0) else BASE_MARKUP
        return float(payg), float(markup)


def code_defaults() -> dict[str, ChargeRate]:
    """Today's Python constants, as rate rows. Used when the table is unread."""
    house = ChargeRate(
        slot="_default",
        rate_kind="derived_markup",
        unit="job",
        usd_per_credit=USD_PER_CREDIT_PAYG,
        markup=BASE_MARKUP,
        credits_per_unit=None,
        min_credits=1,
        rounding="ceil",
        below_cost_ack=False,
        source="code",
        reason="core.financials constants",
    )
    rows = {house.slot: house}
    for spec in CHARGE_SLOTS:
        slot = spec["slot"]
        if slot == "_default":
            continue
        if slot == "restyle_image":
            rows[slot] = ChargeRate(
                slot=slot,
                rate_kind="fixed_credits_per_unit",
                unit="image",
                usd_per_credit=None,
                markup=None,
                credits_per_unit=RESTYLE_CREDITS_PER_IMAGE,
                min_credits=1,
                rounding="ceil",
                below_cost_ack=True,
                source="code",
                reason="RESTYLE_CREDITS_PER_IMAGE",
            )
        elif slot == "export":
            rows[slot] = ChargeRate(
                slot=slot,
                rate_kind="zero_rated",
                unit="job",
                usd_per_credit=None,
                markup=None,
                credits_per_unit=0,
                min_credits=0,
                rounding="none",
                below_cost_ack=False,
                source="code",
                reason="export is a stop, not a charge",
            )
        else:
            rows[slot] = ChargeRate(
                slot=slot,
                rate_kind="derived_markup",
                unit=spec["unit"],
                usd_per_credit=None,
                markup=None,
                credits_per_unit=None,
                min_credits=1,
                rounding="ceil",
                below_cost_ack=False,
                source="code",
                reason="inherits _default",
            )
    return rows


def default_overdraft_floors() -> dict[str, float]:
    return {
        "trial": 0.0,
        "payg": 20.0,
        "starter": 20.0,
        "creator": 20.0,
        "pro": 20.0,
    }


def credits_for_usd(rate: ChargeRate, raw_usd: float, *, house: ChargeRate | None = None) -> float:
    """Credits this rate would bill for a provider USD amount.

    Matches ``job_credits_billed`` for derived_markup with house knobs.
    """
    if rate.rate_kind == "zero_rated":
        return 0.0
    if rate.rate_kind == "fixed_credits_per_unit":
        units = max(0.0, float(raw_usd))  # caller passes unit count in this field for fixed
        per = float(rate.credits_per_unit or 0)
        return _round_credits(units * per, rate)
    payg, markup = (house or rate).knobs() if rate.usd_per_credit is None else rate.knobs()
    if rate.usd_per_credit is None and house is not None:
        payg, markup = house.knobs()
    return float(job_credits_billed(raw_usd, payg, markup))


def credits_for_units(rate: ChargeRate, unit_count: float, *, house: ChargeRate | None = None) -> float:
    if rate.rate_kind == "zero_rated":
        return 0.0
    if rate.rate_kind == "fixed_credits_per_unit":
        if rate.slot == "restyle_image":
            return float(restyle_credits(int(unit_count)))
        return _round_credits(float(unit_count) * float(rate.credits_per_unit or 0), rate)
    return 0.0


def _round_credits(value: float, rate: ChargeRate) -> float:
    floor = float(rate.min_credits or 0)
    if rate.rounding == "none":
        return max(floor, value) if value else 0.0
    if rate.rounding == "floor":
        rounded = math.floor(value + 1e-9)
    elif rate.rounding == "round":
        rounded = round(value)
    else:
        rounded = math.ceil(value - 1e-9)
    if value <= 0 and floor <= 0:
        return 0.0
    return max(floor, float(rounded))


def row_from_record(record: Mapping[str, Any], *, source: str = "table") -> ChargeRate:
    def _f(key: str) -> float | None:
        raw = record.get(key)
        if raw in (None, ""):
            return None
        return float(raw)

    return ChargeRate(
        id=str(record.get("id") or ""),
        slot=str(record.get("slot") or ""),
        tier_id=str(record.get("tier_id") or "") or None,
        rate_kind=str(record.get("rate_kind") or "derived_markup"),
        unit=str(record.get("unit") or "job"),
        usd_per_credit=_f("usd_per_credit"),
        markup=_f("markup"),
        credits_per_unit=_f("credits_per_unit"),
        min_credits=float(record.get("min_credits") if record.get("min_credits") is not None else 1),
        rounding=str(record.get("rounding") or "ceil"),
        below_cost_ack=bool(record.get("below_cost_ack")),
        status=str(record.get("status") or "active"),
        reason=str(record.get("reason") or ""),
        source=source,
    )


__all__ = [
    "CHARGE_SLOTS",
    "ChargeRate",
    "OVERDRAFT_TIERS",
    "RATE_KINDS",
    "ROUNDING",
    "code_defaults",
    "credits_for_units",
    "credits_for_usd",
    "default_overdraft_floors",
    "row_from_record",
]
