"""One medium's nodes, read once, resolvable by handle without a query each time.

Every helper in this package walks pointers, and a walk that called
`Store.node` per pointer would issue tens of thousands of statements to answer
one question about a piece — the live run carries 2,747 nodes and better than
ten thousand declared ids between them. So the store is read once into an index
and the walk resolves locally.

Two behaviours are carried over deliberately rather than reimplemented loosely.

**Scope resolves the way `query.registry` resolves it.** Waves 0-3.5 write
`scope=None` and every medium reads them, so a comic asking for `cast_lyra` gets
her. A medium's own node wins over the shared one at the same handle, and another
medium's node is never returned — a comic that reached a feature's `scene_0001`
is the failure that cost four scenes and everything under them on a live run.

**A handle a rename retired still resolves.** `cid_history` is consulted only
where nothing currently carries the handle, so a handle freed by a rename and
minted again resolves to the live node rather than to the one that left it. That
is `db._answering`'s rule, applied to a dict.

**Nothing here corrects an id.** `declares` answers whether a node exists at a
handle and returns False where one does not; it never reaches for the nearest
plausible node, and every caller in this package reports the miss rather than
closing it.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import Any

from storyatom import canon
from storyatom.store.db import Node, Store

__all__ = ["NodeIndex", "declared_ids", "field_ids", "in_scope", "strings_in"]


def in_scope(node: Node, scope: str | None) -> bool:
    """The same reading `query.registry` applies: this medium plus the shared spine."""
    return scope is None or node.scope is None or node.scope == scope


@dataclass(frozen=True)
class _Slot:
    """What answers to one handle, and whether more than one thing does."""

    node: Node
    shadowed: tuple[Node, ...] = ()


class NodeIndex:
    """The nodes of one medium, keyed by every handle each of them answers to.

    Built from `Store.nodes()` in one read. It is a snapshot: a caller that
    writes to the store afterwards builds a new one rather than mutating this,
    because a half-refreshed index is a walk that disagrees with itself halfway
    through.
    """

    def __init__(self, store: Store, *, scope: str | None = None) -> None:
        self.store = store
        self.scope = scope
        self.nodes: list[Node] = sorted(
            (n for n in store.nodes() if in_scope(n, scope)), key=lambda n: n.cid
        )

        # Current handles first, across every node, so a cid that one medium
        # declares and another only mentions resolves to the declaration. The
        # medium's own node beats the shared one at the same handle; the shared
        # one is kept beside it so a caller can see there were two.
        by_cid: dict[str, _Slot] = {}
        for node in self.nodes:
            standing = by_cid.get(node.cid)
            if standing is None:
                by_cid[node.cid] = _Slot(node)
            elif standing.node.scope is None and node.scope is not None:
                by_cid[node.cid] = _Slot(node, (*standing.shadowed, standing.node))
            else:
                by_cid[node.cid] = _Slot(standing.node, (*standing.shadowed, node))

        # Retired handles only where nothing current carries them.
        for node in self.nodes:
            for handle in node.cid_history:
                by_cid.setdefault(handle, _Slot(node))

        self._by_cid = by_cid
        # Every handle the project answers to, whatever medium declared it. Kept
        # beside the scoped index rather than instead of it, because the two
        # answer different questions and confusing them is expensive both ways:
        # a pointer at another medium's node is a real pointer and materialising
        # it is right, while *showing* a comic panel in a feature's neighbourhood
        # is the interleaving `package.scoped` exists to prevent.
        self._known: set[str] = store.known_handles()
        self._by_prefix: dict[str, list[Node]] = {}
        for node in self.nodes:
            namespace = canon.namespace_for(node.cid)
            if namespace is not None:
                self._by_prefix.setdefault(namespace.prefix, []).append(node)

    # ---- lookups ---------------------------------------------------------

    def node(self, cid: str) -> Node | None:
        """The node at this handle in this medium, or None. Never another medium's."""
        slot = self._by_cid.get(cid)
        return None if slot is None else slot.node

    def shadowed(self, cid: str) -> tuple[Node, ...]:
        """Anything else answering to this handle — a second medium, or the shared node.

        Non-empty means the handle is ambiguous in the read this index performs.
        It is returned rather than raised because this package reports what it
        finds; `Store.node` is where the refusal belongs.
        """
        slot = self._by_cid.get(cid)
        return () if slot is None else slot.shadowed

    def declares(self, cid: str) -> bool:
        """Whether **this medium** declares a node at this handle."""
        return cid in self._by_cid

    def known(self, cid: str) -> bool:
        """Whether **any** medium in the project declares a node at this handle.

        The measure `query.dangling` uses, and the right one for deciding whether
        a pointer resolves: the `edges` table carries no scope column, so an edge
        from a feature scene to an index event another branch of the run scoped to
        the comic is still an edge, and refusing to write it would report 55 live
        pointers as dangling when every one of them lands.
        """
        return cid in self._known

    def by_prefix(self, prefix: str) -> list[Node]:
        """Every node in one namespace, in cid order — which for an owned
        sequence and for a zero-padded ordinal is already delivery order."""
        return list(self._by_prefix.get(prefix, ()))

    def prefixes(self) -> tuple[str, ...]:
        return tuple(sorted(self._by_prefix))

    def __contains__(self, cid: object) -> bool:
        return isinstance(cid, str) and cid in self._by_cid

    def __len__(self) -> int:
        return len(self.nodes)

    def __iter__(self) -> Iterator[Node]:
        return iter(self.nodes)


# --------------------------------------------------------------------------- #
# Reading ids out of a field
# --------------------------------------------------------------------------- #

def strings_in(value: Any) -> Iterator[str]:
    """Every string inside one field's value. Values only — never a key.

    The key walk `iter_strings` performs is right for `query.dangling`, which
    wants a map keyed by cid read as a pointer. It is wrong here: the live store
    is full of field NAMES that open with a namespace prefix — `chr_events` on
    every motion, `evt_id` on every frame, `cast_age_state` on every event — and
    `find_cids` reads every one of them as an id. A derive pass that walked keys
    would materialise an edge from a field name.
    """
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from strings_in(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from strings_in(item)


def field_ids(
    node: Node, field: str, *, index: NodeIndex, targets: Iterable[str] = ()
) -> list[tuple[str, bool]]:
    """`(cid, resolves)` for every id written in one named field, in order.

    Ids are scanned rather than compared whole, because canon §3 has agents
    writing them bare inside running text and the live store does exactly that:
    a frame's `subjects` holds `"cast_kirya at age_kirya_adult"`, and a reader
    that only accepted a bare cid would report the frame as having no subjects.

    `targets` restricts the scan to the namespaces this field is declared to
    point into. That is what keeps `subjects` from also yielding the `age_` it
    names in the same breath — not because the age is wrong, but because it is a
    different relation and typing it as the same one would be this layer deciding
    what the agent meant.

    Duplicates are kept out; the ORDER the agent wrote is kept in. An id that
    resolves to no node comes back with `False` beside it rather than being
    dropped, because a pointer at nothing is the finding.

    **`resolves` is measured project-wide, not against this medium.** A pointer
    is dangling when nothing anywhere declares it — the measure `query.dangling`
    uses — and a scoped read that called another branch's node "unresolved" would
    turn a live run's cross-scope pointers into fifty-five phantom findings.
    """
    wanted = tuple(targets)
    found: list[tuple[str, bool]] = []
    seen: set[str] = set()
    for text in strings_in(node.fields.get(field)):
        for _, _, cid in canon.find_cids(text):
            if cid in seen:
                continue
            if wanted:
                namespace = canon.namespace_for(cid)
                if namespace is None or namespace.prefix not in wanted:
                    continue
            seen.add(cid)
            found.append((cid, index.known(cid)))
    return found


def declared_ids(node: Node, field: str, *, index: NodeIndex, targets: Iterable[str] = ()) -> list[str]:
    """`field_ids`, keeping only the ones a node in this medium declares."""
    return [cid for cid, resolves in field_ids(node, field, index=index, targets=targets) if resolves]
