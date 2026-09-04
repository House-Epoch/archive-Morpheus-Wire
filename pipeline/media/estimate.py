"""One credit quote for any set of media units (WP-11 D4).

Every place that tells a user what an edit will cost — the chat approval
card, ``plan_preview``, the upload commit form — prices through this module,
so the number on the card and the number on the ledger come from the same
constants: provider list prices in ``core.financials.MODEL_COSTS`` and the
credit conversion in ``core.financials`` / ``core.charge_rates``.

A quote is a ceiling, not the bill. The spend plan prices the actual run and
the ledger charges what landed (aggregate provider cost, converted once —
see ``core.cost_router.route_incremental``). This module follows the same
rule: the total is converted once; per-line credits are shown for reading,
and can sum to more than the total because of the one-credit floor.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from core.charge_rates import code_defaults, credits_for_usd
from core.financials import MODEL_COSTS, job_credits_billed

#: Provider model priced per stage, and the charge slot the ledger files it under.
STAGE_PRICING: dict[str, dict[str, str]] = {
    "references": {"label": "Reference re-renders", "model": "google/nano-banana-2-lite", "slot": "image_cast_state", "unit": "image"},
    "frames": {"label": "Frame re-renders", "model": "google/nano-banana-2-lite", "slot": "image_frame", "unit": "image"},
    "edits": {"label": "Frame edits", "model": "google/nano-banana-2-lite", "slot": "image_frame", "unit": "image"},
    # The comic page route renders on openai/gpt-image-2 (handlers/models.py);
    # quoting nano-banana-pro under-quoted page re-renders by 40% (audit M-10).
    "pages": {"label": "Page re-renders", "model": "openai/gpt-image-2", "slot": "image_comic_page", "unit": "image"},
    "clips": {"label": "Clip re-renders", "model": "grok-imagine-video-1.5", "slot": "video_clip", "unit": "second"},
}

#: Seconds assumed per clip when the package does not say (the common
#: Story Atom primary is 4–10 s; 6 s is the observed median).
DEFAULT_CLIP_SECONDS = 6.0


@dataclass(frozen=True, slots=True)
class QuoteLine:
    stage: str
    label: str
    slot: str
    count: int
    unit: str
    units: float
    raw_usd: float
    credits_billed: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "stage": self.stage,
            "label": self.label,
            "slot": self.slot,
            "count": self.count,
            "unit": self.unit,
            "units": round(self.units, 3),
            "raw_usd": round(self.raw_usd, 4),
            "credits_billed": self.credits_billed,
        }


@dataclass(slots=True)
class Quote:
    lines: list[QuoteLine] = field(default_factory=list)
    total_usd: float = 0.0
    credits_billed: int = 0
    basis: str = (
        "provider list price per unit with the house credit conversion; "
        "the spend plan prices the actual run and the ledger charges what landed"
    )

    @property
    def credits(self) -> int:
        return self.credits_billed

    @property
    def display(self) -> str:
        return f"~{self.credits_billed} credits" if self.credits_billed else "no media charge"

    def to_dict(self) -> dict[str, Any]:
        return {
            "available": True,
            "total_usd": round(self.total_usd, 4),
            "credits": self.credits_billed,
            "credits_billed": self.credits_billed,
            "display": self.display,
            "lines": [line.to_dict() for line in self.lines],
            "basis": self.basis,
        }


def unit_raw_usd(stage: str) -> float:
    """Provider list price for one unit of ``stage`` (an image, or one second)."""
    pricing = STAGE_PRICING[stage]
    return float(MODEL_COSTS[pricing["model"]]["usd"])


def quote_units(
    *,
    references: int = 0,
    frames: int = 0,
    edits: int = 0,
    pages: int = 0,
    clips: int = 0,
    clip_seconds: float | None = None,
) -> Quote:
    """Price a set of units. Counts are whole units; clips are priced by seconds."""
    rates = code_defaults()
    house = rates.get("_default")
    counts = {
        "references": max(0, int(references or 0)),
        "frames": max(0, int(frames or 0)),
        "edits": max(0, int(edits or 0)),
        "pages": max(0, int(pages or 0)),
        "clips": max(0, int(clips or 0)),
    }
    lines: list[QuoteLine] = []
    total_usd = 0.0
    for stage, count in counts.items():
        if not count:
            continue
        pricing = STAGE_PRICING[stage]
        units = float(count)
        if stage == "clips":
            per_clip = float(clip_seconds) if clip_seconds and clip_seconds > 0 else DEFAULT_CLIP_SECONDS
            units = count * per_clip
        raw_usd = units * unit_raw_usd(stage)
        total_usd += raw_usd
        rate = rates.get(pricing["slot"]) or house
        line_credits = int(round(credits_for_usd(rate, raw_usd, house=house))) if rate is not None else job_credits_billed(raw_usd)
        lines.append(
            QuoteLine(
                stage=stage,
                label=pricing["label"],
                slot=pricing["slot"],
                count=count,
                unit=pricing["unit"],
                units=units,
                raw_usd=raw_usd,
                credits_billed=max(1, line_credits) if raw_usd > 0 else 0,
            )
        )
    credits = job_credits_billed(total_usd) if total_usd > 0 else 0
    return Quote(lines=lines, total_usd=total_usd, credits_billed=int(credits))


def quote_impact(impact: Any, *, page_ids: list[str] | None = None, clip_seconds: float | None = None) -> Quote:
    """Price an ``EditImpact`` (references, frames, panels→pages, clips)."""
    page_count = len(page_ids) if page_ids is not None else len(getattr(impact, "panels", []) or [])
    return quote_units(
        references=len(getattr(impact, "references", []) or []),
        frames=len(getattr(impact, "frames", []) or []),
        pages=page_count,
        clips=len(getattr(impact, "clips", []) or []),
        clip_seconds=clip_seconds,
    )


__all__ = ["DEFAULT_CLIP_SECONDS", "STAGE_PRICING", "Quote", "QuoteLine", "quote_impact", "quote_units", "unit_raw_usd"]
