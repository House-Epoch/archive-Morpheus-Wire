"""Local provider-cost estimates for planned media work.

Estimates are informational and use the checked-in provider price table. This
module does not create charges, account balances, or payment records.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from core.financials import MODEL_COSTS, provider_cost_usd

STAGE_PRICING: dict[str, dict[str, str]] = {
    "references": {"label": "Reference images", "model": "google/nano-banana-2-lite", "unit": "image"},
    "frames": {"label": "Frame images", "model": "google/nano-banana-2-lite", "unit": "image"},
    "edits": {"label": "Frame edits", "model": "google/nano-banana-2-lite", "unit": "image"},
    "pages": {"label": "Page images", "model": "openai/gpt-image-2", "unit": "image"},
    "clips": {"label": "Video clips", "model": "grok-imagine-video-1.5", "unit": "second"},
}
DEFAULT_CLIP_SECONDS = 6.0


@dataclass(frozen=True, slots=True)
class QuoteLine:
    stage: str
    label: str
    model: str
    count: int
    unit: str
    units: float
    estimated_usd: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "stage": self.stage,
            "label": self.label,
            "model": self.model,
            "count": self.count,
            "unit": self.unit,
            "units": round(self.units, 3),
            "estimated_usd": round(self.estimated_usd, 6),
        }


@dataclass(slots=True)
class Quote:
    lines: list[QuoteLine] = field(default_factory=list)
    total_usd: float = 0.0
    basis: str = "local provider price table; advisory estimate only"

    @property
    def display(self) -> str:
        return f"~${self.total_usd:.2f} provider cost estimate" if self.total_usd else "no provider work"

    def to_dict(self) -> dict[str, Any]:
        return {
            "available": True,
            "total_usd": round(self.total_usd, 6),
            "estimated_usd": round(self.total_usd, 6),
            "display": self.display,
            "lines": [line.to_dict() for line in self.lines],
            "basis": self.basis,
        }


def unit_raw_usd(stage: str) -> float:
    pricing = STAGE_PRICING[stage]
    value = provider_cost_usd(pricing["model"])
    if value is None:
        raise ValueError(f"No provider price is recorded for stage {stage!r}")
    return value


def quote_units(
    *, references: int = 0, frames: int = 0, edits: int = 0,
    pages: int = 0, clips: int = 0, clip_seconds: float | None = None,
) -> Quote:
    counts = {
        "references": max(0, int(references or 0)),
        "frames": max(0, int(frames or 0)),
        "edits": max(0, int(edits or 0)),
        "pages": max(0, int(pages or 0)),
        "clips": max(0, int(clips or 0)),
    }
    lines: list[QuoteLine] = []
    total = 0.0
    for stage, count in counts.items():
        if not count:
            continue
        pricing = STAGE_PRICING[stage]
        units = float(count)
        if stage == "clips":
            seconds = float(clip_seconds) if clip_seconds and clip_seconds > 0 else DEFAULT_CLIP_SECONDS
            units *= seconds
        estimate = provider_cost_usd(pricing["model"], units)
        if estimate is None:
            raise ValueError(f"No provider price is recorded for stage {stage!r}")
        total += estimate
        lines.append(QuoteLine(stage, pricing["label"], pricing["model"], count, pricing["unit"], units, estimate))
    return Quote(lines=lines, total_usd=round(total, 6))


def quote_impact(impact: Any, *, page_ids: list[str] | None = None, clip_seconds: float | None = None) -> Quote:
    page_count = len(page_ids) if page_ids is not None else len(getattr(impact, "panels", []) or [])
    return quote_units(
        references=len(getattr(impact, "references", []) or []),
        frames=len(getattr(impact, "frames", []) or []),
        pages=page_count,
        clips=len(getattr(impact, "clips", []) or []),
        clip_seconds=clip_seconds,
    )


__all__ = ["DEFAULT_CLIP_SECONDS", "STAGE_PRICING", "Quote", "QuoteLine", "quote_impact", "quote_units", "unit_raw_usd"]
