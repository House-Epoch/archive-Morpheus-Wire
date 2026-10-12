"""The document map — a read-only rendering of the store.

Markdown does not flow back. Editing a page under `map/` changes nothing: the
store is the source of truth and the SDK is the write path. Regenerating a page
overwrites whatever was typed into it, which is why the projection is worth
keeping cheap and worth never trusting.

What it buys is that the graph is browsable in Obsidian with no tooling at all.
Frontmatter is typed, `[[wikilinks]]` are the edges, and the wiki PDF stops being
the deliverable and becomes one view of a map that was already legible. The
target shape is the worked example at the top of Architecture v1.5 §1.

Fields render in the order the agent wrote them. Sorting them would make two
renderings of the same node differ for no reason a reader could see, and the
order an agent chose is itself information about how it read the source.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from storyatom import canon
from storyatom.intake.span import Span
from storyatom.store.db import Edge, Node, Store

__all__ = ["project_all", "project_node"]

# A scalar that reads as itself in YAML: opens on a letter or digit, carries no
# structural punctuation, and cannot be mistaken for a number or a boolean.
# Everything else is quoted, so `station: harbourmaster's daughter` stays bare
# and a body that opens with `- ` does not turn into a list.
_BARE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.\-/()'’!?&+]*$")
_YAML_WORDS = frozenset({
    "true", "false", "null", "yes", "no", "on", "off", "y", "n", "~",
})
_NUMERIC = re.compile(r"^[+-]?(\d[\d_]*\.?\d*|\.\d+)([eE][+-]?\d+)?$")

# Windows will not take most of these in a filename, and a cid is held verbatim,
# so a malformed one has to be made writable without being rewritten in the node.
_UNSAFE = re.compile(r"[^A-Za-z0-9._-]")


def project_node(node: Node, store: Store) -> str:
    """One document-map page: typed frontmatter, wikilinked edges, prose body."""
    # The store's own head fields never link. A page whose `id` is a wikilink
    # links to itself, and `authored_by: cast_agent` would link at `cast_`,
    # because an agent's name is a well-formed cid in somebody's namespace.
    # Retired handles do not link either — they are the ids that no longer have
    # a page, which is exactly what makes them worth printing.
    lines: list[str] = ["---"]
    lines.extend(_entry("id", node.cid, links=False))
    lines.extend(_entry("type", node.type, links=False))
    lines.extend(_entry("wave", node.wave, links=False))
    if node.scope is not None:
        lines.extend(_entry("scope", node.scope, links=False))
    lines.extend(_entry("authored_by", node.authored_by, links=False))
    lines.extend(_entry("run", node.run, links=False))
    # Only when they carry information. A page that repeats `version: 1` and
    # `locked: []` on every node teaches a reader to skip the frontmatter.
    if node.version > 1:
        lines.extend(_entry("version", node.version, links=False))
    if node.locked:
        lines.extend(_entry("locked", list(node.locked), links=False))
    if node.stale:
        lines.extend(_entry("stale", True, links=False))
        lines.extend(_entry("stale_reason", node.stale_reason, links=False))
    if node.cid_history:
        lines.extend(_entry("cid_history", list(node.cid_history), links=False))

    used = {
        "id", "type", "wave", "scope", "authored_by", "run", "version",
        "locked", "stale", "stale_reason", "cid_history",
    }
    for key, value in node.fields.items():
        name = str(key)
        lines.extend(_entry(name, value))
        used.add(name)

    for name, rendered in _edge_entries(store.edges_from(node.cid), used):
        lines.append(f"{name}: {rendered}")

    lines.append("---")
    body = node.body
    if body:
        lines.append(body if body.endswith("\n") else body + "\n")
    else:
        lines.append("")
    return "\n".join(lines)


def project_all(store: Store, out_dir: Path) -> int:
    """Render every current node to `<out_dir>/<type>/<cid>.md`. Returns the count.

    Read-only: nothing here reads a page back, and nothing anywhere merges one
    into the store.

    **A cid two media hold is two pages.** Identity is (project, cid, scope), so
    an unscoped projection of a project holding a comic and a feature has two
    `scene_0001` nodes to render — and one filename between them would leave
    whichever sorted last on disk, which is the same silent loss at the file
    layer that the store fixed at the row layer. Only the colliding ones take the
    `.<scope>` suffix: a scoped package renders one medium and its paths are the
    §11 service contract, so a suffix on every scoped node would move files
    nobody asked to move. The cid in the frontmatter is untouched either way.
    """
    out = Path(out_dir)
    nodes = store.nodes()
    shared: set[str] = set()
    seen: set[str] = set()
    for node in nodes:
        if node.cid in seen:
            shared.add(node.cid)
        seen.add(node.cid)

    written = 0
    for node in nodes:
        folder = out / _filename(node.type or "node")
        folder.mkdir(parents=True, exist_ok=True)
        cid = node.cid if node.cid not in shared else f"{node.cid}.{node.scope}"
        stem = _filename(cid)
        if stem != cid:
            # The cid is held verbatim in the store and in the frontmatter; only
            # the filename is made writable, and the guid keeps two mangled cids
            # from landing on one page.
            stem = f"{stem}-{node.guid[:8]}"
        (folder / f"{stem}.md").write_text(project_node(node, store), encoding="utf-8")
        written += 1
    return written


# --------------------------------------------------------------------------- #
# Rendering
# --------------------------------------------------------------------------- #

def _edge_entries(edges: list[Edge], used: set[str]) -> list[tuple[str, str]]:
    """Edges grouped by type, each target a wikilink, spans in parentheses.

    An edge type that collides with a field name the agent already wrote takes an
    `_edges` suffix rather than overwriting it — two keys in one YAML block is a
    page that parses to half of what it says.
    """
    grouped: dict[str, list[str]] = {}
    for edge in edges:
        rendered = f"[[{edge.to_cid}]]"
        span = edge.span
        if span is not None:
            rendered += " " + Span(span[0], None, span[1], None).render()
        elif edge.evidence:
            rendered += f" ({edge.evidence})"
        grouped.setdefault(edge.type, []).append(rendered)

    entries: list[tuple[str, str]] = []
    for edge_type, targets in grouped.items():
        name = edge_type if edge_type not in used else f"{edge_type}_edges"
        entries.append((_key(name), ", ".join(targets)))
    return entries


def _entry(key: str, value: Any, *, links: bool = True) -> list[str]:
    """One frontmatter entry, as one line or as a block scalar."""
    if isinstance(value, str) and "\n" in value:
        indented = "\n".join("  " + line for line in value.split("\n"))
        return [f"{_key(key)}: |-", indented]
    return [f"{_key(key)}: {_render(value, links)}"]


def _key(key: str) -> str:
    return key if _BARE.fullmatch(key) else json.dumps(key, ensure_ascii=False)


def _render(value: Any, links: bool = True) -> str:
    if isinstance(value, str):
        return f"[[{value}]]" if links and _is_cid(value) else _scalar(value)
    if isinstance(value, (list, tuple)):
        items = list(value)
        # `states: [[state_ren_dry]], [[state_ren_oilskin]]` — a list of links
        # reads as links, and a list of anything else reads as a list.
        if links and items and all(isinstance(i, str) and _is_cid(i) for i in items):
            return ", ".join(f"[[{i}]]" for i in items)
        return "[" + ", ".join(_inline(i, links) for i in items) + "]"
    if isinstance(value, dict):
        return "{" + ", ".join(
            f"{_key(str(k))}: {_inline(v, links)}" for k, v in value.items()
        ) + "}"
    return _inline(value, links)


def _inline(value: Any, links: bool = True) -> str:
    """A value inside a flow collection, where a newline would break the line."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(value)
    if isinstance(value, str):
        if links and _is_cid(value):
            return f"[[{value}]]"
        return _scalar(value) if "\n" not in value else json.dumps(value, ensure_ascii=False)
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_inline(i, links) for i in value) + "]"
    if isinstance(value, dict):
        return "{" + ", ".join(
            f"{_key(str(k))}: {_inline(v, links)}" for k, v in value.items()
        ) + "}"
    return json.dumps(value, ensure_ascii=False, default=str)


def _scalar(text: str) -> str:
    if not text:
        return '""'
    if text.lower() in _YAML_WORDS or _NUMERIC.fullmatch(text):
        return json.dumps(text, ensure_ascii=False)
    if _BARE.fullmatch(text) and ": " not in text and not text.endswith(":"):
        return text
    return json.dumps(text, ensure_ascii=False)


def _is_cid(text: str) -> bool:
    """Whether the whole string is one id, and therefore a link rather than prose.

    `canon.find_cids` answers this rather than a second regex here, so a link and
    a rehydration always agree about where an id starts and stops.
    """
    found = canon.find_cids(text)
    return len(found) == 1 and found[0][0] == 0 and found[0][1] == len(text)


def _filename(name: str) -> str:
    safe = _UNSAFE.sub("_", name)
    return safe or "_"
