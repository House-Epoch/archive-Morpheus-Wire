"""Authored units: the renderable atoms a scene declares for itself.

Goal
----
Move the decision of *where one renderable moment ends and the next begins*
into the phase that writes the prose, and leave the structural phase to enrich
what was declared rather than to re-decide it.

Why
---
Today the boundary is decided twice. The `scenes` phase reads the source and
writes a scene — summary, dialogue, entities, atmosphere. Then a second phase
reads that scene back and rules on how many renderable moments it contains:
`beats` for the film scopes, `pages` for a comic, and for a trailer the `cut`
does both jobs in one call. The second reading is a fresh interpretation of an
intent the first reading already held precisely, and it is lossy in a specific
direction — it can only see what the summary preserved. A scene that turned on
a glance has no way to say so once the glance has been summarised away.

The writer knows where the beats fall. Asking a later call to recover that is
asking it to guess at something that was never uncertain.

So a scene may declare `units`: an ordered list of the atoms it contains, each
one subject doing one thing in one context. When they are present the
structural phase consumes them. When they are absent it derives them exactly as
it does now — this is additive, and a scene that declares nothing is not
malformed, it is a scene authored before this existed.

One vocabulary, three nouns
---------------------------
The three scopes render different things and it would be dishonest to pretend
otherwise: a film scope renders an `event`, a comic renders a `panel`, a
trailer renders a `shot`. The *noun* is per-medium and `unit_noun` resolves it
so a flag can say "panel 4 of page 2" to a comic author and "shot 4" to a
trailer author.

The *roles* are shared, because the thing they measure — whether a sequence of
moments has rhythm or merely length — is the same question in every medium. A
comic page of six talking heads and a trailer of six talking heads fail for one
reason, and a shared vocabulary is what lets one analyser say so about both.
"""

from __future__ import annotations

from typing import Any

# The six elements of visual flow, plus the transition that carries a piece
# between two of them.
#
# These are roles a moment *plays*, not shot types. `dialogue` is not "a
# close-up of a mouth" — it is "this moment exists because someone speaks". The
# distinction matters because the analyser downstream asks rhythm questions
# ("does this page stack four dialogue moments in a row") that a shot-type
# vocabulary cannot answer.
UNIT_ROLES: tuple[str, ...] = (
    "establishment",  # the canvas: place, light, atmosphere, before the figures
    "motion",         # something moves — a person, the light, the background
    "action",         # physical business that advances the scene
    "dialogue",       # the moment exists because someone speaks
    "reaction",       # a visible response to the line or action just past
    "weight",         # the held moment; stillness that was earned
    "transition",     # the move between two places, times, or states
)

# Roles that put a spoken line on the page. Kept separate from `UNIT_ROLES`
# ordering so the stacking rule below has one place to change.
_SPEAKING_ROLES = frozenset({"dialogue"})

# Roles that break a run of speech. A reaction counts: it is the listener's
# face, which is a different image from the speaker's even when the words
# continue underneath it.
_BREATHING_ROLES = frozenset(
    {"establishment", "motion", "action", "reaction", "weight", "transition"}
)

# What each scope calls the atom its pipeline actually renders.
#
# Taken from the phase plans rather than invented: the film scopes end
# `beats → frames` and a frame renders an event; a comic ends in `pages` whose
# containers are panels; a trailer's `cut` authors shots which `frames` then
# renders. Anything unlisted falls back to the neutral word rather than
# guessing, so a scope added later reads oddly instead of reading wrongly.
_UNIT_NOUNS: dict[str, str] = {
    "full-feature": "event",
    "feature-length": "event",
    "short-film": "event",
    "comic": "panel",
    "trailer": "shot",
}

_DEFAULT_UNIT_NOUN = "unit"


def unit_noun(scope_key: str | None, plural: bool = False) -> str:
    """What this scope calls one renderable atom.

    Exists so a remark can speak the medium's own language. "panel 3 has no
    cast" is a sentence a comic author can act on; "unit 3 has no cast" makes
    them translate first, and a flag that needs translating is a flag that gets
    skimmed.
    """
    noun = _UNIT_NOUNS.get((scope_key or "").strip().lower(), _DEFAULT_UNIT_NOUN)
    return noun + "s" if plural else noun


def normalize_role(raw: Any) -> str | None:
    """Coerce an authored role into the controlled vocabulary, or None.

    Returns None rather than a default because an un-roled unit and an
    establishment unit are different claims, and silently turning the first
    into the second would put a shot in the rhythm analysis that nobody
    described. The caller decides what an absent role means.
    """
    if not isinstance(raw, str):
        return None
    key = raw.strip().lower().replace("-", "_").replace(" ", "_")
    if key in UNIT_ROLES:
        return key
    # A handful of near-misses worth accepting, because the agent reaches for
    # them and rejecting the synonym only produces an un-roled unit — a strictly
    # worse outcome than mapping a word that has exactly one sensible target.
    aliases = {
        "establishing": "establishment",
        "establish": "establishment",
        "setting": "establishment",
        "speech": "dialogue",
        "talk": "dialogue",
        "response": "reaction",
        "beat": "weight",
        "held": "weight",
        "stillness": "weight",
        "movement": "motion",
        "transitional": "transition",
    }
    return aliases.get(key)


def normalize_unit(
    raw: Any,
    *,
    index: int,
    remarks: list[dict[str, Any]] | None = None,
    path: str = "units",
) -> dict[str, Any] | None:
    """Clean one authored unit. Returns None when there is nothing usable.

    A unit earns its place by describing an image. Everything else on it is
    optional enrichment the structural phase can fill; `image` cannot be, because
    a unit without one declares a boundary around nothing and the phase that
    consumes it would have to invent the content anyway — which is the
    re-derivation this module exists to remove.
    """
    if not isinstance(raw, dict):
        if remarks is not None and raw not in (None, ""):
            remarks.append(
                {
                    "code": "unit_not_object",
                    "path": f"{path}[{index}]",
                    "message": (
                        "a unit must be an object describing one moment; "
                        f"got {type(raw).__name__}"
                    ),
                }
            )
        return None

    image = raw.get("image") or raw.get("summary") or raw.get("description")
    image = image.strip() if isinstance(image, str) else ""
    if not image:
        if remarks is not None:
            remarks.append(
                {
                    "code": "unit_without_image",
                    "path": f"{path}[{index}]",
                    "message": (
                        "a unit declares a boundary around an image; this one names no "
                        "image, so the phase consuming it would have to invent the "
                        "content the unit was meant to fix"
                    ),
                }
            )
        return None

    role = normalize_role(raw.get("role") or raw.get("beat_role"))
    if role is None and remarks is not None:
        remarks.append(
            {
                "code": "unit_without_role",
                "path": f"{path}[{index}]",
                "message": (
                    "unit has no role, so it cannot take part in the rhythm check; "
                    "expected one of: " + ", ".join(UNIT_ROLES)
                ),
            }
        )

    unit: dict[str, Any] = {"order": index + 1, "image": image}
    if role:
        unit["role"] = role

    # Pointer-shaped fields are passed through untouched. This module owns the
    # unit vocabulary, not the cast/prop pointer rules — those already have one
    # normaliser each in `normalize.py`, and duplicating them here is how the
    # two copies drift.
    for key in ("cast", "cast_age_state", "props", "prop_state", "sub_location", "view"):
        if raw.get(key) not in (None, "", [], {}):
            unit[key] = raw[key]

    if isinstance(raw.get("dialogue"), list) and raw["dialogue"]:
        unit["dialogue"] = raw["dialogue"]

    # `source_span` is the verbatim text this unit was drawn from. It is kept
    # here rather than derived later because only the authoring call still has
    # the source in front of it — by the time a structural phase runs, the span
    # is unrecoverable.
    span = raw.get("source_span") or raw.get("source_excerpt")
    if isinstance(span, str) and span.strip():
        unit["source_span"] = span.strip()

    return unit


def normalize_units(
    raw: Any,
    *,
    remarks: list[dict[str, Any]] | None = None,
    path: str = "units",
) -> list[dict[str, Any]]:
    """Clean an authored `units` array, dropping members that carry nothing.

    Order is authorial and is preserved exactly. `order` is restamped from the
    surviving sequence so a dropped member does not leave a hole that later
    reads as a missing moment.
    """
    if raw in (None, "", [], {}):
        return []
    if not isinstance(raw, list):
        if remarks is not None:
            remarks.append(
                {
                    "code": "units_not_array",
                    "path": path,
                    "message": f"units must be an ordered array; got {type(raw).__name__}",
                }
            )
        return []

    cleaned: list[dict[str, Any]] = []
    for index, item in enumerate(raw):
        unit = normalize_unit(item, index=index, remarks=remarks, path=path)
        if unit:
            cleaned.append(unit)
    for position, unit in enumerate(cleaned, start=1):
        unit["order"] = position
    return cleaned


def speaking_runs(units: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Runs of consecutive speaking units, longest first.

    A run of two is the talking-head failure the craft rules exist to prevent:
    two speech images back to back with no listener, no gesture and no room
    between them. Reported rather than corrected — the fix is authorial, and a
    resolver that inserted a reaction would be writing the scene.
    """
    runs: list[dict[str, Any]] = []
    start: int | None = None
    for position, unit in enumerate(units):
        role = unit.get("role")
        if role in _SPEAKING_ROLES:
            if start is None:
                start = position
        else:
            if start is not None and position - start >= 2:
                runs.append({"from": start + 1, "to": position, "length": position - start})
            start = None
    if start is not None and len(units) - start >= 2:
        runs.append(
            {"from": start + 1, "to": len(units), "length": len(units) - start}
        )
    return sorted(runs, key=lambda run: run["length"], reverse=True)


def role_histogram(units: list[dict[str, Any]]) -> dict[str, int]:
    """How many units play each role. Absent roles are omitted, not zeroed."""
    counts: dict[str, int] = {}
    for unit in units:
        role = unit.get("role")
        if role:
            counts[role] = counts.get(role, 0) + 1
    return counts


def unit_flags(
    units: list[dict[str, Any]],
    *,
    container_id: str,
    scope_key: str | None = None,
) -> list[dict[str, Any]]:
    """Rhythm findings for one container's declared units.

    Measures only what the declaration makes measurable. A container that
    declared no units produces no flags — the absence is reported by the caller,
    which is the only place that knows whether declaring them was expected.
    """
    if not units:
        return []

    noun = unit_noun(scope_key)
    flags: list[dict[str, Any]] = []

    for run in speaking_runs(units):
        flags.append(
            {
                "code": "consecutive_dialogue_units",
                "container": container_id,
                "severity": "warning",
                "message": (
                    f"{run['length']} consecutive dialogue {unit_noun(scope_key, plural=True)} "
                    f"({noun} {run['from']}-{run['to']}) with nothing between them. Two speech "
                    "images back to back render as talking heads; the listener's face, a "
                    "gesture or a held moment is what makes the exchange readable."
                ),
            }
        )

    roles = role_histogram(units)
    if len(units) >= 3 and not roles.get("establishment"):
        flags.append(
            {
                "code": "no_establishment_unit",
                "container": container_id,
                "severity": "info",
                "message": (
                    f"no establishment {noun} — the space is never shown before the figures "
                    "act inside it, so every image has to carry its own context"
                ),
            }
        )

    unroled = [unit["order"] for unit in units if not unit.get("role")]
    if unroled:
        flags.append(
            {
                "code": "units_without_role",
                "container": container_id,
                "severity": "info",
                "message": (
                    f"{len(unroled)} {unit_noun(scope_key, plural=True)} carry no role and sit "
                    "outside the rhythm check: " + ", ".join(str(o) for o in unroled)
                ),
            }
        )

    return flags
