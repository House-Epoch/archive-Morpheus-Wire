"""S3c — Deterministic narrative thread synthesis when Story claim threads are thin.

Port spirit of lucid-lines thread-synthesis: compact, high-signal thread set
from cast co-presence and continuity_chain — no LLM required for candidates.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Mapping, Sequence

from pipeline.graph.claim_schemas import (
    NarrativeThreadClaim,
    StoryClaim,
    ThreadBeatTag,
    parse_story_claim,
)


def synthesize_threads(
    story: Any,
    *,
    max_threads: int = 6,
) -> list[dict[str, Any]]:
    """Return thread dicts; prefer claim threads when already rich enough."""
    s = parse_story_claim(story)
    existing = [_thread_to_dict(t) for t in (s.narrative_threads or []) if t.thread_id or t.name]
    # Rich enough if main plot exists with ≥2 beat tags
    rich = [
        t
        for t in existing
        if (t.get("is_main_plot") or t.get("narrative_type") == "main_plot")
        and len(t.get("beat_tags") or []) >= 2
    ]
    if rich and len(existing) >= 1:
        return existing[:max_threads]

    threads: list[dict[str, Any]] = list(existing)
    used_ids = {str(t.get("thread_id") or "") for t in threads}

    # Main plot from spine + all beats
    if not any(t.get("is_main_plot") for t in threads):
        beat_tags = [
            {"beat_id": b.beat_id, "intensity": 0.75}
            for b in s.beats
        ]
        cast_ids: list[str] = []
        for b in s.beats:
            for cid in b.cast_present or []:
                if cid not in cast_ids:
                    cast_ids.append(cid)
        main = {
            "thread_id": "thread_main",
            "name": "Main plot",
            "description": str(s.story_spine.throughline or s.story_spine.logline or "main plot"),
            "narrative_type": "main_plot",
            "is_main_plot": True,
            "related_entity_ids": cast_ids[:8],
            "beat_tags": beat_tags,
        }
        if "thread_main" not in used_ids:
            threads.append(main)
            used_ids.add("thread_main")

    # Character arcs from continuity_chain.cast_arc_lines
    for arc in s.continuity_chain.cast_arc_lines or []:
        if not arc.cast_id:
            continue
        tid = f"thread_arc_{arc.cast_id}"
        if tid in used_ids:
            continue
        tags = []
        for line in arc.per_beat or []:
            # "beat_001: note" form
            beat_id = str(line).split(":", 1)[0].strip()
            if beat_id:
                tags.append({"beat_id": beat_id, "intensity": 0.55})
        if not tags:
            tags = [{"beat_id": b.beat_id, "intensity": 0.4} for b in s.beats if arc.cast_id in (b.cast_present or [])]
        threads.append(
            {
                "thread_id": tid,
                "name": f"Arc: {arc.cast_id}",
                "description": " ".join(arc.per_beat or [])[:240],
                "narrative_type": "character_arc",
                "is_main_plot": False,
                "related_entity_ids": [arc.cast_id],
                "beat_tags": tags[:12],
            }
        )
        used_ids.add(tid)
        if len(threads) >= max_threads:
            break

    # Co-presence secondary narrative if room
    if len(threads) < max_threads:
        pair_beats: dict[tuple[str, str], list[str]] = defaultdict(list)
        for b in s.beats:
            cast = sorted({c for c in (b.cast_present or []) if c})
            for i, a in enumerate(cast):
                for c in cast[i + 1 :]:
                    pair_beats[(a, c)].append(b.beat_id)
        ranked = sorted(pair_beats.items(), key=lambda kv: -len(kv[1]))
        for (a, c), bids in ranked:
            if len(bids) < 2:
                continue
            tid = f"thread_rel_{a}_{c}"
            if tid in used_ids:
                continue
            threads.append(
                {
                    "thread_id": tid,
                    "name": f"{a} × {c}",
                    "description": f"Co-presence across {len(bids)} beats",
                    "narrative_type": "story_narrative",
                    "is_main_plot": False,
                    "related_entity_ids": [a, c],
                    "beat_tags": [{"beat_id": bid, "intensity": 0.5} for bid in bids],
                }
            )
            used_ids.add(tid)
            if len(threads) >= max_threads:
                break

    return threads[:max_threads]


def _thread_to_dict(t: NarrativeThreadClaim | Mapping[str, Any]) -> dict[str, Any]:
    if isinstance(t, NarrativeThreadClaim):
        return t.model_dump(mode="json")
    return dict(t)


def materialize_presence(story: Any) -> list[dict[str, Any]]:
    """beat_entity_presence rows from cast_present / props_present."""
    s = parse_story_claim(story)
    rows: list[dict[str, Any]] = []
    for beat in s.beats:
        for cid in beat.cast_present or []:
            rows.append(
                {
                    "beat_id": beat.beat_id,
                    "entity_id": cid,
                    "role_hint": "cast",
                    "intensity": 1.0,
                }
            )
        for pid in beat.props_present or []:
            rows.append(
                {
                    "beat_id": beat.beat_id,
                    "entity_id": pid,
                    "role_hint": "prop",
                    "intensity": 0.8,
                }
            )
        if beat.primary_location:
            rows.append(
                {
                    "beat_id": beat.beat_id,
                    "entity_id": beat.primary_location,
                    "role_hint": "location",
                    "intensity": 1.0,
                }
            )
    return rows


__all__ = ["materialize_presence", "synthesize_threads"]
