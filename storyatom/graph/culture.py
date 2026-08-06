"""Culture as a first-class graph channel, so a world's dress has somewhere to live.

The world phase could describe an era, an atmosphere and a faction uniform, and
nothing else. That leaves the largest visual channel in the piece — what people
of this world actually wear when nobody has issued them a uniform — with no node
to live on. Wardrobe was then authored per character at enrich time from era
prose alone, so three people from one village came back in three unrelated
idioms, and a garment named in the source turned into the nearest lookalike from
a neighbouring culture.

A culture is the shared idiom: how these people dress, what they make things
from, what their ornament means, and what they never wear. It sits beside
factions rather than inside them, because the two answer different questions:

* a **faction** is a body you can be *in* — it issues attire as a mandate, and
  `wardrobe.faction_attire` says you are wearing the mandate today;
* a **culture** is a world you are *from* — it supplies the cut and the material
  of everything you own, uniform included.

Two rules make this behave like the rest of the graph:

1. **Culture is authored once, in phase 1, and inherited downstream.** Enrich
   dresses a character *in* their culture; it does not re-decide what the culture
   is. Same shape as atmosphere: the wide layer sets the register, the narrow one
   overlays a moment.
2. **A culture only exists if somebody wears it.** A culture nobody belongs to is
   worldbuilding no shot will ever show, and is reported the same way an uncaused
   cast state is.
"""

from __future__ import annotations

from typing import Any

CULTURE_ID_PREFIX = "cul_"

# The visual grammar of a people: what a thing they made looks like before you
# know what it is for.
AESTHETIC_FIELDS = (
    "silhouette",
    "palette",
    "materials",
    "motifs",
    "ornament",
    "craft",
    "grooming",
    "architecture",
)

# Dress by occasion. Registers, not outfits — the cast agent picks the register a
# moment calls for and cuts the actual garment from it.
DRESS_REGISTERS = ("everyday", "labor", "formal", "ceremonial")

# The same four slots the cast agent fills, so a culture's dress can be read
# straight into a state's wardrobe without translation.
WARDROBE_SLOTS = ("headware", "top", "bottoms", "footware")

_PLACEHOLDERS = {"", "unknown", "n/a", "na", "none", "tbd", "unspecified", "null"}


def _clean(value: Any) -> str:
    """Reject the placeholder strings the output mandate already forbids."""
    if not isinstance(value, str):
        return ""
    text = value.strip()
    return "" if text.lower() in _PLACEHOLDERS else text


def _clean_list(value: Any) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for item in value:
        text = _clean(item)
        if text and text not in out:
            out.append(text)
    return out


def _slug(text: str) -> str:
    keep = "".join(c if c.isalnum() else "_" for c in text.lower())
    return "_".join(part for part in keep.split("_") if part)


def _slots(raw: Any) -> dict[str, str]:
    """One dress register, trimmed to the four wardrobe slots."""
    if isinstance(raw, str):
        # A register given as a single sentence still says something useful; keep
        # it whole rather than dropping the only description of how these people
        # dress.
        text = _clean(raw)
        return {"summary": text} if text else {}
    if not isinstance(raw, dict):
        return {}
    out: dict[str, str] = {}
    for slot in WARDROBE_SLOTS:
        text = _clean(raw.get(slot))
        if text:
            out[slot] = text
    summary = _clean(raw.get("summary") or raw.get("description"))
    if summary:
        out["summary"] = summary
    return out


def _dress(raw: Any) -> dict[str, dict[str, str]]:
    """Dress keyed by register, tolerating a bare outfit at the top level.

    A model handed one dress block often writes the four slots directly instead
    of nesting them under a register. That is everyday wear; reading it as an
    unknown register named "headware" would lose it.
    """
    if not isinstance(raw, dict):
        return {}
    if any(key in raw for key in WARDROBE_SLOTS):
        everyday = _slots(raw)
        return {"everyday": everyday} if everyday else {}
    out: dict[str, dict[str, str]] = {}
    for register, value in raw.items():
        name = _clean(register).lower().replace(" ", "_")
        if not name:
            continue
        slots = _slots(value)
        if slots:
            out[name] = slots
    return out


def _codes(raw: Any) -> list[dict[str, str]]:
    """What a garment *says* here: a white cord means a year of mourning."""
    if not isinstance(raw, list):
        return []
    out: list[dict[str, str]] = []
    for item in raw:
        if isinstance(item, str):
            text = _clean(item)
            if text:
                out.append({"marker": text, "meaning": ""})
            continue
        if not isinstance(item, dict):
            continue
        marker = _clean(item.get("marker") or item.get("sign") or item.get("tag"))
        meaning = _clean(item.get("meaning") or item.get("description"))
        if marker or meaning:
            out.append({"marker": marker, "meaning": meaning})
    return out


def normalize_culture(raw: Any, *, index: int = 0) -> dict[str, Any] | None:
    """One culture node in canonical shape, or None when it says nothing."""
    if not isinstance(raw, dict):
        return None
    name = _clean(raw.get("name") or raw.get("title"))
    description = _clean(raw.get("description") or raw.get("summary"))
    node_id = _clean(raw.get("id") or raw.get("culture_id"))
    if not node_id:
        node_id = CULTURE_ID_PREFIX + (_slug(name) or str(index + 1))
    elif not node_id.startswith(CULTURE_ID_PREFIX):
        node_id = CULTURE_ID_PREFIX + _slug(node_id)

    aesthetic_raw = raw.get("aesthetic")
    if not isinstance(aesthetic_raw, dict):
        aesthetic_raw = raw.get("aesthetics") if isinstance(raw.get("aesthetics"), dict) else {}
    aesthetic = {
        field: _clean(aesthetic_raw.get(field))
        for field in AESTHETIC_FIELDS
        if _clean(aesthetic_raw.get(field))
    }

    dress = _dress(raw.get("dress") or raw.get("attire") or raw.get("clothing"))

    node: dict[str, Any] = {"id": node_id, "name": name or node_id}
    if description:
        node["description"] = description
    if aesthetic:
        node["aesthetic"] = aesthetic
    if dress:
        node["dress"] = dress
    codes = _codes(raw.get("codes") or raw.get("dress_codes"))
    if codes:
        node["codes"] = codes
    for key, source in (
        ("customs", raw.get("customs") or raw.get("traditions")),
        ("taboos", raw.get("taboos") or raw.get("forbidden")),
    ):
        values = _clean_list(source)
        if values:
            node[key] = values
    for key in ("members", "locations"):
        ids = _clean_list(raw.get(key))
        if ids:
            node[key] = ids
    if raw.get("source_excerpt"):
        node["source_excerpt"] = raw.get("source_excerpt")
    if not (description or aesthetic or dress or codes):
        # A name and nothing else is a label, not a culture; it would reach the
        # cast agent as an instruction to dress somebody in nothing in
        # particular.
        return None
    return node


def normalize_cultures(raw: Any) -> list[dict[str, Any]]:
    """Canonicalize the culture list, dropping empties and duplicate ids."""
    if isinstance(raw, dict):
        # `{cul_x: {...}}` — key is the id when the node omits one.
        items = []
        for key, value in raw.items():
            if isinstance(value, dict):
                node = dict(value)
                node.setdefault("id", key)
                items.append(node)
        raw = items
    if not isinstance(raw, list):
        return []
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for index, item in enumerate(raw):
        node = normalize_culture(item, index=index)
        if not node or node["id"] in seen:
            continue
        seen.add(node["id"])
        out.append(node)
    return out


def world_cultures(world_doc: Any) -> list[dict[str, Any]]:
    """Pull cultures out of a world doc, tolerating both nestings.

    Cultures are siblings of `world` like every other entity list, but models
    nest them inside it as often as they nest cast — and a nested list that is
    silently dropped means every character is dressed from nothing.
    """
    if not isinstance(world_doc, dict):
        return []
    top = normalize_cultures(world_doc.get("cultures"))
    if top:
        return top
    inner = world_doc.get("world")
    if isinstance(inner, dict):
        return normalize_cultures(inner.get("cultures"))
    return []


def _declared_ids(node: dict[str, Any], cultures: list[dict[str, Any]]) -> list[str]:
    """Culture ids named on an entity, by id or by name."""
    by_id = {c["id"]: c["id"] for c in cultures}
    by_name = {_clean(c.get("name")).lower(): c["id"] for c in cultures if _clean(c.get("name"))}

    def resolve(token: Any) -> str:
        text = _clean(token)
        if not text:
            return ""
        if text in by_id:
            return text
        return by_name.get(text.lower(), text if text.startswith(CULTURE_ID_PREFIX) else "")

    found: list[str] = []
    for key in ("culture_ids", "cultures", "culture_id", "culture"):
        value = node.get(key)
        for token in value if isinstance(value, list) else [value]:
            if isinstance(token, dict):
                token = token.get("id") or token.get("name")
            resolved = resolve(token)
            if resolved and resolved not in found:
                found.append(resolved)
    for relation in node.get("relations") or []:
        if not isinstance(relation, dict):
            continue
        entity_id = _clean(relation.get("entity_id"))
        entity_type = _clean(relation.get("entity_type")).lower()
        if entity_type == "culture" or entity_id.startswith(CULTURE_ID_PREFIX):
            resolved = resolve(entity_id)
            if resolved and resolved not in found:
                found.append(resolved)
    return found


def cultures_for(
    cultures: list[dict[str, Any]] | None,
    node: dict[str, Any] | None,
    *,
    sole_default: bool = True,
) -> list[dict[str, Any]]:
    """The cultures an entity belongs to, resolved from either direction.

    Membership can be declared on the entity (`culture_ids`, a relation) or from
    the culture's side (`members`, `locations`). Both are accepted because a
    world phase that edges one way rarely edges the other.

    `sole_default` covers the common case honestly: when a world declares exactly
    one culture, everyone in it is of that culture, and requiring an edge would
    hand the cast agent nothing in the single-culture worlds that are most of
    them.
    """
    cultures = [c for c in (cultures or []) if isinstance(c, dict) and c.get("id")]
    if not cultures or not isinstance(node, dict):
        return []
    node_id = _clean(node.get("id"))
    wanted = _declared_ids(node, cultures)
    resolved = [c for c in cultures if c["id"] in wanted]
    if node_id:
        for culture in cultures:
            if culture in resolved:
                continue
            listed = set(culture.get("members") or []) | set(culture.get("locations") or [])
            if node_id in listed:
                resolved.append(culture)
    if not resolved and sole_default and len(cultures) == 1:
        return list(cultures)
    return resolved


def members_of(culture: dict[str, Any], cast: list[dict[str, Any]] | None) -> list[str]:
    """Cast ids belonging to one culture, from either direction."""
    cid = _clean(culture.get("id"))
    out = [x for x in (culture.get("members") or []) if _clean(x).startswith("cast_")]
    for person in cast or []:
        if not isinstance(person, dict):
            continue
        person_id = _clean(person.get("id"))
        if person_id and person_id not in out and cid in _declared_ids(person, [culture]):
            out.append(person_id)
    return out


def culture_prompt_block(
    cultures: list[dict[str, Any]] | None,
    *,
    dresses: bool = True,
) -> str:
    """The cultures bearing on this call, as a prompt block.

    Empty when the entity belongs to none, so a call about a harbour crane is
    never handed somebody's mourning dress. `dresses` is False for the calls that
    build rather than clothe — a set or a prop takes the materials, craft and
    ornament and none of the wardrobe instruction.
    """
    rows = [c for c in (cultures or []) if isinstance(c, dict)]
    if not rows:
        return ""
    lines = [
        "\n## CULTURE (INPUT — supplied and binding: the idiom this is cut in)",
        (
            "This is input to this call, not background. Phase 1 authored it; you spend it. Its "
            "materials, cut, fastenings, motifs and palette are the vocabulary every wardrobe "
            "slot below is written in — a garment described without them is a placeholder in the "
            "right shape. Name a garment or ornament by this culture's own name; never substitute "
            "a lookalike from a neighbouring one."
            if dresses
            else "This is input to this call, not background. Phase 1 authored it; you spend it. "
            "Its materials, craft, motifs and palette are the vocabulary this place is described "
            "in. Name a fixture, material or ornament by this culture's own name; never "
            "substitute a lookalike from a neighbouring one."
        ),
    ]
    for culture in rows:
        name = _clean(culture.get("name")) or culture.get("id")
        description = _clean(culture.get("description"))
        lines.append(f"- **{name}**" + (f" — {description}" if description else ""))
        aesthetic = culture.get("aesthetic") or {}
        if aesthetic:
            lines.append(
                "  - aesthetic: "
                + "; ".join(f"{field} {aesthetic[field]}" for field in AESTHETIC_FIELDS if aesthetic.get(field))
            )
        # A set is not dressed, so its call gets the materials and the meanings
        # and none of the wardrobe — printing registers it is told to ignore
        # costs tokens and reads as a contradiction.
        for register, slots in (culture.get("dress") or {}).items() if dresses else []:
            parts = [f"{slot} {slots[slot]}" for slot in WARDROBE_SLOTS if slots.get(slot)]
            if slots.get("summary"):
                parts.append(slots["summary"])
            if parts:
                lines.append(f"  - {register}: " + " | ".join(parts))
        for code in culture.get("codes") or []:
            marker = _clean(code.get("marker"))
            meaning = _clean(code.get("meaning"))
            if marker:
                lines.append(f"  - reads as: {marker}" + (f" — {meaning}" if meaning else ""))
        for taboo in culture.get("taboos") or []:
            lines.append(f"  - never: {taboo}")
        for custom in culture.get("customs") or []:
            lines.append(f"  - custom: {custom}")
    lines.append(
        "A register is a rule, not an outfit: cut the actual garment for the moment out of it. "
        "Each slot joins two things — the culture supplies what the garment IS (material, cut, "
        "closure, motif, colour), the moment supplies its condition (open, soaked, mended, "
        "hastily tied). The idiom holds across a character's states while the condition moves. "
        "Wardrobe still describes the garment alone — culture supplies the idiom, not the body."
        if dresses
        else "Take the materials, craft, motifs and architecture; leave the dress to the "
        "wardrobe phase. Culture is lasting, so it belongs in neutral base state — it is what "
        "this place is built and ornamented from, not what is happening in it today."
    )
    return "\n".join(lines) + "\n"


def culture_flags(
    cultures: list[dict[str, Any]] | None,
    cast: list[dict[str, Any]] | None,
) -> list[dict[str, Any]]:
    """Report cultures and cast the world phase left unable to reach wardrobe."""
    flags: list[dict[str, Any]] = []
    rows = [c for c in (cultures or []) if isinstance(c, dict) and c.get("id")]
    if not rows:
        return flags
    people = [p for p in (cast or []) if isinstance(p, dict)]
    for culture in rows:
        cid = culture.get("id")
        if not culture.get("dress"):
            flags.append(
                {
                    "code": "culture_without_dress",
                    "path": f"cultures/{cid}",
                    "message": (
                        "culture declares no dress in any register — the wardrobe phase has "
                        "nothing to cut from, so this culture will not appear in a single shot"
                    ),
                    "severity": "warning",
                }
            )
        if len(rows) > 1 and not members_of(culture, people):
            flags.append(
                {
                    "code": "culture_unworn",
                    "path": f"cultures/{cid}",
                    "message": (
                        "no cast member belongs to this culture — a culture nobody wears is "
                        "worldbuilding the piece never shows"
                    ),
                    "severity": "warning",
                }
            )
    if len(rows) > 1:
        for person in people:
            if not cultures_for(rows, person, sole_default=False):
                flags.append(
                    {
                        "code": "cast_without_culture",
                        "path": f"cast/{person.get('id') or 'cast_unknown'}",
                        "message": (
                            "cast member belongs to none of the declared cultures — their "
                            "wardrobe will be dressed from era prose alone while everyone "
                            "around them is dressed from an idiom"
                        ),
                        "severity": "warning",
                    }
                )
    return flags


def wardrobe_culture_flags(
    cast_enrichment: dict[str, Any] | None,
    *,
    cultures: list[dict[str, Any]] | None,
    cast_node: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Check the wardrobe a character was actually given against the world's cultures.

    A state may legitimately wear another culture's dress — a disguise, an exile,
    a marriage — so a *foreign* culture is not an error. An id pointing at no
    declared culture is, and so is a whole character dressed without reference to
    the culture they were placed in.
    """
    flags: list[dict[str, Any]] = []
    rows = [c for c in (cultures or []) if isinstance(c, dict) and c.get("id")]
    if not rows or not isinstance(cast_enrichment, dict):
        return flags
    known = {c["id"] for c in rows}
    cast_id = _clean(cast_enrichment.get("cast_id")) or "cast_unknown"
    belongs = cultures_for(rows, cast_node or {"id": cast_id})
    named = False
    states = 0
    for age in cast_enrichment.get("ages") or []:
        if not isinstance(age, dict):
            continue
        age_id = _clean(age.get("age_id")) or "age_unknown"
        for state in age.get("states") or []:
            if not isinstance(state, dict):
                continue
            states += 1
            state_id = _clean(state.get("id")) or "state_unknown"
            wardrobe = state.get("wardrobe") if isinstance(state.get("wardrobe"), dict) else {}
            declared = _clean(wardrobe.get("culture_id"))
            if not declared:
                continue
            named = True
            if declared not in known:
                flags.append(
                    {
                        "code": "wardrobe_culture_unknown",
                        "path": f"{cast_id}/{age_id}/{state_id}/wardrobe.culture_id",
                        "message": (
                            f"wardrobe names culture {declared!r}, which the world phase never "
                            "declared — a pointer at nothing dresses this state from nothing"
                        ),
                        "severity": "warning",
                    }
                )
                continue

            # Which *page* of that culture's dress this state was cut from.
            #
            # `DRESS_REGISTERS` existed and was read by nothing, so both ways of
            # getting this wrong passed silently. An off-list register is the
            # ordinary closed-vocabulary failure. The second one is worse and
            # less obvious: a register that is on the list but which *this*
            # culture never declared. The culture has dress, the pointer is
            # well-formed, and the lookup still finds nothing — so the wardrobe
            # falls back to generic period prose, which is the exact failure the
            # whole culture channel exists to prevent, one level further down.
            register = _clean(wardrobe.get("culture_register"))
            if not register:
                continue
            path = f"{cast_id}/{age_id}/{state_id}/wardrobe.culture_register"
            if register.lower() not in DRESS_REGISTERS:
                flags.append(
                    {
                        "code": "wardrobe_register_unknown",
                        "path": path,
                        "message": (
                            f"register {register!r} is not one of "
                            + " / ".join(DRESS_REGISTERS)
                            + " — it matches no page of any culture's dress"
                        ),
                        "severity": "warning",
                    }
                )
                continue
            culture = next((c for c in rows if c.get("id") == declared), None)
            dress = culture.get("dress") if isinstance((culture or {}).get("dress"), dict) else {}
            written = sorted(k for k, v in dress.items() if v)
            if written and register.lower() not in {k.lower() for k in written}:
                flags.append(
                    {
                        "code": "wardrobe_register_undeclared",
                        "path": path,
                        "message": (
                            f"state is cut from the {register!r} register of {declared}, which "
                            f"declares only {', '.join(written)} — the lookup resolves to nothing "
                            "and the wardrobe falls back to generic prose"
                        ),
                        "severity": "warning",
                    }
                )
    if belongs and states and not named:
        flags.append(
            {
                "code": "wardrobe_without_culture",
                "path": f"{cast_id}/wardrobe.culture_id",
                "message": (
                    "character belongs to "
                    + ", ".join(str(c.get("name") or c.get("id")) for c in belongs)
                    + " but no state says which culture its dress is cut in — the idiom was "
                    "supplied and not used"
                ),
                "severity": "info",
            }
        )
    return flags


def culture_summary(
    cultures: list[dict[str, Any]] | None,
    cast: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Roll up culture coverage: how many, how many dressed, how many worn."""
    rows = [c for c in (cultures or []) if isinstance(c, dict) and c.get("id")]
    people = [p for p in (cast or []) if isinstance(p, dict)]
    dressed = sum(1 for c in rows if c.get("dress"))
    worn = sum(1 for c in rows if members_of(c, people))
    placed = sum(1 for p in people if cultures_for(rows, p))
    return {
        "cultures": len(rows),
        "dressed": dressed,
        "worn": worn,
        "cast_placed": placed,
        "cast": len(people),
    }
