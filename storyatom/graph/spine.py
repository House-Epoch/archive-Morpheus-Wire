"""The piece, in order, as a tree — and everything that did not attach to it.

    scope -> containers (scene_ | page_ | cut_) in delivery order
          -> beats/panels in order
          -> events in order
          -> frames in order, several per event

**Order is read off the id.** An id minted inside a fan-out is owner-scoped and
zero-padded — `frame_scene_0002_0001` — so the text sorts by scene and then by
position, and sorting the text sorts the piece. `delivery_order` is consulted
only where the id cannot answer: it is the agent's own statement of the same
thing, and a sort that preferred it would silently reorder the piece around a
value one call wrote oddly, on a run where the id was always present and always
right. Where the two disagree the id wins here and `report.ordering` says so.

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
from storyatom.graph.resolve import NodeIndex, in_scope, strings_in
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
BY_ID = "id"                          # the ordinal inside the id — the canon's answer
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

def _position(node: Node) -> tuple[int | None, str]:
    """This node's place among its siblings, and where that was read from.

    The id first. Every namespace in the tree is either a zero-padded ordinal or
    an owned sequence ending in a zero-padded position, so `canon.parse` answers
    for a well-formed id and returns None for one that is not — which is the case
    `delivery_order` exists to cover here, not to override.
    """
    parsed = canon.parse(node.cid)
    if parsed is not None and parsed.ordinal is not None:
        return (parsed.ordinal, BY_ID)
    declared = node.fields.get(canon.DELIVERY_ORDER_FIELD)
    if isinstance(declared, bool):
        return (None, BY_CID)
    if isinstance(declared, int):
        return (declared, BY_DELIVERY_ORDER)
    if isinstance(declared, str) and declared.strip().isdigit():
        # Written as text. Read as the number it is; the field keeps its string.
        return (int(declared.strip()), BY_DELIVERY_ORDER)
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

def _owner_from_id(cid: str) -> str | None:
    """The parent named inside the id itself — the strongest answer there is.

    An owned sequence carries its parent whole, so `beat_scene_0004_0005` names
    `scene_0004` structurally and no field has to be trusted for it.
    """
    parsed = canon.parse(cid)
    return None if parsed is None else parsed.owner_cid


def _field_pointers(node: Node) -> list[tuple[str, str]]:
    """`(field, cid)` for every id this node names in a field value, in field order.

    Values only, and never a key. The field NAME is the trap: `scene_id`,
    `page_id` and `evt_id` all read as ids to `find_cids`, and none of them is
    one anybody wrote. Reading keys here would attach every frame in the piece
    to whatever `evt_` happened to be declared at the id `evt_id`.
    """
    found: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for name, value in node.fields.items():
        for text in strings_in(value):
            for _, _, cid in canon.find_cids(text):
                if cid == node.cid or (name, cid) in seen:
                    continue
                seen.add((name, cid))
                found.append((name, cid))
    return found


def _claims(units: dict[str, "Unit"]) -> dict[str, tuple[str, str]]:
    """`child_cid -> (parent_cid, field)` for every child one of these units lists.

    The other direction of the same join, and it is not redundant: `beat_agent`
    writes `events[]` on the beat naming ids it never minted nodes for, and where
    the node *does* exist that list is a pointer the agent made. A child the
    parent claims is placed by the claim.

    First claim wins, in delivery order, so a child two parents both list stays
    where the earlier one put it. That is not a decision about which parent is
    right — `report` names the duplicate — it is a decision to be stable.
    """
    claimed: dict[str, tuple[str, str]] = {}
    for parent in units.values():
        for name, cid in _field_pointers(parent.node):
            claimed.setdefault(cid, (parent.cid, name))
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

    Three readings, in the order they are trusted:

    1. the id's own owner segment, which is structural and cannot drift;
    2. a field on this node naming a placed parent, which is the pointer the
       agent declared;
    3. a `belongs_to` edge the agent wrote.

    A parent that claims the child is the fourth reading and it lives in the
    caller, because it is read off the parents rather than off this node.
    """
    named: list[str] = []
    owner = _owner_from_id(node.cid)
    pointers = _field_pointers(node)
    for candidates in tiers:
        if owner is not None:
            named.append(owner)
            if owner in candidates:
                return (owner, f"{BY_ID}:owner", tuple(dict.fromkeys(named)))
        for name, cid in pointers:
            if cid in candidates:
                named.append(cid)
                return (cid, f"field:{name}", tuple(dict.fromkeys(named)))
        for target in belongs_to.get(node.cid, ()):
            if target in candidates:
                named.append(target)
                return (target, "edge:belongs_to", tuple(dict.fromkeys(named)))
    return (None, "", tuple(dict.fromkeys(named)))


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
            position, ordered_by = _position(node)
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
            if parent is None:
                for claimed in claims:
                    if node.cid in claimed:
                        parent, field = claimed[node.cid]
                        how = f"claimed_by:{field}"
                        named = (*named, parent)
                        break
            position, ordered_by = _position(node)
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
