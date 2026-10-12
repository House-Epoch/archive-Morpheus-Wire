"""Walk from any node to what it touches, in both directions.

This is what makes the store a graph a person can use rather than a table they
query. *Lyra* is a row until you can ask her for her states, her lines, the
frames she appears in and the scenes those sit in, and get four lists back
without knowing that states are owned through a slug, lines through a `speaker`
field, frames through `subjects` and scenes through a `cast_present` list on a
node three levels up.

**Both directions, always.** An agent writes its edges from the node it is
minting to the node it read, so every edge in the store points backwards in time.
Reading only outward from a node therefore answers *what did this read* and never
*what read this*, and the second question is the one a person actually asks about
a character. `Neighbourhood` carries both and marks which is which.

**Ownership is resolved, not left to the reader.** `state_lyra_party_dance` is
owned by `cast_lyra` and says so in its own id; `evt_beat_scene_0004_0005_0001`
carries its whole ancestry in its. Those are relations the canon states
structurally, so they are resolved here whether or not anybody ever wrote an
edge for them.

**It works before the derive pass has run, and it does not double-count after.**
Declared pointers are read in memory from `derive.declared_edges`, unioned with
the rows already in the table on `(from, to, type)`. So a fresh store navigates
exactly as a derived one does, and a derived one shows every link once. `Link`
carries `derived` so a caller can tell an agent's assertion from an index of it.

**Nothing here ranks or trims.** Every link is returned. A caller that wants the
important ones has to decide what important means, and this layer may not.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from storyatom import canon
from storyatom.graph.derive import DERIVED, Declared, declared_edges
from storyatom.graph.resolve import NodeIndex
from storyatom.store.db import Node, Store
from storyatom.store.query import registry

__all__ = [
    "IN",
    "OUT",
    "Link",
    "Neighbourhood",
    "Step",
    "active_progression",
    "around",
    "grouped",
    "walk",
]

OUT = "out"   # this node points at the other one
IN = "in"     # the other one points at this


@dataclass(frozen=True)
class Link:
    """One relation, seen from one end."""

    cid: str                 # the node at the far end
    type: str                # the edge type
    direction: str           # OUT | IN
    authored_by: str         # the agent that wrote it, or `derive:<field>`
    evidence: str = ""
    #: Some medium in this project declares the far end. False is a dangling
    #: pointer — the same fact `query.dangling` reports.
    resolves: bool = True
    #: **This** medium declares the far end. False with `resolves` True is a link
    #: across a scope boundary, which is a real link and not this cut's business.
    in_scope: bool = True

    @property
    def derived(self) -> bool:
        """Written by the derive pass rather than asserted by an agent."""
        return self.authored_by.startswith(DERIVED + ":")

    @property
    def field(self) -> str:
        """The field a derived link was read from, or `""`."""
        return self.authored_by[len(DERIVED) + 1:] if self.derived else ""

    @property
    def prefix(self) -> str:
        namespace = canon.namespace_for(self.cid)
        return "" if namespace is None else namespace.prefix


@dataclass(frozen=True)
class Neighbourhood:
    """Everything one node touches, both ways, with ownership resolved."""

    cid: str
    node: Node | None
    scope: str | None
    out: tuple[Link, ...] = ()
    in_: tuple[Link, ...] = ()
    #: The node this one is owned by, read off its own id. `state_lyra_dry` ->
    #: `cast_lyra`; `evt_beat_scene_0004_0005_0001` -> `beat_scene_0004_0005`.
    owner: str | None = None
    #: Every node owned by this one, read off theirs. The reverse of `owner`,
    #: which is how a cast member reaches her states without an edge existing.
    owns: tuple[str, ...] = ()

    @property
    def links(self) -> tuple[Link, ...]:
        return (*self.out, *self.in_)

    def of(self, *prefixes: str) -> tuple[Link, ...]:
        """Every link whose far end is in one of these namespaces."""
        wanted = set(prefixes)
        return tuple(link for link in self.links if link.prefix in wanted)


@dataclass(frozen=True)
class Step:
    """One node reached by a walk, with how far away it is and how it was reached."""

    cid: str
    hops: int
    via: tuple[str, ...]     # the cids walked through, this node last
    type: str                # the edge type of the last hop
    direction: str


class _Graph:
    """Every link in one medium, indexed both ways, built once.

    Held as a class rather than two dicts because a walk needs both directions
    of the same union and rebuilding it per hop is what turns a two-hop question
    into a full table scan per node.
    """

    def __init__(
        self,
        store: Store,
        *,
        scope: str | None = None,
        index: NodeIndex | None = None,
        include_derived: bool = True,
        declared: Sequence[Declared] | None = None,
    ) -> None:
        self.index = index if index is not None else NodeIndex(store, scope=scope)
        self.scope = scope
        self.out: dict[str, list[Link]] = {}
        self.in_: dict[str, list[Link]] = {}
        seen: set[tuple[str, str, str]] = set()

        for edge in store.edges():
            key = (edge.from_cid, edge.to_cid, edge.type)
            if key in seen:
                continue
            seen.add(key)
            self._add(edge.from_cid, edge.to_cid, edge.type, edge.authored_by, edge.evidence)

        if include_derived:
            reading = (
                list(declared)
                if declared is not None
                else declared_edges(store, scope=scope, index=self.index)
            )
            for item in reading:
                if item.key in seen:
                    continue
                seen.add(item.key)
                self._add(
                    item.from_cid, item.to_cid, item.type, item.authored_by, item.evidence
                )

        # Ownership, read off the ids. Structural, so it holds whether or not an
        # edge was ever written for it.
        self.owner: dict[str, str] = {}
        self.owned: dict[str, list[str]] = {}
        for node in self.index:
            parsed = canon.parse(node.cid)
            if parsed is None or parsed.owner_cid is None:
                continue
            self.owner[node.cid] = parsed.owner_cid
            self.owned.setdefault(parsed.owner_cid, []).append(node.cid)

    def _add(self, from_cid: str, to_cid: str, type: str, authored_by: str, evidence: str) -> None:
        self.out.setdefault(from_cid, []).append(
            Link(to_cid, type, OUT, authored_by, evidence,
                 self.index.known(to_cid), self.index.declares(to_cid))
        )
        self.in_.setdefault(to_cid, []).append(
            Link(from_cid, type, IN, authored_by, evidence,
                 self.index.known(from_cid), self.index.declares(from_cid))
        )


def active_progression(
    store: Store,
    cid: str,
    *,
    cast_ids: Sequence[str] = (),
    scope: str | None = None,
) -> list[tuple[Node, dict]]:
    """The arc phases live at one event, as `(arc node, bullet)` pairs.

    The other direction of the relation `arc_.progression` declares, and it has
    to be computed rather than looked up. Every other pointer in the table
    resolves to a node, so `around` finds it from either end once the derive pass
    has indexed it. A **range** does not: the two edges materialised for a phase
    name its first and last event, and the thirty between them are inside the
    phase without any edge saying so. Asking *who was this person here* at one of
    those thirty is a containment test, and this is where it lives.

    `cast_ids` narrows to the people the caller is actually composing — a frame
    holds four subjects out of a cast of eleven, and the other seven have arcs
    running through this event that are nothing to do with the picture. Left
    empty, every arc live at the event comes back.

    Ordering is the registry's, then the bullet's own order inside its arc, so
    two runs of one project produce the same list and a payload can be diffed.

    Nothing here reads, ranks or summarises the prose. It returns the bullets
    whose declared range contains this event, whole and unedited — what a phase
    *means* for the picture is the composing agent's reading, and a helper that
    picked the most relevant one would be making that call in the wrong place.
    """
    wanted = set(cast_ids)
    out: list[tuple[Node, dict]] = []
    for arc in registry(store, "arc_", scope=scope):
        if wanted and not (_arc_cast(arc) & wanted):
            continue
        phases = arc.fields.get("progression")
        for bullet in phases if isinstance(phases, list) else ():
            if not isinstance(bullet, dict):
                continue
            first, last = bullet.get("from_chr"), bullet.get("to_chr")
            if not (isinstance(first, str) and isinstance(last, str)):
                continue
            if canon.in_ordinal_span(cid, first, last):
                out.append((arc, bullet))
    return out


def _arc_cast(arc: Node) -> set[str]:
    """Whose arc this is, read from `cast_id` and from the id's own slug.

    Both, because the two can be the only one present. `cast_id` is the declared
    field and is what a reader should use; the slug is copied verbatim from the
    cast slug by canon rule, so `arc_ren` is `cast_ren` even on a node whose
    `cast_id` an agent left off.
    """
    found: set[str] = set()
    declared = arc.fields.get("cast_id")
    if isinstance(declared, str) and declared:
        found.add(declared)
    slug = arc.cid[len("arc_"):]
    if slug:
        found.add(f"cast_{slug}")
    return found


def around(
    store: Store,
    cid: str,
    *,
    scope: str | None = None,
    index: NodeIndex | None = None,
    include_derived: bool = True,
    graph: "_Graph | None" = None,
) -> Neighbourhood:
    """Everything this node touches, both ways, with its owner and what it owns.

    A cid nothing declares is not an error here. The neighbourhood comes back
    with `node=None` and whatever points at it, because an id an agent wrote that
    nobody minted is a real thing in the store and the edges at it are how a
    person finds out what was expecting it.
    """
    built = graph if graph is not None else _Graph(
        store, scope=scope, index=index, include_derived=include_derived
    )
    resolved = built.index.node(cid)
    handle = cid if resolved is None else resolved.cid
    handles = [cid] if resolved is None else [resolved.cid, *resolved.cid_history]

    out: list[Link] = []
    in_: list[Link] = []
    seen_out: set[tuple[str, str]] = set()
    seen_in: set[tuple[str, str]] = set()
    for name in dict.fromkeys(handles):
        for link in built.out.get(name, ()):
            if (link.cid, link.type) not in seen_out:
                seen_out.add((link.cid, link.type))
                out.append(link)
        for link in built.in_.get(name, ()):
            if (link.cid, link.type) not in seen_in:
                seen_in.add((link.cid, link.type))
                in_.append(link)

    return Neighbourhood(
        cid=handle,
        node=resolved,
        scope=None if resolved is None else resolved.scope,
        out=tuple(sorted(out, key=lambda l: (l.type, l.cid))),
        in_=tuple(sorted(in_, key=lambda l: (l.type, l.cid))),
        owner=built.owner.get(handle),
        owns=tuple(sorted(built.owned.get(handle, ()))),
    )


def grouped(
    store: Store,
    cid: str,
    *,
    scope: str | None = None,
    index: NodeIndex | None = None,
    include_derived: bool = True,
    declared_only: bool | None = None,
    graph: "_Graph | None" = None,
) -> dict[str, tuple[str, ...]]:
    """What this node touches, one entry per namespace, cids in registry order.

    The shape a person reads. Asked of `cast_lyra` it comes back holding her
    `state_`s, her `dlg_` and `dlgx_` lines, the `frame_`s she appears in, the
    `scene_`s and `beat_`s that list her, the `rel_`s she is an end of and the
    `arc_` written for her — because every one of those is a pointer somebody
    declared, and none of them needed a search.

    Ownership is folded in, so a cast member reaches her states whether or not a
    `states_agent` edge was ever written.

    `declared_only` restricts the far ends to nodes this medium declares, and
    defaults to on exactly when a scope was named. **The edges table carries no
    scope and this does not filter it** — `around` returns every link either way,
    and `Link.in_scope` says which side of the line each one is on. The filter is
    here, in the reading, because one project holds every medium and Lyra
    genuinely appears in the comic's pages and the feature's scenes: a reader who
    asked for the feature is asking which of the two, and answering with both is
    the interleaving `package.scoped` exists to prevent.
    """
    confine = (scope is not None) if declared_only is None else declared_only
    near = around(
        store, cid, scope=scope, index=index, include_derived=include_derived, graph=graph
    )
    found: dict[str, set[str]] = {}
    for link in near.links:
        if confine and not link.in_scope:
            continue
        if link.prefix:
            found.setdefault(link.prefix, set()).add(link.cid)
    for owned in near.owns:
        namespace = canon.namespace_for(owned)
        if namespace is not None:
            found.setdefault(namespace.prefix, set()).add(owned)
    if near.owner is not None:
        namespace = canon.namespace_for(near.owner)
        if namespace is not None:
            found.setdefault(namespace.prefix, set()).add(near.owner)
    return {prefix: tuple(sorted(cids)) for prefix, cids in sorted(found.items())}


def walk(
    store: Store,
    cid: str,
    *,
    hops: int = 2,
    scope: str | None = None,
    index: NodeIndex | None = None,
    include_derived: bool = True,
    through: Sequence[str] = (),
    declared_only: bool | None = None,
    graph: "_Graph | None" = None,
) -> list[Step]:
    """Breadth-first from one node, both directions, out to `hops`.

    *The scenes the frames she appears in sit in* is this at two hops. `through`
    restricts the walk to named edge types, which is a filter on the relation and
    never on the content: a caller that says `through=("appears_in",)` has asked
    a narrower question, not a better one. `declared_only` is the same medium
    filter `grouped` applies, on the same default.

    The nearest reading wins, as in `blast_radius`: a node reached at one hop is
    not reported again at two. The starting node is not a step — it is where you
    are.
    """
    built = graph if graph is not None else _Graph(
        store, scope=scope, index=index, include_derived=include_derived
    )
    confine = (scope is not None) if declared_only is None else declared_only
    wanted = set(through)
    origin = built.index.node(cid)
    start = cid if origin is None else origin.cid

    reached: dict[str, Step] = {}
    frontier: list[tuple[str, tuple[str, ...]]] = [(start, (start,))]

    for hop in range(1, max(0, hops) + 1):
        arrivals: dict[str, Step] = {}
        for here, path in frontier:
            for link in (*built.out.get(here, ()), *built.in_.get(here, ())):
                if wanted and link.type not in wanted:
                    continue
                if confine and not link.in_scope:
                    continue
                if link.cid == start or link.cid in reached or link.cid in arrivals:
                    continue
                arrivals[link.cid] = Step(
                    link.cid, hop, (*path, link.cid), link.type, link.direction
                )
        if not arrivals:
            break
        reached.update(arrivals)
        frontier = [(step.cid, step.via) for step in arrivals.values()]

    return sorted(reached.values(), key=lambda s: (s.hops, s.cid))
