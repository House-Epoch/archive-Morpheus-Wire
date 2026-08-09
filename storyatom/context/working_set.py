"""The ids a slice already names, resolved into the objects behind them.

Segment 9 used to carry one node. `frame_agent`'s role prompt promised it "this
scene, its events in order, and for each one its beat, its `mov_`, its `dlg_` and
`dlgx_` ids"; what arrived was the `scene_` record and its id lists, and the
objects those ids point at sat a hundred and forty thousand characters earlier in
the payload, inside segment 5 and segment 6. The agent could reach them. It had
to retrieve them first, from the far end of its own context, while composing.

This module does the retrieval mechanically and puts the answer where the ask
is. It is a **join, not a selection**. Nothing here ranks, scores, trims to fit,
pads, or decides what is relevant: it starts from the ids the slice carries and
follows two relations the canon already states.

**Forward — an id names a node.** A `scene_` names its `chr_` events, its
`loc_`, its `dlg_` lines. Read exactly the way `query.dangling` reads a pointer,
because canon §3 has agents writing ids bare in running text as well as in list
fields, and a join that only looked at `events[]` would miss half of them.

**Reverse — an owned id names its owner.** `Namespace.owner_prefix` is the
whole of this: `beat_` is owned by `scene_`, `evt_` by `beat_`, `mov_` by `chr_`,
`state_` by `cast_`, `subloc_` by `loc_`, `dlgx_` by `chr_`. So *the beats of
this scene*, *the motions these events sample* and *the states of the cast
present* are one relation read backwards, not three special cases. A namespace
whose owner is a property of the run rather than of the table — `frame_`, whose
`owner_prefix` is None — has no reverse hop here, which is correct: wave 7's
frames are rendered by the runner in delivery order and would only be duplicated.

The reverse hop walks that ownership tree **down from the seeds**, and never
from a node the forward hop resolved. The asymmetry is deliberate and it is what
keeps a chunk's working set the chunk's: a `state_` names in prose the `chr_`
that caused it, and following that pointer is right, but treating the event as a
new root and collecting everything hanging off it is a search. It came back with
motions from the far end of the piece.

Three properties keep this from becoming the thing it must not be.

**Bounded by the agent's own load-bearing list.** `AgentSpec.load_bearing` is
Context Assembly §2 transcribed, and until now it was advisory — `assembly.build`
supplies registries by wave and nothing consulted it. It is the filter here, so
the documented subset is the delivered subset and a working set cannot quietly
grow into a second copy of the payload.

**Matched on declared handles, never on a prefix.** `iter_strings` walks dict
keys as well as values, deliberately, so `find_cids` reads the field NAME
`chr_events` on every `mov_` node as a `chr_` id. An ownership test that checked
the prefix alone therefore matched every motion in the piece against every
chunk. A join follows an id that resolves; a field name resolves to nothing.

**Duplication is the point.** Everything rendered here is also in the shared
prefix at segments 3 through 6, byte for byte unchanged. That is what keeps the
cache: segments 1..8 stay identical across a fan-out and the resolved objects
ride at 9, which is per-call by construction. A working set that had been carved
out of the prefix instead would have saved tokens and un-cached the run.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from storyatom import canon
from storyatom.store.db import Node, Store, iter_strings
from storyatom.store.query import registry

__all__ = [
    "MAX_HOPS",
    "WorkingSet",
    "ids_in",
    "resolve",
    "prefixes_for",
]

#: How far the join walks. Three hops is what the deepest promised chain needs
#: and one more than it uses: a `scene_` reaches its `beat_` on hop 1, the
#: `evt_` inside that beat on hop 2, and whatever an event names on hop 3. The
#: cap is here because a closure with no bound is a closure that renders the
#: graph, and the graph is already in the prefix.
MAX_HOPS = 3


@dataclass(frozen=True)
class WorkingSet:
    """What the slice's ids resolved to, and what they did not.

    `unresolved` is not a repair and not a judgment. An id in a load-bearing
    namespace that no node declares is a **protocol fact** — the same fact
    `query.dangling` reports at a gate — and the agent composing against it is
    the one party that cannot find it out any other way. The live run is the
    case: `beat_agent` wrote 291 `evt_` objects nested inside `beat_` nodes and
    never a single `evt_` node, so every event `frame_agent` was told to draw
    resolved to nothing at all, on every one of fourteen calls.
    """

    nodes: list[Node] = field(default_factory=list)
    unresolved: list[str] = field(default_factory=list)


def ids_in(
    node: Any, *, withhold: tuple[str, ...] = (), keys: bool = True
) -> set[str]:
    """Every declared id this node names, in its fields and in its body.

    The same scan `query.dangling` runs, and for the same reason: canon §3 has
    agents writing ids bare in running text as well as in list fields, so a read
    that only looked at the field it expected would miss half of them. A chunk
    that names its events in a summary sentence rather than in `events[]` still
    covers them.

    `withhold` skips named top-level fields, and it exists for the same reason
    the renderer has it: a wave-7 slice shows a frame as wave 6 composed it,
    because the four patch fields are being written right now by sibling calls.
    A join that read them would seed itself from whichever sibling happened to
    have landed, and one chunk's working set would depend on which other chunk
    answered first.

    An **audit field is not read**, on the same rule and for the same reason
    `withhold` exists: the join must see exactly what the agent sees. A
    `grain_check` is arithmetic about a sweep and never reaches a payload, so an
    id inside one is an id the agent composing here cannot see — following it
    would pull a node into the working set for a reason nothing in the prompt
    explains, and reporting it as named-and-not-declared would hand this call a
    diagnostic about a field it was never shown. `query.dangling` reads them,
    because a gate reads everything.

    `keys=False` reads values only. `iter_strings` walks dict keys deliberately
    — an agent that writes `states: {state_ren_dry: …}` has written a pointer —
    but a **field name** that opens with a namespace prefix is read by the same
    rule, and the live store is full of them: `chr_events` on every `mov_`,
    `prop_state` and `cast_age_state` on every nested event, `evt_id` on every
    frame. None of those is an id anyone wrote. For the join it does not matter,
    because a join only follows an id that resolves to a node and none of them
    does. For *reporting* an id as named-and-not-declared it matters entirely,
    which is the one place this is turned off.
    """
    held = set(withhold)
    fields = {
        key: value
        for key, value in node.fields.items()
        if str(key) not in held and not canon.is_audit_field(str(key))
    }
    texts = (
        (text for _, text in iter_strings(fields)) if keys else _values(fields)
    )
    found = {cid for text in texts for _, _, cid in canon.find_cids(text)}
    found.update(cid for _, _, cid in canon.find_cids(node.body or ""))
    return found


def _values(value: Any):
    """Every string inside a decoded JSON value, keys not included.

    `iter_strings` with its key walk switched off. Written here rather than as a
    flag on the store's version because the store's rule is the right one for
    the store: `query.dangling` wants the keys, since a map keyed by cid is a
    pointer. Only the report in this module wants them left out.
    """
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _values(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _values(item)


def prefixes_for(load_bearing: tuple[str, ...], *, exclude: tuple[str, ...] = ()) -> tuple[str, ...]:
    """The namespaces in a load-bearing list, in the order the roster wrote them.

    Entries that are not namespaces are dropped rather than reported: `source`
    and `scope` are named inputs by design — segment 2 is the whole grid and the
    scope is resolved into the role prompt — and neither has nodes to join to.

    Order is the roster's own. Sorting it would make the rendered working set
    disagree with the table the agent's role prompt reads, for no reason a reader
    could see.
    """
    dropped = set(exclude)
    return tuple(
        prefix
        for prefix in load_bearing
        if prefix in canon.NAMESPACES and prefix not in dropped
    )


def resolve(
    store: Store,
    roots: list[Node],
    *,
    prefixes: tuple[str, ...],
    scope: str | None,
    withhold: tuple[str, ...] = (),
    max_hops: int = MAX_HOPS,
) -> WorkingSet:
    """The nodes these roots' ids point at, inside these namespaces.

    `roots` are the nodes already rendered into segment 9 — the chunk, plus at
    wave 7 the chunk's frames. They are seeds and never results: a root is
    already on the page and printing it twice would be the payload arguing with
    itself. They are read through `withhold` for the same reason they are
    rendered through it, so the join sees exactly what the agent sees.

    Ordering is deterministic and it has to be, even though segment 9 is not
    hashed. Two runs of one project assemble the same call or the artifacts on
    disk cannot be diffed, and `registry` is the same order the prefix uses —
    ordinal namespaces by ordinal, named and owned ones by cid, which for an
    owned sequence is delivery order.
    """
    seeds: set[str] = {node.cid for node in roots}
    named: set[str] = set()               # values only — what the report reads
    for node in roots:
        seeds |= ids_in(node, withhold=withhold)
        named |= ids_in(node, withhold=withhold, keys=False)

    wanted = tuple(prefix for prefix in prefixes if prefix in canon.NAMESPACES)
    # The reverse hop reads a whole namespace once per pass, so each one is
    # paired with the namespace it is owned BY up front rather than inside the
    # loop. The pairing is the whole guard: a `mov_` joins because it names a
    # tracked `chr_`, never because it happens to mention a tracked `cast_`.
    # Matching on any tracked id instead pulled every motion in the piece into
    # one scene's working set — all 57 of them — and each one dragged its own
    # events and their lines in behind it, until a scene slice was the manuscript
    # again with extra steps.
    owned = tuple(
        (prefix, canon.NAMESPACES[prefix].owner_prefix)
        for prefix in wanted
        if canon.NAMESPACES[prefix].owner_prefix is not None
    )

    # Every handle the store answers to, including the ones a rename retired.
    # The reverse hop is matched against this rather than against the raw scan,
    # and that is what keeps a field NAME out of the join: `chr_events` is the
    # key on every `mov_` node and `find_cids` reads it as a `chr_` id, so an
    # owner test that only checked the prefix matched all 57 motions in the
    # piece against a scene that has eight. A declared handle cannot do that.
    declared = store.known_handles()

    known: set[str] = set(seeds)          # every id seen, whatever its namespace
    held: dict[str, Node] = {}            # what resolved, keyed by cid
    roots_by_cid = {node.cid for node in roots}
    # The ownership tree, rooted at the seeds and grown only by the reverse hop.
    # A node the FORWARD hop resolved never becomes an owner to walk down from,
    # and that asymmetry is the whole of what keeps the set the chunk's. A
    # `state_` names in prose the `chr_` that caused it; resolving that event is
    # following a pointer the agent wrote, and it is right. Then treating the
    # event as a new root and collecting every motion hanging off it is a search
    # — one scene's wardrobe came back holding 28 motions from the far end of
    # the piece, reached by way of the events that had put people in clothes.
    owners: set[str] = {cid for cid in seeds if cid in declared}

    for _ in range(max(0, max_hops)):
        arrivals: list[Node] = []
        descended: list[Node] = []

        # Forward: a tracked id whose namespace is load-bearing, resolved.
        for cid in sorted(known):
            if cid in held or cid in roots_by_cid:
                continue
            namespace = canon.namespace_for(cid)
            if namespace is None or namespace.prefix not in wanted:
                continue
            node = _resolve(store, cid, scope)
            if node is not None and _in_scope(node, scope):
                arrivals.append(node)

        # Reverse: an owned node names an owner in the tree, so it hangs off it.
        for prefix, owner_prefix in owned:
            for node in registry(store, prefix, scope=scope):
                if node.cid in held or node.cid in roots_by_cid:
                    continue
                if any(
                    cid.startswith(owner_prefix) and cid in owners
                    for cid in ids_in(node)
                ):
                    arrivals.append(node)
                    descended.append(node)

        if not arrivals:
            break
        for node in arrivals:
            held[node.cid] = node
            known.add(node.cid)
            known |= ids_in(node)
            named |= ids_in(node, keys=False)
        owners |= {node.cid for node in descended}

    return WorkingSet(
        nodes=_ordered(store, held, wanted, scope),
        unresolved=_unresolved(named, declared, roots_by_cid, wanted),
    )


def _resolve(store: Store, cid: str, scope: str | None) -> Node | None:
    """This run's node at that handle, asked for by scope rather than filtered after.

    Identity is (project, cid, scope), so a bare lookup of a handle two media
    hold answers from whichever medium the store picked — and `_in_scope` below
    could only ever *drop* that answer, never swap it for this run's node. A
    comic assembling a payload would have lost its own scene and reported
    nothing.

    An unscoped run has no medium to prefer, so it reads whichever declares the
    handle, scope-independent first. `nodes_at` orders that, which is why the
    fallback is a list index rather than `node()`: an unscoped payload is
    ambiguous by construction and stopping the assembly over it would be this
    layer refusing a run the operator asked for.
    """
    if scope is not None:
        return store.node(cid, scope=scope)
    found = store.nodes_at(cid)
    return found[0] if found else None


def _in_scope(node: Node, scope: str | None) -> bool:
    """The same reading `query.registry` applies: this scope plus the shared ones.

    Waves 0-3.5 write `scope=None` and every medium reads them, so an equality
    test alone would hand a comic run an empty cast.
    """
    return scope is None or node.scope is None or node.scope == scope


def _ordered(
    store: Store, held: dict[str, Node], wanted: tuple[str, ...], scope: str | None
) -> list[Node]:
    """Grouped by namespace in the roster's order, nodes in the registry's.

    Re-read from `registry` rather than sorted here, so there is one answer in
    the system to *what order is this namespace in* and a working set can never
    present `frame_scene_0002_0003` before `frame_scene_0002_0001`.
    """
    out: list[Node] = []
    for prefix in wanted:
        for node in registry(store, prefix, scope=scope):
            if node.cid in held:
                out.append(held[node.cid])
    return out


def _unresolved(
    named: set[str], declared: set[str], roots: set[str], wanted: tuple[str, ...]
) -> list[str]:
    """Ids in a load-bearing namespace that no node declares, sorted.

    Read from the values-only scan, and measured against every handle the store
    answers to — the same measure `query.dangling` uses, so a pointer at an id a
    rename retired is not reported. It resolves, which is the whole point of
    `cid_history`.

    Restricted to the namespaces this agent was told it depends on. An id
    outside them dangling is a real finding and it belongs to the gate, which
    scans the whole store for it; naming it here would be handing one agent a
    diagnostic about work that is not its.
    """
    missing = {
        cid
        for cid in named
        if cid not in declared
        and cid not in roots
        and (ns := canon.namespace_for(cid)) is not None
        and ns.prefix in wanted
    }
    return sorted(missing)
