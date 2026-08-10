"""The two fields that name something a blind sibling has not minted yet.

Wave 2 runs `cast_agent` and `location_agent` beside each other, blind, off the
same wave-1 inputs. `cast_agent` has to say where a fixed extra or a crowd
stands. `location_agent` has to say whose account a remembered place rests on.
Neither sibling's ids exist when the other writes: every `loc_` is being minted
in a call `cast_agent` cannot see, and every `cast_` is being minted in a call
`location_agent` cannot see. Both prompts required an id anyway, and that is a
requirement the payload cannot satisfy — not a rule an agent was failing to
follow.

The two ways an agent answers it regardless are both worse than the gap. An
invented `loc_harbour_front` dangles for the rest of the run and reads exactly
like a real pointer; an omitted `place` loses where the crowd stood, silently and
permanently.

So the field carries **what the call actually holds: the expression the source
uses, and the coordinate of its first use.** That is a claim made in the agent's
own evidence, and it is the shape identity is already declared in — a `cast_` and
a `loc_` both list `aliases[]` as `{expression, first_seen}` pairs, so the
reference and the declaration meet on the same key. `resolve_references` is the
explicit later join, and it runs when both registries are whole.

**The join reads. It never writes.** Nothing here renames a node, fills a field,
mints an id or edits what an agent said. It reports what an expression resolved
to and, where it resolved to nothing or to more than one thing, it says so and
leaves the reference exactly as written. That is the same line `query.dangling`
sits on: identity uniqueness and declared reference targets are protocol facts,
and reporting one is not an opinion about the words.

**Matching is exact, and it is allowed to fail.** An expression matches a node's
`name` or one of its declared aliases, whole, compared with case and run-together
whitespace folded out. Two nodes answering to the same expression are separated
by the coordinate the reference carries, compared as written. Anything else — no
match, two matches the coordinate cannot separate, a reference with no expression
in it — comes back unresolved with the reason on it. A join that reached for the
nearest plausible node would be the id normalisation v1.5 deleted, arriving one
field at a time.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from storyatom import canon
from storyatom.store.db import Node, Store
from storyatom.store.query import registry

__all__ = [
    "COORDINATE_KEY",
    "EXPRESSION_KEY",
    "REFERENCE_FIELDS",
    "BY_COORDINATE",
    "BY_EXPRESSION",
    "WRITTEN_AS_ID",
    "Reference",
    "reference_targets",
    "resolve_references",
]

#: The two keys a deferred reference is written under. They are the alias keys,
#: deliberately: `cast_agent` and `location_agent` already declare every
#: referring expression as `{expression, first_seen}`, so a reference is written
#: in the vocabulary the thing it points at was declared in, and the join is a
#: comparison between two of the same kind of claim rather than a translation.
EXPRESSION_KEY = "expression"
COORDINATE_KEY = "first_seen"

#: Which namespaces an id in this field would have to live in, per namespace and
#: field. This is the whole protocol: a field named here holds a reference and
#: never an id, because at the wave it is written the id space it would point
#: into does not exist yet.
#:
#: Every entry is a wave-2 sibling pointing at another, which is not a
#: coincidence — it is the only place in the pipeline where two lenses that
#: cannot see each other each need the other's ids. Everywhere else the pointer
#: runs backwards in time, at a namespace an earlier wave already closed.
REFERENCE_FIELDS: dict[tuple[str, str], tuple[str, ...]] = {
    # `cast_agent`, on a fixed extra and on a crowd: where they occur. A
    # sub-location is as legitimate an answer as a location — the second clerk
    # stands in the counting house, not in the harbour — so both are targets and
    # the join does not prefer either.
    ("xtr_", "place"): ("loc_", "subloc_"),
    ("crd_", "place"): ("loc_", "subloc_"),
    # `location_agent`, on a place whose only evidence is somebody saying so.
    # `account_of` was ratified into the design after both prompts were written,
    # and it is what closed the loop: before it, only one of the two siblings
    # needed the other's ids.
    ("loc_", "account_of"): ("cast_",),
    ("subloc_", "account_of"): ("cast_",),
    # `location_agent`, on the inside of a movable object. A thing the story
    # goes inside is two nodes — the `prop_` seen from outside and the `loc_`
    # entered — and v1 linked them by id in both directions because one phase
    # minted both. At wave 2 `prop_agent` is minting its half in a call this
    # lens cannot see, so the interior names the object the same way it names a
    # teller. Only the place carries it: the object's own node is the target,
    # and a room inside the interior is a `subloc_` of the place, not of the
    # object.
    ("loc_", "object_of"): ("prop_",),
}

#: How a reference resolved, where it did. Kept apart from `why` because they
#: answer different questions — this one is *what the join matched on*, and it is
#: worth reading even on a reference that came out fine: a match the coordinate
#: had to settle is a name two nodes answer to, which is worth a person's eye.
BY_EXPRESSION = "expression"
BY_COORDINATE = "coordinate"
#: Not a match at all. The field held something id-shaped, which is the failure
#: the reference form exists to stop: at wave 2 that id space had not been minted
#: when the call was assembled, so whatever it says was reached for rather than
#: read. Reported whether or not it happens to land on a node.
WRITTEN_AS_ID = "written_as_id"


@dataclass(frozen=True)
class Reference:
    """One deferred reference, and what the join made of it.

    `cid` empty means unresolved, and `why` is then the sentence saying what
    stopped it. The two are not opposites: a reference written as an id resolves
    and still carries a `why`, because a guess that landed is a guess. Neither
    state changes the node — the field holds exactly what the agent wrote, here
    and in the store.
    """

    source_cid: str            # the node the reference was written on
    field: str                 # "place" | "account_of"
    expression: str            # as the source names it; "" where none was given
    coordinate: str            # the first-use coordinate; "" where none was given
    targets: tuple[str, ...]   # the namespaces an id here would have to live in
    cid: str = ""              # what it resolved to, or ""
    candidates: tuple[str, ...] = ()   # every node the expression matched
    matched_on: str = ""       # BY_EXPRESSION | BY_COORDINATE | WRITTEN_AS_ID
    why: str = ""              # what stopped it, or what is wrong with how it landed

    @property
    def resolved(self) -> bool:
        return bool(self.cid)


def reference_targets(prefix: str, field: str) -> tuple[str, ...]:
    """The namespaces a reference in this field points into, or ().

    Empty for every field that is not one of the two, so a caller can ask about
    any field without knowing the table.
    """
    return REFERENCE_FIELDS.get((prefix, field), ())


def resolve_references(
    store: Store, *, scope: str | None = None
) -> list[Reference]:
    """Every deferred reference in the store, joined to an id where it joins.

    The explicit later join. It is safe to run at any point after wave 2 and
    pointless before it, because what makes the reference resolvable is both
    registries being whole — which is exactly the condition the two calls that
    wrote them could not have.

    Ordered by the node the reference sits on, then by field, so two runs of one
    project produce the same list and it can be diffed.
    """
    found: list[Reference] = []
    for (prefix, field), targets in REFERENCE_FIELDS.items():
        for node in registry(store, prefix, scope=scope):
            value = node.fields.get(field)
            found.extend(_read(store, node, field, value, targets, scope))
    return sorted(found, key=lambda ref: (ref.source_cid, ref.field, ref.expression))


def _read(
    store: Store,
    node: Node,
    field: str,
    value: Any,
    targets: tuple[str, ...],
    scope: str | None,
) -> list[Reference]:
    """One field's value as references — nothing, one, or one per list entry.

    A list is not a shape either prompt describes and it is read rather than
    dropped: an agent that put two places in `place` has said something, and a
    reader that skipped the field entirely would report the extra as having named
    nowhere.
    """
    if value is None or value == "" or value == {} or value == []:
        return []
    if isinstance(value, (list, tuple)):
        out: list[Reference] = []
        for item in value:
            out.extend(_read(store, node, field, item, targets, scope))
        return out
    if isinstance(value, dict):
        return [_from_claim(store, node, field, value, targets, scope)]
    if isinstance(value, str):
        return [_from_text(store, node, field, value, targets, scope)]
    # A number, a boolean, anything else: recorded as written, unresolved. The
    # store holds what the agent said; this says what could not be made of it.
    return [
        Reference(
            source_cid=node.cid,
            field=field,
            expression="",
            coordinate="",
            targets=targets,
            why=(
                f"`{field}` holds {type(value).__name__} {value!r}, which is neither "
                f"an expression with a coordinate nor anything else this join can "
                f"read. Nothing was substituted for it."
            ),
        )
    ]


def _from_claim(
    store: Store,
    node: Node,
    field: str,
    claim: dict,
    targets: tuple[str, ...],
    scope: str | None,
) -> Reference:
    """The declared form: an expression and the coordinate of its first use.

    `name` is accepted beside `expression` for the same reason `_handles` reads
    three alias spellings: a generous *read* costs nothing, because a wrong read
    still has to match a whole expression before anything resolves, while a
    missed read is an unresolved reference somebody chases for an afternoon.
    """
    expression = _text(claim.get(EXPRESSION_KEY)) or _text(claim.get("name"))
    coordinate = _text(claim.get(COORDINATE_KEY))
    if not expression:
        return Reference(
            source_cid=node.cid,
            field=field,
            expression="",
            coordinate=coordinate,
            targets=targets,
            why=(
                f"`{field}` carries no `{EXPRESSION_KEY}`, so there is nothing to "
                f"join on. A coordinate alone points at source rows; it does not "
                f"name the {' or '.join(targets)} the row is about."
            ),
        )
    return _join(store, node, field, expression, coordinate, targets, scope)


def _from_text(
    store: Store,
    node: Node,
    field: str,
    text: str,
    targets: tuple[str, ...],
    scope: str | None,
) -> Reference:
    """A bare string: either an id somebody reached for, or an expression.

    The id branch is the live failure, reported whether or not it lands. At wave
    2 the namespace it points into had not been minted when the call was
    assembled, so a value there was guessed — and a guess that happens to be
    right is still a guess, which is the thing worth seeing at a gate.
    """
    text = text.strip()
    namespace = canon.namespace_for(text)
    if namespace is not None and namespace.prefix in targets:
        known = text in store.known_handles()
        reached = (
            f"`{field}` holds `{text}`, written as an id by an agent that could not "
            f"have had one: {namespace.agent} mints `{namespace.prefix}` in a call "
            f"this one ran beside and could not see. Write the expression and its "
            f"first-use coordinate instead."
        )
        return Reference(
            source_cid=node.cid,
            field=field,
            expression="",
            coordinate="",
            targets=targets,
            cid=text if known else "",
            candidates=(text,) if known else (),
            matched_on=WRITTEN_AS_ID,
            why=reached if known else f"{reached} No node declares it, either.",
        )
    return _join(store, node, field, text, "", targets, scope)


def _join(
    store: Store,
    node: Node,
    field: str,
    expression: str,
    coordinate: str,
    targets: tuple[str, ...],
    scope: str | None,
) -> Reference:
    """Match one expression against the declared handles in the target namespaces.

    One match resolves. Several are separated by the coordinate and only by the
    coordinate — the reference and the alias were both written at a first use, so
    two claims about the same coordinate are two claims about the same passage.
    Where that does not separate them, or where nothing matched, the reference
    comes back unresolved with every candidate listed. Nothing is ranked and
    nothing is picked.
    """
    folded = _fold(expression)
    candidates: list[tuple[str, set[str]]] = []
    for prefix in targets:
        for candidate in registry(store, prefix, scope=scope):
            coordinates = _handles(candidate).get(folded)
            if coordinates is not None:
                candidates.append((candidate.cid, coordinates))

    cids = tuple(cid for cid, _ in candidates)
    base = Reference(
        source_cid=node.cid,
        field=field,
        expression=expression,
        coordinate=coordinate,
        targets=targets,
        candidates=cids,
    )
    if not candidates:
        return _with(
            base,
            why=(
                f"no node in {' or '.join(targets)} answers to {expression!r}. Either "
                f"the lens that owns that namespace never declared it, or it declared "
                f"it under an expression the source does not use here. Nothing was "
                f"renamed to close the gap."
            ),
        )
    if len(candidates) == 1:
        return _with(base, cid=cids[0], matched_on=BY_EXPRESSION)

    narrowed = [cid for cid, coordinates in candidates if coordinate and coordinate in coordinates]
    if len(narrowed) == 1:
        return _with(base, cid=narrowed[0], matched_on=BY_COORDINATE)
    return _with(
        base,
        why=(
            f"{len(candidates)} nodes answer to {expression!r} — {', '.join(cids)} — "
            + (
                f"and none of them declares it at {coordinate}"
                if coordinate
                else "and the reference carries no coordinate to separate them"
            )
            + ". Two answers to a question that has one, so it has none."
        ),
    )


def _with(base: Reference, **changed: Any) -> Reference:
    """A copy with the outcome filled in. `dataclasses.replace` by another name,
    written out so the frozen record is only ever built in one shape."""
    return Reference(
        source_cid=base.source_cid,
        field=base.field,
        expression=base.expression,
        coordinate=base.coordinate,
        targets=base.targets,
        cid=changed.get("cid", base.cid),
        candidates=changed.get("candidates", base.candidates),
        matched_on=changed.get("matched_on", base.matched_on),
        why=changed.get("why", base.why),
    )


def _handles(node: Node) -> dict[str, set[str]]:
    """Every expression this node answers to, folded, with where it was declared.

    `name` and `aliases[]`, and nothing else. A `description` that happens to
    contain the words is not a handle, and matching against prose is how a join
    becomes a search.

    Three alias spellings are read — `expression`, `alias`, `name` — because the
    cost of the two the mandate does not use is nil and the cost of missing one
    is a reference reported unresolved against a node that declares it.
    """
    found: dict[str, set[str]] = {}
    node_coordinate = _text(node.fields.get(COORDINATE_KEY))

    def add(text: str, coordinate: str) -> None:
        key = _fold(text)
        if not key:
            return
        at = found.setdefault(key, set())
        if coordinate:
            at.add(coordinate)

    name = _text(node.fields.get("name"))
    if name:
        add(name, node_coordinate)

    aliases = node.fields.get("aliases")
    if isinstance(aliases, (list, tuple)):
        for alias in aliases:
            if isinstance(alias, str):
                add(alias, "")
            elif isinstance(alias, dict):
                text = (
                    _text(alias.get(EXPRESSION_KEY))
                    or _text(alias.get("alias"))
                    or _text(alias.get("name"))
                )
                add(text, _text(alias.get(COORDINATE_KEY)))
    return found


def _fold(text: str) -> str:
    """The comparison form: case folded, runs of whitespace collapsed.

    Comparison only — nothing folded here is ever written back. *The Harbour* and
    *the harbour* are one expression written twice, and a join that missed on the
    capital would report a reference as unresolved against the node that declares
    it. Everything past that is left alone: an article dropped or a word changed
    is a different expression, and reading it as the same one would be the join
    deciding what the agent meant.
    """
    return " ".join(str(text).split()).casefold()


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""
