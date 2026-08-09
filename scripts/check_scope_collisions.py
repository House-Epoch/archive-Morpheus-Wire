"""Which cids two media both minted, and which medium's node is the one you read.

A node's identity is `(project, cid, scope)`. It was not always: while identity
was `(project, cid)` alone, a comic, a trailer and a feature writing their own
`scene_0001` off their own local counters read as three **versions** of one node,
and the last run won. The nodes underneath the losers are still on the table with
`is_current = 0`, still perfectly intact, and nothing anywhere says they were
retired by another medium rather than by a re-run of their own. That is what made
the loss invisible: every count still adds up, every artifact still renders, and
one branch is simply four scenes shorter than it was.

Stores written before the fix still hold that shape. This turns it into one
command.

    python scripts/check_scope_collisions.py <path-to-store.db>

**It reads and it does not touch.** The connection is opened read-only at the
SQLite level — `mode=ro`, so a write would raise rather than merely not happen —
and it deliberately does not go through `store.Store`, which would take a write
lock, set a journal mode and widen an index on the way in. Nothing here
un-supersedes a node, renames one, merges two or repairs anything: which medium's
`scene_0001` a person wants back is a question about their piece, and the answer
to a store in this state is a re-run of the branch that lost, under code where
identity carries the scope.

Exit status is 1 where any cid is held by more than one scope, so the check can
sit in front of a package step.
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

__all__ = ["Collision", "Held", "collisions_in", "render", "main"]


@dataclass(frozen=True)
class Held:
    """One medium's claim on a cid: how many versions, and whether it is the live one."""

    scope: str | None
    versions: int
    is_current: bool
    authored_by: str
    run: str

    @property
    def where(self) -> str:
        return "scope-independent" if self.scope is None else self.scope


@dataclass
class Collision:
    """One cid, and every scope that ever wrote a row under it in one project."""

    project: str
    cid: str
    held: list[Held] = field(default_factory=list)

    @property
    def winner(self) -> Held | None:
        """The scope whose node a read actually returns, or None if none is current.

        None is not an error state and it is worth printing: it means every row
        at this cid is superseded, which happens where a rename moved the live
        version to another handle.
        """
        return next((h for h in self.held if h.is_current), None)

    @property
    def losers(self) -> list[Held]:
        return [h for h in self.held if not h.is_current]


def collisions_in(path: Path) -> list[Collision]:
    """Every cid more than one scope wrote a row under, worst first.

    "Wrote a row under" rather than "currently holds", deliberately: the whole
    corruption is that the losing medium's rows are *not* current, so a report
    that only read `is_current = 1` would show a clean store. Superseded versions
    are what the evidence is made of.
    """
    uri = f"file:{Path(path).resolve().as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT project, cid, scope, is_current, version, authored_by, run"
            " FROM nodes ORDER BY project, cid, version"
        ).fetchall()
    finally:
        conn.close()

    grouped: dict[tuple[str, str], dict[str | None, list[sqlite3.Row]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for row in rows:
        grouped[(row["project"], row["cid"])][row["scope"]].append(row)

    found: list[Collision] = []
    for (project, cid), by_scope in grouped.items():
        if len(by_scope) < 2:
            continue
        held = [
            Held(
                scope=scope,
                versions=len(versions),
                is_current=any(v["is_current"] for v in versions),
                # The newest row's author and run: who last wrote under this
                # handle in this medium, which is where a person starts looking.
                authored_by=versions[-1]["authored_by"],
                run=versions[-1]["run"],
            )
            # Scope-independent first, then the media alphabetically, so two runs
            # of this script over one store print the same report.
            for scope, versions in sorted(
                by_scope.items(), key=lambda kv: (kv[0] is not None, kv[0] or "")
            )
        ]
        found.append(Collision(project=project, cid=cid, held=held))

    # The ones with a loser first: a cid held live by two scopes is the fixed
    # behaviour working, and a cid whose other scopes are all superseded is the
    # bug. Both are printed; only one of them is why anybody ran this.
    return sorted(found, key=lambda c: (not c.losers, c.project, c.cid))


def render(collisions: list[Collision], path: Path, *, detail: bool = True) -> str:
    """The report, in ASCII.

    Deliberately plain text with no box drawing and no dashes above U+007F: a
    Windows console runs cp1252 by default and an em dash comes out of it as a
    question mark, which is a report that looks corrupted while describing a
    corruption.
    """
    if not collisions:
        return f"{path}\n  No cid in this store is held by more than one scope."

    lost: dict[str, int] = defaultdict(int)
    for hit in collisions:
        for held in hit.losers:
            lost[held.where] += 1

    lines = [
        f"{path}",
        f"  {len(collisions)} cid(s) held by more than one scope.",
        "",
        "  Nodes superseded by another medium's write, by the scope that lost them:",
    ]
    for where, count in sorted(lost.items(), key=lambda kv: (-kv[1], kv[0])):
        lines.append(f"      {where:<20} {count}")
    lines.append("")

    if detail:
        for hit in collisions:
            winner = hit.winner
            won = (
                "nothing is current at this cid"
                if winner is None
                else f"a read returns the {winner.where} node"
            )
            lines.append(f"  {hit.cid}  [{hit.project}] -- {won}")
            for held in hit.held:
                mark = "CURRENT   " if held.is_current else "superseded"
                plural = "" if held.versions == 1 else "s"
                lines.append(
                    f"      {mark}  {held.where:<20} {held.versions} version{plural}"
                    f"   last by {held.authored_by} in run {held.run}"
                )
            lines.append("")

    lines.append(
        "  Reported, not repaired. Nothing here un-supersedes, renames or merges a "
        "node -- which medium you want back is a question about the piece, and the "
        "answer is a re-run of the branch that lost, under code where identity is "
        "(project, cid, scope)."
    )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("store", type=Path, help="path to a store.db")
    parser.add_argument(
        "--summary",
        action="store_true",
        help="counts only. A store written before the fix can hold hundreds of "
             "colliding cids, and the per-cid list is then noise around the number.",
    )
    args = parser.parse_args(argv)

    if not args.store.exists():
        print(f"no store at {args.store}", file=sys.stderr)
        return 2
    collisions = collisions_in(args.store)
    print(render(collisions, args.store, detail=not args.summary))
    return 1 if collisions else 0


if __name__ == "__main__":
    raise SystemExit(main())
