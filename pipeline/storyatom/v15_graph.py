"""Project Story Atom v1.5 ``graph/project_graph.json`` into translate intermediates.

v1.5 stores truth in ``store.db`` and projects ``graph/project_graph.json`` as
a flat node list (cid/type/fields). The wire translate path historically read
coalesced v1 JSON files (``world.json``, ``entities.json``, …). This module
rebuilds those intermediate shapes so existing translate helpers keep working.
"""

from __future__ import annotations

import json
import re
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any, Iterable, Iterator

from core.storyatom_paths import export_scopes, find_story_atom_sandbox
from core.windows_path import path_for_io, path_is_file

# Public compatibility name used throughout the Story Atom layer.  The
# implementation lives in core so persistence can share it without importing
# upward into the pipeline.
find_sandbox_dir = find_story_atom_sandbox


# A workspace snapshot consults Story Atom through several focused read-model
# helpers. They all need the same immutable packaged graph, which can be
# hundreds of megabytes on a mature title. Keep that decoded object only for
# the current synchronous read scope: no cross-request staleness and no repeated
# JSON parse / store freshness query inside one response.
_GRAPH_READ_SCOPE_CACHE: ContextVar[dict[str, dict[str, Any] | None] | None] = (
    ContextVar("story_atom_graph_read_scope_cache", default=None)
)
# Decoding the graph once is not enough: every read model then re-flattens it
# per cid-prefix. Memoise those projections for the same scope, keyed by the
# identity of the decoded graph (the graph is retained alongside so its id
# stays valid for as long as the projection is cached).
_NODE_PROJECTION_CACHE: ContextVar[
    dict[int, tuple[dict[str, Any], dict[str, list[dict[str, Any]]]]] | None
] = ContextVar("story_atom_node_projection_cache", default=None)


@contextmanager
def story_atom_graph_read_scope() -> Iterator[None]:
    """Reuse decoded Story Atom graphs within one composite read operation."""
    active = _GRAPH_READ_SCOPE_CACHE.get()
    if active is not None:
        yield
        return
    token = _GRAPH_READ_SCOPE_CACHE.set({})
    projection_token = _NODE_PROJECTION_CACHE.set({})
    try:
        yield
    finally:
        _NODE_PROJECTION_CACHE.reset(projection_token)
        _GRAPH_READ_SCOPE_CACHE.reset(token)


def story_counts(project_dir: Path | str) -> dict[str, int]:
    """How much story exists for this project, counted off Story Atom.

    The authored counts a success contract should measure. Returns zeros when
    no sandbox or no readable graph exists, so "no story" and "unreadable" are
    both safely falsy without pretending to a number.
    """
    empty = {"scenes": 0, "cast": 0, "locations": 0, "props": 0, "moments": 0, "nodes": 0}
    sandbox = find_sandbox_dir(project_dir)
    if sandbox is None:
        return empty
    graph = load_project_graph(sandbox)
    if not graph:
        return empty

    def _count(prefix: str) -> int:
        return len(_nodes_by_prefix(graph, prefix))

    return {
        "scenes": _count("scene_"),
        "cast": _count("cast_"),
        "locations": _count("loc_"),
        "props": _count("prop_"),
        "moments": _count("chr_"),
        "nodes": len(graph.get("nodes") or []),
    }


def is_v15_sandbox(sandbox_dir: Path | str) -> bool:
    root = Path(sandbox_dir)
    return path_is_file(root / "graph" / "project_graph.json") or path_is_file(
        root / "source" / "grid.json"
    )


# Stage-3/4 authorship the packaged JSON can lag behind ``store.db``.
# Live 2026-08-13 (Ages Upload): wave 5 wrote 11 ``beat_`` rows into the
# store while both ``project_graph.json`` siblings stayed at the outline
# export. The script gate reads this projection, so it failed after a
# successful Story Atom run.
_AUTHORED_CID_PREFIXES = (
    "beat_",
    "page_",
    "panel_",
    "cut_",
    "frame_",
    "evt_",
    "image_",
)


def _cid_of(node: Any) -> str:
    if not isinstance(node, dict):
        return ""
    return str(node.get("cid") or node.get("id") or "").strip()


def _node_cids(payload: dict[str, Any] | None) -> set[str]:
    if not isinstance(payload, dict):
        return set()
    return {
        cid
        for cid in (_cid_of(node) for node in (payload.get("nodes") or []))
        if cid
    }


def authored_prefix_counts(cids: Iterable[str]) -> dict[str, int]:
    counts = {prefix: 0 for prefix in _AUTHORED_CID_PREFIXES}
    for cid in cids:
        token = str(cid or "").strip()
        for prefix in _AUTHORED_CID_PREFIXES:
            if token.startswith(prefix):
                counts[prefix] += 1
                break
    return counts


def store_is_ahead(
    packaged: dict[str, Any] | None, store_cids: Iterable[str]
) -> bool:
    """True when the SQLite checkpoint holds authored nodes the JSON lacks."""
    packaged_counts = authored_prefix_counts(_node_cids(packaged))
    store_counts = authored_prefix_counts(store_cids)
    return any(store_counts[prefix] > packaged_counts[prefix] for prefix in store_counts)


def store_node_cids(sandbox_dir: Path | str) -> set[str]:
    """Current node cids in ``store.db``, or empty when the file is unreadable."""
    import sqlite3

    path = Path(sandbox_dir) / "store.db"
    if not path.is_file() or path.stat().st_size <= 0:
        return set()
    uri = path.resolve().as_posix()
    try:
        con = sqlite3.connect(f"file:{uri}?mode=ro", uri=True)
    except sqlite3.Error:
        return set()
    try:
        try:
            rows = con.execute(
                "SELECT cid FROM nodes "
                "WHERE COALESCE(is_current, 1) = 1 AND cid IS NOT NULL"
            ).fetchall()
        except sqlite3.Error:
            try:
                rows = con.execute(
                    "SELECT cid FROM nodes WHERE cid IS NOT NULL"
                ).fetchall()
            except sqlite3.Error:
                return set()
    finally:
        con.close()
    return {str(row[0] or "").strip() for row in rows if str(row[0] or "").strip()}


def store_current_nodes(sandbox_dir: Path | str) -> list[dict[str, Any]]:
    """Project current ``store.db`` rows without importing the vendor package.

    Runtime code must not import ``skills/story_atom/engine``. The checkpoint schema
    is stable (cid/type/fields/body/is_current); a dummy or locked file
    returns an empty list so callers stay on the packaged JSON.
    """
    import sqlite3

    path = Path(sandbox_dir) / "store.db"
    if not path.is_file() or path.stat().st_size <= 0:
        return []
    uri = path.resolve().as_posix()
    try:
        con = sqlite3.connect(f"file:{uri}?mode=ro", uri=True)
    except sqlite3.Error:
        return []
    try:
        con.row_factory = sqlite3.Row
        try:
            rows = con.execute(
                "SELECT guid, cid, type, wave, scope, authored_by, run, version, "
                "fields, body, locked, stale, stale_reason, cid_history "
                "FROM nodes WHERE COALESCE(is_current, 1) = 1"
            ).fetchall()
        except sqlite3.Error:
            try:
                rows = con.execute(
                    "SELECT cid FROM nodes WHERE cid IS NOT NULL"
                ).fetchall()
            except sqlite3.Error:
                return []
            return [
                {"cid": str(row[0]).strip()}
                for row in rows
                if str(row[0] or "").strip()
            ]
    finally:
        con.close()

    nodes: list[dict[str, Any]] = []
    for row in rows:
        mapping = dict(row)
        cid = str(mapping.get("cid") or "").strip()
        if not cid:
            continue
        fields = mapping.get("fields")
        if isinstance(fields, str):
            try:
                fields = json.loads(fields)
            except json.JSONDecodeError:
                fields = {}
        if not isinstance(fields, dict):
            fields = {}
        locked = mapping.get("locked")
        if isinstance(locked, str):
            try:
                locked = json.loads(locked)
            except json.JSONDecodeError:
                locked = []
        history = mapping.get("cid_history")
        if isinstance(history, str):
            try:
                history = json.loads(history)
            except json.JSONDecodeError:
                history = []
        nodes.append(
            {
                "guid": mapping.get("guid") or "",
                "cid": cid,
                "type": mapping.get("type") or "",
                "wave": mapping.get("wave") or "",
                "scope": mapping.get("scope"),
                "authored_by": mapping.get("authored_by") or "",
                "run": mapping.get("run") or "",
                "version": mapping.get("version") or 1,
                "fields": fields,
                "body": mapping.get("body") or "",
                "locked": locked if isinstance(locked, list) else [],
                "stale": bool(mapping.get("stale")),
                "stale_reason": mapping.get("stale_reason") or "",
                "cid_history": history if isinstance(history, list) else [],
            }
        )
    return nodes


def graph_from_store_nodes(nodes: list[dict[str, Any]]) -> dict[str, Any]:
    by_type: dict[str, int] = {}
    for node in nodes:
        kind = str(node.get("type") or "").strip() or (
            str(node.get("cid") or "").split("_", 1)[0]
        )
        if kind:
            by_type[kind] = by_type.get(kind, 0) + 1
    return {
        "format": "storyatom.graph/v1.5",
        "counts": {"nodes": len(nodes), "by_type": by_type},
        "nodes": nodes,
        "edges": [],
    }


def store_unfinished_authoring_calls(sandbox_dir: Path | str) -> list[dict[str, Any]] | None:
    """Read the pinned checkpoint's execution findings without importing it.

    None means an older/absent checkpoint with no such ledger, not proof of
    completeness. A present but unreadable ledger fails explicitly. This prevents
    a graph recovery from erasing an unfinished authoring result.
    """
    import sqlite3

    path = Path(sandbox_dir) / 'store.db'
    if not path.is_file() or path.stat().st_size == 0:
        return None
    try:
        con = sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)
        try:
            con.row_factory = sqlite3.Row
            # Historical test fixtures can contain non-SQLite checkpoint bytes.
            try:
                present = con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='authoring_calls'").fetchone()
            except sqlite3.DatabaseError:
                with path.open('rb') as checkpoint:
                    is_sqlite = checkpoint.read(16) == b'SQLite format 3\x00'
                if not is_sqlite:
                    return None
                raise
            if not present:
                return None
            columns = {row['name'] for row in con.execute('PRAGMA table_info(authoring_calls)')}
            blockers = 'c.blocking_problems' if 'blocking_problems' in columns else "'[]'"
            rows = con.execute(f"""
                SELECT c.agent, c.wave, c.scope, c.target, c.status, {blockers} AS blocking_problems
                FROM authoring_calls c
                WHERE c.sequence = (
                    SELECT max(n.sequence) FROM authoring_calls n
                    WHERE n.project = c.project AND n.agent = c.agent
                      AND n.scope = c.scope AND n.target = c.target
                ) AND c.status <> 'complete'
                ORDER BY c.sequence
            """).fetchall()
            findings = []
            for row in rows:
                finding = dict(row)
                blocking_problems = json.loads(finding.pop('blocking_problems'))
                if not isinstance(blocking_problems, list) or any(not isinstance(item, str) for item in blocking_problems):
                    raise ValueError('Story Atom authoring completion ledger has invalid blocking problems')
                if blocking_problems:
                    finding['blocking_problems'] = blocking_problems
                findings.append(finding)
            return findings
        finally:
            con.close()
    except sqlite3.Error as exc:
        raise ValueError('Story Atom authoring completion ledger is unreadable; operator must restore the checkpoint') from exc


def write_project_graph(sandbox_dir: Path | str, payload: dict[str, Any]) -> Path:
    dest = Path(sandbox_dir) / "graph" / "project_graph.json"
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".json.tmp")
    tmp.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    tmp.replace(dest)
    return dest


def _merge_missing_store_nodes(
    packaged: dict[str, Any], store_nodes: list[dict[str, Any]]
) -> dict[str, Any]:
    """Keep packaged leaves and append store nodes the export never received."""
    existing = _node_cids(packaged)
    extra = [
        node
        for node in store_nodes
        if str(node.get("cid") or "").strip()
        and str(node.get("cid") or "").strip() not in existing
    ]
    if not extra:
        return packaged
    merged = dict(packaged)
    merged["nodes"] = list(packaged.get("nodes") or []) + extra
    return merged


def _normalise_scope(scope: Any) -> str | None:
    value = str(scope or "").strip().lower()
    return value if re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", value) else None


def _project_scope_for_sandbox(sandbox_dir: Path | str) -> str | None:
    """Read the active Morpheus media scope that owns this sandbox view."""
    project_manifest = Path(sandbox_dir).parent.parent / "project.json"
    try:
        manifest = json.loads(project_manifest.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return None
    return _normalise_scope(manifest.get("scope"))


def refresh_project_graph_if_store_ahead(
    sandbox_dir: Path | str, scope: str | None = None
) -> dict[str, Any] | None:
    """Rewrite ``project_graph.json`` when ``store.db`` holds more authored nodes."""
    sandbox = Path(sandbox_dir)
    active_scope = _normalise_scope(scope) or _project_scope_for_sandbox(sandbox)
    packaged = _load_packaged_graph_files(sandbox, active_scope)
    unfinished = store_unfinished_authoring_calls(sandbox)
    if packaged is not None and unfinished is not None:
        packaged = {**packaged, 'unfinished_authoring_calls': unfinished}
    # Freshness needs identities only. Loading every current row also decodes
    # large ``fields``/``body`` payloads; on a 215 MB production checkpoint,
    # doing that for every workspace reader cost ~7.5 seconds per call. Read
    # full rows only on the uncommon self-heal path where the store is ahead.
    store_cids = store_node_cids(sandbox)
    if not store_is_ahead(packaged, store_cids) and not (packaged is None and unfinished):
        return packaged
    store_nodes = store_current_nodes(sandbox)
    if active_scope:
        # A scoped project graph must not replace Story Atom's unscoped outline
        # snapshot. Keep the package's authored edges and merge any missing
        # current store records into this read model; Story Atom owns package
        # writes for the scoped export.
        projected = _merge_missing_store_nodes(packaged or graph_from_store_nodes([]), store_nodes)
        if unfinished is not None:
            projected["unfinished_authoring_calls"] = unfinished
        return _with_map_leaves(projected, sandbox)
    packaged_counts = authored_prefix_counts(_node_cids(packaged))
    store_counts = authored_prefix_counts(store_cids)
    if (
        packaged is not None
        and packaged_counts["image_"] > store_counts["image_"]
    ):
        projected = _merge_missing_store_nodes(packaged, store_nodes)
    else:
        projected = graph_from_store_nodes(store_nodes)
    if unfinished is not None:
        projected['unfinished_authoring_calls'] = unfinished
    write_project_graph(sandbox, projected)
    return projected


_WIKILINK_RE = re.compile(r"^\[\[(.+)\]\]$")
_MAP_LEAF_KINDS = ("image", "video", "sound")


def _unwrap_wikilink(value: str) -> str:
    text = str(value or "").strip().strip('"')
    match = _WIKILINK_RE.fullmatch(text)
    return match.group(1).strip() if match else text


def _parse_map_leaf_markdown(text: str) -> dict[str, Any] | None:
    """Parse one wave-8 ``map/{image,video,sound}/*.md`` leaf into a graph node.

    package_agent writes these documents even when ``project_graph.json`` later
    drops the ``image_`` / ``video_`` / ``sound_`` rows. The still prompt lives
    in the ``prompt: |-`` block; the picture cid is a wikilink on ``picture``.
    """
    raw = str(text or "").lstrip("\ufeff")
    if raw.startswith("---"):
        raw = raw[3:]
    fields: dict[str, str] = {}
    lines = raw.splitlines()
    index = 0
    while index < len(lines):
        line = lines[index]
        if line.strip() == "---":
            break
        if not line.strip() or line.lstrip().startswith("#") or ":" not in line:
            index += 1
            continue
        key, _, rest = line.partition(":")
        key = key.strip()
        rest = rest.strip()
        if not key:
            index += 1
            continue
        if rest in ("|-", "|", ">"):
            block: list[str] = []
            index += 1
            while index < len(lines):
                nxt = lines[index]
                if nxt.startswith("  "):
                    block.append(nxt[2:])
                    index += 1
                    continue
                if nxt.strip() == "" and block:
                    block.append("")
                    index += 1
                    continue
                break
            fields[key] = "\n".join(block).strip("\n")
            continue
        fields[key] = _unwrap_wikilink(rest)
        index += 1
    cid = _unwrap_wikilink(fields.get("id") or fields.get("cid") or "")
    if not cid:
        return None
    return {
        "cid": cid,
        "type": str(fields.get("type") or cid.split("_", 1)[0] or "").strip(),
        "wave": str(fields.get("wave") or "").strip().strip('"'),
        "fields": {
            "prompt": str(fields.get("prompt") or "").strip(),
            "picture": _unwrap_wikilink(fields.get("picture") or ""),
            "of": _unwrap_wikilink(fields.get("of") or ""),
            "kind": str(fields.get("kind") or fields.get("type") or "").strip(),
        },
    }


def map_leaf_nodes(sandbox_dir: Path | str) -> list[dict[str, Any]]:
    """Wave-8 media leaves that survive as ``map/*.md`` after the JSON export."""
    root = Path(sandbox_dir)
    nodes: list[dict[str, Any]] = []
    seen: set[str] = set()
    for kind in _MAP_LEAF_KINDS:
        folder = path_for_io(root / "map" / kind, force=True)
        if not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.md")):
            try:
                parsed = _parse_map_leaf_markdown(path.read_text(encoding="utf-8"))
            except OSError:
                continue
            node = parsed
            if node is None:
                stem = path.stem.strip()
                if not stem.startswith(("image_", "video_", "sound_")):
                    continue
                picture = stem.split("_", 1)[1] if "_" in stem else ""
                node = {
                    "cid": stem,
                    "type": kind,
                    "wave": "8",
                    "fields": {
                        "prompt": "",
                        "picture": picture,
                        "of": "",
                        "kind": kind,
                    },
                }
            cid = str(node.get("cid") or "").strip()
            if not cid or cid in seen:
                continue
            seen.add(cid)
            nodes.append(node)
    return nodes


def _with_map_leaves(
    payload: dict[str, Any] | None, sandbox_dir: Path | str
) -> dict[str, Any] | None:
    """Append map-document leaves the JSON / store export dropped."""
    extra = map_leaf_nodes(sandbox_dir)
    if not extra or not isinstance(payload, dict):
        return payload
    existing = _node_cids(payload)
    new = [
        node
        for node in extra
        if str(node.get("cid") or "").strip()
        and str(node.get("cid") or "").strip() not in existing
    ]
    if not new:
        return payload
    merged = dict(payload)
    merged["nodes"] = list(payload.get("nodes") or []) + new
    return merged


def _load_packaged_graph_files(
    sandbox_dir: Path | str, scope: str | None = None
) -> dict[str, Any] | None:
    """Prefer the active scope's package, then media leaves/richest graph."""
    graph_dir = path_for_io(Path(sandbox_dir) / "graph", force=True)
    # Story Atom's own scope token first: a ``film`` project's export is ``project_graph.feature-length.json``.
    for active_scope in export_scopes(scope):
        scoped_path = graph_dir / f"project_graph.{active_scope}.json"
        if scoped_path.is_file():
            try:
                payload = json.loads(scoped_path.read_text(encoding="utf-8"))
            except (OSError, UnicodeError, json.JSONDecodeError):
                payload = None
            if isinstance(payload, dict) and payload.get("nodes"):
                # This scoped export belongs to the current Morpheus project.
                # The unscoped file remains the outline checkpoint and must not
                # win simply because it was written by an earlier wave.
                return _with_map_leaves(payload, sandbox_dir)
    candidates = [graph_dir / "project_graph.json"]
    candidates.extend(sorted(graph_dir.glob("project_graph.*.json")))
    sb = Path(sandbox_dir)
    for parent_lvl in [sb.parent, sb.parents[1] if len(sb.parents) > 1 else None]:
        if parent_lvl is not None:
            cg = parent_lvl / "graph" / "project_graph.json"
            if cg not in candidates:
                candidates.append(cg)
    fallback: dict[str, Any] | None = None
    fallback_score = -1
    selected: dict[str, Any] | None = None
    for path in candidates:
        if not path.is_file():
            continue
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            continue
        if not isinstance(payload, dict) or not payload.get("nodes"):
            continue
        if any(
            str(node.get("cid") or "").startswith("image_")
            for node in payload["nodes"]
            if isinstance(node, dict)
        ):
            selected = payload
            break
        score = sum(authored_prefix_counts(_node_cids(payload)).values())
        if fallback is None or score > fallback_score:
            fallback = payload
            fallback_score = score
    return _with_map_leaves(selected or fallback, sandbox_dir)


def load_project_graph(
    sandbox_dir: Path | str, scope: str | None = None
) -> dict[str, Any] | None:
    """Load the sandbox package, falling back to a scope-suffixed export.

    Story Atom writes ``project_graph.json`` and a scoped sibling
    (``project_graph.short-film.json`` / ``.comic.json`` / ``.trailer.json``).
    The scoped export is the completed package: it alone carries the wave-8
    media leaves, and ``image_`` is where the assembled render prompt lives.
    The base file stops at the authored nodes, so reading it meant every frame
    was rendered from a prompt Morpheus re-composed rather than the one Story
    Atom packaged.

    Prefer whichever candidate carries those leaves; otherwise the file with
    the most stage-3/4 authored nodes. When ``store.db`` is still ahead of
    every JSON sibling, project the checkpoint over the lagging export so
    gates cannot fail a wave that already landed.

    Wave-8 ``map/image/*.md`` (and video/sound siblings) are merged last.
    Live 2026-08-14: Orchids had 61 packaged stills on disk and zero ``image_``
    rows in either JSON sibling, so stage 4 re-ran and the render never fired.
    """
    sandbox = Path(sandbox_dir)
    active_scope = _normalise_scope(scope) or _project_scope_for_sandbox(sandbox)
    cache = _GRAPH_READ_SCOPE_CACHE.get()
    cache_key = f"{sandbox.resolve()}::{active_scope or ''}"
    if cache is not None and cache_key in cache:
        return cache[cache_key]

    refreshed = (refresh_project_graph_if_store_ahead(sandbox, active_scope)
                 if active_scope is not None else refresh_project_graph_if_store_ahead(sandbox))
    graph = refreshed if refreshed is not None else _load_packaged_graph_files(sandbox, active_scope)
    graph = _with_map_leaves(graph, sandbox)
    if cache is not None:
        cache[cache_key] = graph
    return graph


# Keys that carry machine ids / structural refs. Rehydration must NEVER overwrite
# these — only add parallel display companions (see ``_display_field_name``).
_STRUCTURAL_REF_KEYS = frozenset(
    {
        "ages",
        "events",
        "narratives",
        "participants",
        "dialogue",
        "principals",
        "sub_locations",
        "genotype",
        "lane",
        "of",
        "parent",
        "location",
        "cast_id",
        "from",
        "to",
        "chr_events",
        "actors",
        "objects",
        "between",
        "chr_id",
        "holds",
        "themes",
        # Beat / frame / dialogue pointers (must stay machine ids)
        "scene_id",
        "evt_id",
        "event_id",
        "speaker",
        "addressee",
        "cast_present",
        "props_present",
        "source_events",
        "subjects",
        "prop_id",
        "movements",
    }
)

# Friendly display companions when rehydration expands an identity field.
_DISPLAY_FIELD_ALIASES: dict[str, str] = {
    "name": "display_name",
    "scene_id": "scene_name_display",
    "speaker": "speaker_display",
    "cast_id": "cast_name_display",
    "location": "location_name_display",
    "addressee": "addressee_display",
    "cast_present": "cast_present_display",
    "principals": "principals_display",
    "narratives": "narratives_display",
    "genotype": "genotype_display",
    "participants": "participants_display",
    "dialogue": "dialogue_display",
    "events": "events_display",
    "ages": "ages_display",
    "subjects": "subjects_display",
}


def _display_field_name(key: str) -> str:
    return _DISPLAY_FIELD_ALIASES.get(key, f"{key}_display")


def _is_empty(value: Any) -> bool:
    return value in (None, "", [], {}, ())


def _values_differ(raw: Any, rehyd: Any) -> bool:
    if _is_empty(raw) or _is_empty(rehyd):
        return False
    return raw != rehyd


def merge_raw_and_rehydrated_fields(
    fields: dict[str, Any],
    re_fields: dict[str, Any],
    *,
    machine_cid: str,
) -> dict[str, Any]:
    """Merge SA raw + rehydrated fields without identity overwrite.

    Contract (what rehydration *should* be):
    * Raw ``fields`` own machine ids and structural refs.
    * Rehydration **adds** expanded prose / display companions.
    * Rehydration must **not** replace ``cast_mei`` with ``"Mei"`` on the same key.

    When a rehydrated value collides with a non-empty raw value (especially
    structural ids), the raw value is kept and the rehydrated form is stored on
    a parallel display key (``speaker_display``, ``scene_name_display``, …).
    """
    merged: dict[str, Any] = dict(fields)

    for key, re_val in re_fields.items():
        if key in {"cid", "id"}:
            # Never take identity from rehydration; cid is the node machine id.
            continue

        raw_val = fields.get(key)
        structural = key in _STRUCTURAL_REF_KEYS

        if structural:
            # Keep machine id; stash human form if rehydration expanded it.
            if not _is_empty(raw_val):
                if _values_differ(raw_val, re_val):
                    display_key = _display_field_name(key)
                    if _is_empty(merged.get(display_key)):
                        merged[display_key] = re_val
                # raw already set on merged via dict(fields)
                continue
            # Raw missing structural value — only accept rehyd if it still looks
            # like a machine id (cast_/scene_/loc_/dlg_/…); else display-only.
            if isinstance(re_val, str) and (
                re_val.startswith(
                    (
                        "cast_",
                        "scene_",
                        "loc_",
                        "subloc_",
                        "dlg_",
                        "beat_",
                        "frame_",
                        "prop_",
                        "nar_",
                        "age_",
                        "state_",
                        "evt_",
                        "chr_",
                        "ke_",
                        "spc_",
                    )
                )
            ):
                merged[key] = re_val
            elif not _is_empty(re_val):
                display_key = _display_field_name(key)
                if _is_empty(merged.get(display_key)):
                    merged[display_key] = re_val
            continue

        # Non-structural: fill empties; never clobber non-empty raw.
        if _is_empty(raw_val):
            if not _is_empty(re_val):
                merged[key] = re_val
            continue

        if _values_differ(raw_val, re_val):
            # e.g. name already set but rehyd has a longer display form
            display_key = _display_field_name(key)
            if _is_empty(merged.get(display_key)):
                merged[display_key] = re_val
            # Prefer explicit display_name for human name
            if key == "name" and _is_empty(merged.get("display_name")):
                merged["display_name"] = re_val

    # Identity is always the top-level machine cid (never a display name).
    merged["cid"] = machine_cid
    merged["id"] = machine_cid
    return merged


_NODE_META_KEYS = frozenset(
    {
        "cid",
        "id",
        "type",
        "fields",
        "rehydrated",
        "wave",
        "authored_by",
        "run",
        "scope",
        "tags",
        "created_at",
        "updated_at",
    }
)


def _project_nodes_by_prefix(graph: dict[str, Any], prefix: str) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for node in graph.get("nodes") or []:
        if not isinstance(node, dict):
            continue
        cid = str(node.get("cid") or node.get("id") or "")
        if not cid.startswith(prefix):
            continue
        fields = node.get("fields") if isinstance(node.get("fields"), dict) else {}
        if not fields:
            # Flat node (tests / simplified exports): lift non-meta keys.
            fields = {
                key: value
                for key, value in node.items()
                if key not in _NODE_META_KEYS and value not in (None, "")
            }
        rehyd = node.get("rehydrated") if isinstance(node.get("rehydrated"), dict) else {}
        re_fields = rehyd.get("fields") if isinstance(rehyd.get("fields"), dict) else {}
        out.append(merge_raw_and_rehydrated_fields(fields, re_fields, machine_cid=cid))
    return out


def _nodes_by_prefix(graph: dict[str, Any], prefix: str) -> list[dict[str, Any]]:
    """Flatten nodes of one cid-prefix into field dicts for translate.

    Rehydration is additive display only — see :func:`merge_raw_and_rehydrated_fields`.

    Accepts both package-export shape (``fields`` bag on the node) and flat
    fixture/test nodes (top-level keys). Flat keys other than package metadata
    are treated as authored fields.

    Inside a read scope the per-prefix projection is memoised. A composite read
    such as a workspace snapshot asks for the same prefixes thousands of times
    (every picture resolves its own leaves and dialogue), and re-merging the
    whole node list each time is what pushed mature projects past the Studio's
    open timeout. Rows are handed out as per-call shallow copies, which is the
    same ownership the uncached path gives: a fresh top-level dict whose nested
    values still belong to the graph.
    """
    cache = _NODE_PROJECTION_CACHE.get()
    if cache is None:
        return _project_nodes_by_prefix(graph, prefix)
    entry = cache.get(id(graph))
    if entry is None or entry[0] is not graph:
        # Hold the graph in the entry so its id cannot be recycled by another
        # object while this projection is still cached.
        entry = (graph, {})
        cache[id(graph)] = entry
    rows = entry[1].get(prefix)
    if rows is None:
        rows = _project_nodes_by_prefix(graph, prefix)
        entry[1][prefix] = rows
    return [dict(row) for row in rows]


def _first(graph: dict[str, Any], prefix: str) -> dict[str, Any]:
    rows = _nodes_by_prefix(graph, prefix)
    return rows[0] if rows else {}


def _age_physiological(age: dict[str, Any]) -> dict[str, Any]:
    """Map SA age body fields into a physiological bag without inventing text."""
    existing = age.get("physiological")
    phys: dict[str, Any] = dict(existing) if isinstance(existing, dict) else {}
    for key in (
        "band",
        "build",
        "height",
        "face",
        "hair",
        "marks",
        "eyes",
        "skin",
        "body",
        "voice",
    ):
        val = age.get(key)
        if val not in (None, "") and key not in phys:
            phys[key] = val
    return phys


def _picture_light_and_atmosphere(item: dict[str, Any]) -> tuple[str, str]:
    """``(time_of_day, atmosphere)`` from a picture unit's light/weather bags.

    v1.5 resolves the world -> scene -> beat cascade onto the picture as
    ``light`` {hour, light} and ``weather`` {weather}, where translate reads
    ``time_of_day`` / ``atmosphere``. Shared by film frames and comic panels so
    a panel is not left without an hour just because it is not a film frame.
    """
    light = item.get("light") if isinstance(item.get("light"), dict) else {}
    weather = item.get("weather") if isinstance(item.get("weather"), dict) else {}
    atmosphere = "; ".join(
        bit
        for bit in (
            str(light.get("light") or "").strip(),
            str(weather.get("weather") or "").strip(),
        )
        if bit
    )
    return str(light.get("hour") or "").strip(), atmosphere


def _harvest_chronicle(
    event_ids: list[str],
    chr_by_id: dict[str, dict[str, Any]],
    *,
    cast_present: list[str],
    props_present: list[str],
    sublocations: list[str],
    dialogue_ids: list[str],
    location: Any,
) -> Any:
    """Fold chr_ participants/dialogue into a container's own contents.

    A v1.5 scene (and a trailer cut) cites chronicle rows and states nothing
    else itself, so its cast, props, sub-spaces and spoken lines all live on
    the chr_ nodes. Returns the resolved location, mutating the lists in place.
    """
    for eid in event_ids:
        chr_node = chr_by_id.get(str(eid))
        if not chr_node:
            continue
        for part in chr_node.get("participants") or []:
            pref = str(part)
            if pref.startswith(("cast_", "xtr_", "crd_")) and pref not in cast_present:
                cast_present.append(pref)
            elif pref.startswith("loc_") and not location:
                location = pref
            elif pref.startswith("prop_") and pref not in props_present:
                props_present.append(pref)
            elif pref.startswith("subloc_") and pref not in sublocations:
                sublocations.append(pref)
        for did in chr_node.get("dialogue") or []:
            text = str(did)
            if text.startswith(("spk_", "dlgx_", "dlg_")) and text not in dialogue_ids:
                dialogue_ids.append(text)
    return location


def _parent_from_edges(item: dict[str, Any], graph: dict[str, Any]) -> str:
    """Resolve belongs_to parent cid for subloc/cast links from graph edges."""
    cid = str(item.get("cid") or item.get("id") or "")
    for edge in graph.get("edges") or []:
        if not isinstance(edge, dict):
            continue
        if str(edge.get("from_cid") or "") == cid and str(edge.get("type") or "") in {
            "belongs_to",
            "in",
            "of",
        }:
            return str(edge.get("to_cid") or "")
    for edge in item.get("edges") or []:
        if not isinstance(edge, dict):
            continue
        if str(edge.get("type") or "") in {"belongs_to", "in", "of"}:
            return str(edge.get("to") or "")
    return ""


def project_world(graph: dict[str, Any]) -> dict[str, Any]:
    """Shape expected by ``_world_node`` / cast-location loaders."""
    aes = _first(graph, "aes_")
    vis = _first(graph, "vis_")
    spc_nodes = _nodes_by_prefix(graph, "spc_")
    spc = spc_nodes[0] if spc_nodes else {}
    spc_by_cid = {str(s.get("cid") or ""): s for s in spc_nodes}
    age_nodes = {str(a.get("cid") or ""): a for a in _nodes_by_prefix(graph, "age_")}
    state_nodes = {str(s.get("cid") or ""): s for s in _nodes_by_prefix(graph, "state_")}
    subloc_nodes = {str(s.get("cid") or ""): s for s in _nodes_by_prefix(graph, "subloc_")}

    # v1.5 states are first-class ``state_`` nodes that point UP at their owner
    # (``cast_id`` + ``age_id`` on the node, plus a belongs_to edge) rather than
    # being listed DOWN on the age. Reading only ``age.states`` therefore dropped
    # every wardrobe state Story Atom authored -- the studio showed empty cast
    # cards, no state variants rendered, and cast[].states stayed empty, which
    # is what left the phase-4 references gate unable to open.
    #
    # Index them by owner so each projected age carries its own states.
    states_by_age: dict[str, list[dict[str, Any]]] = {}
    states_by_cast: dict[str, list[dict[str, Any]]] = {}
    for state in state_nodes.values():
        owner_age = str(state.get("age_id") or "").strip()
        owner_cast = str(state.get("cast_id") or "").strip() or _parent_from_edges(state, graph)
        if owner_age:
            states_by_age.setdefault(owner_age, []).append(state)
        elif owner_cast:
            states_by_cast.setdefault(owner_cast, []).append(state)

    def _project_state(state: dict[str, Any]) -> dict[str, Any]:
        """v1.5 state node -> the state shape ``translate`` consumes.

        ``_state_machine_id`` reads ``id``/``state_id`` (the package carries the
        machine id as ``cid``), and wardrobe is a flat channel bag here where the
        legacy shape nested it under ``custom``.
        """
        cid = str(state.get("cid") or state.get("id") or "").strip()
        projected = dict(state)
        projected["id"] = cid or str(state.get("name") or "")
        projected["state_id"] = projected["id"]
        return projected

    cast_rows = []
    for item in _nodes_by_prefix(graph, "cast_"):
        ages = item.get("ages") if isinstance(item.get("ages"), list) else []
        resolved_ages: list[dict[str, Any]] = []
        for age_ref in ages or []:
            if isinstance(age_ref, dict):
                aid = str(age_ref.get("cid") or age_ref.get("id") or "")
                base = dict(age_nodes.get(aid, age_ref))
                base.update({k: v for k, v in age_ref.items() if v not in (None, "")})
            else:
                aid = str(age_ref)
                base = dict(age_nodes.get(aid, {"id": aid, "cid": aid}))
            states_raw = base.get("states") if isinstance(base.get("states"), list) else []
            states: list[dict[str, Any]] = []
            for st in states_raw:
                if isinstance(st, dict):
                    states.append(st)
                else:
                    sid = str(st)
                    states.append(state_nodes.get(sid, {"id": sid, "name": sid}))
            if not states:
                # v1.5: the age lists nothing; its states point back at it.
                owned = states_by_age.get(aid) or states_by_cast.get(
                    str(item.get("cid") or item.get("id") or "")
                ) or []
                states = [_project_state(st) for st in owned]
            phys = _age_physiological(base)
            label = (
                str(base.get("label") or base.get("name") or base.get("band") or aid).strip()
            )
            resolved_ages.append(
                {
                    **base,
                    "id": base.get("cid") or base.get("id") or aid,
                    "cid": base.get("cid") or aid,
                    "label": label,
                    "name": label,
                    "physiological": phys,
                    "states": states,
                }
            )

        genotype_raw = item.get("genotype")
        genotype: dict[str, Any]
        species = str(item.get("species") or "").strip()
        if isinstance(genotype_raw, dict):
            genotype = {str(k): v for k, v in genotype_raw.items() if v not in (None, "")}
            species = species or str(genotype.get("species") or "").strip()
        elif isinstance(genotype_raw, str) and genotype_raw.strip():
            # Machine id (spc_human) or rehydrated name — keep both when possible.
            gkey = genotype_raw.strip()
            genotype = {"species": gkey}
            if gkey in spc_by_cid:
                species = species or str(
                    spc_by_cid[gkey].get("name") or spc_by_cid[gkey].get("cid") or gkey
                )
                genotype["species_id"] = gkey
            else:
                species = species or gkey
        else:
            genotype = {}

        color = item.get("color") if isinstance(item.get("color"), dict) else {}
        # Preserve voice / role / station in genotype bag (CastNode has no freeform
        # slot for them) without inventing values — only copy what SA authored.
        for key in (
            "role",
            "station",
            "gender",
            "branch",
            "pitch",
            "timbre",
            "tone",
            "delivery",
            "disposition",
            "under_pressure",
            "wants",
            "avoids",
            "moral_line",
            "humour",
            "tells",
            "contradiction",
        ):
            val = item.get(key)
            if val not in (None, "") and key not in genotype:
                genotype[key] = val

        # Shell summary = station only; role is its own field.
        role = str(item.get("role") or "").strip()
        station = str(item.get("station") or "").strip()
        tier_hint = str(item.get("tier") or "").strip()
        cast_rows.append(
            {
                "id": item.get("cid") or item.get("id"),
                "name": item.get("name") or "",
                "role": role,
                "station": station,
                "tier": tier_hint,
                "branch": item.get("branch") or "",
                "species": species,
                "genotype": genotype,
                "phenotype": {str(k): str(v) for k, v in color.items() if v not in (None, "")},
                "ages": resolved_ages,
                "description": station,
            }
        )

    # Crowd plates (crd_) and walk-on extras (xtr_) — map 1:1 onto cast rows.
    # SA already authored appearance / how_many / place; do not invent ages.
    for item in _nodes_by_prefix(graph, "crd_"):
        cid = str(item.get("cid") or item.get("id") or "").strip()
        if not cid:
            continue
        appearance = str(item.get("appearance") or item.get("description") or "").strip()
        label = str(item.get("label") or item.get("name") or cid).strip()
        how_many = str(item.get("how_many") or "").strip()
        station_bits = [bit for bit in (how_many, appearance) if bit]
        genotype: dict[str, Any] = {}
        graw = item.get("genotype")
        if isinstance(graw, str) and graw.strip():
            genotype = {"species": graw.strip()}
        elif isinstance(graw, dict):
            genotype = {str(k): v for k, v in graw.items() if v not in (None, "")}
        for key in ("branch", "scale", "occasion"):
            val = item.get(key)
            if isinstance(val, str) and val.strip():
                genotype[key] = val.strip()
        place = item.get("place")
        if isinstance(place, dict) and place.get("expression"):
            genotype["place"] = str(place.get("expression")).strip()
        elif isinstance(place, str) and place.strip():
            genotype["place"] = place.strip()
        cast_rows.append(
            {
                "id": cid,
                "name": label,
                "role": "crowd",
                "station": " · ".join(station_bits) if station_bits else label,
                "tier": "crowd",
                "branch": str(item.get("branch") or "group"),
                "species": str(genotype.get("species") or ""),
                "genotype": genotype,
                "phenotype": {},
                "ages": [],
                "description": appearance or label,
            }
        )
    for item in _nodes_by_prefix(graph, "xtr_"):
        cid = str(item.get("cid") or item.get("id") or "").strip()
        if not cid:
            continue
        label = str(item.get("label") or item.get("name") or cid).strip()
        appearance = str(item.get("appearance") or item.get("description") or "").strip()
        role = str(item.get("role") or "extra").strip()
        genotype = {}
        graw = item.get("genotype")
        if isinstance(graw, str) and graw.strip():
            genotype = {"species": graw.strip()}
        cast_rows.append(
            {
                "id": cid,
                "name": label,
                "role": role,
                "station": appearance or label,
                "tier": "extra",
                "branch": str(item.get("branch") or "extra"),
                "species": str(genotype.get("species") or ""),
                "genotype": genotype,
                "phenotype": {},
                "ages": [],
                "description": appearance or label,
            }
        )

    locations = []
    for item in _nodes_by_prefix(graph, "loc_"):
        loc_id = str(item.get("cid") or item.get("id") or "")
        raw_subs = item.get("sub_locations") if isinstance(item.get("sub_locations"), list) else []
        interior_subs: list[dict[str, Any]] = []
        exterior_subs: list[dict[str, Any]] = []
        # Prefer full subloc_ nodes (machine ids + descriptions + radial views).
        for sub_ref in raw_subs:
            if isinstance(sub_ref, dict):
                sid = str(sub_ref.get("cid") or sub_ref.get("id") or "")
                sub = dict(subloc_nodes.get(sid, sub_ref))
            else:
                sid = str(sub_ref)
                sub = dict(subloc_nodes.get(sid, {"id": sid, "cid": sid, "name": sid}))
            sid = str(sub.get("cid") or sub.get("id") or sid)
            sub_row = {
                "id": sid,
                "cid": sid,
                "name": sub.get("name") or sid,
                "description": sub.get("description") or "",
            }
            # Carry radial/orbital prose if present (view keys).
            for vk in (
                "northwest_view",
                "north_view",
                "northeast_view",
                "southeast_view",
                "south_view",
                "southwest_view",
                "west_view",
                "east_view",
                "radial",
                "orbital",
                "entrance",
            ):
                if sub.get(vk) not in (None, "", {}):
                    sub_row[vk] = sub.get(vk)
            if sub.get("has_exterior") and not sub.get("has_interior"):
                exterior_subs.append(sub_row)
            else:
                interior_subs.append(sub_row)

        # Also attach any subloc edged to this loc but missing from sub_locations list.
        for sid, sub in subloc_nodes.items():
            parent = _parent_from_edges(sub, graph)
            if parent != loc_id:
                continue
            if any(str(s.get("cid") or s.get("id")) == sid for s in interior_subs + exterior_subs):
                continue
            sub_row = {
                "id": sid,
                "cid": sid,
                "name": sub.get("name") or sid,
                "description": sub.get("description") or "",
            }
            for vk in ("radial", "orbital", "entrance"):
                if sub.get(vk) not in (None, "", {}):
                    sub_row[vk] = sub.get(vk)
            interior_subs.append(sub_row)

        loc_payload: dict[str, Any] = {
            "id": loc_id,
            "name": item.get("name") or "",
            "description": item.get("description") or "",
            "scale": item.get("scale") or "",
            "facing": item.get("facing") or "",
            "sub_locations": [str(s.get("cid") or s.get("id")) for s in interior_subs + exterior_subs],
        }
        # SA direction views — pass through, do not invent compass renames.
        for vk in ("radial", "orbital", "entrance", "has_interior", "has_exterior"):
            if item.get(vk) not in (None, "", {}):
                loc_payload[vk] = item.get(vk)
        if exterior_subs:
            loc_payload["exterior"] = {"sub_locations": exterior_subs}
        if interior_subs:
            loc_payload["interior"] = {"sub_locations": interior_subs}
        locations.append(loc_payload)

    # v1.5 calls a prop's states "modes": the prop lists mode_ ids and each
    # mode_ node carries name / appearance / cause plus a belongs_to edge.
    # Dropping them left every prop stateless, and a stateless prop renders
    # NOTHING -- _render_prop_state_grid returns early because a prop's single
    # image IS its all-states grid -- so the Props tab had no art to show and
    # the references gate skipped the prop check vacuously.
    mode_nodes = {str(m.get("cid") or ""): m for m in _nodes_by_prefix(graph, "mode_")}
    modes_by_prop: dict[str, list[dict[str, Any]]] = {}
    for mode in mode_nodes.values():
        owner = str(mode.get("prop_id") or "").strip() or _parent_from_edges(mode, graph)
        if owner:
            modes_by_prop.setdefault(owner, []).append(mode)

    def _project_mode(mode: dict[str, Any]) -> dict[str, Any]:
        cid = str(mode.get("cid") or mode.get("id") or "").strip()
        projected = dict(mode)
        projected["id"] = cid or str(mode.get("name") or "")
        projected["state_id"] = projected["id"]
        # translate reads `operation` for the state trigger; v1.5 says `cause`.
        if not projected.get("operation"):
            projected["operation"] = mode.get("cause") or ""
        return projected

    props = []
    for item in _nodes_by_prefix(graph, "prop_"):
        prop_cid = str(item.get("cid") or item.get("id") or "")
        declared = [
            mode_nodes[str(ref)]
            for ref in (item.get("modes") or [])
            if not isinstance(ref, dict) and str(ref) in mode_nodes
        ]
        declared.extend(
            ref for ref in (item.get("modes") or []) if isinstance(ref, dict)
        )
        resolved = declared or modes_by_prop.get(prop_cid) or []
        props.append(
            {
                "id": prop_cid,
                "name": item.get("name") or "",
                "description": item.get("description") or "",
                "function": item.get("function") or "",
                "states": [_project_mode(mode) for mode in resolved],
            }
        )
    principles = []
    for index, p in enumerate(aes.get("principles") or []):
        if isinstance(p, str) and p.strip():
            principles.append({"tag": f"p{index+1}", "description": p.strip()})
        elif isinstance(p, dict):
            principles.append(p)
    # Aesthetic qualities are authored content — fold into principles when list of objects.
    for index, q in enumerate(aes.get("qualities") or []):
        if isinstance(q, dict):
            name = str(q.get("name") or "").strip()
            shows = str(q.get("shows_as") or q.get("description") or "").strip()
            text = f"{name}: {shows}".strip(": ").strip() if name or shows else ""
            if text:
                principles.append({"tag": f"q{index+1}", "description": text})
        elif isinstance(q, str) and q.strip():
            principles.append({"tag": f"q{index+1}", "description": q.strip()})

    species_enum = []
    species_custom = []
    for node in spc_nodes:
        species_enum.append(str(node.get("name") or node.get("cid") or "species"))
        species_custom.append(node)
    if not species_enum and spc:
        species_enum.append(str(spc.get("name") or spc.get("cid") or "species"))
        species_custom = [spc]

    world_description_parts = [
        str(vis.get("register") or "").strip(),
        str(vis.get("signature_image") or "").strip(),
        str(aes.get("register") or "").strip(),
    ]
    world_description = " ".join(p for p in world_description_parts if p)

    return {
        "world": {
            "era": str(aes.get("period_characteristics") or aes.get("register") or ""),
            "advancements": str(aes.get("advancements") or ""),
            "description": world_description,
            "principles": principles,
            "species": {
                "enum": species_enum,
                "custom": species_custom,
            },
            "visual_register": str(vis.get("register") or aes.get("register") or ""),
            "palette": str(vis.get("palette") or ""),
            "texture": str(vis.get("texture") or ""),
            "light_behaviour": str(vis.get("light_behaviour") or ""),
        },
        "cast": cast_rows,
        "locations": locations,
        "props": props,
    }


def project_story(graph: dict[str, Any]) -> dict[str, Any]:
    syn = _first(graph, "syn_")
    ke_rows = _nodes_by_prefix(graph, "ke_")
    chr_rows = _nodes_by_prefix(graph, "chr_")
    nar_rows = _nodes_by_prefix(graph, "nar_")
    dlg_rows = _nodes_by_prefix(graph, "dlg_")
    key_events: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    def _event_summary(item: dict[str, Any]) -> str:
        for key in (
            "description",
            "summary",
            "what",
            "line",
            "why",
            "weight",
            "premise",
        ):
            text = str(item.get(key) or "").strip()
            if text:
                return text
        return ""

    for index, item in enumerate(ke_rows):
        eid = str(item.get("cid") or item.get("id") or f"evt_{index + 1}")
        if eid in seen_ids:
            continue
        seen_ids.add(eid)
        key_events.append({"id": eid, "summary": _event_summary(item)})

    # Chronology events (chr_*) are first-class action units scenes cite — always
    # surface them. Prefer line text so summaries are not empty when ke.why alone
    # was the only prior source.
    for index, item in enumerate(chr_rows[:40]):
        eid = str(item.get("cid") or item.get("id") or f"chr_{index + 1}")
        if eid in seen_ids:
            continue
        seen_ids.add(eid)
        key_events.append({"id": eid, "summary": _event_summary(item)})

    narratives = []
    for item in nar_rows:
        narratives.append(
            {
                "id": item.get("cid") or item.get("id"),
                "title": item.get("title") or item.get("name") or "",
                "synopsis": item.get("description")
                or item.get("synopsis")
                or item.get("spine")
                or "",
                "events": item.get("events") or [],
                "principals": item.get("principals") or [],
                "themes": item.get("themes") or [],
                "resolution": item.get("resolution") or "",
            }
        )
    # Extracted lines (dlg_) and wave-3.2 authored lines (dlgx_) both ship as
    # first-class dialogue. Frames/panels reference both by id; dropping dlgx_
    # was a silent translate loss (balloons never lettered).
    dialogue = []
    seen_dlg: set[str] = set()
    for item in [*dlg_rows, *_nodes_by_prefix(graph, "dlgx_"), *_nodes_by_prefix(graph, "spk_")]:
        cid = str(item.get("cid") or item.get("id") or "").strip()
        if not cid or cid in seen_dlg:
            continue
        seen_dlg.add(cid)
        speaker = str(
            item.get("speaker") or item.get("who") or item.get("cast_id") or ""
        ).strip()
        dialogue.append(
            {
                "id": cid,
                "cast_id": speaker if speaker.startswith("cast_") else "",
                "speaker": speaker,
                "speaker_name": item.get("speaker_name") or "",
                "text": item.get("text") or item.get("line") or "",
                "line": item.get("line") or item.get("text") or "",
                "excerpt": item.get("excerpt") or item.get("evidence"),
                "delivery": item.get("delivery") or item.get("mode") or "",
                "note": item.get("delivery") or item.get("note") or "",
            }
        )

    # Preserve full synopsis channels as a single logline-preferring string while
    # keeping secondary SA fields available for story body if premise alone is thin.
    premise = str(syn.get("premise") or "").strip()
    follows = str(syn.get("follows") or "").strip()
    turns_on = str(syn.get("turns_on") or "").strip()
    changes = str(syn.get("changes") or "").strip()
    logline = premise or follows or str(syn.get("logline") or "").strip()
    # If only secondary fields exist, concatenate without inventing connectors.
    if not logline:
        logline = " ".join(p for p in (follows, turns_on, changes) if p)

    return {
        "logline": logline,
        "follows": follows,
        "turns_on": turns_on,
        "changes": changes,
        "key_events": key_events,
        "narratives": narratives,
        "dialogue": dialogue,
    }


def project_entities(graph: dict[str, Any]) -> dict[str, Any]:
    """Enrichment bag — cast ages/states already merged into world cast when possible."""
    return {"cast": {}, "locations": {}, "props": {}}


def project_scenes(graph: dict[str, Any]) -> list[dict[str, Any]]:
    chr_by_id = {str(c.get("cid") or ""): c for c in _nodes_by_prefix(graph, "chr_")}
    scenes = []
    for item in _nodes_by_prefix(graph, "scene_"):
        event_ids = [str(e) for e in (item.get("events") or []) if e]
        cast_present = list(item.get("cast_present") or [])
        location = item.get("location")
        # A v1.5 scene cites chronicle rows and states nothing else itself, so
        # its props, its sub-spaces and its spoken lines all live on the chr_
        # participants/dialogue. Harvesting only cast_ and loc_ left every
        # scene with no prop_ids, no sublocation_ids and no dialogue_ids.
        props_present = list(item.get("props_present") or [])
        sublocations: list[str] = []
        dialogue_ids = list(item.get("dialogue") or [])
        location = _harvest_chronicle(
            event_ids,
            chr_by_id,
            cast_present=cast_present,
            props_present=props_present,
            sublocations=sublocations,
            dialogue_ids=dialogue_ids,
            location=location,
        )
        summary = str(item.get("summary") or "").strip()
        act = str(item.get("act_position") or "").strip()
        if not summary and act:
            summary = act
        scenes.append(
            {
                "id": item.get("cid") or item.get("id"),
                "number": item.get("number") or item.get("delivery_order"),
                "title": item.get("title") or "",
                "summary": summary,
                "events": event_ids,
                "location": location,
                "cast_present": cast_present,
                "props_present": props_present,
                "dialogue": dialogue_ids,
                "sublocations": sublocations,
                "narratives": item.get("narratives") or [],
                # Explicit entity bag for translate._scene_nodes
                "entities": {
                    "cast": cast_present,
                    "locations": [location] if location else [],
                    "props": props_present,
                    "sublocations": sublocations,
                },
                "narrative_edges": item.get("narratives") or [],
            }
        )
    # Trailer cuts may stand in for scenes. A cut cites chronicle rows exactly
    # as a scene does, so it needs the same harvest -- without it a trailer's
    # cuts carried no props, no sub-spaces and no dialogue.
    if not scenes:
        for item in _nodes_by_prefix(graph, "cut_"):
            cut_event_ids = [str(e) for e in (item.get("events") or []) if e]
            cast_present = list(item.get("cast_present") or [])
            props_present = list(item.get("props_present") or [])
            sublocations: list[str] = []
            dialogue_ids = list(item.get("dialogue") or [])
            location = _harvest_chronicle(
                cut_event_ids,
                chr_by_id,
                cast_present=cast_present,
                props_present=props_present,
                sublocations=sublocations,
                dialogue_ids=dialogue_ids,
                location=item.get("location"),
            )
            scenes.append(
                {
                    "id": item.get("cid") or item.get("id"),
                    "number": item.get("delivery_order") or item.get("number"),
                    "title": item.get("title") or item.get("cid") or "",
                    "summary": item.get("summary") or item.get("description") or "",
                    "events": cut_event_ids,
                    "location": location,
                    "cast_present": cast_present,
                    "props_present": props_present,
                    "sublocations": sublocations,
                    "dialogue": dialogue_ids,
                    "narratives": item.get("narratives") or [],
                    "entities": {
                        "cast": cast_present,
                        "locations": [location] if location else [],
                        "props": props_present,
                        "sublocations": sublocations,
                    },
                    "narrative_edges": item.get("narratives") or [],
                }
            )
    return scenes


def project_beats(graph: dict[str, Any]) -> dict[str, Any]:
    by_scene: dict[str, list[dict[str, Any]]] = {}
    # A v1.5 beat lists its events as cids; the prose, the cast/prop state
    # bindings, the spoken lines and the space all live on the evt_ nodes.
    # translate keeps only dict events, so an unexpanded id list read as "this
    # beat has no events": no cast_states, no prop_states, no dialogue_ids, and
    # initial/resolving_action fell back to the beat's intent.
    event_nodes = {str(e.get("cid") or ""): e for e in _nodes_by_prefix(graph, "evt_")}

    def _expand_event(ref: Any) -> dict[str, Any] | None:
        if isinstance(ref, dict):
            return ref
        node = event_nodes.get(str(ref))
        if node is None:
            return None
        cast_age_state = _normalize_cast_age_state_list(
            node.get("cast_age_state") or node.get("subjects") or []
        )
        prop_state = _normalize_prop_state_list(
            node.get("prop_state") or node.get("props") or []
        )
        return {
            **node,
            # v1.5 edges are a belongs_to list; the legacy event shape used
            # `edges` as a dict bag (edges.dialogue). Keep the raw list under a
            # distinct key so translate's dict access does not blow up.
            "edges": {},
            "node_edges": node.get("edges") or [],
            "id": node.get("cid") or node.get("id"),
            "cast_age_state": cast_age_state,
            "prop_state": prop_state,
            # The bag shape translate's _ingest_entity_bag walks to build the
            # beat's cast_states / prop_states bindings.
            "entities": {
                "present": {
                    "cast_age_state": cast_age_state,
                    "prop_state": prop_state,
                }
            },
            "visible": {"cast_age_state": cast_age_state, "prop_state": prop_state},
            "entities_visible": cast_age_state,
            "props_visible": prop_state,
            "dialogue": node.get("dialogue") or [],
        }

    for item in _nodes_by_prefix(graph, "beat_"):
        # Machine scene id only (rehydration may expand titles into scene_id).
        scene_id = str(item.get("scene_id") or item.get("of") or "").strip()
        if not scene_id.startswith("scene_"):
            # Recover from beat cid: beat_scene_0001_0001 → scene_0001
            cid = str(item.get("cid") or item.get("id") or "")
            parts = cid.split("_")
            if len(parts) >= 3 and parts[0] == "beat" and parts[1] == "scene":
                scene_id = f"scene_{parts[2]}"
            else:
                scene_id = "scene_unknown"
        beat_row = {
            "id": item.get("cid") or item.get("id"),
            "order": item.get("delivery_order") or item.get("order"),
            "delivery_order": item.get("delivery_order"),
            "intent": item.get("intent") or "",
            "events": [
                expanded
                for expanded in (
                    _expand_event(ref)
                    for ref in (item.get("events") or item.get("source_events") or [])
                )
                if expanded is not None
            ],
            "dialogue": item.get("dialogue") or [],
            "dialogue_block": item.get("dialogue_block") or [],
            "cast_present": item.get("cast_present") or [],
            "movements": item.get("movements") or [],
            "description": item.get("intent") or item.get("description") or "",
            # String event ids from SA — expand later if only cids present.
            "source_events": item.get("source_events") or item.get("events") or [],
            # Comic page_agent stamps page geometry on the beat; pages accumulate
            # by layout.page in translate_stage3.
            "layout": item.get("layout") if isinstance(item.get("layout"), dict) else {},
        }
        # v1 beats.json shape: by_scene[scene_id] = { beats: [...] }
        bucket = by_scene.setdefault(
            scene_id,
            {"parent_scene_id": scene_id, "beats": []},
        )
        if isinstance(bucket, list):
            # Defensive: older callers expected a bare list.
            bucket = {"parent_scene_id": scene_id, "beats": bucket}
            by_scene[scene_id] = bucket
        bucket.setdefault("beats", []).append(beat_row)
    return {"by_scene": by_scene}


def _frame_parent_ids(item: dict[str, Any]) -> tuple[str, str]:
    """Derive (parent_scene_id, parent_beat_id) from frame cid / evt_id."""
    cid = str(item.get("cid") or item.get("id") or "")
    evt = str(item.get("evt_id") or item.get("event_id") or "").strip()
    parent_scene = str(item.get("parent_scene_id") or item.get("scene_id") or "").strip()
    parent_beat = str(item.get("parent_beat_id") or item.get("beat_id") or "").strip()

    if not parent_scene.startswith("scene_") and cid.startswith("frame_scene_"):
        # frame_scene_0001_0001 → scene_0001
        parts = cid.split("_")
        if len(parts) >= 3 and parts[1] == "scene":
            parent_scene = f"scene_{parts[2]}"

    if not parent_beat.startswith("beat_") and evt.startswith("evt_beat_"):
        # evt_beat_scene_0001_0001_0001 → beat_scene_0001_0001
        body = evt[len("evt_") :]
        parts = body.split("_")
        if len(parts) >= 5 and parts[0] == "beat":
            parent_beat = "_".join(parts[:-1])
        elif body.startswith("beat_"):
            parent_beat = body

    if not parent_beat.startswith("beat_") and cid.startswith("frame_scene_"):
        # frame_scene_0001_0001 → beat_scene_0001_0001 (frame ordinal = beat ordinal)
        parts = cid.split("_")
        if len(parts) >= 4 and parts[1] == "scene":
            parent_beat = f"beat_scene_{parts[2]}_{parts[3]}"

    return parent_scene, parent_beat


def _packaged_prompts(graph: dict[str, Any]) -> dict[str, str]:
    """``picture id -> assembled render prompt`` from the wave-8 image_ leaves.

    package_agent assembles the prompt Story Atom intends a picture to be drawn
    from -- composition, focus, staging, the aesthetic register and its
    restraint clauses -- and keys it by ``picture`` (a frame_ or panel_ cid).
    Morpheus re-composed its own from shot/angle/view + composition and this
    was never read, so the register and restraint never reached the renderer.
    """
    prompts: dict[str, str] = {}
    for node in _nodes_by_prefix(graph, "image_"):
        picture = str(node.get("picture") or node.get("of") or "").strip()
        text = str(node.get("prompt") or "").strip()
        if picture and text:
            prompts.setdefault(picture, text)
    return prompts


def _packaged_media_leaves(graph: dict[str, Any]) -> dict[str, dict[str, str]]:
    """``picture id -> {sound, ambience, motion}`` from the other wave-8 leaves.

    ``sound_`` carries the bed Story Atom wrote for the picture (ambience,
    effects, who speaks); ``video_`` carries a per-picture motion block. Both
    were packaged and neither had anywhere to land.

    ``video_.video_prompt`` is deliberately NOT read here: it is the wave-9
    container brief fanned onto every leaf in the container -- identical across
    them -- and the clip path already consumes that same brief through
    ``load_sa_video_prompt_export`` to plan groups and durations.
    """
    out: dict[str, dict[str, str]] = {}
    for node in _nodes_by_prefix(graph, "sound_"):
        picture = str(node.get("picture") or node.get("of") or "").strip()
        if not picture:
            continue
        row = out.setdefault(picture, {})
        row.setdefault("sound", str(node.get("prompt") or "").strip())
        row.setdefault("ambience", str(node.get("ambience") or "").strip())
    for node in _nodes_by_prefix(graph, "video_"):
        picture = str(node.get("picture") or node.get("of") or "").strip()
        if not picture:
            continue
        out.setdefault(picture, {}).setdefault(
            "motion", str(node.get("prompt") or "").strip()
        )
    return out


def project_frames(graph: dict[str, Any]) -> list[dict[str, Any]]:
    packaged = _packaged_prompts(graph)
    leaves = _packaged_media_leaves(graph)
    chr_by_id = {str(row.get("cid") or ""): row for row in _nodes_by_prefix(graph, "chr_")}
    frames = []
    for item in _nodes_by_prefix(graph, "frame_"):
        parent_scene, parent_beat = _frame_parent_ids(item)
        composition = str(item.get("composition") or "").strip()
        focus = str(item.get("focus") or "").strip()
        shot_bits = [
            bit
            for bit in (
                str(item.get("shot") or "").strip(),
                str(item.get("angle") or "").strip(),
                str(item.get("view") or "").strip(),
            )
            if bit
        ]
        shot_description = composition or focus
        if shot_bits and shot_description:
            shot_description = f"{', '.join(shot_bits)}. {shot_description}"
        elif shot_bits:
            shot_description = ", ".join(shot_bits)

        # Subjects may be cast_age_state tokens ("cast_x at age_y [in state_z]"),
        # objects, or bare cast ids. Normalize so translate builds cast_blocking.
        # Frames commonly point at their authored chronicle rather than
        # repeating its participants. This is an explicit Story Atom pointer,
        # not a Morpheus inference: project the named chr_ row before building
        # visibility/reference bindings.
        subjects = list(item.get("subjects") or [])
        props = list(item.get("props") or [])
        dialogue = list(item.get("dialogue") or [])
        location = _harvest_chronicle(
            [str(item.get("evt_id") or item.get("event_id") or "")],
            chr_by_id,
            cast_present=subjects,
            props_present=props,
            sublocations=[],
            dialogue_ids=dialogue,
            location=item.get("location"),
        )
        cast_age_state = _normalize_cast_age_state_list(
            item.get("cast_age_state") or subjects
        )
        prop_state = _normalize_prop_state_list(item.get("prop_state") or props)
        position = item.get("position") if isinstance(item.get("position"), dict) else {}

        # v1.5 resolves the world -> scene -> beat cascade onto the frame as
        # `light` {hour, light} and `weather` {weather}. Translate was reading
        # `time_of_day` / `atmosphere`, which v1.5 never writes, so every frame
        # went to the renderer with no hour and no atmosphere at all -- 92/92
        # empty on the orchid-florist sandbox despite SA authoring all of them.
        time_of_day, atmosphere = _picture_light_and_atmosphere(item)
        picture_id = str(item.get("cid") or item.get("id") or "")

        frames.append(
            {
                "id": item.get("cid") or item.get("id"),
                "time_of_day": time_of_day,
                "atmosphere": atmosphere,
                "packaged_prompt": packaged.get(picture_id, ""),
                "packaged_sound_prompt": leaves.get(picture_id, {}).get("sound", ""),
                "packaged_sound_ambience": leaves.get(picture_id, {}).get("ambience", ""),
                "packaged_motion_prompt": leaves.get(picture_id, {}).get("motion", ""),
                "delivery_order": item.get("delivery_order"),
                "evt_id": item.get("evt_id") or item.get("event_id"),
                "event_id": item.get("evt_id") or item.get("event_id"),
                "parent_scene_id": parent_scene,
                "parent_beat_id": parent_beat,
                "location": location,
                "shot": item.get("shot"),
                "angle": item.get("angle"),
                "view": item.get("view"),
                "composition": composition,
                "shot_description": shot_description,
                "subjects": subjects,
                "cast_age_state": cast_age_state,
                "prop_state": prop_state,
                "props": props,
                "dialogue": dialogue,
                "dialogue_block": item.get("dialogue_block")
                if isinstance(item.get("dialogue_block"), list)
                else [],
                "focus": focus,
                "motion_phase": item.get("motion_phase"),
                "light": item.get("light"),
                "weather": item.get("weather"),
                "position": position,
                "visible": {
                    "cast_age_state": cast_age_state,
                    "prop_state": prop_state,
                },
                "entities_visible": cast_age_state,
                "props_visible": prop_state,
                "camera": {
                    "angle": item.get("angle") or "",
                    "focus": focus,
                    "facing_direction": item.get("view") or item.get("bearing") or "",
                },
            }
        )
    # Comic panels are the picture unit (wave 5 panel_agent). Project them as
    # frames so MW translate + page render see one picture list with the same
    # dialogue / cast blocking shape film frames use.
    if not frames:
        # SA authors the page itself (wave 4) with its own number; the panel cid
        # was being parsed for it instead, which silently gives up on a
        # page_scene_0001_0002 style id. The authored number wins.
        page_numbers: dict[str, int] = {}
        for page in _nodes_by_prefix(graph, "page_"):
            cid = str(page.get("cid") or page.get("id") or "")
            try:
                number = int(page.get("number"))
            except (TypeError, ValueError):
                continue
            if cid and number > 0:
                page_numbers[cid] = number
        for item in _nodes_by_prefix(graph, "panel_"):
            parent_scene, parent_beat, parent_page, layout = _panel_parent_ids(item)
            if parent_page in page_numbers:
                layout["page"] = page_numbers[parent_page]
            composition = str(
                item.get("composition") or item.get("description") or ""
            ).strip()
            focus = str(item.get("focus") or "").strip()
            subjects = item.get("subjects") or []
            # Panel agent authors cast_age_state / prop_state (string tokens or
            # objects). Fold into the film-frame ``visible`` bag so translate
            # ``_frame_visibility`` builds FrameCastBlocking the same way.
            cast_age_state = _normalize_cast_age_state_list(
                item.get("cast_age_state") or subjects
            )
            prop_state = _normalize_prop_state_list(item.get("prop_state") or [])
            dialogue = item.get("dialogue") if isinstance(item.get("dialogue"), list) else []
            dialogue_block = (
                item.get("dialogue_block")
                if isinstance(item.get("dialogue_block"), list)
                else []
            )
            panel_time_of_day, panel_atmosphere = _picture_light_and_atmosphere(item)
            frames.append(
                {
                    "id": item.get("cid") or item.get("id"),
                    "delivery_order": item.get("delivery_order") or item.get("order"),
                    "evt_id": item.get("evt_id") or item.get("event_id") or "",
                    "event_id": item.get("evt_id") or item.get("event_id") or "",
                    "time_of_day": panel_time_of_day,
                    "atmosphere": panel_atmosphere,
                    "packaged_prompt": packaged.get(
                        str(item.get("cid") or item.get("id") or ""), ""
                    ),
                    "packaged_sound_prompt": leaves.get(
                        str(item.get("cid") or item.get("id") or ""), {}
                    ).get("sound", ""),
                    "packaged_sound_ambience": leaves.get(
                        str(item.get("cid") or item.get("id") or ""), {}
                    ).get("ambience", ""),
                    "packaged_motion_prompt": leaves.get(
                        str(item.get("cid") or item.get("id") or ""), {}
                    ).get("motion", ""),
                    "parent_scene_id": parent_scene,
                    "parent_beat_id": parent_beat,
                    "parent_page_id": parent_page,
                    "layout": layout,
                    "location": item.get("location"),
                    "shot": item.get("shot") or "panel",
                    "angle": item.get("angle") or "",
                    "view": item.get("view") or "",
                    "composition": composition,
                    "description": str(item.get("description") or "").strip(),
                    "size": str(item.get("size") or "").strip(),
                    "shape": str(item.get("shape") or "").strip(),
                    "shot_description": composition or focus,
                    "subjects": subjects,
                    "cast_age_state": cast_age_state,
                    "prop_state": prop_state,
                    "props": item.get("props") or [],
                    # Comic panel speech: [{id, lettering}] and/or dialogue_block.
                    "dialogue": dialogue,
                    "dialogue_block": dialogue_block,
                    "sfx_lettering": item.get("sfx_lettering") or [],
                    "focus": focus,
                    "visible": {
                        "cast_age_state": cast_age_state,
                        "prop_state": prop_state,
                    },
                    "entities_visible": cast_age_state,
                    "props_visible": prop_state,
                    "camera": {
                        "angle": item.get("angle") or "",
                        "focus": focus,
                        "facing_direction": item.get("view") or "",
                    },
                }
            )
    return frames


def _normalize_cast_age_state_list(raw: Any) -> list[dict[str, Any]]:
    """Panel ``cast_age_state`` tokens → dicts for frame visibility / blocking.

    A v1.5 event carries ONE token as a bare string ("cast_mei at
    age_mei_adolescent in state_mei_rehearsal"), not a list, and returning []
    for it left every beat with no cast_states or prop_states at all.
    """
    if isinstance(raw, str):
        raw = [raw] if raw.strip() else []
    out: list[dict[str, Any]] = []
    if not isinstance(raw, (list, tuple)):
        return out
    for entry in raw:
        if isinstance(entry, dict):
            cast_id = str(
                entry.get("cast_id") or entry.get("id") or entry.get("cid") or ""
            ).strip()
            if not cast_id:
                continue
            out.append(
                {
                    "cast_id": cast_id,
                    "age_id": str(entry.get("age_id") or "").strip(),
                    "state_id": str(entry.get("state_id") or "state").strip() or "state",
                    "action": str(entry.get("action") or "").strip(),
                    "appearance_note": str(entry.get("appearance_note") or "").strip(),
                    "position": entry.get("position")
                    if isinstance(entry.get("position"), dict)
                    else {},
                }
            )
            continue
        text = str(entry or "").strip()
        if not text:
            continue
        # "cast_ren at age_ren_grown in state_ren_walked_the_sea_wall"
        # or film frames: "cast_mei at age_mei_adolescent" (state optional)
        m = re.match(
            r"((?:cast|xtr|crd)_[\w]+)(?:\s+at\s+(age_[\w]+))?(?:\s+in\s+(state_[\w]+))?",
            text,
            flags=re.IGNORECASE,
        )
        if m and m.group(1):
            out.append(
                {
                    "cast_id": m.group(1),
                    "age_id": m.group(2) or "",
                    "state_id": m.group(3) or "state",
                }
            )
            continue
        if text.startswith(("cast_", "xtr_", "crd_")):
            # Bare id with trailing junk stripped at first space
            cast_id = text.split()[0]
            out.append({"cast_id": cast_id, "age_id": "", "state_id": "state"})
    return out


def _normalize_prop_state_list(raw: Any) -> list[dict[str, Any]]:
    # As with cast_age_state, a v1.5 event states one prop token as a string.
    if isinstance(raw, str):
        raw = [raw] if raw.strip() else []
    out: list[dict[str, Any]] = []
    if not isinstance(raw, (list, tuple)):
        return out
    for entry in raw:
        if isinstance(entry, dict):
            prop_id = str(
                entry.get("prop_id") or entry.get("id") or entry.get("cid") or ""
            ).strip()
            if prop_id:
                out.append(
                    {
                        "prop_id": prop_id,
                        "state_id": str(entry.get("state_id") or "state").strip()
                        or "state",
                        "note": str(entry.get("note") or "").strip(),
                    }
                )
            continue
        text = str(entry or "").strip()
        if not text:
            continue
        # "prop_ledger in mode_ledger_shut" or "prop_ledger"
        m = re.match(r"(prop_[\w]+)(?:\s+in\s+(\w+))?", text, flags=re.IGNORECASE)
        if m:
            out.append(
                {
                    "prop_id": m.group(1),
                    "state_id": m.group(2) or "state",
                    "note": "",
                }
            )
    return out


def _panel_parent_ids(
    item: dict[str, Any],
) -> tuple[str, str, str, dict[str, Any]]:
    """Derive (scene, beat, page, layout) for a comic ``panel_`` node."""
    cid = str(item.get("cid") or item.get("id") or "")
    parent_page = str(
        item.get("page_id") or item.get("parent_page_id") or item.get("of") or ""
    ).strip()
    parent_scene = str(item.get("parent_scene_id") or item.get("scene_id") or "").strip()
    parent_beat = str(item.get("parent_beat_id") or item.get("beat_id") or "").strip()
    layout: dict[str, Any] = {}
    if isinstance(item.get("layout"), dict):
        layout = dict(item["layout"])

    # panel_page_0001_0003 → page_0001
    if not parent_page.startswith("page_") and cid.startswith("panel_page_"):
        parts = cid.split("_")
        # panel, page, 0001, 0003
        if len(parts) >= 3 and parts[1] == "page":
            parent_page = f"page_{parts[2]}"

    # page_0001 → recover page number for PageNode layout
    if parent_page.startswith("page_"):
        tail = parent_page[len("page_") :]
        try:
            layout.setdefault("page", int(tail))
        except ValueError:
            # page_scene_0001_0002 style — keep string id only
            pass

    # panel_page_… may still lack beat; keep empty so translate can place via page
    if not parent_scene.startswith("scene_"):
        for key in ("scene_id", "parent_scene_id", "of"):
            raw = str(item.get(key) or "").strip()
            if raw.startswith("scene_"):
                parent_scene = raw
                break
        if not parent_scene and "scene_" in cid:
            i = cid.find("scene_")
            bits = cid[i:].split("_")
            if len(bits) >= 2:
                parent_scene = f"scene_{bits[1]}"

    if not parent_beat.startswith("beat_"):
        for key in ("beat_id", "parent_beat_id", "evt_id"):
            raw = str(item.get(key) or "").strip()
            if raw.startswith("beat_"):
                parent_beat = raw
                break
            if raw.startswith("evt_beat_"):
                parent_beat = raw[len("evt_") :]
                # evt_beat_scene_0001_0001_0001 → beat_scene_0001_0001
                parts = parent_beat.split("_")
                if len(parts) >= 5 and parts[0] == "beat":
                    parent_beat = "_".join(parts[:-1])
                break

    return parent_scene, parent_beat, parent_page, layout


def _clean(value: Any) -> str:
    return str(value or "").strip()


def _rows(value: Any) -> list[Any]:
    return [item for item in value] if isinstance(value, (list, tuple)) else []


def project_story_brief(graph: dict[str, Any]) -> dict[str, Any]:
    """Everything the Outline surface shows, read straight off the SA graph.

    This is a READ, not an authoring pass. Story Atom has already written the
    synopsis, the narrative spine, the themes, the aesthetic register and the
    chronicle — and it ships a rehydrated copy of each where the machine ids
    are replaced by the names a person recognises ("Lira finds sealed brass
    tube washed up on the shore at dawn"). ``_nodes_by_prefix`` hands back that
    merged form, so nothing here re-derives prose the vendor already produced.

    The chronicle (``chr_``) rows are the outline items: one readable line per
    beat of story time, in lane order.
    """
    syn = _first(graph, "syn_")
    aes = _first(graph, "aes_")

    narratives = [
        {
            "id": _clean(row.get("cid")),
            "title": _clean(row.get("title")),
            "spine": _clean(row.get("spine")),
            "resolution": _clean(row.get("resolution")),
        }
        for row in _nodes_by_prefix(graph, "nar_")
    ]

    themes = [
        {
            "id": _clean(row.get("cid")),
            "name": _clean(row.get("name")),
            "statement": _clean(row.get("statement")),
        }
        for row in _nodes_by_prefix(graph, "thm_")
    ]

    items: list[dict[str, Any]] = []
    for row in _nodes_by_prefix(graph, "chr_"):
        # The merge keeps the authored value on the key and parks the
        # rehydrated human form on a `_display` companion, so the readable
        # sentence ("Lira finds sealed brass tube …") is on ``line_display``
        # while ``line`` still carries the machine ids. The outline is for a
        # person, so show the display form and fall back to the raw one.
        line = _clean(row.get("line_display") or row.get("line"))
        if not line:
            # Never drop a chronicle row silently: an id with no readable line
            # still belongs on the outline, labelled by its id, so a vendor gap
            # shows up as a visible item rather than a shorter list.
            line = _clean(row.get("cid")) or "(unnamed moment)"
        extent = _rows(row.get("extent"))
        items.append(
            {
                "id": _clean(row.get("cid")),
                "line": line,
                "lane": _clean(row.get("lane_display") or row.get("lane")),
                "grain": _clean(row.get("grain")),
                # Names when the vendor rehydrated them, ids otherwise.
                "participants": [
                    _clean(item)
                    for item in _rows(row.get("participants_display") or row.get("participants"))
                    if _clean(item)
                ],
                "start": extent[0] if extent else None,
                "end": extent[-1] if extent else None,
                "order": row.get("lane_seq"),
            }
        )
    items.sort(key=lambda item: (item.get("order") is None, item.get("order") or 0, item["id"]))

    return {
        "synopsis": {
            "premise": _clean(syn.get("premise")),
            "follows": _clean(syn.get("follows")),
            "turnsOn": _clean(syn.get("turns_on")),
            "changes": _clean(syn.get("changes")),
            "costs": _clean(syn.get("costs")),
            "endsOn": _clean(syn.get("ends_on")),
        },
        "counts": {
            "cast": len(_nodes_by_prefix(graph, "cast_")),
            "props": len(_nodes_by_prefix(graph, "prop_")),
            "locations": len(_nodes_by_prefix(graph, "loc_")),
        },
        "narratives": narratives,
        "themes": themes,
        "aesthetic": {
            "register": _clean(aes.get("register")),
            "qualities": [
                _clean(item.get("name")) if isinstance(item, dict) else _clean(item)
                for item in _rows(aes.get("qualities"))
            ],
        },
        "items": items,
    }


def project_source_grid(sandbox_dir: Path | str) -> dict[int, str]:
    """v1.5 ``source/grid.json`` rows → line number map."""
    path = Path(sandbox_dir) / "source" / "grid.json"
    if not path.is_file():
        return {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return {}
    lines: dict[int, str] = {}
    for row in payload.get("rows") or []:
        if not isinstance(row, dict):
            continue
        try:
            number = int(row.get("r"))
        except (TypeError, ValueError):
            continue
        lines[number] = str(row.get("text") or "").rstrip()
    return lines
