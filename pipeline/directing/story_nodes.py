"""Story Atom's variant nodes, read from the project's graph store.

The story context carries cast, places, props and moments. The graph also
authors how they change: a person's ages and wardrobe states, a prop's modes,
the sublocations inside a place, and which moments each one applies to.
References are rendered per variant, and every shot picks the variant its
moment calls for.
"""
from __future__ import annotations

import ast
import json
import sqlite3
from functools import lru_cache
from pathlib import Path
from typing import Any


def _store(project_dir: Path) -> Path | None:
    """The graph of record: the store in Story Atom's current sandbox (the newest, by its own rule)."""
    from core.storyatom_paths import find_story_atom_sandbox

    sandbox = find_story_atom_sandbox(project_dir)
    if sandbox is not None and (sandbox / "store.db").is_file():
        return sandbox / "store.db"
    stores = sorted((Path(project_dir) / "story_atom").glob("proj_*/store.db"))
    return stores[0] if stores else None


def _value(raw: Any) -> Any:
    """Fields are JSON; some writers stored Python reprs of lists and dicts."""
    if isinstance(raw, str) and raw[:1] in "[{":
        for parse in (json.loads, ast.literal_eval):
            try:
                return parse(raw)
            except (ValueError, SyntaxError):
                continue
    return raw


@lru_cache(maxsize=8)
def _load(store: str, stamp: float) -> dict[str, dict[str, Any]]:
    con = sqlite3.connect(f"file:{store}?mode=ro", uri=True)
    try:
        rows = con.execute("select cid, fields from nodes where is_current = 1").fetchall()
    finally:
        con.close()
    nodes: dict[str, dict[str, Any]] = {}
    for cid, fields in rows:
        try:
            data = json.loads(fields) if fields else {}
        except ValueError:
            continue
        nodes[cid] = {k: _value(v) for k, v in data.items()} if isinstance(data, dict) else {}
    return nodes


def load_nodes(project_dir: Path | str) -> dict[str, dict[str, Any]]:
    store = _store(Path(project_dir))
    if not store:
        return {}
    # Story Atom writes through SQLite's write-ahead log mid-run; its changes count too.
    wal = store.with_name(store.name + "-wal")
    stamp = max(store.stat().st_mtime, wal.stat().st_mtime if wal.is_file() else 0.0)
    return _load(str(store), stamp)


def owner(node: dict[str, Any]) -> str:
    """The cast member, prop or place a variant belongs to."""
    for key in ("cast_id", "prop_id", "location_id", "loc_id", "parent_id"):
        if node.get(key):
            return str(node[key])
    for edge in node.get("edges") or []:
        if isinstance(edge, dict) and edge.get("type") == "belongs_to" and edge.get("to"):
            return str(edge["to"])
    return ""


def variants(project_dir: Path | str, prefix: str, owner_id: str) -> list[tuple[str, dict[str, Any]]]:
    """Variant nodes (`state_`, `mode_`, `age_`, `subloc_`) owned by one entity, in id order."""
    return sorted((cid, node) for cid, node in load_nodes(project_dir).items()
                  if cid.startswith(prefix) and owner(node) == owner_id)


def applies(node: dict[str, Any]) -> set[str]:
    """Moments a variant is authored for."""
    moments = set(map(str, node.get("applies") or []))
    for scoped in (node.get("applies_by_scope") or {}).values():
        moments.update(map(str, scoped or []))
    return moments
