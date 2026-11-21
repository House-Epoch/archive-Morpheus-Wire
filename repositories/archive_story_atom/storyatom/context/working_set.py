"""Resolve the ids a slice already names into the load-bearing objects behind them.

This is a mechanical join: forward pointers, owned children, and declared
``applies_over`` relations. It never ranks or invents relevance. Presence uses a
scope-keyed routing representation so shared xtr_/crd_ identity can coexist with
scope-specific Chrono ids without last-writer-wins or cross-medium collisions.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from storyatom import canon
from storyatom.contracts import ContractError
from storyatom.graph.derive import applies_pointers
from storyatom.store.db import Node, Store, iter_strings
from storyatom.store.query import registry

__all__ = ["EVENT", "MAX_HOPS", "WorkingSet", "ids_in", "resolve", "prefixes_for"]

EVENT = "chr_"
MAX_HOPS = 3
MAX_OBJECTS = 100_000


@dataclass(frozen=True)
class WorkingSet:
    nodes: list[Node] = field(default_factory=list)
    unresolved: list[str] = field(default_factory=list)


def ids_in(node: Any, *, withhold: tuple[str, ...] = (), keys: bool = True) -> set[str]:
    """Every declared id named by one node, excluding withheld/audit fields."""
    held = set(withhold)
    fields = {
        key: value
        for key, value in node.fields.items()
        if str(key) not in held and not canon.is_audit_field(str(key))
    }
    # Canon's open-valued authored_by tag identifies the writer, not a story
    # object. Writers such as prop_agent and scene_agent overlap CID prefixes.
    # Live agents emit list-form slash tags (`authored_by/cast_agent`); the older
    # dict form (`authored_by: cast_agent`) still appears in some fixtures.
    # find_cids treats those agent names as cast_/prop_ CIDs, so provenance must
    # be stripped in both shapes. Keep other tag values and every actual story
    # field in the closure.
    tags = fields.get('tags')
    if isinstance(tags, dict):
        fields['tags'] = {key: value for key, value in tags.items()
                          if key != 'authored_by'}
    elif isinstance(tags, list):
        fields['tags'] = [
            item for item in tags
            if not (isinstance(item, str) and item.startswith('authored_by/'))
        ]
    texts = (text for _, text in iter_strings(fields)) if keys else _values(fields)
    found = {cid for text in texts for _, _, cid in canon.find_cids(text)}
    found.update(cid for _, _, cid in canon.find_cids(node.body or ""))
    return found


def _values(value: Any):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _values(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _values(item)


def prefixes_for(load_bearing: tuple[str, ...], *, exclude: tuple[str, ...] = ()) -> tuple[str, ...]:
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
    applicable_hop: bool = True,
    max_hops: int | None = None,
    max_objects: int = MAX_OBJECTS,
) -> WorkingSet:
    """Resolve to a fixed point within the role's declared authority set.

    Explicit hop bounds remain available to diagnostic callers. Runtime calls
    use complete traversal; exceeding the object limit fails before an agent
    call instead of returning a silently truncated required working set.
    """
    if type(max_objects) is not int or max_objects < 1:
        raise ValueError('max_objects must be a positive integer')
    if max_hops is not None and (type(max_hops) is not int or max_hops < 0):
        raise ValueError('max_hops must be a nonnegative integer or None')
    seeds: set[str] = {node.cid for node in roots}
    named: set[str] = set()
    for node in roots:
        seeds |= ids_in(node, withhold=withhold)
        named |= ids_in(node, withhold=withhold, keys=False)

    wanted = tuple(prefix for prefix in prefixes if prefix in canon.NAMESPACES)
    owned = tuple(
        (prefix, canon.NAMESPACES[prefix].owner_prefix)
        for prefix in wanted
        if canon.NAMESPACES[prefix].owner_prefix is not None
    )
    applicable = tuple(
        (prefix, pointers)
        for prefix in wanted
        if (pointers := applies_pointers(prefix, into=EVENT))
    ) if applicable_hop else ()

    declared = store.known_handles()
    known: set[str] = set(seeds)
    held: dict[str, Node] = {}
    roots_by_cid = {node.cid for node in roots}
    if len(roots_by_cid) > max_objects:
        raise ContractError('CONTEXT_OVERFLOW', '/required_ids', 'required roots exceed configured object capacity')
    followed: set[str] = set()
    loaded_handles: set[str] = set(roots_by_cid)
    rows_by_prefix = {prefix: registry(store, prefix, scope=scope) for prefix in wanted}
    owners: set[str] = {cid for cid in seeds if cid in declared}
    # Events the root chunk itself stands at. This set never grows from joined
    # nodes, preventing an applicable body from dragging unrelated events in.
    present: frozenset[str] = frozenset(owners)

    hop = 0
    while max_hops is None or hop < max_hops:
        hop += 1
        arrivals: list[Node] = []
        descended: list[Node] = []
        routed: dict[str, tuple[str, ...]] = {}

        # Forward pointer resolution.
        for cid in sorted(known):
            if cid in followed or cid in held or cid in roots_by_cid:
                continue
            followed.add(cid)
            namespace = canon.namespace_for(cid)
            if namespace is None or namespace.prefix not in wanted:
                continue
            node = _resolve(store, cid, scope)
            if node is not None and _in_scope(node, scope):
                loaded_handles.add(cid)
                if node.cid not in held and node.cid not in roots_by_cid:
                    arrivals.append(node)

        # Reverse owner traversal from roots/descended owners only.
        for prefix, owner_prefix in owned:
            for node in rows_by_prefix[prefix]:
                if node.cid in held or node.cid in roots_by_cid:
                    continue
                if any(
                    cid.startswith(owner_prefix) and cid in owners
                    for cid in ids_in(node)
                ):
                    arrivals.append(node)
                    descended.append(node)

        # Applicable relation. For shared xtr_/crd_ identity, routing is selected
        # from applies_by_scope[current_scope]. State_/Arc retain their canonical
        # fields unchanged.
        for prefix, pointers in applicable:
            fields = tuple(dict.fromkeys(
                field
                for pointer in pointers
                for field in (
                    pointer.field,
                    "applies_by_scope" if pointer.field == "applies" and prefix in ("xtr_", "crd_") else "",
                )
                if field
            ))
            for node in rows_by_prefix[prefix]:
                if node.cid in held or node.cid in roots_by_cid:
                    continue
                if _routes_to(node, pointers, present, declared, scope=scope):
                    arrivals.append(node)
                    routed[node.cid] = fields

        if not arrivals:
            break
        for node in arrivals:
            if node.cid not in held and len(held) + len(roots_by_cid) >= max_objects:
                raise ContractError('CONTEXT_OVERFLOW', '/required_ids',
                                    'required working set exceeds configured object capacity')
            held[node.cid] = node
            known.add(node.cid)
            hold = routed.get(node.cid, ())
            known |= ids_in(node, withhold=hold)
            named |= ids_in(node, withhold=hold, keys=False)
        owners |= {node.cid for node in descended}

    return WorkingSet(
        nodes=_ordered(store, held, wanted, scope),
        # Globally declared is not necessarily loaded: a node can belong to
        # another medium or lie past a diagnostic caller's explicit hop bound.
        unresolved=_unresolved(named, set(held) | loaded_handles, roots_by_cid, wanted),
    )


def _routing_value(node: Node, pointer: Any, scope: str | None) -> Any:
    """Return the routing value appropriate to this branch without inventing it."""
    if (
        pointer.field == "applies"
        and node.cid.startswith(("xtr_", "crd_"))
        and scope is not None
    ):
        by_scope = node.fields.get("applies_by_scope")
        if isinstance(by_scope, dict):
            return by_scope.get(scope)
    return node.fields.get(pointer.field)


def _routes_to(
    node: Node,
    pointers: tuple[Any, ...],
    present: frozenset[str],
    declared: set[str],
    *,
    scope: str | None,
) -> bool:
    """Whether a declared routing field reaches an event this chunk is at."""
    for pointer in pointers:
        value = _routing_value(node, pointer, scope)
        if value is None:
            continue
        if pointer.bounds is not None:
            if _spans_one_of(value, pointer.bounds, present, declared):
                return True
            continue
        for text in _values(value):
            for _, _, cid in canon.find_cids(text):
                if cid in present and cid in declared:
                    return True
    return False


def _spans_one_of(
    value: Any,
    bounds: tuple[str, str],
    present: frozenset[str],
    declared: set[str],
) -> bool:
    first_key, last_key = bounds
    for item in value if isinstance(value, list) else ():
        if not isinstance(item, dict):
            continue
        first, last = item.get(first_key), item.get(last_key)
        if not (isinstance(first, str) and isinstance(last, str)):
            continue
        if any(
            cid in declared and canon.in_ordinal_span(cid, first, last)
            for cid in present
        ):
            return True
    return False


def _resolve(store: Store, cid: str, scope: str | None) -> Node | None:
    if scope is not None:
        return store.node(cid, scope=scope)
    found = store.nodes_at(cid)
    return found[0] if found else None


def _in_scope(node: Node, scope: str | None) -> bool:
    return scope is None or node.scope is None or node.scope == scope


def _ordered(
    store: Store,
    held: dict[str, Node],
    wanted: tuple[str, ...],
    scope: str | None,
) -> list[Node]:
    out: list[Node] = []
    for prefix in wanted:
        for node in registry(store, prefix, scope=scope):
            if node.cid in held:
                out.append(held[node.cid])
    return out


def _unresolved(
    named: set[str],
    declared: set[str],
    roots: set[str],
    wanted: tuple[str, ...],
) -> list[str]:
    missing = {
        cid
        for cid in named
        if cid not in declared
        and cid not in roots
        and (namespace := canon.namespace_for(cid)) is not None
        and namespace.prefix in wanted
    }
    return sorted(missing)
