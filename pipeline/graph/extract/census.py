"""Entity census candidates from scenes + dialogue (proposal, not truth)."""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

from pipeline.graph.extract.ids import mint_id

STOP_NAMES = {
    "The", "She", "Her", "His", "They", "You", "And", "But", "For", "With",
    "This", "That", "Then", "There", "What", "Where", "When", "How", "Not",
    "Just", "Are", "Can", "Does", "Come", "Back", "One", "Yes", "No",
    "Hello", "Thank", "However", "Because", "During", "Through", "Someone",
    "Nothing", "Being", "Every", "More", "Really", "Our", "Your", "Their",
    "First", "Next", "Another", "Better", "Slowly", "Quickly", "Meanwhile",
    "Scene", "Act", "Chapter", "Episode", "Fade", "Cut", "Interior", "Exterior",
    "Day", "Night", "Morning", "Evening", "Later", "Continuous",
    "Man", "Woman", "Girl", "Boy", "Child", "People", "Everyone", "Someone",
    "Captain", "Doctor", "Officer", "General", "Sir", "Madam", "Miss", "Mr",
    "Mrs", "Ms",
}

# Capitalized name tokens (not ALL CAPS screenplay cues alone)
NAME_RE = re.compile(r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})\b")


def _evidence_window(text: str, mention: str, *, radius: int = 60) -> str:
    pos = (text or "").find(mention)
    if pos < 0:
        return (text or "")[:120]
    start = max(0, pos - radius)
    end = min(len(text), pos + len(mention) + radius)
    return re.sub(r"\s+", " ", text[start:end]).strip()


def build_census(
    *,
    scenes: list[dict[str, Any]],
    dialogue: list[dict[str, Any]],
    full_text: str = "",
) -> list[dict[str, Any]]:
    """Return entity candidates with stable ids, kind_guess, evidence, confidence."""
    mention_map: dict[str, dict[str, Any]] = {}  # display -> stats

    def _note(name: str, kind: str, evidence: str, weight: float = 1.0) -> None:
        name = re.sub(r"\s+", " ", (name or "").strip())
        if not name or name in STOP_NAMES or len(name) < 2:
            return
        if name.upper() == name and len(name) > 20:
            return
        # Normalize Title Case for display
        display = name.title() if name.isupper() else name
        key = display.lower()
        slot = mention_map.setdefault(
            key,
            {
                "display_name": display,
                "kind_votes": defaultdict(float),
                "evidence": [],
                "count": 0,
            },
        )
        slot["count"] += 1
        slot["kind_votes"][kind] += weight
        if evidence and len(slot["evidence"]) < 5:
            if evidence not in slot["evidence"]:
                slot["evidence"].append(evidence[:160])

    # Dialogue speakers → cast
    for dlg in dialogue:
        speaker = str(dlg.get("speaker") or "").strip()
        if speaker:
            _note(speaker, "cast", dlg.get("line") or "", weight=2.0)

    # Scene locations
    for scene in scenes:
        loc = str(scene.get("location_name") or "").strip()
        if loc:
            # Clean "KITCHEN - NIGHT" remnants
            loc = re.split(r"\s+[-—]+\s+", loc)[0].strip()
            loc = re.sub(r"\b(DAY|NIGHT|MORNING|EVENING|DUSK|DAWN)\b", "", loc, flags=re.I).strip(" -")
            if loc:
                _note(loc, "location", scene.get("title") or loc, weight=2.5)
        span = str(scene.get("source_span") or "")
        for m in NAME_RE.finditer(span):
            token = m.group(1)
            if token in STOP_NAMES:
                continue
            _note(token, "cast", _evidence_window(span, token), weight=0.6)

    # Prop-ish: "the X" nouns after possession-ish verbs (light heuristic)
    prop_re = re.compile(
        r"\b(?:holds?|carries?|picks?\s+up|draws?|puts?\s+down|grabs?|wields?)\s+"
        r"(?:the|a|an|his|her|their)\s+([a-z][a-z\-]+(?:\s+[a-z][a-z\-]+)?)",
        re.IGNORECASE,
    )
    for m in prop_re.finditer(full_text or ""):
        prop_name = m.group(1).strip()
        if prop_name.lower() in {"hand", "hands", "head", "way", "look", "step"}:
            continue
        _note(prop_name, "prop", m.group(0), weight=1.2)

    used_ids: set[str] = set()
    candidates: list[dict[str, Any]] = []
    for key, slot in sorted(mention_map.items(), key=lambda kv: -kv[1]["count"]):
        votes = slot["kind_votes"]
        kind = max(votes, key=votes.get) if votes else "cast"
        count = int(slot["count"])
        confidence = min(0.95, 0.35 + 0.12 * count + 0.1 * (votes[kind] / max(count, 1)))
        if confidence < 0.4 and kind == "cast" and count < 2:
            continue
        display = slot["display_name"]
        ent_id = mint_id(kind, display, used=used_ids)
        candidates.append(
            {
                "id": ent_id,
                "display_name": display,
                "kind_guess": "cast" if kind == "character" else kind,
                "confidence": round(confidence, 3),
                "evidence": list(slot["evidence"]),
                "mention_count": count,
                "merged_from": [],
            }
        )
    return candidates
