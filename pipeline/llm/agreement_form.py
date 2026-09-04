"""Agreement form payload for a pending Morpheus change.

Jobs (media renders) are billed as jobs. Rewrites (agent / graph text) are
billed as LLM usage. The Studio modal shows both, plus the expandable list of
items that will change, before anything is spent.
"""

from __future__ import annotations

import json
from typing import Any

from core.financials import LLM_COST_PER_1M, job_credits_billed, job_credits_exact

# One rewrite pass ≈ one grok turn (planning already happened; this is enact).
_REWRITE_INPUT_TOKENS = 800
_REWRITE_OUTPUT_TOKENS = 400


def quote_rewrite_credits(*, rewrite_count: int = 1) -> dict[str, Any]:
    """Price LLM rewrite usage. Not a media job — slot is llm_text."""
    count = max(1, int(rewrite_count or 1))
    usd = count * (
        _REWRITE_INPUT_TOKENS * LLM_COST_PER_1M["input"] / 1_000_000
        + _REWRITE_OUTPUT_TOKENS * LLM_COST_PER_1M["output"] / 1_000_000
    )
    return {
        "kind": "llm_text",
        "label": "Rewrites (LLM usage)",
        "count": count,
        "credits_exact": round(job_credits_exact(usd), 2),
        "credits_billed": job_credits_billed(usd),
        "note": "Charged for agent/text usage, not as a media job.",
    }


def credits_from_payload(value: Any) -> int | None:
    """Pull a billed credit count out of a tool result, if it reported one."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (TypeError, ValueError):
            return None
    if not isinstance(value, dict):
        return None
    for key in ("credits_billed", "credits", "spent_credits", "job_credits"):
        raw = value.get(key)
        if isinstance(raw, bool):
            continue
        if isinstance(raw, (int, float)):
            return int(raw)
    for nested in (value.get("cost"), value.get("spend"), value.get("render")):
        found = credits_from_payload(nested)
        if found is not None:
            return found
    return None


def _ids(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def media_order_count(cost: dict[str, Any] | None, extra_items: list[dict[str, str]] | None = None) -> dict[str, int]:
    """How many media generations the order points at, by kind."""
    counts = {"reference": 0, "frame": 0, "clip": 0, "page": 0}
    affected = cost.get("affected") if isinstance(cost, dict) else None
    if isinstance(affected, dict):
        counts["reference"] = len(
            _ids(affected.get("references") or affected.get("entities"))
        )
        counts["frame"] = len(_ids(affected.get("frames")))
        counts["clip"] = len(_ids(affected.get("clips")))
        counts["page"] = len(_ids(affected.get("pages") or affected.get("panels")))
    extras = {"reference": 0, "frame": 0, "clip": 0, "page": 0}
    counted: set[str] = set()
    for row in extra_items or []:
        kind = str(row.get("kind") or "").strip().lower()
        item_id = str(row.get("id") or "").strip()
        if item_id and item_id in counted:
            continue
        counted.add(item_id)
        if kind in {"frame", "panel", "picture"}:
            extras["frame"] += 1
        elif kind in extras:
            extras[kind] += 1
    for key, extra in extras.items():
        if counts[key] == 0 and extra:
            counts[key] = extra
    return counts


def describe_media_order(counts: dict[str, int]) -> str:
    parts: list[str] = []
    labels = (
        ("frame", "image", "images"),
        ("page", "page", "pages"),
        ("clip", "video clip", "video clips"),
        ("reference", "reference photo", "reference photos"),
    )
    for key, one, many in labels:
        n = int(counts.get(key) or 0)
        if n:
            parts.append(f"{n} {one if n == 1 else many}")
    return " + ".join(parts) if parts else "the listed items"


def items_from_cost(cost: dict[str, Any] | None) -> list[dict[str, str]]:
    affected = cost.get("affected") if isinstance(cost, dict) else None
    if not isinstance(affected, dict):
        return []
    rows: list[dict[str, str]] = []
    for kind, label in (
        ("references", "reference"),
        ("frames", "frame"),
        ("clips", "clip"),
        ("pages", "page"),
    ):
        values = affected.get(kind)
        if kind == "references" and not values:
            values = affected.get("entities")
        if kind == "pages" and not values:
            values = affected.get("panels")
        for item_id in _ids(values):
            rows.append({"kind": label, "id": item_id})
    return rows


def build_agreement_form(
    *,
    task: str,
    cost: dict[str, Any] | None = None,
    extra_items: list[dict[str, str]] | None = None,
    rewrite_count: int = 1,
) -> dict[str, Any]:
    """The request form the user must Yes/No before work starts."""
    items = items_from_cost(cost)
    seen = {row["id"] for row in items}
    for row in extra_items or []:
        kind = str(row.get("kind") or "item").strip() or "item"
        item_id = str(row.get("id") or "").strip()
        # One picture is one row whatever a tool called it.
        if not item_id or item_id in seen:
            continue
        items.append({"kind": kind, "id": item_id})
        seen.add(item_id)

    job_credits = 0
    job_lines: list[dict[str, Any]] = []
    if isinstance(cost, dict) and cost.get("available") is not False:
        job_credits = int(cost.get("credits_billed") or 0)
        for line in cost.get("lines") or []:
            if not isinstance(line, dict):
                continue
            job_lines.append(
                {
                    "stage": line.get("stage") or "",
                    "label": line.get("label") or line.get("stage") or "Job",
                    "count": line.get("count") or 0,
                    "credits_billed": line.get("credits_billed") or 0,
                }
            )

    rewrites = quote_rewrite_credits(rewrite_count=rewrite_count)
    counts = media_order_count(cost, extra_items)
    order = describe_media_order(counts)
    media_display = (
        f"~{job_credits} credits for {order}" if job_credits else f"~media for {order}"
    )
    # Client-facing copy. Short sentences, no billing jargon: the person
    # reading this is approving a creative change, not auditing a ledger.
    return {
        "kind": "morpheus_agreement_form",
        "phase": "quote",
        "title": "Approve this change?",
        "agreement": (
            "Here is what will change and what it will cost. "
            "The cost is an estimate at today's rates. "
            "You see the final total when the work is done."
        ),
        "task": task,
        "items": items,
        "charges": {
            "jobs": {
                "kind": "job",
                "label": "Pictures and video",
                "estimate": True,
                "credits_billed": job_credits,
                "counts": counts,
                "order": order,
                "display": media_display,
                "lines": job_lines,
                "note": "Priced from the items listed below. This is the most it can cost, not the final bill.",
            },
            "rewrites": {
                **rewrites,
                "will_be_charged": True,
                "estimate": True,
                "display": "+ writing help",
                "note": "Writing help is billed for what is used. The final total shows when the work is done.",
            },
            "display_total": f"{media_display} + writing" if job_credits else "~media + writing",
            "total_credits_billed": job_credits,
        },
    }


def build_job_total(
    *,
    quote: dict[str, Any] | None = None,
    media_credits: int | None = None,
    llm_credits: int | None = None,
    source: str = "used",
) -> dict[str, Any]:
    """What was actually used, shown after the job."""
    quoted = quote or {}
    charges = quoted.get("charges") if isinstance(quoted.get("charges"), dict) else {}
    jobs = charges.get("jobs") if isinstance(charges.get("jobs"), dict) else {}
    media = int(media_credits if media_credits is not None else jobs.get("credits_billed") or 0)
    llm = int(llm_credits if llm_credits is not None else quote_rewrite_credits()["credits_billed"])
    order = str(jobs.get("order") or "")
    return {
        "kind": "morpheus_job_total",
        "phase": "actual",
        "media_credits": media,
        "llm_credits": llm,
        "job_total": media + llm,
        "order": order,
        "source": source,
        "display": (
            f"Job total: {media + llm} credits used"
            + (f" ({order} + LLM)" if order else " (media + LLM)")
        ),
    }


__all__ = [
    "build_agreement_form",
    "build_job_total",
    "describe_media_order",
    "items_from_cost",
    "media_order_count",
    "quote_rewrite_credits",
]
