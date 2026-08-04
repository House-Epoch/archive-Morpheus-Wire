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


# Words that describe the *person* rather than the garment. Garment vocabulary
# is deliberately absent: "wide-leg trousers", "shoulder panels" and "high
# collar" are cut, not anatomy, and flagging them would train the description
# out of being specific.
#
# `hair` is the common case and the most damaging, because a state already
# carries `physiological.hair`. Live output put "bare head, silver-streaked hair
# loose" in a wardrobe slot while the hair field said something else — two
# sources for one fact, free to contradict.
_BODY_WORDS = frozenset(
    (
        "bosom", "breast", "breasts", "cheek", "cheeks", "cleavage", "complexion",
        "curves", "eyebrow", "eyebrows", "eyelash", "eyelashes", "eyes", "figure",
        "freckle", "freckles", "hair", "jawline", "lips", "midriff", "physique",
        "skin", "thigh", "thighs", "collarbone", "cleavage",
    )
)
# Compound garment words that legitimately contain a body word.
_GARMENT_COMPOUNDS = ("hairpin", "hairpins", "hairband", "hairnet", "hairclip", "hairgrip")


def wardrobe_body_words(text: str) -> list[str]:
    """Body words in a wardrobe slot, ignoring garments that merely contain one."""
    lowered = text.lower()
    for compound in _GARMENT_COMPOUNDS:
        lowered = lowered.replace(compound, " ")
    words = "".join(c if c.isalnum() else " " for c in lowered).split()
    return sorted({w for w in words if w in _BODY_WORDS})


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
            custom = (state.get("wardrobe") or {}).get("custom") or {}
            for slot, text in custom.items():
                found = wardrobe_body_words(_clean(text)) if isinstance(text, str) else []
                if found:
                    flags.append(
                        {
                            "code": "wardrobe_describes_the_body",
                            "path": f"{path}/wardrobe.{slot}",
                            "message": (
                                f"wardrobe slot {slot!r} describes the person ({', '.join(found)}) "
                                "rather than the garment — wardrobe is the outfit and how it sits; "
                                "the body belongs to physiological"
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


# Permanent within one age. A face does not change between a character being at
# work and being at home; a build does not change with mood. These were being
# re-authored on every state, and the re-authoring is where the drift came from:
# the base fact agreed and the moment got appended to it, so "softly squared,
# clean-shaven" became "softly squared, slightly dropped" one state later. A
# dropped jaw is an expression, and an expression is not a permanent feature.
PERMANENT_FIELDS = (
    ("physiological", "facial", "head_shape"),
    ("physiological", "facial", "jaw"),
    ("physiological", "facial", "ears"),
    ("physiological", "facial", "eyes"),
    ("physiological", "facial", "brow"),
    ("physiological", "stature", "height"),
    ("physiological", "stature", "build"),
    ("physiological", "voice", "timbre"),
    ("physiological", "voice", "pitch"),
    ("physiological", "hair", "length"),
)


def _read(node: Any, path: tuple[str, ...]) -> str:
    for key in path:
        node = node.get(key) if isinstance(node, dict) else None
    return _clean(node)


def _write(node: dict[str, Any], path: tuple[str, ...], value: str) -> None:
    for key in path[:-1]:
        nxt = node.get(key)
        if not isinstance(nxt, dict):
            nxt = {}
            node[key] = nxt
        node = nxt
    node[path[-1]] = value


def settle_permanent_features(cast_enrichment: dict[str, Any]) -> list[dict[str, Any]]:
    """Hold permanent features steady across an age's states, in place.

    The first state that fills a permanent field sets it for the age; later
    states inherit it, and a later state that says something different has its
    value replaced and the disagreement reported. What a state legitimately
    changes — hair *style*, voice *delivery*, wardrobe — is untouched.

    This is the same inherit-by-omission rule atmosphere already follows: state
    the layer that changes, inherit the rest, and there is only ever one source
    for a fact.
    """
    remarks: list[dict[str, Any]] = []
    cast_id = _clean(cast_enrichment.get("cast_id")) or "cast_unknown"
    for age in cast_enrichment.get("ages") or []:
        if not isinstance(age, dict):
            continue
        age_id = _clean(age.get("age_id")) or "age_unknown"
        baseline: dict[tuple[str, ...], str] = {}
        for state in age.get("states") or []:
            if not isinstance(state, dict):
                continue
            state_id = _clean(state.get("id")) or "state_unknown"
            for path in PERMANENT_FIELDS:
                value = _read(state, path)
                held = baseline.get(path)
                if held is None:
                    if value:
                        baseline[path] = value
                    continue
                if not value:
                    _write(state, path, held)
                elif value != held:
                    remarks.append(
                        {
                            "code": "cast_permanent_feature_drifted",
                            "path": f"{cast_id}/{age_id}/{state_id}/{'.'.join(path[1:])}",
                            "message": (
                                f"{'.'.join(path[1:])} reads {value!r} here and {held!r} on an "
                                "earlier state of the same age — a permanent feature cannot differ "
                                "between two moments, so the first value is kept"
                            ),
                            "severity": "warning",
                        }
                    )
                    _write(state, path, held)
    return remarks
