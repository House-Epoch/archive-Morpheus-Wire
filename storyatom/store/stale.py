"""Marking, which is the one mechanical act allowed on the graph's shape.

Editing `cast_ren`'s age does not redraw forty frames. The eager alternative —
invalidate and re-run everything downstream — is correct, expensive and
surprising, and it is not what this does. This flags, and a person chooses what
to re-run.

It is legitimate under constraint 1 for exactly one reason: it **moves and
reports, it does not judge**. It never edits a node's content, never re-runs
anything, and never decides that an agent's answer was wrong. It sets two
columns that mean "this was written before something above it changed" and
leaves the reading of that to whoever opens the gate.
"""

from __future__ import annotations

from storyatom.store.db import ANY_SCOPE, Scope, Store
from storyatom.store.query import UNAFFECTED, blast_radius

__all__ = ["MARK_AUTHOR", "mark_stale"]

# `patches.author` is documented as "human:<id>" or "agent:<agent_name>" and a
# flag is neither. The mechanical layer signs its own row rather than borrowing a
# name, so nothing in the audit trail reads as though a person or an agent
# decided this.
MARK_AUTHOR = "store:mark_stale"


def mark_stale(
    store: Store,
    cid: str,
    *,
    reason: str,
    run: str,
    max_hops: int = 4,
    scope: Scope = ANY_SCOPE,
) -> list[str]:
    """Flag everything downstream of `cid` and return the cids flagged.

    Walks the edges pointing at `cid`, transitively, and marks every dependent
    the walk reaches. A node the walk finds `unaffected` is not flagged and is
    not walked through — the same decision twice, since nothing behind it was
    reached either.

    `stale_reason` carries the reason *and* how the node was reached, because
    "may be inconsistent" is unactionable where "possibly_wrong, 1 hop from
    cast_ren via belongs_to" is the sentence that says which re-run answers it.

    Content is untouched. This writes `stale`, `stale_reason` and a patches row,
    and nothing else. Marked, not cascaded.

    **`scope` says which node changed, and only that.** It is not passed on to
    the dependents, and threading it there is a mistake worth naming because it
    is the obvious thing to do and it is wrong: the origin's scope is not its
    dependents'. Editing shared `cast_lila` — a wave-2 node, `scope=None` — has
    to flag the *scoped* frames that cite her, and narrowing the flags to the
    origin's own scope flagged nothing at all. So the walk flags every node
    wearing a dependent's cid; `edges` carries no scope for it to do better with,
    and `flag_stale` says why erring wide is the right side to err on.
    """
    impacts = [
        i
        for i in blast_radius(store, cid, max_hops=max_hops, scope=scope)
        if i.verdict != UNAFFECTED
    ]
    if not impacts:
        return []

    origin_node = store.node(cid, scope=scope)
    origin = cid if origin_node is None else origin_node.cid
    notes = [
        (
            impact.cid,
            f"{reason} ({impact.verdict}, {impact.hops} hop"
            f"{'' if impact.hops == 1 else 's'} from {origin} via {impact.edge_type})",
        )
        for impact in impacts
    ]
    return store.flag_stale(notes, author=MARK_AUTHOR, run=run)
