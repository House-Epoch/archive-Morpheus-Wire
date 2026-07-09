"""Q3 — deterministic STORY SPINE PACKET for Stage 2 scoped context.

Author once (Q1 skeleton / graph), project cheaply into every Stage 2 call that
needs cross-beat narrative without re-dumping the full manifest.

Packet contract (review-doc §4.2–4.3; redesign Q3):
  - full story_spine (logline, arc, throughline)
  - target beat: beat_intent / entry_state / exit_state / arc_position
  - one-line prev/next beat intents
  - hard length budget ~1200 chars

Flag:
  ``MORPHEUSWIRE_STORY_SPINE_PACKET`` default **ON** (``1``).
  Set ``0`` / false / no / off to disable inject (rollback / A-B).

Cache discipline:
  Include :func:`spine_packet_cache_token` (or the packet text hash) in any
  LLM / checkpoint cache key that embeds the packet, matching ledger-scoping
  practice (``c55c8eeb`` / frame-ledger cache-key hashing).
"""

from __future__ import annotations

import hashlib
import os
import re
from typing import Any, Mapping, Optional, Sequence, Union

# Hard budget — keep well under ~1.2k so scene-scoped Stage 2 stays lean.
STORY_SPINE_PACKET_MAX_CHARS = 1200
STORY_SPINE_PACKET_MARKER = "STORY SPINE PACKET"
STORY_SPINE_PACKET_PATH = "story_spine_packet.md"


def story_spine_packet_enabled() -> bool:
    """Return True when Stage 2 / frame waves should inject the spine packet."""
    raw = (os.getenv("MORPHEUSWIRE_STORY_SPINE_PACKET") or "1").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def spine_packet_cache_token(packet: str) -> str:
    """Short stable hash for cache keys (empty packet → empty token)."""
    text = (packet or "").strip()
    if not text:
        return ""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def _clip(value: Any, limit: int = 160) -> str:
    text = re.sub(r"\s+", " ", str(value or "").strip())
    if len(text) <= limit:
        return text
    return text[: max(0, limit - 1)].rstrip() + "…"


def _as_mapping(value: Any) -> dict[str, Any]:
    if value is None:
        return {}
    if isinstance(value, Mapping):
        return dict(value)
    # Pydantic model
    dump = getattr(value, "model_dump", None)
    if callable(dump):
        try:
            data = dump()
            if isinstance(data, dict):
                return data
        except Exception:  # noqa: BLE001
            pass
    for attr in ("logline", "arc", "throughline"):
        if hasattr(value, attr):
            return {
                "logline": getattr(value, "logline", "") or "",
                "arc": list(getattr(value, "arc", None) or []),
                "throughline": getattr(value, "throughline", "") or "",
            }
    return {}


def _beat_id(beat: Mapping[str, Any]) -> str:
    return str(
        beat.get("id")
        or beat.get("beat_id")
        or beat.get("scene_id")
        or ""
    ).strip()


def _beat_intent(beat: Mapping[str, Any]) -> str:
    return str(
        beat.get("beat_intent")
        or beat.get("scene_intent")
        or beat.get("line")
        or beat.get("what_happens")
        or beat.get("title")
        or ""
    ).strip()


def _norm_id(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(value or "").strip().lower()).strip("_")


def _target_index(
    beats: Sequence[Mapping[str, Any]],
    target_beat_id: str,
) -> int:
    if not beats:
        return -1
    target = _norm_id(target_beat_id)
    if not target:
        return 0
    candidates = {target}
    if target.startswith("scene_"):
        candidates.add(target[len("scene_") :])
    else:
        candidates.add(f"scene_{target}")
    for index, beat in enumerate(beats):
        bid = _norm_id(_beat_id(beat))
        if bid in candidates:
            return index
        # Prefix match: scene_beat_01 vs beat_01
        if bid and any(
            bid == c or bid.endswith("_" + c) or c.endswith("_" + bid)
            for c in candidates
            if c
        ):
            return index
    return 0


def build_story_spine_packet(
    *,
    story_spine: Any = None,
    beats: Optional[Sequence[Mapping[str, Any]]] = None,
    target_beat_id: str = "",
    max_chars: int = STORY_SPINE_PACKET_MAX_CHARS,
) -> str:
    """Build a deterministic STORY SPINE PACKET string.

    Returns ``""`` when there is no spine and no usable beat narrative (nothing
    to inject). Always respects ``max_chars`` (default 1200).
    """
    spine = _as_mapping(story_spine)
    logline = _clip(spine.get("logline"), 200)
    throughline = _clip(spine.get("throughline"), 160)
    arc_raw = spine.get("arc") or []
    if isinstance(arc_raw, str):
        arc_items = [arc_raw] if arc_raw.strip() else []
    elif isinstance(arc_raw, Sequence):
        arc_items = [str(item).strip() for item in arc_raw if str(item).strip()]
    else:
        arc_items = []
    # Prefer full arc when short; otherwise compress.
    if arc_items:
        if sum(len(a) for a in arc_items) + 4 * len(arc_items) <= 280:
            arc_line = " | ".join(f"{i + 1}) {_clip(a, 80)}" for i, a in enumerate(arc_items))
        else:
            arc_line = " | ".join(f"{i + 1}) {_clip(a, 48)}" for i, a in enumerate(arc_items[:7]))
    else:
        arc_line = ""

    beat_list = [dict(b) for b in (beats or []) if isinstance(b, Mapping)]
    idx = _target_index(beat_list, target_beat_id)
    target = beat_list[idx] if idx >= 0 and beat_list else {}
    prev_b = beat_list[idx - 1] if idx > 0 else {}
    next_b = beat_list[idx + 1] if 0 <= idx < len(beat_list) - 1 else {}

    tid = _beat_id(target) or str(target_beat_id or "").strip() or "?"
    intent = _clip(
        target.get("beat_intent") or target.get("scene_intent") or "",
        140,
    )
    entry = _clip(
        target.get("entry_state") or target.get("entry_conditions") or "",
        120,
    )
    exit_s = _clip(
        target.get("exit_state") or target.get("exit_conditions") or "",
        120,
    )
    arc_pos = _clip(target.get("arc_position") or "", 80)
    title = _clip(target.get("title") or "", 60)
    kind = _clip(target.get("kind_hint") or "", 24)
    line = _clip(target.get("line") or target.get("what_happens") or "", 120)

    prev_intent = _clip(_beat_intent(prev_b), 100) if prev_b else ""
    next_intent = _clip(_beat_intent(next_b), 100) if next_b else ""
    prev_id = _beat_id(prev_b) if prev_b else ""
    next_id = _beat_id(next_b) if next_b else ""

    if not any((logline, throughline, arc_line, intent, entry, exit_s, line)):
        return ""

    lines = [
        f"## {STORY_SPINE_PACKET_MARKER}",
        "Cross-beat narrative anchors (do not re-derive from titles alone).",
        "Open from entry_state, land on exit_state; serve beat_intent.",
    ]
    if logline:
        lines.append(f"logline: {logline}")
    if arc_line:
        lines.append(f"arc: {arc_line}")
    if throughline:
        lines.append(f"throughline: {throughline}")
    lines.append(f"target: {tid}" + (f" — {title}" if title else ""))
    if intent:
        lines.append(f"  beat_intent: {intent}")
    if entry:
        lines.append(f"  entry_state: {entry}")
    if exit_s:
        lines.append(f"  exit_state: {exit_s}")
    if arc_pos:
        lines.append(f"  arc_position: {arc_pos}")
    if kind:
        lines.append(f"  kind_hint: {kind}")
    if line and line != intent:
        lines.append(f"  line: {line}")
    if prev_intent:
        lines.append(f"prev ({prev_id}): {prev_intent}")
    else:
        lines.append("prev: (none)")
    if next_intent:
        lines.append(f"next ({next_id}): {next_intent}")
    else:
        lines.append("next: (none)")

    packet = "\n".join(lines).strip() + "\n"
    budget = max(200, int(max_chars or STORY_SPINE_PACKET_MAX_CHARS))
    if len(packet) <= budget:
        return packet

    # Progressive trim: drop optional line/kind, then clip long fields.
    while len(packet) > budget and lines:
        # Drop least-critical trailing detail lines first.
        drop_prefixes = ("  line:", "  kind_hint:", "  arc_position:")
        dropped = False
        for prefix in drop_prefixes:
            for i in range(len(lines) - 1, -1, -1):
                if lines[i].startswith(prefix):
                    lines.pop(i)
                    dropped = True
                    break
            if dropped:
                break
        if not dropped:
            # Hard clip with ellipsis marker — keep total length ≤ budget.
            suffix = "\n…[spine packet truncated]\n"
            head_budget = max(0, budget - len(suffix))
            hard = packet[:head_budget].rstrip() + suffix
            return hard[:budget]
        packet = "\n".join(lines).strip() + "\n"
    return packet if len(packet) <= budget else packet[:budget]


def build_story_spine_packet_from_manifest(
    text: str,
    target_beat_id: str = "",
    *,
    max_chars: int = STORY_SPINE_PACKET_MAX_CHARS,
) -> str:
    """Build packet from hermetic marker text (///StorySpine + ///Beats)."""
    from pipeline.manifest_language import (
        _manifest_extract_beat_blocks,
        _manifest_extract_story_spine,
    )

    spine = _manifest_extract_story_spine(text or "")
    beats = _manifest_extract_beat_blocks(text or "")
    return build_story_spine_packet(
        story_spine=spine,
        beats=beats,
        target_beat_id=target_beat_id,
        max_chars=max_chars,
    )


def build_story_spine_packet_from_graph(
    graph: Any,
    target_beat_id: str = "",
    *,
    max_chars: int = STORY_SPINE_PACKET_MAX_CHARS,
) -> str:
    """Build packet from a NarrativeGraph (or compatible object)."""
    spine = getattr(graph, "story_spine", None)
    if spine is None and isinstance(graph, Mapping):
        spine = graph.get("story_spine")

    beats_map = getattr(graph, "beats", None)
    if beats_map is None and isinstance(graph, Mapping):
        beats_map = graph.get("beats") or {}
    order = getattr(graph, "beat_order", None)
    if order is None and isinstance(graph, Mapping):
        order = graph.get("beat_order") or list((beats_map or {}).keys())
    order = list(order or [])

    beats: list[dict[str, Any]] = []
    if isinstance(beats_map, Mapping):
        keys = order or list(beats_map.keys())
        for key in keys:
            node = beats_map.get(key)
            if node is None:
                continue
            if hasattr(node, "model_dump"):
                data = node.model_dump()
            elif isinstance(node, Mapping):
                data = dict(node)
            else:
                continue
            data.setdefault("id", data.get("beat_id") or key)
            data.setdefault("beat_id", data.get("id") or key)
            beats.append(data)

    return build_story_spine_packet(
        story_spine=spine,
        beats=beats,
        target_beat_id=target_beat_id,
        max_chars=max_chars,
    )


def extract_spine_packet_from_context_files(
    context_files: Optional[Sequence[Mapping[str, Any]]],
) -> str:
    """Return packet text already present in context_files, if any."""
    for item in context_files or []:
        if not isinstance(item, Mapping):
            continue
        path = str(item.get("path") or "").replace("\\", "/").rsplit("/", 1)[-1].lower()
        source = str(item.get("source") or "").strip().lower()
        text = str(item.get("text") or "")
        if source == "q3_spine_packet" or path == STORY_SPINE_PACKET_PATH:
            return text
        if STORY_SPINE_PACKET_MARKER in text and len(text) <= STORY_SPINE_PACKET_MAX_CHARS + 200:
            # Prefer dedicated packet over a full file that merely mentions the marker.
            if path == STORY_SPINE_PACKET_PATH or source == "q3_spine_packet":
                return text
    return ""


def build_story_spine_packet_from_context_files(
    context_files: Optional[Sequence[Mapping[str, Any]]],
    target_beat_id: str = "",
    *,
    max_chars: int = STORY_SPINE_PACKET_MAX_CHARS,
) -> str:
    """Build packet from Stage 2 context_files (prefer full manifest.md)."""
    if not story_spine_packet_enabled():
        return ""
    existing = extract_spine_packet_from_context_files(context_files)
    if existing.strip():
        return existing

    # Prefer manifest.md (full spine + beats); fall back to any marker text.
    preferred: list[str] = []
    fallback: list[str] = []
    for item in context_files or []:
        if not isinstance(item, Mapping):
            continue
        path = str(item.get("path") or "").replace("\\", "/").rsplit("/", 1)[-1].lower()
        text = str(item.get("text") or "")
        if not text.strip():
            continue
        if path == "manifest.md":
            preferred.append(text)
        elif "///storyspine" in text.lower() or "///beats" in text.lower():
            fallback.append(text)
    for text in preferred + fallback:
        packet = build_story_spine_packet_from_manifest(
            text,
            target_beat_id=target_beat_id,
            max_chars=max_chars,
        )
        if packet.strip():
            return packet
    return ""


def spine_packet_cache_suffix(
    context_files: Optional[Sequence[Mapping[str, Any]]] = None,
    packet: str = "",
) -> str:
    """Cache-key fragment ``:sp{token}`` when a packet is present; else ``\"\"``."""
    text = (packet or "").strip() or extract_spine_packet_from_context_files(context_files)
    token = spine_packet_cache_token(text)
    return f":sp{token}" if token else ""


__all__ = [
    "STORY_SPINE_PACKET_MARKER",
    "STORY_SPINE_PACKET_MAX_CHARS",
    "STORY_SPINE_PACKET_PATH",
    "build_story_spine_packet",
    "build_story_spine_packet_from_context_files",
    "build_story_spine_packet_from_graph",
    "build_story_spine_packet_from_manifest",
    "extract_spine_packet_from_context_files",
    "spine_packet_cache_suffix",
    "spine_packet_cache_token",
    "story_spine_packet_enabled",
]
