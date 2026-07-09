"""S1 / Stage 1A — Mechanical census (candidates, not truth).

Public entry for claim-mode Stage 1. Wraps O2 extractors and normalizes to
redesign §2 proposal shape::

    {
      "candidates": [
        {
          "id": "cast_mei",
          "display_name": "Mei",
          "kind_guess": "cast",
          "confidence": 0.82,
          "evidence": ["..."],
          "merged_from": []
        }
      ],
      "counts": {...},
      "source_format": "screenplay|markdown|prose",
      "generator": "pipeline.graph.census.s1"
    }

Bible agent arbitrates (confirm/merge/split/add/drop). Census never re-mints
ids for the same display/kind on the same source — stable across runs.
"""

from __future__ import annotations

import re
from typing import Any, Iterable, Mapping, Optional

from pipeline.graph.extract.api import run_deterministic_extract
from pipeline.graph.extract.ids import mint_id, slugify

# Honorific / age prefixes that collapse into a base name (recorded in merged_from).
_VARIANT_PREFIXES = (
    "older",
    "younger",
    "young",
    "old",
    "elder",
    "little",
    "big",
    "mr",
    "mrs",
    "ms",
    "miss",
    "dr",
    "sir",
    "lady",
    "lord",
    "captain",
    "general",
    "inspector",
    "officer",
    "professor",
)

_PREFIX_RE = re.compile(
    r"^(?:" + "|".join(re.escape(p) for p in _VARIANT_PREFIXES) + r")\s+",
    re.IGNORECASE,
)


def _base_display(name: str) -> str:
    text = re.sub(r"\s+", " ", (name or "").strip())
    if not text:
        return ""
    # Strip leading honorific / age tokens repeatedly
    prev = None
    while prev != text:
        prev = text
        text = _PREFIX_RE.sub("", text).strip()
    # Title-case for merge key stability when all-caps
    if text.isupper() and len(text) > 1:
        text = text.title()
    return text


def _normalize_candidate(raw: Mapping[str, Any]) -> dict[str, Any]:
    """Force §2 field names; drop internal extract-only fields from public shape."""
    kind = str(raw.get("kind_guess") or raw.get("kind") or "cast").strip().lower()
    if kind in {"character", "person"}:
        kind = "cast"
    if kind in {"loc", "place"}:
        kind = "location"
    display = str(raw.get("display_name") or raw.get("name") or "").strip()
    evidence = list(raw.get("evidence") or [])
    # Evidence windows ≈ short context blocks
    evidence = [str(e)[:200] for e in evidence if str(e).strip()][:8]
    return {
        "id": str(raw.get("id") or "").strip(),
        "display_name": display,
        "kind_guess": kind if kind in {"cast", "location", "prop"} else "cast",
        "confidence": float(raw.get("confidence") or 0.0),
        "evidence": evidence,
        "merged_from": list(raw.get("merged_from") or []),
        # Keep mention_count as optional diagnostic (not in §2 minimal shape)
        "mention_count": int(raw.get("mention_count") or 0),
    }


def merge_name_variants(candidates: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Collapse honorific/age variants into one candidate; record merges.

    Example: ``Older Earl`` + ``Earl`` → keep higher-confidence / shorter
    base id; ``merged_from`` lists dropped display names (and their ids).
    """
    normalized = [_normalize_candidate(c) for c in candidates]
    # Group by kind + base slug
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for cand in normalized:
        base = _base_display(cand["display_name"]) or cand["display_name"]
        key = (cand["kind_guess"], slugify(base))
        groups.setdefault(key, []).append(cand)

    merged: list[dict[str, Any]] = []
    for (_kind, _slug), group in groups.items():
        if len(group) == 1:
            merged.append(group[0])
            continue
        # Prefer: higher confidence, then shorter display, then more evidence
        group_sorted = sorted(
            group,
            key=lambda c: (
                -float(c.get("confidence") or 0),
                len(str(c.get("display_name") or "")),
                -len(c.get("evidence") or []),
            ),
        )
        primary = dict(group_sorted[0])
        base_name = _base_display(primary["display_name"]) or primary["display_name"]
        # Re-mint id from base display for stability after merge
        used: set[str] = set()
        primary["id"] = mint_id(primary["kind_guess"], base_name, used=used)
        primary["display_name"] = base_name
        merged_from: list[str] = list(primary.get("merged_from") or [])
        evidence = list(primary.get("evidence") or [])
        mention_total = int(primary.get("mention_count") or 0)
        confidences = [float(primary.get("confidence") or 0)]
        for other in group_sorted[1:]:
            label = other.get("display_name") or other.get("id")
            oid = other.get("id")
            tag = f"{oid}:{label}" if oid and oid != primary["id"] else str(label)
            if tag and tag not in merged_from:
                merged_from.append(tag)
            for ev in other.get("evidence") or []:
                if ev not in evidence and len(evidence) < 8:
                    evidence.append(ev)
            mention_total += int(other.get("mention_count") or 0)
            confidences.append(float(other.get("confidence") or 0))
        primary["merged_from"] = merged_from
        primary["evidence"] = evidence
        primary["mention_count"] = mention_total
        primary["confidence"] = round(min(0.98, max(confidences) + 0.05 * (len(group) - 1)), 3)
        merged.append(primary)

    # Re-resolve id collisions after merge
    used_ids: set[str] = set()
    out: list[dict[str, Any]] = []
    for cand in sorted(merged, key=lambda c: (-float(c.get("confidence") or 0), c.get("id") or "")):
        cid = cand.get("id") or mint_id(cand["kind_guess"], cand["display_name"], used=used_ids)
        if cid in used_ids:
            cid = mint_id(cand["kind_guess"], cand["display_name"], used=used_ids)
        else:
            used_ids.add(cid)
        cand["id"] = cid
        out.append(cand)
    return out


def public_candidate(cand: Mapping[str, Any]) -> dict[str, Any]:
    """§2 minimal public shape (plus optional mention_count for diagnostics)."""
    return {
        "id": str(cand.get("id") or ""),
        "display_name": str(cand.get("display_name") or ""),
        "kind_guess": str(cand.get("kind_guess") or "cast"),
        "confidence": float(cand.get("confidence") or 0.0),
        "evidence": list(cand.get("evidence") or []),
        "merged_from": list(cand.get("merged_from") or []),
    }


def run_census(source_text: str, *, merge_variants: bool = True) -> dict[str, Any]:
    """Mechanical census from source material. Pure function; no LLM.

    Stable: two calls with identical text produce identical candidate ids
    and ordering (by confidence desc, then id).
    """
    extract = run_deterministic_extract(source_text or "")
    raw_candidates = list(extract.get("candidates") or [])
    if merge_variants:
        candidates = merge_name_variants(raw_candidates)
    else:
        candidates = [_normalize_candidate(c) for c in raw_candidates]

    # Deterministic sort for stability
    candidates = sorted(
        candidates,
        key=lambda c: (-float(c.get("confidence") or 0), str(c.get("id") or "")),
    )
    public = [public_candidate(c) for c in candidates]
    # Attach mention_count on internal copy only via counts by kind
    cast_n = sum(1 for c in public if c["kind_guess"] == "cast")
    loc_n = sum(1 for c in public if c["kind_guess"] == "location")
    prop_n = sum(1 for c in public if c["kind_guess"] == "prop")

    return {
        "candidates": public,
        "counts": {
            "candidates": len(public),
            "cast_candidates": cast_n,
            "loc_candidates": loc_n,
            "prop_candidates": prop_n,
            "scenes": int((extract.get("counts") or {}).get("scenes") or 0),
            "beats": int((extract.get("counts") or {}).get("beats") or 0),
            "dialogue": int((extract.get("counts") or {}).get("dialogue") or 0),
        },
        "source_format": str(extract.get("source_format") or "prose"),
        "generator": "pipeline.graph.census.s1",
        # Optional full extract for claim-mode graph build (not required by §2)
        "extract": {
            "scenes": extract.get("scenes") or [],
            "beats": extract.get("beats") or [],
            "dialogue": extract.get("dialogue") or [],
        },
    }


def candidate_ids(census: Mapping[str, Any]) -> list[str]:
    return [str(c.get("id") or "") for c in (census.get("candidates") or []) if c.get("id")]


def match_gold(
    candidates: Iterable[Mapping[str, Any]],
    gold: Iterable[Mapping[str, Any]],
) -> dict[str, Any]:
    """Recall / precision vs hand labels.

    Gold entries: ``{id?, display_name, kind?}``. Match if:
    - same id, or
    - same kind (if both set) and slugify(display) equal, or
    - display_name casefold equal.
    """
    cands = list(candidates)
    gold_list = list(gold)
    if not gold_list:
        return {
            "recall": 1.0 if not cands else 0.0,
            "precision": 1.0 if not cands else 0.0,
            "true_positives": 0,
            "gold_n": 0,
            "pred_n": len(cands),
            "matched_gold": [],
            "missed_gold": [],
            "extra_pred": [public_candidate(c) for c in cands],
        }

    def _keys(item: Mapping[str, Any]) -> set[str]:
        keys: set[str] = set()
        cid = str(item.get("id") or "").strip().lower()
        if cid:
            keys.add(f"id:{cid}")
        display = str(item.get("display_name") or item.get("name") or "").strip()
        kind = str(item.get("kind_guess") or item.get("kind") or "").strip().lower()
        if display:
            keys.add(f"name:{display.casefold()}")
            slug = slugify(_base_display(display) or display)
            if kind:
                keys.add(f"kindslug:{kind}:{slug}")
            keys.add(f"slug:{slug}")
        return keys

    gold_matched: list[dict[str, Any]] = []
    gold_missed: list[dict[str, Any]] = []
    pred_hit: set[int] = set()

    for g in gold_list:
        gkeys = _keys(g)
        found_i: Optional[int] = None
        for i, c in enumerate(cands):
            if i in pred_hit:
                continue
            if gkeys & _keys(c):
                found_i = i
                break
        if found_i is not None:
            pred_hit.add(found_i)
            gold_matched.append(dict(g))
        else:
            gold_missed.append(dict(g))

    tp = len(gold_matched)
    gold_n = len(gold_list)
    pred_n = len(cands)
    extra = [public_candidate(cands[i]) for i in range(pred_n) if i not in pred_hit]
    recall = tp / gold_n if gold_n else 0.0
    precision = tp / pred_n if pred_n else 0.0
    return {
        "recall": round(recall, 4),
        "precision": round(precision, 4),
        "true_positives": tp,
        "gold_n": gold_n,
        "pred_n": pred_n,
        "matched_gold": gold_matched,
        "missed_gold": gold_missed,
        "extra_pred": extra,
        "f1": round(
            (2 * precision * recall / (precision + recall)) if (precision + recall) else 0.0,
            4,
        ),
    }


__all__ = [
    "candidate_ids",
    "match_gold",
    "merge_name_variants",
    "public_candidate",
    "run_census",
]
