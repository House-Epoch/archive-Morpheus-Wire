"""One project holds every medium. Wave 8 has to be able to ask for one of them.

The architecture's whole reason for keeping a comic, a trailer and a feature in
one project is that waves 1 through 2.5 are scope-independent: one register, one
cast, one set of places and one dialogue extract serve all three, and running
them as separate projects would pay for the shared half three times and produce
three different casts to compare three cuts across.

The consequence is that a package with no scope renders every branch at once —
four cuts interleaved in one document, which is not a deliverable for any of
them. This wraps the store so wave 8 can be asked for one medium.

`Store.nodes(scope=X)` deliberately returns *only* nodes carrying that scope; its
docstring is explicit that deciding to also return the scope-independent ones
"would be a filter with an opinion". So the opinion lives here, where it belongs:
a scoped package reads the shared spine **plus** one branch, which is exactly the
rule `query.registry` already applies when it assembles a payload — a filter on
equality alone would hand `page_agent` an empty cast.

The single-node reads are filtered here too, and they matter more than the bulk
one. Identity is (project, cid, scope), so every medium mints its own
`scene_0001`; `Store.node` with no scope refuses rather than picking, and a
package that hit that refusal would stop mid-render. This view knows which medium
it is, so it answers instead of refusing — with this medium's node or the shared
one, never another medium's.

Everything that is not scope-dependent passes straight through. Edges, patches
and the source are not filtered: an edge from a shared node to a scoped one is
still an edge, and dropping it would hide the join rather than scope it.
"""

from __future__ import annotations

from typing import Any

from storyatom.store.db import ANY_SCOPE, Node, Scope, Store

__all__ = ["ScopedStore", "scoped"]


class ScopedStore:
    """A read-only view of one medium's half of a project.

    A proxy rather than a parameter threaded through every writer, because the
    wiki model alone calls the store from a dozen places and each of those would
    have become a site where somebody could forget. Forgetting here is not a
    crash — it is a document that quietly contains another medium's frames.
    """

    def __init__(self, store: Store, scope: str) -> None:
        self._store = store
        self.scope = scope

    # ---- the three methods that filter -----------------------------------

    def nodes(self, **kw: Any) -> list[Node]:
        """This medium's nodes, plus every node that belongs to no medium.

        A caller that asks for a *different* scope explicitly gets exactly what
        it asked for: it has overridden the view on purpose, and second-guessing
        that would be the opinion this class exists to hold in one place.
        """
        asked = kw.pop("scope", None)
        if asked is not None and asked != self.scope:
            return self._store.nodes(scope=asked, **kw)
        found = self._store.nodes(**kw)
        return [n for n in found if n.scope is None or n.scope == self.scope]

    def node(self, cid: str, *, scope: Scope = ANY_SCOPE) -> Node | None:
        """This medium's node at that handle, or the shared one, or None.

        The single-node read has to be filtered for the same reason `nodes` is,
        and it is the more dangerous of the two: `Store.node` with no scope
        *refuses* where two media hold a cid, so a wiki builder walking a scoped
        view would stop on the first `scene_0001` in a three-medium project. The
        view knows which medium it is, so it says so — and the answer is this
        medium's node or the shared spine, never another medium's.
        """
        return self._store.node(cid, scope=self.scope if scope is ANY_SCOPE else scope)

    def nodes_at(self, cid: str) -> list[Node]:
        """Every reading of that handle **this medium can see** — at most two.

        Filtered for the same reason `nodes` is. Unfiltered it would hand a
        caller the trailer's `scene_0001` in a comic package, and the callers of
        `nodes_at` are the ones that take the first entry when they only need
        one.
        """
        return [
            n for n in self._store.nodes_at(cid)
            if n.scope is None or n.scope == self.scope
        ]

    # ---- the whole project, for the readers that need to see past one medium --

    @property
    def base(self) -> Store:
        """The unfiltered store this is a view of.

        Public because two readers legitimately need the project and not the
        medium, and reaching for `_store` from outside would put that need
        behind a private name. `graph.spine` does its own scoping through
        `NodeIndex` and needs to see the *other* media to be able to say "which
        this medium does not declare and short-film does" — the sentence that
        names the real cause of a unit falling out of a cut. A census is the
        same: it is a fact about the project, and one counted through a scoped
        view would report every other medium's namespaces as empty.

        A caller that wants one medium keeps asking this object. Nothing is
        unwrapped implicitly.
        """
        return self._store

    # ---- everything else is the store -----------------------------------

    def __getattr__(self, name: str) -> Any:
        return getattr(self._store, name)


def scoped(store: Store, scope: str | None) -> Store | ScopedStore:
    """`store` unchanged when no medium was named, a view of one when it was."""
    return store if scope is None else ScopedStore(store, scope)
