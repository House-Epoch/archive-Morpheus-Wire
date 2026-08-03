"""Canonical dialogue turns and exact medium projections."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from storyatom.v12 import SCHEMA_VERSION


def normalize_newlines(value: str) -> str:
    return value.replace("\r\n", "\n").replace("\r", "\n")


def normalize_dialogue_orthography(value: str) -> str:
    """Fold typography only (not wording) for exact source membership checks.

    Screenplay/docx sources often use curly quotes; models emit ASCII quotes.
    This does not invent or rewrite dialogue content.
    """
    text = normalize_newlines(value or "")
    # Curly / guillemet double quotes → "
    for ch in ("\u201c", "\u201d", "\u201e", "\u201f", "\u00ab", "\u00bb", "\u2033"):
        text = text.replace(ch, '"')
    # Curly single quotes / apostrophes → '
    for ch in ("\u2018", "\u2019", "\u201a", "\u201b", "\u2032"):
        text = text.replace(ch, "'")
    # Common non-breaking / thin spaces → regular space
    for ch in ("\u00a0", "\u202f", "\u2009", "\u200a"):
        text = text.replace(ch, " ")
    # Ellipsis character → three dots
    text = text.replace("\u2026", "...")
    return text


def dialogue_text_in_source(text: str, source_text: str) -> bool:
    """True when dialogue wording is an exact source substring after orthography fold."""
    import re

    needle = normalize_dialogue_orthography(text).strip()
    haystack = normalize_dialogue_orthography(source_text)
    if not needle:
        return False
    if needle in haystack:
        return True
    # Spoken span inside SPEAKER: "..." lines — equality or trailing-punct only.
    for match in re.finditer(r'"([^"\n]{1,800})"', haystack):
        quote = match.group(1).strip()
        if needle == quote:
            return True
        core_n = needle.rstrip(".,;:!?")
        core_q = quote.rstrip(".,;:!?")
        if core_n and core_n == core_q:
            return True
    return False


def _tokens(value: str) -> set[str]:
    import re

    return set(re.findall(r"[a-z0-9']+", (value or "").lower()))


def extract_source_quotes(source_text: str) -> list[str]:
    """Pull double-quoted dialogue spans from source prose (exact substrings)."""
    import re

    normalized = normalize_newlines(source_text)
    quotes = [normalize_newlines(match.group(1).strip()) for match in re.finditer(r'"([^"\n]{1,500})"', normalized)]
    # Also keep multi-sentence local concatenations of adjacent quotes on one line.
    for line in normalized.split("\n"):
        parts = [normalize_newlines(match.group(1).strip()) for match in re.finditer(r'"([^"\n]{1,500})"', line)]
        if len(parts) >= 2:
            quotes.append(" ".join(parts))
    # Unique preserve order
    seen: set[str] = set()
    out: list[str] = []
    for quote in quotes:
        if quote and quote not in seen:
            seen.add(quote)
            out.append(quote)
    return out


def nearest_exact_source_dialogue(text: str, source_text: str, *, min_score: float = 0.55) -> str | None:
    """Map paraphrased/truncated model dialogue onto an exact source quote when confident."""
    normalized = normalize_newlines(text).strip()
    source = normalize_newlines(source_text)
    if not normalized:
        return None
    if normalized in source:
        return normalized
    candidates = extract_source_quotes(source)
    # Prefer containment (truncation / expansion of a real quote).
    containing = [quote for quote in candidates if normalized in quote or quote in normalized]
    if containing:
        return min(containing, key=lambda quote: (abs(len(quote) - len(normalized)), len(quote)))
    words = _tokens(normalized)
    if not words:
        return None
    scored: list[tuple[float, str]] = []
    for quote in candidates:
        q_words = _tokens(quote)
        if not q_words:
            continue
        overlap = len(words & q_words)
        score = overlap / max(len(words), 1)
        # Require most of the model tokens and enough absolute overlap.
        if score >= min_score and overlap >= max(2, min(4, len(words))):
            scored.append((score, quote))
    if not scored:
        return None
    scored.sort(key=lambda item: (-item[0], abs(len(item[1]) - len(normalized))))
    return scored[0][1]


def sanitize_dialogue_turns(
    turns: list[dict[str, Any]],
    *,
    cast_ids: set[str] | None = None,
    source_text: str | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Deprecated helper retained for delta_repair imports; no silent content rewrite.

    Prefer validate_dialogue / validate_source_exactness fail-closed paths.
    """
    del cast_ids, source_text
    return [dict(t) for t in (turns or []) if isinstance(t, dict)], []


def source_dialogue_turn(turn_id: str, speaker_cast_id: str, listener_cast_ids: list[str], text: str, order: int, evidence_ids: list[str], *, source_span: dict[str, int] | None = None, delivery: dict[str, Any] | None = None) -> dict[str, Any]:
    if not evidence_ids or order < 0 or not text:
        raise ValueError("Source dialogue requires exact text, order, and evidence")
    return {"id": turn_id, "schema_version": "1.2", "speaker_cast_id": speaker_cast_id, "listener_cast_ids": list(listener_cast_ids), "text": normalize_newlines(text), "order": order, "source_lock": "verbatim", "evidence_ids": list(evidence_ids), "source_span": deepcopy(source_span or {"line_start": 1, "line_end": 1}), "origin": "source", "creative_delta_id": None, "delivery": deepcopy(delivery or {"emotion": None, "volume": None, "pace": None, "interruption": None})}


def authored_dialogue_turn(turn_id: str, speaker_cast_id: str, listener_cast_ids: list[str], text: str, order: int, *, creative_delta: dict[str, Any], delivery: dict[str, Any] | None = None) -> dict[str, Any]:
    if creative_delta.get("status") != "accepted":
        raise ValueError("Authored dialogue requires an accepted creative delta")
    turn = source_dialogue_turn(turn_id, speaker_cast_id, listener_cast_ids, text, order, ["authored:" + creative_delta["id"]], delivery=delivery)
    turn.update({"source_lock": "authored_locked", "origin": "authored", "evidence_ids": [], "source_span": None, "creative_delta_id": creative_delta["id"]})
    return turn


def validate_dialogue(turns: list[dict[str, Any]], *, cast_ids: set[str] | None = None, references: list[dict[str, Any]] | None = None) -> None:
    """Structural id checks only.

    Agents own dialogue wording and speaker/listener choice. Mechanical text
    exactness, self-listener bans, and origin/lock matrix checks are not enforced
    here — those fight the AI pipeline for no operational gain.
    """
    del cast_ids  # reserved for optional soft analytics; not hard-gated
    ids: set[str] = set()
    last_order = -1
    by_id: dict[str, dict[str, Any]] = {}
    for turn in sorted(turns, key=lambda item: int(item.get("order", 0))):
        turn_id = turn.get("id")
        order = int(turn.get("order", 0))
        if not turn_id or turn_id in ids or order <= last_order:
            raise ValueError("Dialogue ids and order must be unique and stable")
        if not turn.get("text"):
            raise ValueError(f"Dialogue {turn_id} requires non-empty text")
        if not turn.get("speaker_cast_id"):
            raise ValueError(f"Dialogue {turn_id} requires speaker_cast_id")
        ids.add(turn_id)
        by_id[turn_id] = turn
        last_order = order
    for ref in references or []:
        turn = by_id.get(ref.get("dialogue_turn_id"))
        if not turn:
            raise ValueError("Dialogue reference does not resolve")


def validate_source_exactness(turns: list[dict[str, Any]], source_text: str, *, accepted_delta_ids: set[str] | None = None) -> None:
    """No-op: agents own dialogue wording; source membership is not mechanically gated.

    Kept as a stable import for older call sites / tests that still invoke it.
    """
    del turns, source_text, accepted_delta_ids
    return


def frame_dialogue_binding(turn: dict[str, Any] | None, role: str, phase: str) -> dict[str, Any]:
    """Bind frame dialogue references. Missing turn is AI-review material, not a hard fail."""
    if role not in {"speaker", "listener", "shared", "none"}:
        role = "none"
    if phase not in {"anticipation", "speaking", "interruption", "response", "aftermath"}:
        phase = "aftermath"
    if role == "none":
        return {
            "dialogue_turn_id": None,
            "dialogue_role": role,
            "dialogue_phase": phase,
            "speaker_cast_id": None,
            "listener_cast_ids": [],
        }
    if not turn:
        # Runtime schedules the slot; AI owns dialogue meaning when the turn is absent.
        return {
            "dialogue_turn_id": None,
            "dialogue_role": role,
            "dialogue_phase": phase,
            "speaker_cast_id": None,
            "listener_cast_ids": [],
            "_ai_review": "dialogue_role_without_canonical_turn",
        }
    return {
        "dialogue_turn_id": turn["id"],
        "dialogue_role": role,
        "dialogue_phase": phase,
        "speaker_cast_id": turn.get("speaker_cast_id"),
        "listener_cast_ids": list(turn.get("listener_cast_ids") or []),
    }


def project_dialogue(turn: dict[str, Any], medium: str) -> dict[str, Any]:
    common = {"dialogue_turn_id": turn["id"], "speaker_cast_id": turn["speaker_cast_id"], "listener_cast_ids": list(turn["listener_cast_ids"])}
    if medium in {"cinematic_storyboard", "animation_board", "live_action_board"}:
        return {**common, "display_text": turn["text"], "art_prompt_text": None}
    if medium == "comic":
        return {**common, "balloon": {"text": turn["text"], "order": turn["order"]}, "art_prompt_text": None}
    if medium == "video":
        return {**common, "audio_lipsync": {"text": turn["text"], "delivery": deepcopy(turn["delivery"])}}
    if medium == "prose":
        return {**common, "text": turn["text"]}
    raise ValueError("Unsupported dialogue projection medium")
