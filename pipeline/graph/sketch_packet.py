"""DET_ACTIVE_SCHEMA packet — compact corrector context.

Built from O2 extract / census / optional projected graph. Handed to
grok-latest or coding agents with source text + culled items so they
output insertable corrections only.
"""

from __future__ import annotations

import json
from typing import Any, Mapping, Optional, Sequence


def _clip(text: Any, n: int) -> str:
    s = str(text or "").strip()
    if len(s) <= n:
        return s
    return s[: n - 1] + "…"


def build_det_active_schema(
    *,
    census: Optional[Mapping[str, Any]] = None,
    extract: Optional[Mapping[str, Any]] = None,
    graph: Any = None,
    culled: Optional[Sequence[Any]] = None,
    max_candidates: int = 40,
    max_beats: int = 80,
    max_scenes: int = 40,
    max_frames: int = 120,
    max_culled: int = 40,
) -> dict[str, Any]:
    """Assemble a JSON-serializable active schema for LLM/agent correctors.

    Prefer explicit ``extract``; fall back to ``census["extract"]``.
    When ``graph`` is provided, include shell topology (ids + thin fields).
    """
    census = dict(census or {})
    extract = dict(extract or census.get("extract") or {})
    candidates = list(census.get("candidates") or [])[:max_candidates]

    scenes_out: list[dict[str, Any]] = []
    for sc in list(extract.get("scenes") or [])[:max_scenes]:
        scenes_out.append(
            {
                "scene_id": sc.get("scene_id"),
                "title": sc.get("title") or sc.get("location_name") or "",
                "location_name": sc.get("location_name") or "",
                "int_ext": sc.get("int_ext") or "",
                "time_of_day": sc.get("time_of_day") or "",
                "beat_ids": list(sc.get("beat_ids") or [])[:40],
                "dialogue_count": sc.get("dialogue_count"),
                "beat_count": sc.get("beat_count"),
                "source_span": _clip(sc.get("source_span"), 280),
            }
        )

    beats_out: list[dict[str, Any]] = []
    for b in list(extract.get("beats") or [])[:max_beats]:
        beats_out.append(
            {
                "beat_id": b.get("beat_id"),
                "scene_id": b.get("scene_id"),
                "kind_hint": b.get("kind_hint") or "",
                "line": _clip(b.get("line"), 200),
                "has_dialogue": bool(b.get("has_dialogue")),
                "speakers": list(b.get("speakers") or [])[:8],
                "dialogue_gist": _clip(b.get("dialogue_gist"), 160),
            }
        )

    dialogue_out: list[dict[str, Any]] = []
    for d in list(extract.get("dialogue") or [])[:60]:
        dialogue_out.append(
            {
                "speaker": d.get("speaker") or "",
                "line": _clip(d.get("line"), 160),
                "scene_id": d.get("scene_id") or "",
            }
        )

    counts = dict(extract.get("counts") or census.get("counts") or {})

    graph_shells: dict[str, Any] = {}
    if graph is not None:
        cast_shells = []
        for cid, node in (getattr(graph, "cast", None) or {}).items():
            cast_shells.append(
                {
                    "id": cid,
                    "name": getattr(node, "display_name", None) or getattr(node, "name", "") or cid,
                    "sketch_status": getattr(node, "sketch_status", "") or "",
                    "significance": _clip(getattr(node, "significance", "") or getattr(node, "summary", ""), 120),
                }
            )
        loc_shells = []
        for lid, node in (getattr(graph, "locations", None) or {}).items():
            loc_shells.append(
                {
                    "id": lid,
                    "name": getattr(node, "name", "") or lid,
                    "sketch_status": getattr(node, "sketch_status", "") or "",
                }
            )
        beat_shells = []
        for bid, beat in list((getattr(graph, "beats", None) or {}).items())[:max_beats]:
            beat_shells.append(
                {
                    "beat_id": bid,
                    "title": getattr(beat, "title", "") or "",
                    "line": _clip(getattr(beat, "line", "") or getattr(beat, "what_happens", ""), 160),
                    "shorthand_line": _clip(getattr(beat, "shorthand_line", ""), 120),
                    "cast_present": list(getattr(beat, "cast_present", None) or [])[:12],
                    "primary_location": getattr(beat, "primary_location", "") or "",
                    "frame_ids": list(getattr(beat, "frame_ids", None) or [])[:8],
                    "entry_state": _clip(getattr(beat, "entry_state", ""), 100),
                    "exit_state": _clip(getattr(beat, "exit_state", ""), 100),
                    "attachment_types": [
                        getattr(a, "attachment_type", "")
                        for a in (getattr(beat, "attachments", None) or [])[:12]
                    ],
                }
            )
        frame_shells = []
        for fid in list(getattr(graph, "frame_order", None) or [])[:max_frames]:
            fr = (getattr(graph, "frames", None) or {}).get(fid)
            if fr is None:
                continue
            frame_shells.append(
                {
                    "frame_id": fid,
                    "parent_beat_id": getattr(fr, "parent_beat_id", "") or "",
                    "narrative_beat": _clip(getattr(fr, "narrative_beat", ""), 140),
                    "cast_ids": list(getattr(fr, "cast_ids", None) or [])[:12],
                    "location_id": getattr(fr, "location_id", None) or "",
                    "attachment_ids": list(getattr(fr, "attachment_ids", None) or [])[:12],
                }
            )
        graph_shells = {
            "cast": cast_shells,
            "locations": loc_shells,
            "beats": beat_shells,
            "frames": frame_shells,
            "beat_order": list(getattr(graph, "beat_order", None) or [])[:max_beats],
            "frame_order": list(getattr(graph, "frame_order", None) or [])[:max_frames],
        }

    culled_out: list[dict[str, Any]] = []
    raw_culled = list(culled or [])
    if not raw_culled and graph is not None:
        raw_culled = list(getattr(graph, "culled_items", None) or [])
    for c in raw_culled[:max_culled]:
        if hasattr(c, "model_dump"):
            d = c.model_dump(mode="json")
        elif isinstance(c, Mapping):
            d = dict(c)
        else:
            continue
        culled_out.append(
            {
                "name": d.get("name") or "",
                "kind_guess": d.get("kind_guess") or "",
                "confidence": d.get("confidence") or 0,
                "reason": _clip(d.get("reason"), 120),
                "evidence": [ _clip(e, 100) for e in list(d.get("evidence") or [])[:3] ],
                "suggested_op": d.get("suggested_op") or "",
                "original_candidate_id": d.get("original_candidate_id") or "",
            }
        )

    return {
        "kind": "det_active_schema",
        "version": 1,
        "counts": counts,
        "candidates": [
            {
                "id": c.get("id"),
                "display_name": c.get("display_name") or c.get("name"),
                "kind_guess": c.get("kind_guess") or c.get("kind"),
                "confidence": c.get("confidence"),
                "evidence": [ _clip(e, 100) for e in list(c.get("evidence") or [])[:3] ],
            }
            for c in candidates
        ],
        "scenes": scenes_out,
        "beats": beats_out,
        "dialogue": dialogue_out,
        "graph_shells": graph_shells,
        "culled_items": culled_out,
        "instructions": (
            "Topology counts and ids are proposal truth. "
            "Emit insertable corrections only (confirm/merge/drop/patch). "
            "Do not free-author a parallel topology that ignores extract counts "
            "without creative_freedom waiver."
        ),
    }


def render_det_active_schema_for_prompt(
    packet: Mapping[str, Any],
    *,
    max_chars: int = 10000,
) -> str:
    """JSON text for claim/corrector user prompts, hard-capped."""
    text = json.dumps(packet, indent=2, ensure_ascii=False)
    if len(text) <= max_chars:
        return text
    # Progressive shrink
    slim = dict(packet)
    slim["dialogue"] = list(slim.get("dialogue") or [])[:20]
    slim["beats"] = list(slim.get("beats") or [])[:40]
    shells = dict(slim.get("graph_shells") or {})
    if shells:
        shells["frames"] = list(shells.get("frames") or [])[:40]
        shells["beats"] = list(shells.get("beats") or [])[:40]
        slim["graph_shells"] = shells
    text = json.dumps(slim, indent=2, ensure_ascii=False)
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 20] + "\n… [truncated]\n"


__all__ = [
    "build_det_active_schema",
    "render_det_active_schema_for_prompt",
]
