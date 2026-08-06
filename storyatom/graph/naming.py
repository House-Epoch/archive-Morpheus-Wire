"""One way to turn a name in the source into an id in the graph.

The source calls a character `LYRA:`. The world phase mints
`{"id": "cast_lyra", "name": "Lyra Alsire"}`. Both are correct and neither
knows about the other, so every join between them is a guess — and on a live
run of a 1,128-line teleplay the guess dropped **176 of 468 spoken lines**,
130 of them the protagonist's, because `route_unassigned_dialogue` matched the
speaker token against the cast *name* as an exact lowercased string. `Kirya`,
`Bok` and `Obe` survived only because those characters happen to have
single-word names.

The rigour was already in this codebase, applied to the wrong thing.
`_match_enriched_sub_location` resolves a sub_location through four passes —
id substring, exact name, substring name, sole-candidate — while cast got one
dict lookup. This module is that resolver, generalised, so every family
resolves the same way and a new caller cannot accidentally pick the weak one.

Two rules make it safe to be forgiving:

**Earlier passes win outright.** An exact id match is never overruled by a
loose name match somewhere down the list, so adding a lenient pass can only
resolve names that previously resolved to nothing.

**Ambiguity refuses.** `Lyra Alsire` and `Commander Lyron Alsire` share a
surname, so a surname pass would answer "Alsire" with the protagonist or her
father depending on dict order. Any pass matching more than one candidate
returns nothing and says why. A wrong id is worse than an absent one: absent
is visible downstream and wrong is not.

Measured
--------
The scenes phase was re-run against the **same unchanged world graph** — still
`Lyra Alsire`, still no declared aliases — so the only variable is this module:

    attribution   292/468 (62.4%)  ->  455/468 (97.2%)   +163 lines
    mechanical    157/333 (47.1%)  ->  429/442 (97.1%)

Every named cast member went to 100%: Lyra 192, Kirya 117, Bok 61, Lyron 55,
Obe 30. The thirteen still unattributed are not naming failures — eleven are
walk-ons the world phase never minted a node for (BRIDGE WORKER, FISH COOK,
OLDER HUNTER, HUNTER'S COMPANION, ELDERLY DANCER) and two are quoted strings
that are not speech. All eleven now carry `speaker_name`, so a later pass or a
reader can still see who spoke; before, that token was discarded.

That residue is a *world coverage* question — whether minor speaking parts
deserve cast nodes — and not something a resolver should paper over.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

# Titles and honorifics a script drops from its speaker cues but a world phase
# writes into the name. "Commander Lyron Alsire" is cued `LYRON:`.
_TITLES = {
    "captain", "commander", "chief", "doctor", "dr", "professor", "prof",
    "general", "admiral", "sergeant", "lieutenant", "colonel", "major",
    "officer", "elder", "master", "mistress", "lord", "lady", "sir", "dame",
    "king", "queen", "prince", "princess", "father", "mother", "brother",
    "sister", "uncle", "aunt", "mr", "mrs", "ms", "miss",
}


def slug(value: Any) -> str:
    """Lowercase, underscore-joined, punctuation stripped."""
    return re.sub(r"[^a-z0-9]+", "_", str(value or "").lower()).strip("_")


# Articles are dropped from the front for the same reason titles are: they are
# not part of the name. "The Alsire Compass" otherwise answers to `the`, which is
# both a handle no source cue would ever mean and — since two entities named
# "The …" would each claim it — a collision that makes both refuse.
_LEADING_NOISE = _TITLES | {"the", "a", "an"}


def name_tokens(value: Any) -> list[str]:
    """A name's words, lowercased, with leading titles and articles dropped."""
    parts = [p for p in re.split(r"[^a-z0-9]+", str(value or "").lower()) if p]
    while parts and parts[0] in _LEADING_NOISE:
        parts = parts[1:]
    return parts


def id_suffix(entity_id: Any, prefix: str = "") -> str:
    """`cast_lyra` -> `lyra`. The handle the agent chose for itself."""
    raw = str(entity_id or "")
    if prefix and raw.startswith(prefix):
        raw = raw[len(prefix):]
    return slug(raw)


@dataclass
class Resolution:
    """What was decided, and on what evidence — so a miss can be explained."""

    entity_id: str | None = None
    how: str = "unresolved"
    candidates: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return bool(self.entity_id)

    @property
    def ambiguous(self) -> bool:
        return not self.entity_id and len(self.candidates) > 1


def _declared_aliases(entity: dict[str, Any]) -> list[str]:
    """Every spelling the entity itself claims."""
    out: list[str] = []
    for key in ("aliases", "alias", "also_known_as", "speaker_tokens", "short_name"):
        value = entity.get(key)
        if isinstance(value, str):
            out.append(value)
        elif isinstance(value, list):
            out.extend(str(v) for v in value if v)
    return out


def resolve_entity(
    token: Any,
    entities: list[dict[str, Any]],
    *,
    prefix: str = "",
) -> Resolution:
    """Resolve one name-or-id against a list of entity nodes.

    Passes run in descending confidence and the first that matches exactly one
    candidate wins. A pass matching several returns ambiguous rather than
    picking, which is the whole point: on this material a surname pass has two
    right answers and no way to choose.
    """
    text = str(token or "").strip()
    if not text or not entities:
        return Resolution()

    key = slug(text)
    if not key:
        return Resolution()

    def uniq(hits: list[dict[str, Any]], how: str) -> Resolution | None:
        ids = []
        for e in hits:
            eid = str(e.get("id") or "")
            if eid and eid not in ids:
                ids.append(eid)
        if len(ids) == 1:
            return Resolution(ids[0], how)
        if len(ids) > 1:
            return Resolution(None, how + "_ambiguous", ids)
        return None

    passes: list[tuple[str, list[dict[str, Any]]]] = [
        # The id itself, verbatim. Nothing overrules this.
        ("exact_id", [e for e in entities if str(e.get("id") or "") == text]),
        ("slug_id", [e for e in entities if slug(e.get("id")) == key]),
        # The full name as written.
        ("exact_name", [e for e in entities if slug(e.get("name")) == key]),
        # A spelling the entity declares for itself — the channel that makes
        # this deterministic instead of clever.
        ("declared_alias", [
            e for e in entities
            if any(slug(a) == key for a in _declared_aliases(e))
        ]),
        # `cast_lyra` answers to `LYRA`. The agent picked that handle; taking
        # it seriously costs nothing and is what the id form is for.
        ("id_handle", [e for e in entities if id_suffix(e.get("id"), prefix) == key]),
        # "Lyra Alsire" answers to "Lyra"; "Commander Lyron Alsire" to "Lyron"
        # once the title is dropped.
        ("given_name", [e for e in entities if name_tokens(e.get("name"))[:1] == [key]]),
        # Any single word of the name — surnames land here, which is exactly
        # where two Alsires collide and the pass declines to answer.
        ("name_token", [e for e in entities if key in name_tokens(e.get("name"))]),
    ]
    for how, hits in passes:
        got = uniq(hits, how)
        if got is not None and (got.ok or got.ambiguous):
            return got
    return Resolution()


def resolve_speaker(
    token: Any,
    cast: list[dict[str, Any]],
) -> Resolution:
    """The cast-shaped call, which is where the loss was measured."""
    return resolve_entity(token, cast, prefix="cast_")


# The entity families that carry minted ids, and the prefix each id starts with.
# Order is the order they are declared in, which is the order they read best in.
FAMILY_PREFIX: tuple[tuple[str, str], ...] = (
    ("cast", "cast_"),
    ("locations", "loc_"),
    ("props", "prop_"),
    ("factions", "fac_"),
    ("cultures", "cul_"),
)


def candidate_handles(entity: dict[str, Any], *, prefix: str = "") -> set[str]:
    """Every spelling `resolve_entity` will try against this entity.

    One function so the report and the resolver cannot disagree about what a
    handle *is*. They did: the report recorded only `name_tokens(...)[0]` while
    the resolver's last pass matches **any** token, so a shared surname — the
    case in this module's own opening example — was refused at runtime and
    absent from the report that exists to warn about it.
    """
    handles = {
        slug(entity.get("id")),
        id_suffix(entity.get("id"), prefix),
        slug(entity.get("name")),
    }
    handles |= {slug(a) for a in _declared_aliases(entity)}
    handles |= set(name_tokens(entity.get("name")))
    return {h for h in handles if h}


def canonical_report(entities: list[dict[str, Any]], *, prefix: str = "") -> list[dict[str, Any]]:
    """Every name an entity can be reached by, and every clash between them.

    Written into the run so a name that resolves to nothing is a fact on disk
    rather than a silence. The clashes matter more than the hits: two entities
    sharing a token is the case that will refuse, and it is better read before
    a run than inferred from a gap after one.

    Each candidate spelling is **put through `resolve_entity` itself** rather
    than scored by a second implementation of its rules. That is the only way
    the answer stays true as passes are added: a model of the resolver drifts
    from it silently, and this report's whole job is to be trusted about what
    will and will not resolve. It also makes a third outcome visible — a
    spelling an entity offers that a *different* entity wins outright, which
    neither reaches this entity nor refuses.

    Rows carry `handles` (reach me), `shared` (reach nobody) and `shadowed`
    (reach someone else).
    """
    rows: list[dict[str, Any]] = []
    for e in entities:
        eid = str(e.get("id") or "")
        if not eid:
            continue
        reaches: list[str] = []
        shared: list[str] = []
        shadowed: list[dict[str, str]] = []
        for handle in sorted(candidate_handles(e, prefix=prefix)):
            got = resolve_entity(handle, entities, prefix=prefix)
            if got.entity_id == eid:
                reaches.append(handle)
            elif got.ambiguous and eid in got.candidates:
                shared.append(handle)
            elif got.ok:
                shadowed.append({"handle": handle, "won_by": got.entity_id or ""})
        rows.append(
            {
                "id": eid,
                "name": e.get("name"),
                "handles": reaches,
                "shared": shared,
                "shadowed": shadowed,
            }
        )
    return rows


def world_naming_report(world: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    """`canonical_report` across every family the world phase mints.

    One call so the run has a single artifact answering "what can be reached by
    what", and so the clash list is computed *within* a family rather than
    across all of them — `cast_watch` and `fac_watch` both answering to "watch"
    is not a collision, because nothing resolves a speaker cue against factions.
    """
    return {
        family: canonical_report(
            [e for e in (world.get(family) or []) if isinstance(e, dict)],
            prefix=prefix,
        )
        for family, prefix in FAMILY_PREFIX
    }


def naming_clashes(report: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """The handles that resolve to nobody, one row each, ready to be logged."""
    out: list[dict[str, Any]] = []
    for family, rows in report.items():
        owners: dict[str, list[str]] = {}
        for row in rows:
            for handle in row.get("shared") or []:
                owners.setdefault(handle, []).append(str(row.get("id")))
        for handle, ids in sorted(owners.items()):
            out.append({"family": family, "handle": handle, "ids": sorted(ids)})
    return out


def format_declared_names(report: dict[str, list[dict[str, Any]]], *, max_chars: int = 24_000) -> str:
    """The report as a prompt block, or nothing when there is nothing to declare.

    The same argument as the cast/state pointer block one level up: a phase is
    already handed the entity nodes, but not which *words* reach them, and not
    which words reach two of them and therefore reach neither. The second is the
    part no agent can derive from its own slice — it needs every sibling at once,
    and only the world phase ever had that.
    """
    lines: list[str] = []
    any_clash = False
    # Budget is spread across the families that have rows, so a long cast list
    # cannot push locations and props out of the block entirely. Truncating the
    # joined body did exactly that, and a silently absent family reads as a
    # world that declared none — the failure mode this block exists to prevent,
    # committed by the block itself.
    populated = [(f, r) for f, r in report.items() if r]
    if not populated:
        return ""
    per_family = max(400, max_chars // len(populated))
    for family, rows in populated:
        lines.append(f"### {family}")
        kept = 0
        used = 0
        for row in rows:
            handles = ", ".join(row.get("handles") or [])
            shared = row.get("shared") or []
            shadowed = row.get("shadowed") or []
            note = ""
            if shared:
                note += f"   [!] reaches nobody: {', '.join(shared)}"
            if shadowed:
                note += "   [!] " + "; ".join(
                    f"{s.get('handle')} reaches {s.get('won_by')} instead" for s in shadowed
                )
            any_clash = any_clash or bool(shared or shadowed)
            line = f"{row.get('id')} | {row.get('name')} | {handles}{note}"
            if used + len(line) > per_family and kept:
                lines.append(
                    f"[... {len(rows) - kept} further {family} omitted from this listing; "
                    "their ids are in the graph context above ...]"
                )
                break
            lines.append(line)
            used += len(line) + 1
            kept += 1
    body = "\n".join(lines)
    warning = (
        "\nA `[!]` handle does not reach the entity it is listed under — either two entities in the "
        "family answer to it and the pipeline declines to guess, or another entity wins it outright. "
        "Use the id, or one of that entity's own handles.\n"
        if any_clash
        else ""
    )
    return (
        "\n## DECLARED NAMES (binding — the words that reach each id)\n"
        "Every spelling a mechanical pass will match against these entities: their ids, their "
        "declared names, and their aliases. **Select from this list.** A name you write that is not "
        "here reaches the entity only by luck, and an id that is not here reaches nothing at all.\n"
        + body
        + "\n"
        + warning
    )
