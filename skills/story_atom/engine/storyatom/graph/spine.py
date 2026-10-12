"""The piece, in order, as a tree — and everything that did not attach to it.

    scope -> containers (scene_ | page_ | cut_) in delivery order
          -> beats/panels in order
          -> events in order
          -> frames in order, several per event

**Order is read only from agent-authored fields.** Container agents own
``number``/``order`` and unit agents own ``delivery_order``. A cid is identity;
its spelling never supplies a missing position or silently overrides a field.

**The shape of the tree is read out of the canon, not memorised here.** A
container is an ordinal namespace delivered in delivery order; a level below it
is an owned sequence whose `owner_prefix` names the level above. That is
`scene_ -> beat_ -> evt_` and `page_ -> panel_` without either chain being
written down, and it is why a trailer's `cut_`, which owns no wave-5 namespace,
comes back as a container holding frames directly rather than as a hole.

`frame_` is the one namespace whose owner is a property of the run rather than of
the table, and its `owner_prefix` is None for exactly that reason. So a frame is
placed under the most specific unit it names — the event it depicts, then the
beat, then the container — and in the live comic that is a `panel_`, because the
frame's own `evt_id` field points at one. Nothing here decides which of those a
frame meant; it takes the deepest one the frame itself declared.

**Nothing is dropped.** A beat under no scene, an event under no beat, a frame
naming an id nobody declared: every one of them comes back in `unattached` with
the sentence saying what it named and what answered. An event under no container
is the single most useful thing this function can surface, and a tree that
quietly omitted it would make the cut look complete.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass

from storyatom import canon
from storyatom.graph.resolve import NodeIndex, in_scope
from storyatom.store.db import Node, Store

__all__ = [
    "BY_CID",
    "BY_DELIVERY_ORDER",
    "BY_ID",
    "CONTAINER_PREFIXES",
    "Spine",
    "Unattached",
    "Unit",
    "child_prefixes",
    "floating_prefixes",
    "scopes_with_containers",
    "spine",
    "tier_prefixes",
]

#: Where a unit's place in the sequence was read from.
BY_ID = "id"                          # legacy report vocabulary; never an order source
BY_DELIVERY_ORDER = "delivery_order"  # the field, where the id could not answer
BY_CID = "cid"                        # neither answered; the raw text is the only order

#: The wave-4 containers, derived from Canon and Naming §6 rather than listed:
#: an ordinal namespace numbered in delivery order is a container by definition.
CONTAINER_PREFIXES: tuple[str, ...] = tuple(
    sorted(
        prefix
        for prefix, ns in canon.NAMESPACES.items()
        if ns.form == canon.ORDINAL and ns.order == canon.DELIVERY
    )
)


def child_prefixes(prefix: str) -> tuple[str, ...]:
    """The owned sequences that hang off this namespace, per the canon's table."""
    return tuple(
        sorted(
            child
            for child, ns in canon.NAMESPACES.items()
            if ns.owned_sequence and ns.owner_prefix == prefix
        )
    )


def floating_prefixes() -> tuple[str, ...]:
    """Owned sequences whose owner is a property of the run rather than of the table.

    `frame_` and nothing else today. Its owner is a `scene_` under film, a
    `page_` under comic and a `cut_` under trailer, so the table declares None
    and the placement is read off what each frame actually names.
    """
    return tuple(
        sorted(
            prefix
            for prefix, ns in canon.NAMESPACES.items()
            if ns.form == canon.OWNED and ns.owner_prefix is None and ns.order == canon.DELIVERY
        )
    )


def tier_prefixes() -> tuple[tuple[str, ...], ...]:
    """The namespaces of the tree by depth, shallowest first.

    `(("cut_", "page_", "scene_"), ("beat_", "panel_"), ("evt_",))` — read off
    the canon's ownership column, so a project holding a comic and a feature has
    one shape and each medium walks its own branch of it. Depth is what makes
    "most specific parent first" a property of the structure rather than of an
    if-statement about frames.
    """
    tiers: list[tuple[str, ...]] = [CONTAINER_PREFIXES]
    seen = set(CONTAINER_PREFIXES)
    while True:
        below = tuple(
            sorted(
                {
                    child
                    for parent in tiers[-1]
                    for child in child_prefixes(parent)
                    if child not in seen
                }
            )
        )
        if not below:
            return tuple(tiers)
        seen.update(below)
        tiers.append(below)


@dataclass(frozen=True)
class Unit:
    """One node in the tree, with its place and how that place was read."""

    cid: str
    node: Node
    prefix: str                 # the namespace: "scene_", "beat_", "evt_", "frame_"
    position: int | None        # its place among its siblings, or None where nothing said
    ordered_by: str             # BY_ID | BY_DELIVERY_ORDER | BY_CID
    attached_by: str            # how its parent was found; "" for a container
    children: tuple["Unit", ...] = ()

    @property
    def title(self) -> str:
        """The container's own title, exactly as written, or `""`.

        `title` first because that is the key the wave-4 agents write; `name`
        after it because a namespace that carries one is still naming itself.
        Nothing is composed here — an empty string means the node has no title,
        and `report.naming` is where that is said out loud.
        """
        for key in ("title", "name"):
            value = self.node.fields.get(key)
            if isinstance(value, str) and value.strip():
                return value
        return ""

    def walk(self) -> Iterator["Unit"]:
        """This unit and everything under it, depth first, in delivery order."""
        yield self
        for child in self.children:
            yield from child.walk()


@dataclass(frozen=True)
class Unattached:
    """A unit that named no parent this medium declares. Reported, never adopted."""

    cid: str
    prefix: str
    scope: str | None
    named: tuple[str, ...]      # the parent-shaped ids it did name, resolving or not
    why: str


@dataclass(frozen=True)
class Spine:
    """One medium's piece, in delivery order, and what fell outside it."""

    scope: str | None
    containers: tuple[Unit, ...] = ()
    unattached: tuple[Unattached, ...] = ()
    #: Every prefix that took part, shallowest first — the shape the canon gave
    #: this medium, so a caller can name the levels without re-deriving them.
    levels: tuple[str, ...] = ()

    def walk(self) -> Iterator[Unit]:
        for container in self.containers:
            yield from container.walk()

    def units(self, prefix: str) -> list[Unit]:
        """Every placed unit in one namespace, in delivery order."""
        return [unit for unit in self.walk() if unit.prefix == prefix]

    def unit(self, cid: str) -> Unit | None:
        return next((unit for unit in self.walk() if unit.cid == cid), None)

    @property
    def cids(self) -> tuple[str, ...]:
        return tuple(unit.cid for unit in self.walk())


def scopes_with_containers(store: Store) -> list[str | None]:
    """The media this project actually cut, in a stable order.

    Read off the containers rather than off a policy, because the question this
    answers is *what is in the store* — a run configured for four media that
    produced three has three, and the fourth is a finding somewhere else.
    """
    found: set[str | None] = set()
    for prefix in CONTAINER_PREFIXES:
        for node in store.nodes(prefix=prefix):
            found.add(node.scope)
    return sorted(found, key=lambda s: (s is not None, s or ""))


# --------------------------------------------------------------------------- #
# Ordering
# --------------------------------------------------------------------------- #

def _position(node: Node, prefix: str) -> tuple[int | None, str]:
    """This node's place among its siblings, and where that was read from.

    No value is coerced and no position is recovered from identity. Missing or
    malformed authored order remains ``None`` so report/gates can block it.
    """
    field = "number" if prefix in {"scene_", "page_"} else "order" if prefix == "cut_" else canon.DELIVERY_ORDER_FIELD
    declared = node.fields.get(field)
    if isinstance(declared, int) and not isinstance(declared, bool) and declared > 0:
        return (declared, field)
    return (None, BY_CID)


def _order_key(unit: Unit) -> tuple[int, int, str]:
    """Total and stable. A unit with no number sorts after every unit with one,
    in cid order, so it is visible at the end rather than interleaved at zero."""
    if unit.position is None:
        return (1, 0, unit.cid)
    return (0, unit.position, unit.cid)


# --------------------------------------------------------------------------- #
# Attachment
# --------------------------------------------------------------------------- #

_PARENT_FIELDS: dict[str, tuple[str, ...]] = {
    "beat_": ("scene_id",),
    "panel_": ("page_id",),
    "evt_": ("beat_id",),
    "frame_": ("evt_id",),
}
_CHILD_FIELDS: dict[str, tuple[str, ...]] = {
    "beat_": ("events",),
}


def _field_pointers(node: Node, names: tuple[str, ...]) -> list[tuple[str, str]]:
    """Exact ids in declared structural pointer fields, in authored list order."""
    found: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for name in names:
        value = node.fields.get(name)
        values = value if isinstance(value, (list, tuple)) else (value,)
        for cid in values:
            if not isinstance(cid, str) or cid == node.cid or (name, cid) in seen:
                continue
            seen.add((name, cid))
            found.append((name, cid))
    return found


def _claims(units: dict[str, "Unit"]) -> dict[str, list[tuple[str, str]]]:
    """`child_cid -> (parent_cid, field)` for every child one of these units lists.

    The other direction of the same join, and it is not redundant: `beat_agent`
    writes `events[]` on the beat naming ids it never minted nodes for, and where
    the node *does* exist that list is a pointer the agent made. A child the
    parent claims is placed by the claim.

    Every claim is retained. The caller attaches only a uniquely claimed child;
    conflicting parents remain an unresolved authored contradiction.
    """
    claimed: dict[str, list[tuple[str, str]]] = {}
    for parent in units.values():
        for name, cid in _field_pointers(parent.node, _CHILD_FIELDS.get(parent.prefix, ())):
            claimed.setdefault(cid, []).append((parent.cid, name))
    return claimed


def _attach(
    node: Node,
    tiers: list[dict[str, "Unit"]],
    belongs_to: dict[str, list[str]],
) -> tuple[str | None, str, tuple[str, ...]]:
    """The parent this node named, how it named it, and every parent-shaped id it named.

    `tiers` is deepest-first. A frame that names both its event and its scene
    goes under the event, because the event is what it is a picture of and the
    scene is where the event sits — most specific first, always.

    Only exact structural fields and authored ``belongs_to`` edges participate;
    ids in prose and owner-shaped cid segments do not.

    A parent that claims the child is the fourth reading and it lives in the
    caller, because it is read off the parents rather than off this node.
    """
    named: list[str] = []
    prefix = canon.namespace_for(node.cid)
    names = () if prefix is None else _PARENT_FIELDS.get(prefix.prefix, ())
    pointers = _field_pointers(node, names)
    declared = [(cid, f"field:{name}") for name, cid in pointers]
    declared.extend((target, "edge:belongs_to") for target in belongs_to.get(node.cid, ()))
    named = list(dict.fromkeys(cid for cid, _how in declared))
    if len(named) != 1:
        return (None, "", tuple(named))
    target = named[0]
    for candidates in tiers:
        if target in candidates:
            how = next(how for cid, how in declared if cid == target)
            return (target, how, tuple(named))
    return (None, "", tuple(named))


def _belongs_to_index(store: Store) -> dict[str, list[str]]:
    """`from_cid -> [to_cid]` for every `belongs_to` edge, read in one pass.

    One query rather than one per node. A five-hundred-frame medium walked
    per-node issued five hundred statements to answer a question the table
    answers once.
    """
    found: dict[str, list[str]] = {}
    for edge in store.edges():
        if edge.type == "belongs_to":
            found.setdefault(edge.from_cid, []).append(edge.to_cid)
    return found


# --------------------------------------------------------------------------- #
# The spine
# --------------------------------------------------------------------------- #

def spine(store: Store, *, scope: str | None = None, index: NodeIndex | None = None) -> Spine:
    """The piece in delivery order, as a tree, with everything unattached named.

    `scope` reads one medium plus the scope-independent nodes, which is the
    reading `query.registry` already applies. Left unset, every medium's
    containers come back in one list — right for a single-medium project and
    four cuts interleaved for a project that holds four, so a caller that means
    one medium says so. `scopes_with_containers` lists them.
    """
    idx = index if index is not None else NodeIndex(store, scope=scope)
    belongs_to = _belongs_to_index(store)
    # Which media hold each handle, project-wide. Read once, and only ever used
    # to make an unattached node's sentence say *the other cut declares this*
    # rather than *nobody does*. Nothing is resolved across a scope boundary.
    elsewhere: dict[str, tuple[str | None, ...]] = {}
    for node in store.nodes():
        if not in_scope(node, scope):
            elsewhere.setdefault(node.cid, ())
            elsewhere[node.cid] = (*elsewhere[node.cid], node.scope)

    containers: list[Unit] = []
    for prefix in CONTAINER_PREFIXES:
        for node in idx.by_prefix(prefix):
            position, ordered_by = _position(node, prefix)
            containers.append(Unit(node.cid, node, prefix, position, ordered_by, ""))
    containers.sort(key=_order_key)

    placed_tiers: list[dict[str, Unit]] = [{unit.cid: unit for unit in containers}]
    by_parent: dict[str, list[Unit]] = {}
    unattached: list[Unattached] = []
    levels: list[str] = [unit.prefix for unit in containers]

    def place(prefix: str, tiers: list[dict[str, Unit]]) -> dict[str, Unit]:
        """Every node in one namespace, hung off the deepest parent it named."""
        claims = [_claims(tier) for tier in tiers]
        landed: dict[str, Unit] = {}
        for node in idx.by_prefix(prefix):
            parent, how, named = _attach(node, tiers, belongs_to)
            if parent is None and not named:
                matching_claims = [claim for claimed in claims for claim in claimed.get(node.cid, ())]
                unique_claims = list(dict.fromkeys(matching_claims))
                if len({cid for cid, _field in unique_claims}) == 1:
                    for parent, field in unique_claims[:1]:
                        how = f"claimed_by:{field}"
                        named = (*named, parent)
                elif unique_claims:
                    named = (*named, *(cid for cid, _field in unique_claims))
            position, ordered_by = _position(node, prefix)
            if parent is None:
                unattached.append(
                    Unattached(node.cid, prefix, node.scope, named, _why(node, named, idx, elsewhere))
                )
                continue
            unit = Unit(node.cid, node, prefix, position, ordered_by, how)
            landed[node.cid] = unit
            by_parent.setdefault(parent, []).append(unit)
        return landed

    # Down the tree one tier at a time, deepest-first at each step so a unit that
    # names two levels lands on the more specific one.
    for tier in tier_prefixes()[1:]:
        arrived: dict[str, Unit] = {}
        for prefix in tier:
            if not idx.by_prefix(prefix):
                continue
            levels.append(prefix)
            arrived.update(place(prefix, list(reversed(placed_tiers))))
        if arrived:
            placed_tiers.append(arrived)

    # Frames last, because they hang off whichever level this medium ended at.
    for prefix in floating_prefixes():
        if not idx.by_prefix(prefix):
            continue
        levels.append(prefix)
        place(prefix, list(reversed(placed_tiers)))

    return Spine(
        scope=scope,
        containers=tuple(_hang(unit, by_parent) for unit in containers),
        unattached=tuple(sorted(unattached, key=lambda u: (u.prefix, u.cid))),
        levels=tuple(dict.fromkeys(levels)),
    )


def _hang(unit: Unit, by_parent: dict[str, list[Unit]]) -> Unit:
    """Attach a unit's children, in order, recursively.

    Rebuilt rather than mutated because `Unit` is frozen, and it is frozen for
    the reason everything in this package is: a tree a caller can edit in place
    is a tree that can be renamed downstream of the layer forbidden to rename.
    """
    children = sorted(by_parent.get(unit.cid, ()), key=_order_key)
    return Unit(
        unit.cid,
        unit.node,
        unit.prefix,
        unit.position,
        unit.ordered_by,
        unit.attached_by,
        tuple(_hang(child, by_parent) for child in children),
    )


def _why(
    node: Node,
    named: tuple[str, ...],
    index: NodeIndex,
    elsewhere: dict[str, tuple[str | None, ...]],
) -> str:
    """The sentence saying what this node named and what answered.

    Written out rather than left to the caller because the cases read differently
    and a reader has to be able to tell them apart: no pointer at all, a pointer
    at an id nobody declared anywhere, a pointer at an id **another medium**
    declares, and a pointer at a node that is in this medium and still outside
    the cut.

    The third case is the one worth the extra sentence. On the live run a
    feature-length beat carried `scene_0004`, which is a *short-film* scene: one
    ordinal counter, two cuts, and a wave-5 call that indexed into the wrong one.
    Reporting it as merely undeclared would send somebody looking for a scene
    that exists.
    """
    if not named:
        return (
            f"{node.cid} names no container, no unit, and no owner inside its own id, "
            f"so nothing in this cut holds it. It is in the store and it is in no piece."
        )
    missing = [cid for cid in named if not index.declares(cid)]
    crossed = [cid for cid in missing if elsewhere.get(cid)]
    if crossed:
        where = sorted({s or "no medium" for cid in crossed for s in elsewhere[cid]})
        return (
            f"{node.cid} names {', '.join(crossed)}, which this medium does not declare and "
            f"{', '.join(where)} does. One ordinal counter is shared across the cuts in a "
            f"project, so a container id is only unambiguous beside its scope. Nothing was "
            f"re-pointed; the field stands as written."
        )
    if missing:
        return (
            f"{node.cid} names {', '.join(missing)}, which no node in this project declares. "
            f"The pointer stands exactly as written and nothing was substituted for it."
        )
    return (
        f"{node.cid} names {', '.join(named)}, which is declared and is not placed in this "
        f"cut — so the parent is itself unattached."
    )
