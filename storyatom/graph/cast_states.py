"""Whether a cast member's states earn their place.

A state exists to answer one question: where in this story would this person
visibly look different, and why? It is not a wardrobe catalogue. So the two
failures are symmetrical, and both are invisible to a count:

* **Invented states** — an unseen suitor given court robes, armour and a
  private-chambers robe. Three appearances the story never shows and no shot
  will ever use. A run like this scores *higher* on "states per cast" while
  describing less of the actual story.
* **Degenerate states** — two states on one age carrying the same wardrobe.
  Two rows, one appearance; the second one buys nothing, and downstream a
  pointer to either produces an identical drawing.

Both are checked here, deterministically, against the `cause` each state now
has to carry.
"""

from __future__ import annotations

from typing import Any

# What decides whether two states would actually be drawn apart. Hair belongs
# here as much as clothing: the pivotal image of a live run was the same qipao
# with the ribbon untied, which is a different drawing and a different beat.
_SLOTS = ("headware", "top", "bottoms", "footware")

_STOPWORDS = frozenset(
    ("a", "an", "and", "at", "in", "of", "on", "over", "the", "to", "with", "under")
)


def _clean(value: Any) -> str:
    return value.strip() if isinstance(value, str) and value.strip() else ""


def _appearance_key(state: dict[str, Any]) -> frozenset[str]:
    if not isinstance(state, dict):
        return frozenset()
    custom = (state.get("wardrobe") or {}).get("custom") or {}
    hair = (state.get("physiological") or {}).get("hair") or {}
    text = " ".join(
        [_clean(custom.get(slot)) for slot in _SLOTS]
        + [_clean(hair.get("style")), _clean(hair.get("length"))]
    ).lower()
    words = "".join(c if c.isalnum() else " " for c in text).split()
    return frozenset(w for w in words if w not in _STOPWORDS and len(w) > 2)


def _same_appearance(a: frozenset[str], b: frozenset[str], threshold: float = 0.8) -> bool:
    """Near-identical appearances are one appearance.

    Exact string equality misses the real case: live output gave one character
    two states both reading "simple cream linen tunic with rolled sleeves" with
    identical hair, where the only difference was the state's name.
    """
    if not a or not b:
        return False
    return len(a & b) / len(a | b) >= threshold


def state_flags(cast_enrichment: dict[str, Any]) -> list[dict[str, Any]]:
    """Report states that do not earn their place, for one cast member."""
    flags: list[dict[str, Any]] = []
    cast_id = _clean(cast_enrichment.get("cast_id")) or "cast_unknown"
    for age in cast_enrichment.get("ages") or []:
        if not isinstance(age, dict):
            continue
        age_id = _clean(age.get("age_id")) or "age_unknown"
        seen: list[tuple[str, frozenset[str]]] = []
        for state in age.get("states") or []:
            if not isinstance(state, dict):
                continue
            state_id = _clean(state.get("id")) or "state_unknown"
            path = f"{cast_id}/{age_id}/{state_id}"
            if not _clean(state.get("cause")):
                flags.append(
                    {
                        "code": "cast_state_uncaused",
                        "path": path,
                        "message": (
                            "state names no story moment that produces it — a state without a "
                            "cause is a wardrobe idea, not an appearance the piece will use"
                        ),
                        "severity": "warning",
                    }
                )
            key = _appearance_key(state)
            twin = next((sid for sid, other in seen if _same_appearance(key, other)), "")
            if twin:
                flags.append(
                    {
                        "code": "cast_state_duplicate_appearance",
                        "path": path,
                        "message": (
                            f"wardrobe and hair are both the same as {twin} — two states that "
                            "would be drawn identically are one state"
                        ),
                        "severity": "warning",
                    }
                )
            elif key:
                seen.append((state_id, key))
    return flags


def state_summary(cast_enrichments: dict[str, Any]) -> dict[str, Any]:
    """Roll up state coverage and its flags across the whole cast.

    `caused` is the number worth reporting — a count of states alone says
    nothing, because the cheapest way to raise it is to invent appearances the
    story never shows.
    """
    total = 0
    caused = 0
    flags: list[dict[str, Any]] = []
    for enrichment in (cast_enrichments or {}).values():
        if not isinstance(enrichment, dict):
            continue
        for age in enrichment.get("ages") or []:
            if not isinstance(age, dict):
                continue
            for state in age.get("states") or []:
                if isinstance(state, dict):
                    total += 1
                    caused += 1 if _clean(state.get("cause")) else 0
        flags.extend(state_flags(enrichment))
    by_code: dict[str, int] = {}
    for flag in flags:
        by_code[flag["code"]] = by_code.get(flag["code"], 0) + 1
    return {
        "cast": len(cast_enrichments or {}),
        "states": total,
        "caused": caused,
        "flags": flags,
        "by_code": by_code,
    }
