"""The questions worth asking the store, and none of them scores anything.

`registry` is the payload query: one namespace, complete, in an order that does
not move between two calls in the same wave. The wave's prefix is hashed, so an
unstable sort here is a cache miss on every call in a fan-out.

`dangling` is the highest-value query in the file. It finds every pointer with no
declared target — and most of them are not edges. Agents write ids **bare in
running text**, per canon §3, which is where a `cast_` that nobody declared
actually shows up: inside a chrono bullet, inside a frame's description. So the
scan reads node bodies and every string in their fields with `canon.find_cids`,
and the wave-1/wave-2 omissions that used to be permanent and invisible surface
as rows in a gate.

`orphan_parents` is the one pointer `dangling` cannot see, and it sits here for
that reason. An owned id names its parent **inside itself** — `subloc_harbour_office`
says `loc_harbour` — so a sub-location minted with its owner segment missing,
`subloc_sunroot_shelf`, points at a `loc_sunroot` that appears in no edge, no
field and no body. There is nothing for `dangling` to scan and nothing for
`canon.validate` to object to: the string is well-formed, and no string can know
that "sunroot" is not a place. Only the graph knows, which is why the question is
put to the store rather than to the harness — the harness reads artifacts and is
not a gate, and a claimed parent that is absent is a protocol fact the gate
should carry beside the dangling pointers it already carries. It reports and
renames nothing.

`unclaimed_rows` is the coverage check, arrived at by reading extents rather than
counting them. Nobody asserts that chrono emitted enough events; the source rows
that no extent-emitting node claims are simply listed.

`blast_radius` is the only classifier here, and it classifies a *report*, never
content. Its worked example is the design's own: make Ren late thirties, and her
states are possibly wrong, the frames citing those states are stale, her arc is
possibly wrong, and two relations are unaffected.

Edge direction. Every agent writes its edges from the node it is minting to the
node it read — `frame_scene_0012_0003 cites state_ren_oilskin`, `state_ren_oilskin
belongs_to cast_ren`. So the dependents of a node are the edges pointing **at**
it, and that is the direction both `blast_radius` and `mark_stale` walk.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from storyatom import canon
from storyatom.intake.span import Span, find_spans
from storyatom.store.db import ANY_SCOPE, Node, Scope, Store, iter_strings

if TYPE_CHECKING:  # the run's configuration, never a dependency of a query
    from storyatom.policy import RunPolicy

__all__ = [
    "EXTENT_PREFIXES",
    "POSSIBLY_WRONG",
    "STALE",
    "UNAFFECTED",
    "VERDICT_BY_EDGE",
    "Dangling",
    "Impact",
    "OrphanParent",
    "blast_radius",
    "dangling",
    "gated_namespace_rows",
    "gated_namespaces",
    "orphan_parents",
    "owner_slugs",
    "registry",
    "unclaimed_rows",
    "dialogue_claimed_ids",
    "unclaimed_dialogue_ids",
    "chr_ids_in_applies",
    "states_for_chr",
    "state_applies_overlaps",
    "arc_progression_bounds",
    "choreography_problems",
    "arcs_missing_progression",
    "states_missing_applies",
]

STALE = "stale"
POSSIBLY_WRONG = "possibly_wrong"
UNAFFECTED = "unaffected"

# Context Assembly §7 splits every coordinate into two kinds. An **extent** says
# the thing is here — dialogue, chrono, staging — and the range *is* the item.
# **Evidence** says I read this from here — cultures, lore, themes, relations —
# and the range is what a claim rests on. Only extents can claim source, so only
# these namespaces are read for coverage. A theme resting on r0412 does not make
# r0412 covered.
EXTENT_PREFIXES: tuple[str, ...] = ("dlg_", "chr_", "mov_")

# What a change to a node does to the things pointing at it. The keys are the
# edge vocabulary the contract names; anything outside it lands on the default,
# which is `possibly_wrong` because "we do not know" reads as "look at this",
# never as "fine".
VERDICT_BY_EDGE: dict[str, str] = {
    # The dependent reproduced something from the node. Whatever it copied is now
    # a copy of an older version, which is what stale means.
    "cites": STALE,
    "depicts": STALE,
    "delivers": STALE,
    # Authored *for* the node as it was. Still true, possibly no longer right.
    "belongs_to": POSSIBLY_WRONG,
    "owns": POSSIBLY_WRONG,
    # Presence does not depend on the node's fields. Ren is in the scene whatever
    # her age, and a relation between two people survives one of them ageing.
    "participates_in": UNAFFECTED,
    "appears_in": UNAFFECTED,
}
DEFAULT_VERDICT = POSSIBLY_WRONG

_RANK = {UNAFFECTED: 0, POSSIBLY_WRONG: 1, STALE: 2}


@dataclass(frozen=True)
class Dangling:
    """A pointer with nothing at the other end."""

    cid: str          # the id no node declares
    source_cid: str   # the node the pointer was written on
    where: str        # "edge_to" | "edge_from" | "field" | "body"
    detail: str       # the edge type, or the dotted path to the field


@dataclass(frozen=True)
class OrphanParent:
    """An owned id whose parent, spelled inside the id, no node declares."""

    cid: str          # the owned id, exactly as the agent wrote it
    owner_cid: str    # the parent it claims, read back out of the id
    authored_by: str  # who minted it, so the report has somebody to name


@dataclass(frozen=True)
class Impact:
    cid: str
    hops: int
    edge_type: str
    verdict: str      # "stale" | "possibly_wrong" | "unaffected"


def registry(store: Store, prefix: str, *, scope: str | None = None) -> list[Node]:
    """Every current node in one namespace, in Store inspection order.

    This is an inventory query, not a story-order query. It neither parses
    identity nor treats cid/ordinal order as delivery order. Consumers that
    require narrative, page, frame, or clip order must read the agent-authored
    order field and fail closed when that field is missing or ambiguous.

    Story-time walks over `chr_` must use
    `storyatom.graph.chrono.ordered_chrono_events`, never this listing.

    `scope` includes the scope-independent nodes. Waves 0–3.5 write `scope=None`
    and a comic run reads all of them; a filter on equality alone would hand
    `page_agent` an empty cast.
    """
    nodes = store.nodes(prefix=prefix)
    if scope is not None:
        nodes = [n for n in nodes if n.scope is None or n.scope == scope]
    return nodes


# Field names that open with a namespace prefix (`evt_id`, `cast_identity`,
# `beat_agent`, `chr_events`) are schema labels, not pointers. `find_cids`
# still reads them as ids if they are walked as dict keys. Values and maps
# keyed by a real instance cid (`state_ren_dry`, `cast_jones_implied`) stay.
_SCHEMA_CID_BODIES = frozenset({
    "id", "ids", "identity", "agent", "events", "state", "states",
    "reference", "age_state", "trigger",
})


def _is_instance_cid_key(key: str) -> bool:
    hits = canon.find_cids(key)
    if len(hits) != 1:
        return False
    start, end, cid = hits[0]
    if start != 0 or end != len(key):
        return False
    ns = canon.namespace_for(cid)
    if ns is None:
        return False
    return cid[len(ns.prefix):] not in _SCHEMA_CID_BODIES


def _pointer_strings(value: Any, path: str = "") -> Iterable[tuple[str, str]]:
    """String values, plus dict keys that are themselves instance cids."""
    if isinstance(value, str):
        yield (path, value)
    elif isinstance(value, dict):
        for key, item in value.items():
            here = f"{path}.{key}" if path else str(key)
            if isinstance(key, str) and _is_instance_cid_key(key):
                yield (here, key)
            yield from _pointer_strings(item, here)
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            yield from _pointer_strings(item, f"{path}[{index}]")


def dangling(store: Store) -> list[Dangling]:
    """Every edge and every inline id pointing at a cid no node declares.

    Reports; never repairs. The permanent wave-1/wave-2 omissions live here — a
    `cast_` in a chrono bullet that `cast_agent` never declared is a person who
    will otherwise be missing from the finished piece with nothing to say so.

    Measured against `known_handles`, so a pointer at an id a rename retired is
    not reported: it resolves, which is the whole point of `cid_history`.
    """
    known = store.known_handles()
    found: list[Dangling] = []

    for edge in store.edges():
        if edge.to_cid not in known:
            found.append(Dangling(edge.to_cid, edge.from_cid, "edge_to", edge.type))
        if edge.from_cid not in known:
            found.append(Dangling(edge.from_cid, edge.to_cid, "edge_from", edge.type))

    for node in store.nodes():
        seen: set[tuple[str, str, str]] = set()
        for path, text in _pointer_strings(node.fields):
            for _, _, cid in canon.find_cids(text):
                if cid in known:
                    continue
                key = ("field", path, cid)
                if key in seen:
                    continue
                seen.add(key)
                found.append(Dangling(cid, node.cid, "field", path))
        for _, _, cid in canon.find_cids(node.body):
            if cid in known:
                continue
            key = ("body", "", cid)
            if key in seen:
                continue
            seen.add(key)
            found.append(Dangling(cid, node.cid, "body", ""))
    return found


def owner_slugs(store: Store) -> dict[str, frozenset[str]]:
    """`{owner prefix: the slugs declared under it}` — where an owned id splits.

    The registry that turns a guess into a reading. Without it `canon.parse`
    splits an owned name at its first underscore, so `state_ren_smith_oilskin`
    is owner `ren` and `subloc_high_forest_sunroot_shelf` is owner `high` — and
    a caller checking those against the graph reports two thirds of a healthy
    run as broken. The store holds every parent that was actually declared, so
    the split is read off the graph rather than assumed from punctuation.

    Every handle, not every current cid: a parent that has been renamed still
    answers to what it was called, and a child minted before the rename is not
    an orphan.
    """
    found: dict[str, set[str]] = {}
    for node in store.nodes():
        for handle in node.handles:
            namespace = canon.namespace_for(handle)
            if namespace is None:
                continue
            slug = handle[len(namespace.prefix):]
            if slug:
                found.setdefault(namespace.prefix, set()).add(slug)
    return {prefix: frozenset(slugs) for prefix, slugs in found.items()}


def orphan_parents(store: Store) -> list[OrphanParent]:
    """Every owned id that names a parent no node declares.

    **The pointer `dangling` cannot see.** An owned id carries its parent in its
    own string, so an id minted without its owner segment points at something
    that appears nowhere else — `subloc_sunroot_shelf` claims a `loc_sunroot`
    that is in no edge, no field and no body, and the live run that produced
    this query minted ten sub-locations that way. `canon.validate` passes every
    one of them, and it is right to: the string is well-formed and no string can
    know that "sunroot" is not a place. Only the graph knows.

    **A protocol fact, not a judgment.** The id claims a parent; the parent is
    absent. Nothing here renames the child, invents the parent, re-points an
    edge or drops a row. It is the same kind of statement `dangling` makes,
    about the one pointer that is written inside an identity rather than beside
    it.

    Measured against `known_handles`, so a child pointing at the name a parent
    used to have resolves, exactly as a dangling check does.

    Silent about two things on purpose. An id `canon.parse` cannot read is
    malformed, and `validate` already says so — claiming a parent for it here
    would be a second, worse opinion about a broken string. And an owned
    namespace whose parent's namespace is a property of the run rather than of
    the table still reports, because an owned sequence spells its parent whole:
    `frame_scene_0002_0001` names `scene_0002` and either that scene is in the
    graph or it is not.
    """
    known = store.known_handles()
    slugs = owner_slugs(store)
    found: list[OrphanParent] = []
    for node in store.nodes():
        namespace = canon.namespace_for(node.cid)
        if namespace is None or namespace.form != canon.OWNED:
            continue
        parsed = canon.parse(
            node.cid, owner_slugs=slugs.get(namespace.owner_prefix or "", ())
        )
        if parsed is None or not parsed.owner_cid:
            continue
        if parsed.owner_cid in known:
            continue
        found.append(
            OrphanParent(
                cid=node.cid,
                owner_cid=parsed.owner_cid,
                authored_by=node.authored_by,
            )
        )
    return sorted(found, key=lambda row: (row.owner_cid, row.cid))


def dialogue_claimed_ids(store: Store) -> set[str]:
    """Every speech id chrono listed on some ``chr_.dialogue[]`` (mode A claims).

    Chrono cites mechanical ``spk_`` tags. A leftover graph that still lists a
    parent ``dlg_`` is treated as claiming every ``spk_`` child of that parent.
    """
    from storyatom.package.speech_tags import speech_tags_for_dialogue

    claimed: set[str] = set()
    for node in store.nodes(prefix="chr_"):
        raw = node.fields.get("dialogue")
        if not isinstance(raw, (list, tuple)):
            continue
        for item in raw:
            cid = ""
            if isinstance(item, str):
                cid = item
            elif isinstance(item, dict):
                raw_cid = item.get("cid") or item.get("dlg_id") or item.get("id")
                if isinstance(raw_cid, str):
                    cid = raw_cid
            if cid.startswith("spk_"):
                claimed.add(cid)
            elif cid.startswith("dlg_"):
                children = speech_tags_for_dialogue(store, cid)
                claimed.update(children or [cid])
    return claimed


def unclaimed_dialogue_ids(store: Store) -> list[str]:
    """``spk_`` tags not listed on any ``chr_.dialogue[]``.

    Mode A only: the consumable delivery unit is the speech tag. Parent ``dlg_``
    rows stay provenance and are not themselves the claim target.
    """
    claimed = dialogue_claimed_ids(store)
    return sorted(
        node.cid for node in store.nodes(prefix="spk_") if node.cid not in claimed
    )


def chr_ids_in_applies(fields: dict) -> list[str]:
    """Chr handles explicitly authored in the structural `applies` list."""
    out: list[str] = []
    raw = fields.get("applies")
    if isinstance(raw, (list, tuple)):
        for item in raw:
            if isinstance(item, str) and item.startswith("chr_"):
                out.append(item)
            elif isinstance(item, dict):
                cid = item.get("cid") or item.get("id")
                if isinstance(cid, str) and cid.startswith("chr_"):
                    out.append(cid)
    # de-dupe preserving order
    seen: set[str] = set()
    unique: list[str] = []
    for cid in out:
        if cid not in seen:
            seen.add(cid)
            unique.append(cid)
    return unique


def states_for_chr(
    store: Store,
    chr_id: str,
    *,
    cast_id: str | None = None,
    kind: str | None = None,
) -> list[Node]:
    """`state_` nodes whose explicit `applies` covers this progress point.

    Lane-aware filter: if the chr_ has a `lane` and the state names a `lane`,
    they must match. Cast filter optional. `kind` filters wardrobe vs condition.
    """
    chr_node = store.node(chr_id)
    chr_lane = ""
    if chr_node is not None:
        lane = chr_node.fields.get("lane")
        if isinstance(lane, str):
            chr_lane = lane

    matches: list[Node] = []
    for node in store.nodes(prefix="state_"):
        fields = node.fields or {}
        if cast_id is not None and fields.get("cast_id") != cast_id:
            continue
        if kind is not None:
            node_kind = fields.get("kind") or "wardrobe"
            if node_kind != kind:
                continue
        applies = chr_ids_in_applies(fields)
        if chr_id not in applies:
            continue
        state_lane = fields.get("lane")
        if (
            chr_lane
            and isinstance(state_lane, str)
            and state_lane
            and state_lane != chr_lane
        ):
            continue
        matches.append(node)
    return sorted(matches, key=lambda n: n.cid)


def states_missing_applies(store: Store) -> list[str]:
    """state_ nodes with no explicitly authored chr_ in `applies`."""
    missing: list[str] = []
    for node in store.nodes(prefix="state_"):
        if not chr_ids_in_applies(node.fields or {}):
            missing.append(node.cid)
    return sorted(missing)


def choreography_problems(store: Store) -> list[tuple[str, str]]:
    """`cho_` entries that break the two invariants the split rests on.

    **A `required` bridge carries no extent.** It is the claim that continuity
    cannot work unless this happened *and the source never mentions it*, so a row
    range on one is a citation to text that does not say the thing. That is worse
    than an absent coordinate, because an absent coordinate is legible as absent
    and a false one is legible as evidence.

    **Nothing in story-space may name a `chr_`.** The index is minted a whole
    wave later, so a `cho_` citing one is either an id that does not exist yet or
    a loop — and the ordering is the entire reason this lens was moved. Reported
    here rather than trusted to the prompt, because the failure it guards against
    is the one the wave number exists to make impossible.

    Returns `(cid, why)` rows. Reported, never repaired: neither the extent nor
    the citation can be corrected without deciding what the agent meant.
    """
    problems: list[tuple[str, str]] = []
    for node in store.nodes(prefix="cho_"):
        fields = node.fields or {}
        if fields.get("attested") in {"required", "authored"} and fields.get("extent") is not None:
            problems.append(
                (node.cid, "a required or authored journey is at no source row and carries an extent")
            )
        for _, text in iter_strings(fields):
            named = {
                cid for _, _, cid in canon.find_cids(text)
                if canon.namespace_for(cid) is canon.NAMESPACES["chr_"]
            }
            for cid in sorted(named):
                problems.append((node.cid, f"names {cid}, which is minted a wave later"))
        if node.body:
            for cid in sorted({
                cid for _, _, cid in canon.find_cids(node.body)
                if canon.namespace_for(cid) is canon.NAMESPACES["chr_"]
            }):
                problems.append((node.cid, f"names {cid}, which is minted a wave later"))
    return problems


def arcs_missing_progression(store: Store) -> list[str]:
    """arc_ nodes carrying no progression phase at all.

    An arc without one is the skeleton without the walk: `from`, `to` and the
    turns say where it moved, and nothing says who the person was for the thirty
    events between two turns. Every agent downstream then composes against a
    start and an end with no way to know which is currently true.

    Reported rather than repaired, like everything else at a gate. There is no
    honest default here — a phase is a reading, and inventing one from the `from`
    field would be this layer writing the arc.
    """
    missing: list[str] = []
    for node in store.nodes(prefix="arc_"):
        phases = (node.fields or {}).get("progression")
        if not isinstance(phases, list) or not any(
            isinstance(item, dict) for item in phases
        ):
            missing.append(node.cid)
    return sorted(missing)


def arc_progression_bounds(store: Store) -> list[tuple[str, int, str]]:
    """Progression bullets whose `chr_` range cannot be read, as (arc, index, why).

    Four ways a range fails, and each one silently narrows or widens the stretch
    the phase covers rather than raising anywhere:

    - a **missing bound** is an interval nobody stated, and reading the absent end
      as *the rest of the piece* would put one person's arc into every chunk after
      them;
    - a **reversed** pair is a malformed claim, not an empty range;
    - a bound that is **not a `chr_`** is pointing at the wrong index entirely;
    - a bound **nothing declares** is the same dangling-pointer fact
      `query.dangling` reports, and the containment test around it answers
      nothing.

    A bullet with no prose is reported too. A bounded range that says nothing is
    a span claiming a stretch of the story and describing nobody in it.
    """
    known = store.known_handles()
    problems: list[tuple[str, int, str]] = []
    for node in store.nodes(prefix="arc_"):
        phases = (node.fields or {}).get("progression")
        for index, item in enumerate(phases if isinstance(phases, list) else ()):
            if not isinstance(item, dict):
                problems.append((node.cid, index, "phase is not an object"))
                continue
            first, last = item.get("from_chr"), item.get("to_chr")
            for name, end in (("from_chr", first), ("to_chr", last)):
                if not isinstance(end, str) or not end:
                    problems.append((node.cid, index, f"{name} is missing"))
                elif canon.namespace_for(end) is not canon.NAMESPACES["chr_"]:
                    problems.append((node.cid, index, f"{name} {end} is not a chr_"))
                elif end not in known:
                    problems.append((node.cid, index, f"{name} {end} is not declared"))
            if (
                isinstance(first, str) and isinstance(last, str)
                and first and last and first > last
            ):
                problems.append((node.cid, index, f"range {first}..{last} runs backwards"))
            text = item.get("text")
            if not isinstance(text, str) or not text.strip():
                problems.append((node.cid, index, "phase carries no prose"))
    return problems


def state_applies_overlaps(store: Store) -> list[tuple[str, str, str, str]]:
    """Pairs of states that both claim the same chr_ for the same person/layer.

    Returns (cast_id, kind, chr_id, "state_a|state_b") rows for gate reporting.
    Wardrobe bases compete with wardrobe; each condition kind competes with itself.
    """
    # index: (cast_id, layer_key, chr_id) -> [state_cid]
    from collections import defaultdict

    buckets: dict[tuple[str, str, str], list[str]] = defaultdict(list)
    for node in store.nodes(prefix="state_"):
        fields = node.fields or {}
        cast_id = fields.get("cast_id")
        if not isinstance(cast_id, str) or not cast_id:
            continue
        kind = fields.get("kind") or "wardrobe"
        if kind == "condition":
            # condition layer key includes name so soaked ≠ cut
            name = fields.get("name") or "condition"
            layer = f"condition:{name}"
        else:
            layer = "wardrobe"
        for chr_id in chr_ids_in_applies(fields):
            buckets[(cast_id, layer, chr_id)].append(node.cid)

    rows: list[tuple[str, str, str, str]] = []
    for (cast_id, layer, chr_id), cids in sorted(buckets.items()):
        if len(cids) < 2:
            continue
        cids = sorted(set(cids))
        if len(cids) < 2:
            continue
        rows.append((cast_id, layer, chr_id, "|".join(cids)))
    return rows


def unclaimed_rows(
    store: Store,
    total_rows: int,
    *,
    extent_prefixes: Sequence[str] = EXTENT_PREFIXES,
) -> list[tuple[int, int]]:
    """The stretches of source no extent-emitting node claims.

    Every coordinate an extent-emitting node writes is read as a claim on those
    rows — in its fields, in its body, and on its outgoing edges. There is no
    special field name to get right and nothing counts anything: coverage is the
    complement of what was claimed.

    Ranges come back inclusive and in row order. A range written backwards still
    claims the rows between its endpoints; reading it that way is not the same as
    rewriting the span, which stays exactly as the agent wrote it.
    """
    if total_rows <= 0:
        return []
    claimed = bytearray(total_rows + 1)

    for prefix in extent_prefixes:
        for node in store.nodes(prefix=prefix):
            for _, text in iter_strings(node.fields):
                _claim(claimed, find_spans(text), total_rows)
            _claim(claimed, find_spans(node.body), total_rows)
            for edge in store.edges_from(node.cid):
                if edge.span_from is not None and edge.span_to is not None:
                    _claim(claimed, [Span(edge.span_from, None, edge.span_to, None)], total_rows)

    gaps: list[tuple[int, int]] = []
    start: int | None = None
    for row in range(1, total_rows + 1):
        if claimed[row]:
            if start is not None:
                gaps.append((start, row - 1))
                start = None
        elif start is None:
            start = row
    if start is not None:
        gaps.append((start, total_rows))
    return gaps


def _claim(claimed: bytearray, spans: Iterable[Span], total_rows: int) -> None:
    for span in spans:
        lo, hi = sorted((span.r_from, span.r_to))
        for row in range(max(1, lo), min(total_rows, hi) + 1):
            claimed[row] = 1


def gated_namespaces(policy: "RunPolicy") -> tuple[str, ...]:
    """The prefixes this run's freedom tier forbade a call in. Empty above STRICT.

    Derived from `AgentSpec.freedom_gated` rather than spelled `dlgx_` here, so a
    second gated wave is covered the day somebody adds one. Imported inside the
    function because `waves/` imports this module: the roster is dispatch
    information and the store does not depend on it at import time.
    """
    if policy.runs_freedom_gated():
        return ()
    from storyatom.waves.spec import AGENTS

    return tuple(
        prefix
        for spec in AGENTS.values()
        if spec.freedom_gated
        for prefix in spec.namespaces
    )


def gated_namespace_rows(store: Store, policy: "RunPolicy") -> list[Node]:
    """Every current node minted in a namespace this run's freedom tier gated shut.

    A ROW COUNT THAT REPORTS. It never deletes a node, never marks one stale and
    never reads a line — which is what keeps it inside constraint 1 even though at
    first glance it looks like code judging output. Under STRICT the gated wave is
    not called at all: `agents_for("3.2", policy)` returns an empty list, no
    payload is built and no model is asked. So a row in `dlgx_` under STRICT is
    not a line the code disliked; it is proof that a wave which should never have
    run, ran. That is a fact about the machinery, exactly like a `prefix_hash`
    mismatch, and reporting it requires no opinion about the words.

    Above STRICT the list is empty because nothing is gated — not because
    everything passed.

    What to do about a row here is a human's call at the gate. Nothing in the
    mechanical layer touches them.
    """
    found: list[Node] = []
    for prefix in gated_namespaces(policy):
        found.extend(store.nodes(prefix=prefix))
    return sorted(found, key=lambda node: node.cid)


def blast_radius(
    store: Store, cid: str, *, max_hops: int = 4, scope: Scope = ANY_SCOPE
) -> list[Impact]:
    """What a change to this node reaches, classified per hop.

    Breadth-first over the edges pointing at the node, so the nearest reading of
    a dependent is the one reported. Traversal stops at an `unaffected` node:
    nothing behind something a change does not reach is reached through it.

    The node itself is not an impact. It is the thing that changed.

    `scope` says which medium's node changed, and it is only read to resolve the
    origin handle. The walk itself cannot be scoped: `edges` is keyed on cid with
    no scope column, so where two media hold one handle the dependents of both
    come back together. That is the graph as it is stored, reported rather than
    narrowed to whichever half looked likelier.
    """
    origin_node = store.node(cid, scope=scope)
    origin = cid if origin_node is None else origin_node.cid
    impacts: dict[str, Impact] = {}
    frontier: list[str] = [origin]

    for hop in range(1, max(0, max_hops) + 1):
        arrivals: dict[str, Impact] = {}
        for target in frontier:
            for edge in store.edges_to(target):
                dependent = edge.from_cid
                if dependent == origin or dependent == target or dependent in impacts:
                    continue
                verdict = VERDICT_BY_EDGE.get(edge.type, DEFAULT_VERDICT)
                standing = arrivals.get(dependent)
                # Two edges can reach one node on the same hop. The stronger
                # reading wins, so a node that is both cited and merely present
                # is reported as cited.
                if standing is None or _RANK[verdict] > _RANK[standing.verdict]:
                    arrivals[dependent] = Impact(dependent, hop, edge.type, verdict)
        if not arrivals:
            break
        impacts.update(arrivals)
        frontier = [c for c, impact in arrivals.items() if impact.verdict != UNAFFECTED]
        if not frontier:
            break

    return sorted(impacts.values(), key=lambda i: (i.hops, i.cid))
