"""Measure rhythm, which density targets do not produce.

A run can sit perfectly inside its scene/beat/event bands and still be a flat
line — every beat the same length, every `tension.pace` the same word. Density
says *how much*; pacing says *how it moves*, and the two are independent.

Both forms this matters most for fail in opposite directions:

* a **trailer** is defined by acceleration — later beats must cut faster than
  early ones, then stop dead before the button. A trailer whose beats are all
  "measured" is a mood reel.
* a **short film** is defined by contrast — one held moment for the turn to
  break against. Without stillness there is nothing for compression to hit.

Everything here is deterministic and read-only.
"""

from __future__ import annotations

import re
from typing import Any

# Ordered slow → fast. Position in this list is the pace's numeric weight, which
# is what makes acceleration measurable across a beat list.
PACE_SCALE = (
    "still",
    "suspended",
    "slow",
    "measured",
    "deliberate",
    "building",
    "quick",
    "urgent",
    "breakneck",
)

_PACE_INDEX = {term: i for i, term in enumerate(PACE_SCALE)}


def pace_weight(raw: Any) -> int | None:
    """The scale position of a pace, or None when it does not name one.

    This used to scan for a scale term *anywhere* in the string, which read
    `"unmeasured"` as `measured` — the same weight as the word it negates — and
    `"breakneckish"` as `breakneck`. A guess that lands on the opposite of what
    was written is worse than no answer, because the piece is then measured
    against a rhythm nobody chose.

    The contract asks agents to **lead with the term** and allows a qualifier
    after it, so that is exactly what is read: the first word, and nothing else.
    A value that does not begin with a scale term has no weight and is reported
    rather than interpreted.
    """
    if not isinstance(raw, str) or not raw.strip():
        return None
    head = re.split(r"[^a-z]+", raw.strip().lower(), maxsplit=1)[0]
    return _PACE_INDEX.get(head)


def _beats_in_order(beats_doc: dict[str, Any], scenes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_scene = beats_doc.get("by_scene") if isinstance(beats_doc, dict) else {}
    if not isinstance(by_scene, dict):
        return []
    ordered: list[dict[str, Any]] = []
    for scene in scenes:
        doc = by_scene.get(str(scene.get("id"))) or {}
        for beat in doc.get("beats") or []:
            if isinstance(beat, dict):
                ordered.append(beat)
    return ordered


def _variance(values: list[float]) -> float:
    if len(values) < 2:
        return 0.0
    mean = sum(values) / len(values)
    return round(sum((v - mean) ** 2 for v in values) / len(values), 3)


def _trend(values: list[float]) -> float:
    """Mean of the last third minus mean of the first third.

    Positive means the piece speeds up. Compares thirds rather than fitting a
    line because a trailer's shape is hook → build → stop, not a straight ramp.
    """
    if len(values) < 3:
        return 0.0
    cut = max(1, len(values) // 3)
    head = values[:cut]
    tail = values[-cut:]
    return round((sum(tail) / len(tail)) - (sum(head) / len(head)), 3)


def pacing_profile(
    scenes: list[dict[str, Any]],
    beats_doc: dict[str, Any],
) -> dict[str, Any]:
    """Rhythm measurements over the whole piece, in reading order."""
    beats = _beats_in_order(beats_doc, scenes)
    if not beats:
        return {"beats": 0}

    events = [float(len(b.get("events") or [])) for b in beats]
    paces_raw = [((b.get("tension") or {}).get("pace")) for b in beats]
    weights = [pace_weight(p) for p in paces_raw]
    known = [float(w) for w in weights if w is not None]

    distinct_pace_terms = {w for w in weights if w is not None}
    uniform_events = len(set(events)) <= 1
    # `len(set()) <= 1` is True for an empty set, so a run whose pace labels are
    # all unreadable would report as a flat line rather than as unmeasurable.
    uniform_pace = bool(known) and len(distinct_pace_terms) <= 1

    return {
        "beats": len(beats),
        "events_per_beat": {
            "values": [int(e) for e in events],
            "min": int(min(events)),
            "max": int(max(events)),
            "variance": _variance(events),
            "trend": _trend(events),
            "uniform": uniform_events,
        },
        "pace": {
            "labelled": len(known),
            "distinct_terms": len(distinct_pace_terms),
            "variance": _variance(known),
            "trend": _trend(known),
            "uniform": uniform_pace,
            "unrecognised": sum(1 for w in weights if w is None),
        },
        # A piece is flat when neither channel varies — nothing distinguishes
        # one moment from the next.
        "flatline": uniform_events and uniform_pace,
    }


def pacing_flags(profile: dict[str, Any], scope_key: str) -> list[dict[str, Any]]:
    """Judge the profile against what the scope's form requires."""
    flags: list[dict[str, Any]] = []
    if not profile or not profile.get("beats"):
        return flags

    ev = profile.get("events_per_beat") or {}
    pace = profile.get("pace") or {}

    if profile.get("flatline"):
        flags.append(
            {
                "code": "pacing_flatline",
                "message": (
                    "every beat carries the same event count and the same pace — "
                    "the piece has no rhythm"
                ),
                "severity": "error",
            }
        )
    elif pace.get("uniform") and pace.get("labelled"):
        flags.append(
            {
                "code": "pacing_uniform_pace",
                "message": "every labelled beat resolves to the same pace on the slow→fast scale",
                "severity": "warning",
            }
        )

    if pace.get("unrecognised"):
        flags.append(
            {
                "code": "pacing_pace_unreadable",
                "message": (
                    f"{pace['unrecognised']} beats have a pace that matches no term on the "
                    "scale, so their rhythm cannot be compared"
                ),
                "severity": "info",
            }
        )

    if scope_key == "trailer":
        # The defining property of the form.
        if pace.get("labelled", 0) >= 3 and pace.get("trend", 0.0) <= 0:
            flags.append(
                {
                    "code": "trailer_does_not_accelerate",
                    "message": (
                        f"pace trend is {pace.get('trend')} — a trailer must cut faster "
                        "as it escalates, not hold or slow"
                    ),
                    "severity": "error",
                }
            )
        if ev.get("max", 0) <= 1:
            flags.append(
                {
                    "code": "trailer_no_montage",
                    "message": (
                        "no beat carries more than one event, so the cut never compresses "
                        "into a montage run"
                    ),
                    "severity": "warning",
                }
            )

    if scope_key == "short-film":
        weights_present = pace.get("labelled", 0)
        if weights_present >= 3 and (pace.get("variance") or 0.0) < 0.5:
            flags.append(
                {
                    "code": "short_film_no_contrast",
                    "message": (
                        "pace barely varies across the piece — a short earns its turn by "
                        "holding still and then breaking, which needs contrast"
                    ),
                    "severity": "warning",
                }
            )

    if scope_key == "comic" and profile.get("beats", 0) >= 3 and ev.get("uniform"):
        flags.append(
            {
                "code": "comic_uniform_panel_count",
                "message": "every page carries the same panel count — pages read as a storyboard",
                "severity": "warning",
            }
        )

    return flags
