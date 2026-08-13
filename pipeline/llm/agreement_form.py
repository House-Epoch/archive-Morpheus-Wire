"""Agreement form payload for a pending Morpheus change.

Jobs (media renders) are billed as jobs. Rewrites (agent / graph text) are
billed as LLM usage. The Studio modal shows both, plus the expandable list of
items that will change, before anything is spent.
"""

from __future__ import annotations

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


def _ids(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()]


def items_from_cost(cost: dict[str, Any] | None) -> list[dict[str, str]]:
    affected = cost.get("affected") if isinstance(cost, dict) else None
    if not isinstance(affected, dict):
        return []
    rows: list[dict[str, str]] = []
    for kind, label in (
        ("entities", "reference"),
        ("frames", "frame"),
        ("clips", "clip"),
        ("pages", "page"),
    ):
        for item_id in _ids(affected.get(kind)):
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
    seen = {(row["kind"], row["id"]) for row in items}
    for row in extra_items or []:
        kind = str(row.get("kind") or "item").strip() or "item"
        item_id = str(row.get("id") or "").strip()
        if not item_id or (kind, item_id) in seen:
            continue
        items.append({"kind": kind, "id": item_id})
        seen.add((kind, item_id))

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
    rewrite_credits = int(rewrites["credits_billed"])
    return {
        "kind": "morpheus_agreement_form",
        "title": "Agree to this work?",
        "agreement": (
            "Jobs are charged as jobs. Rewrites are charged as LLM usage. "
            "Nothing is written or rendered until you say Yes."
        ),
        "task": task,
        "items": items,
        "charges": {
            "jobs": {
                "kind": "job",
                "label": "Jobs (media renders)",
                "credits_billed": job_credits,
                "lines": job_lines,
                "note": "Each render stage is one pipeline job.",
            },
            "rewrites": rewrites,
            "total_credits_billed": job_credits + rewrite_credits,
        },
    }


__all__ = [
    "build_agreement_form",
    "items_from_cost",
    "quote_rewrite_credits",
]
