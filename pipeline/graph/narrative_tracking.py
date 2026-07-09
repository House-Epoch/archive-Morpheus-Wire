"""Q4 — advisory narrative continuity + wardrobe tag checks for the outline gate.

Pure / deterministic. Never blocks the pipeline — findings are advisory only
(severity ``info`` | ``advisory`` | ``warning``). Studio outline gate renders
spine + entry/exit + these findings.

Checks:
  1. Story spine presence (logline / arc / throughline)
  2. Per-beat entry_state / exit_state presence
  3. Exit→entry reciprocity heuristic (beat N exit vs beat N+1 entry)
  4. Deterministic wardrobe / cast-state tag pass (or explicit noop + log)

Thread lanes / full story-projection LLM are deferred (Q1b / later).
"""

from __future__ import annotations

import logging
import re
from typing import Any, Mapping, Optional, Sequence, Union

logger = logging.getLogger("morpheuswire.narrative_tracking")

GraphLike = Union[Mapping[str, Any], Any]


def _as_dict(value: Any) -> dict[str, Any]:
    if value is None:
        return {}
    if isinstance(value, Mapping):
        return dict(value)
    dump = getattr(value, "model_dump", None)
    if callable(dump):
        try:
            data = dump()
            if isinstance(data, dict):
                return data
        except Exception:  # noqa: BLE001
            pass
    return {}


def _clip(text: Any, limit: int = 160) -> str:
    cleaned = re.sub(r"\s+", " ", str(text or "").strip())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: max(0, limit - 1)].rstrip() + "…"


def _tokens(text: str) -> set[str]:
    """Content tokens for reciprocity heuristic (drop very short stop-ish words)."""
    stop = {
        "a", "an", "the", "and", "or", "to", "of", "in", "on", "at", "is", "are",
        "was", "were", "be", "been", "with", "for", "from", "by", "as", "it",
        "this", "that", "his", "her", "their", "she", "he", "they", "has", "have",
        "still", "now", "then", "into", "out",
    }
    words = re.findall(r"[a-z0-9']+", (text or "").lower())
    return {w for w in words if len(w) >= 3 and w not in stop}


def extract_story_spine(graph: GraphLike | None = None, *, manifest_text: str = "") -> dict[str, Any]:
    """Return ``{logline, arc, throughline}`` from graph and/or manifest marker text."""
    spine: dict[str, Any] = {"logline": "", "arc": [], "throughline": ""}
    if graph is not None:
        raw = getattr(graph, "story_spine", None)
        if raw is None and isinstance(graph, Mapping):
            raw = graph.get("story_spine")
        data = _as_dict(raw)
        if data:
            arc = data.get("arc") or []
            if isinstance(arc, str):
                arc = [arc] if arc.strip() else []
            spine = {
                "logline": str(data.get("logline") or "").strip(),
                "arc": [str(a).strip() for a in arc if str(a).strip()],
                "throughline": str(data.get("throughline") or "").strip(),
            }
    if (not spine["logline"] or not spine["throughline"] or len(spine["arc"]) < 3) and manifest_text:
        try:
            from pipeline.manifest_language import _manifest_extract_story_spine

            from_text = _manifest_extract_story_spine(manifest_text)
            if not spine["logline"]:
                spine["logline"] = str(from_text.get("logline") or "").strip()
            if not spine["throughline"]:
                spine["throughline"] = str(from_text.get("throughline") or "").strip()
            if len(spine["arc"]) < 3:
                arc = from_text.get("arc") or []
                if isinstance(arc, list) and arc:
                    spine["arc"] = [str(a).strip() for a in arc if str(a).strip()]
        except Exception:  # noqa: BLE001
            logger.debug("story_spine extract from manifest failed", exc_info=True)
    return spine


def ordered_beat_rows(graph: GraphLike | None = None) -> list[dict[str, Any]]:
    """Flatten graph beats (or scene-shaped beats) into ordered narrative rows."""
    if graph is None:
        return []
    beats_map = getattr(graph, "beats", None)
    if beats_map is None and isinstance(graph, Mapping):
        beats_map = graph.get("beats") or {}
    if not isinstance(beats_map, Mapping):
        beats_map = {}
    order = getattr(graph, "beat_order", None)
    if order is None and isinstance(graph, Mapping):
        order = graph.get("beat_order") or list(beats_map.keys())
    order = list(order or beats_map.keys())

    rows: list[dict[str, Any]] = []
    for key in order:
        node = beats_map.get(key)
        if node is None:
            continue
        data = _as_dict(node)
        beat_id = str(data.get("beat_id") or data.get("id") or key).strip()
        entry = str(
            data.get("entry_state")
            or data.get("entry_conditions")
            or ""
        ).strip()
        exit_s = str(
            data.get("exit_state")
            or data.get("exit_conditions")
            or ""
        ).strip()
        rows.append(
            {
                "id": beat_id,
                "title": str(data.get("title") or "").strip(),
                "beat_intent": str(
                    data.get("beat_intent") or data.get("scene_intent") or ""
                ).strip(),
                "entry_state": entry,
                "exit_state": exit_s,
                "arc_position": str(data.get("arc_position") or "").strip(),
                "kind_hint": str(data.get("kind_hint") or "").strip(),
                "line": str(data.get("line") or data.get("what_happens") or "").strip(),
                "cast_present": list(data.get("cast_present") or []),
            }
        )
    return rows


def ordered_beat_rows_from_scenes(scenes: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Build beat rows from outline scene dicts (pre-graph Stage 1 review)."""
    rows: list[dict[str, Any]] = []
    for scene in scenes or []:
        if not isinstance(scene, Mapping):
            continue
        beat_id = str(scene.get("id") or scene.get("beatId") or scene.get("sceneId") or "").strip()
        entry = str(
            scene.get("entryConditions")
            or scene.get("entry_state")
            or scene.get("entry_conditions")
            or ""
        ).strip()
        exit_s = str(
            scene.get("exitConditions")
            or scene.get("exit_state")
            or scene.get("exit_conditions")
            or ""
        ).strip()
        rows.append(
            {
                "id": beat_id or f"beat_{len(rows) + 1:02d}",
                "title": str(scene.get("title") or scene.get("heading") or "").strip(),
                "beat_intent": str(
                    scene.get("beatIntent")
                    or scene.get("beat_intent")
                    or scene.get("scene_intent")
                    or ""
                ).strip(),
                "entry_state": entry,
                "exit_state": exit_s,
                "arc_position": str(scene.get("arcPosition") or scene.get("arc_position") or "").strip(),
                "kind_hint": str(scene.get("kind_hint") or "").strip(),
                "line": str(scene.get("line") or scene.get("description") or "").strip(),
                "cast_present": list(scene.get("characters") or scene.get("cast_present") or []),
            }
        )
    return rows


def check_entry_exit_continuity(beats: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Advisory findings for missing entry/exit and weak exit→entry handoffs."""
    findings: list[dict[str, Any]] = []
    rows = [dict(b) for b in beats if isinstance(b, Mapping)]
    for index, beat in enumerate(rows):
        bid = str(beat.get("id") or f"beat_{index + 1}")
        entry = str(beat.get("entry_state") or "").strip()
        exit_s = str(beat.get("exit_state") or "").strip()
        if not entry:
            findings.append(
                {
                    "id": f"entry_missing:{bid}",
                    "kind": "entry_state_missing",
                    "severity": "advisory",
                    "beatId": bid,
                    "message": f"Beat '{bid}' is missing entry_state.",
                    "advisory": True,
                }
            )
        if not exit_s:
            findings.append(
                {
                    "id": f"exit_missing:{bid}",
                    "kind": "exit_state_missing",
                    "severity": "advisory",
                    "beatId": bid,
                    "message": f"Beat '{bid}' is missing exit_state.",
                    "advisory": True,
                }
            )
        if index + 1 >= len(rows):
            continue
        nxt = rows[index + 1]
        next_id = str(nxt.get("id") or f"beat_{index + 2}")
        next_entry = str(nxt.get("entry_state") or "").strip()
        if not exit_s or not next_entry:
            continue
        # Reciprocity heuristic: non-empty states should share some content
        # tokens OR one should paraphrase the other. Pure opposites with zero
        # overlap surface as advisory mismatches for the gate.
        if _reciprocity_suspect(exit_s, next_entry):
            findings.append(
                {
                    "id": f"entry_exit_mismatch:{bid}->{next_id}",
                    "kind": "entry_exit_mismatch",
                    "severity": "warning",
                    "beatId": next_id,
                    "fromBeatId": bid,
                    "toBeatId": next_id,
                    "exitState": _clip(exit_s, 120),
                    "entryState": _clip(next_entry, 120),
                    "message": (
                        f"Beat '{next_id}' entry_state may not follow beat '{bid}' exit_state "
                        f"(exit={_clip(exit_s, 80)!r} → entry={_clip(next_entry, 80)!r})."
                    ),
                    "advisory": True,
                }
            )
    return findings


def _reciprocity_suspect(exit_state: str, entry_state: str) -> bool:
    """True when exit→entry handoff looks broken under a cheap heuristic."""
    a = (exit_state or "").strip().lower()
    b = (entry_state or "").strip().lower()
    if not a or not b:
        return False
    if a == b:
        return False
    # Substring containment = satisfied
    if a in b or b in a:
        return False
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        # Very short states — only flag obvious antonym pairs
        return _antonym_clash(a, b)
    overlap = ta & tb
    # Shared content tokens → likely reciprocal enough
    if overlap:
        return _antonym_clash(a, b) and len(overlap) <= 1
    # No shared content tokens: suspect unless both are tiny
    if len(ta) >= 2 and len(tb) >= 2:
        return True
    return _antonym_clash(a, b)


def _antonym_clash(a: str, b: str) -> bool:
    pairs = (
        ("open", "closed"),
        ("closed", "open"),
        ("locked", "unlocked"),
        ("unlocked", "locked"),
        ("empty", "full"),
        ("alone", "crowded"),
        ("alive", "dead"),
        ("safe", "danger"),
        ("hidden", "exposed"),
        ("night", "day"),
        ("inside", "outside"),
    )
    for left, right in pairs:
        if left in a and right in b and left not in b and right not in a:
            return True
    return False


def check_story_spine_presence(spine: Mapping[str, Any] | None) -> list[dict[str, Any]]:
    findings: list[dict[str, Any]] = []
    spine = spine or {}
    if not str(spine.get("logline") or "").strip():
        findings.append(
            {
                "id": "spine_logline_missing",
                "kind": "spine_incomplete",
                "severity": "advisory",
                "field": "logline",
                "message": "story_spine.logline is empty.",
                "advisory": True,
            }
        )
    arc = spine.get("arc") or []
    if not isinstance(arc, list) or len([a for a in arc if str(a).strip()]) < 3:
        findings.append(
            {
                "id": "spine_arc_thin",
                "kind": "spine_incomplete",
                "severity": "advisory",
                "field": "arc",
                "message": "story_spine.arc needs at least 3 movements.",
                "advisory": True,
            }
        )
    if not str(spine.get("throughline") or "").strip():
        findings.append(
            {
                "id": "spine_throughline_missing",
                "kind": "spine_incomplete",
                "severity": "advisory",
                "field": "throughline",
                "message": "story_spine.throughline is empty.",
                "advisory": True,
            }
        )
    return findings


def check_wardrobe_state_tags(
    graph: GraphLike | None = None,
    *,
    frames: Optional[Mapping[str, Any]] = None,
    beat_order: Optional[Sequence[str]] = None,
) -> list[dict[str, Any]]:
    """Deterministic wardrobe / cast-state tag continuity pass.

    When no per-frame state tags are available, emits a single **noop** finding
    (and logs) so the gate is explicit that the pass ran.
    """
    findings: list[dict[str, Any]] = []
    frames_map: dict[str, Any] = {}
    if frames is not None and isinstance(frames, Mapping):
        frames_map = dict(frames)
    elif graph is not None:
        raw = getattr(graph, "frames", None)
        if raw is None and isinstance(graph, Mapping):
            raw = graph.get("frames") or {}
        if isinstance(raw, Mapping):
            frames_map = dict(raw)

    order = list(beat_order or [])
    if not order and graph is not None:
        bo = getattr(graph, "beat_order", None)
        if bo is None and isinstance(graph, Mapping):
            bo = graph.get("beat_order")
        order = list(bo or [])

    frame_order: list[str] = []
    if graph is not None:
        fo = getattr(graph, "frame_order", None)
        if fo is None and isinstance(graph, Mapping):
            fo = graph.get("frame_order")
        frame_order = list(fo or frames_map.keys())
    else:
        frame_order = list(frames_map.keys())

    # per cast → sequence of (frame_id, state_tag)
    sequences: dict[str, list[tuple[str, str]]] = {}
    tagged = 0
    for fid in frame_order:
        node = frames_map.get(fid)
        data = _as_dict(node)
        if not data and node is None:
            continue
        # cast_visible entries may carry state
        for item in data.get("cast_visible") or []:
            rec = _as_dict(item)
            cast_id = str(rec.get("cast_id") or "").strip()
            state = str(
                rec.get("state")
                or rec.get("state_tag")
                or rec.get("active_state_tag")
                or ""
            ).strip()
            if cast_id and state:
                sequences.setdefault(cast_id, []).append((str(fid), state))
                tagged += 1
        # optional cast_states_map-like fields on frame
        states_map = data.get("cast_states_map") or data.get("cast_states") or {}
        if isinstance(states_map, Mapping):
            for cast_id, state in states_map.items():
                cid = str(cast_id or "").strip()
                st = str(state or "").strip()
                if cid and st:
                    sequences.setdefault(cid, []).append((str(fid), st))
                    tagged += 1

    if tagged == 0:
        logger.info(
            "wardrobe_state_tag_pass: no per-frame cast state tags available; noop"
        )
        findings.append(
            {
                "id": "wardrobe_pass_noop",
                "kind": "wardrobe_pass_noop",
                "severity": "info",
                "message": (
                    "Wardrobe/state-tag pass ran: no per-frame cast state tags on the "
                    "graph yet (noop). Re-run after Stage 2 contracts stamp states."
                ),
                "advisory": True,
                "noop": True,
            }
        )
        return findings

    for cast_id, seq in sorted(sequences.items()):
        prev_state = ""
        prev_fid = ""
        for fid, state in seq:
            if prev_state and state and state != prev_state:
                # Track transitions; flag rapid flip-flop A→B→A within three frames
                # as a soft wardrobe continuity note (deterministic, cheap).
                pass
            prev_state, prev_fid = state, fid
        # Collapse consecutive duplicates; flag if cast has >6 distinct tags without
        # intermediate beats (pathological flip) — rare, advisory only.
        distinct = []
        for _fid, state in seq:
            if not distinct or distinct[-1] != state:
                distinct.append(state)
        if len(distinct) >= 6:
            findings.append(
                {
                    "id": f"wardrobe_churn:{cast_id}",
                    "kind": "wardrobe_state_churn",
                    "severity": "advisory",
                    "castId": cast_id,
                    "message": (
                        f"Cast '{cast_id}' changes state tags {len(distinct)} times "
                        f"({', '.join(distinct[:6])}…). Review wardrobe continuity."
                    ),
                    "advisory": True,
                }
            )

    if not findings:
        findings.append(
            {
                "id": "wardrobe_pass_ok",
                "kind": "wardrobe_pass_ok",
                "severity": "info",
                "message": (
                    f"Wardrobe/state-tag pass ran on {tagged} cast-state observation(s); "
                    "no churn flags."
                ),
                "advisory": True,
            }
        )
    return findings


def build_outline_gate_packet(
    *,
    graph: GraphLike | None = None,
    scenes: Optional[Sequence[Mapping[str, Any]]] = None,
    manifest_text: str = "",
) -> dict[str, Any]:
    """Assemble the outline-gate narrative surface (spine + findings).

    Returns a JSON-serializable dict for ``skeletonPlan`` / Studio.
    """
    spine = extract_story_spine(graph, manifest_text=manifest_text)
    beats = ordered_beat_rows(graph)
    if not beats and scenes:
        beats = ordered_beat_rows_from_scenes(scenes)

    findings: list[dict[str, Any]] = []
    findings.extend(check_story_spine_presence(spine))
    findings.extend(check_entry_exit_continuity(beats))
    wardrobe = check_wardrobe_state_tags(graph)
    findings.extend(wardrobe)

    # Beat rows for UI (entry/exit always present as strings)
    beat_summaries = [
        {
            "id": b["id"],
            "title": b.get("title") or "",
            "beatIntent": b.get("beat_intent") or "",
            "entryState": b.get("entry_state") or "",
            "exitState": b.get("exit_state") or "",
            "arcPosition": b.get("arc_position") or "",
            "kindHint": b.get("kind_hint") or "",
            "line": b.get("line") or "",
        }
        for b in beats
    ]

    advisory_count = sum(1 for f in findings if f.get("severity") in {"advisory", "warning"})
    return {
        "storySpine": {
            "logline": spine.get("logline") or "",
            "arc": list(spine.get("arc") or []),
            "throughline": spine.get("throughline") or "",
        },
        "beats": beat_summaries,
        "narrativeFindings": findings,
        "wardrobeFindings": [f for f in findings if str(f.get("kind") or "").startswith("wardrobe")],
        "advisoryCount": advisory_count,
        "blocking": False,  # Q4 is advisory-only
    }


def apply_narrative_fields_to_scene_items(
    items: list[dict[str, Any]],
    gate_packet: Mapping[str, Any],
) -> list[dict[str, Any]]:
    """Stamp entry/exit/intent onto outline scene items from the gate packet."""
    by_id = {
        str(b.get("id") or ""): b
        for b in (gate_packet.get("beats") or [])
        if isinstance(b, Mapping)
    }
    for item in items:
        if not isinstance(item, dict):
            continue
        bid = str(item.get("id") or item.get("beatId") or "").strip()
        row = by_id.get(bid) or {}
        entry = str(row.get("entryState") or item.get("entryConditions") or "").strip()
        exit_s = str(row.get("exitState") or item.get("exitConditions") or "").strip()
        item["entryConditions"] = entry or item.get("entryConditions")
        item["exitConditions"] = exit_s or item.get("exitConditions")
        item["entryState"] = entry
        item["exitState"] = exit_s
        if row.get("beatIntent"):
            item["beatIntent"] = row.get("beatIntent")
        if row.get("title") and not item.get("title"):
            item["title"] = row.get("title")
    return items


__all__ = [
    "apply_narrative_fields_to_scene_items",
    "build_outline_gate_packet",
    "check_entry_exit_continuity",
    "check_story_spine_presence",
    "check_wardrobe_state_tags",
    "extract_story_spine",
    "ordered_beat_rows",
    "ordered_beat_rows_from_scenes",
]
