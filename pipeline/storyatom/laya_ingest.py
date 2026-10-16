"""Local Laya-pipeline ingest: raw script text -> Story Atom v1.5 sandbox.

The Laya temporal-scanning engine (TypeScript, dependency-free, runs on Node)
scans a screenplay linearly and exports a graph JSON: standing points (T_n)
with exact token spans, time pockets (TP_k beats), and canonical ranked nodes
with coalesced aliases. This module maps that export into the
``storyatom.graph/v1.5`` projection that :mod:`pipeline.storyatom.v15_graph`
already loads, so the rest of Morpheus (graph handle, consumption, media
handlers) reads a Laya-authored story through the same contract as any other
Story Atom package.

Authorship boundary: the Laya engine is the author; Morpheus only consumes.
Mock extractor heads cap entity/relation precision until laya-storyatom-v1
ships — consume in hybrid mode (graph as index, source spans as evidence).
"""

from __future__ import annotations

import json
import logging
import subprocess
import uuid
from pathlib import Path
from typing import Any

from pipeline.storyatom.v15_graph import write_project_graph

LOGGER = logging.getLogger(__name__)

LAYA_GRAPH_FORMAT = "storyatom.graph/v1.5"
AUTHORED_BY = "laya_local_ingest"
_SCHEMA_SQL = Path(__file__).with_name("store_schema.sql")
GRID_ROW_WIDTH = 72

# Laya category -> v1.5 cid prefix. props/wardrobe have no established v1.5
# prefix yet; they are emitted as prop/wrd and downstream field coverage is
# an open mapping (see docs/laya-local-ingest.md).
_CATEGORY_PREFIX = {
    "characters": "cast",
    "locations": "loc",
    "props": "prop",
    "wardrobe": "wrd",
}

_GUID_NS = uuid.uuid5(uuid.NAMESPACE_URL, "https://houseepoch.dev/laya-local-ingest")


def _guid(key: str) -> str:
    """Deterministic guid so re-ingesting the same script is idempotent."""
    return str(uuid.uuid5(_GUID_NS, key))


def _slug(node_id: str) -> str:
    return node_id.split(":")[-1].strip().lower().replace(" ", "_") or "unnamed"


def _node_type(node: dict[str, Any]) -> str:
    return _CATEGORY_PREFIX.get(str(node.get("category") or ""), "ke")


def _entity_node(node: dict[str, Any], run_id: str) -> dict[str, Any]:
    cid = f"{_node_type(node)}_{_slug(node['node_id'])}"
    notes = node.get("semantic_notes") or {}
    return {
        "guid": _guid(f"node:{node['node_id']}"),
        "cid": cid,
        "type": _node_type(node),
        "wave": "1",
        "scope": None,
        "authored_by": AUTHORED_BY,
        "run": run_id,
        "version": 1,
        "fields": {
            "cid": cid,
            "tags": {
                "wave": "1",
                "kind": "declare",
                "attested": "observed",
                "authored_by": AUTHORED_BY,
                "laya_level": str(node.get("level") or ""),
                "laya_rank": str(node.get("specificity_rank") or ""),
            },
            "display_name": node.get("display_name") or "",
            "aliases": [a for a in (node.get("akas") or []) if not str(a).startswith("L")],
            "temporal_presence": len(node.get("time_points") or []),
            "first_point": (node.get("time_points") or [None])[0],
            "last_point": (node.get("time_points") or [None])[-1],
            "note_excerpt": next(iter(notes.values()), ""),
        },
    }


def laya_to_v15(laya_graph: dict[str, Any], run_id: str | None = None) -> dict[str, Any]:
    """Map a Laya engine export into a storyatom.graph/v1.5 projection."""
    run_id = run_id or str(uuid.uuid4())
    points = laya_graph.get("standingTimePoints") or []
    pockets = laya_graph.get("timePockets") or []
    entities = laya_graph.get("canonicalGraphNodes") or []
    point_by_id = {p.get("time_id"): p for p in points}

    nodes: list[dict[str, Any]] = []
    edges: list[dict[str, Any]] = []
    edge_id = 0

    def add_edge(from_cid: str, to_cid: str, etype: str, evidence: str = "",
                 span_from: int | None = None, span_to: int | None = None) -> None:
        nonlocal edge_id
        edge_id += 1
        edges.append({
            "id": edge_id,
            "from_cid": from_cid,
            "to_cid": to_cid,
            "type": etype,
            "evidence": evidence,
            "span_from": span_from,
            "span_to": span_to,
            "authored_by": AUTHORED_BY,
            "run": run_id,
        })

    # Entities (characters / locations / props / wardrobe).
    cid_of: dict[str, str] = {}
    for node in entities:
        v15 = _entity_node(node, run_id)
        cid_of[node["node_id"]] = v15["cid"]
        nodes.append(v15)

    # Time pockets -> scene nodes (the story's beats, in story order).
    for idx, pocket in enumerate(pockets):
        cid = f"scene_tp_{idx + 1:03d}"
        members = pocket.get("member_time_ids") or []
        nodes.append({
            "guid": _guid(f"pocket:{idx}:{pocket.get('pocket_id')}"),
            "cid": cid,
            "type": "scene",
            "wave": "1",
            "scope": None,
            "authored_by": AUTHORED_BY,
            "run": run_id,
            "version": 1,
            "fields": {
                "cid": cid,
                "tags": {"wave": "1", "kind": "interpret", "authored_by": AUTHORED_BY},
                "seq": idx + 1,
                "pocket_id": pocket.get("pocket_id") or "",
                "location": pocket.get("location") or "",
                "member_count": len(members),
                "viewer_perspectives": pocket.get("viewer_perspectives") or [],
                "digest": pocket.get("l6_expression_digest") or "",
            },
        })
        for tid in members:
            add_edge(cid, f"ke_{tid.lower()}", "contains", evidence=tid)

    # Standing points -> ke (key event) nodes with exact token spans.
    for point in points:
        tid = point.get("time_id") or ""
        cid = f"ke_{tid.lower()}"
        nodes.append({
            "guid": _guid(f"point:{tid}"),
            "cid": cid,
            "type": "ke",
            "wave": "1",
            "scope": None,
            "authored_by": AUTHORED_BY,
            "run": run_id,
            "version": 1,
            "fields": {
                "cid": cid,
                "tags": {"wave": "1", "kind": "declare", "authored_by": AUTHORED_BY},
                "time_id": tid,
                "span_from": point.get("global_token_start"),
                "span_to": point.get("global_token_end"),
                "viewer_perspective": point.get("viewer_perspective") or "unknowing",
                "excerpt": (point.get("raw_50_tokens") or "")[:160],
            },
        })
        for node_id in point.get("minted_or_touched_nodes") or []:
            target = cid_of.get(node_id)
            if target:
                add_edge(cid, target, "touches", evidence=tid,
                         span_from=point.get("global_token_start"),
                         span_to=point.get("global_token_end"))

    # Entity relations -> typed edges with span evidence.
    for node in entities:
        src = cid_of.get(node["node_id"])
        if not src:
            continue
        for rel in node.get("relationships") or []:
            dst = cid_of.get(rel.get("target_node_id") or "")
            if not dst:
                continue
            point = point_by_id.get(rel.get("time_id") or "")
            add_edge(src, dst, str(rel.get("relation") or "related_to"),
                     evidence=str(rel.get("time_id") or ""),
                     span_from=(point or {}).get("global_token_start"),
                     span_to=(point or {}).get("global_token_end"))

    by_type: dict[str, int] = {}
    for node in nodes:
        by_type[node["type"]] = by_type.get(node["type"], 0) + 1

    return {
        "format": LAYA_GRAPH_FORMAT,
        "counts": {"nodes": len(nodes), "edges": len(edges), "by_type": by_type},
        "nodes": nodes,
        "edges": edges,
    }


def run_laya_engine(script_path: Path | str, engine_dir: Path | str,
                    out_json: Path | str, micro_token_size: int = 50,
                    lookback: int | None = None) -> Path:
    """Run the TypeScript Laya engine over a script via Node (24+)."""
    cmd = ["node", "samples/run_demo.ts", str(script_path), str(micro_token_size)]
    if lookback is not None:
        cmd.append(str(lookback))
    LOGGER.info("laya engine: %s (cwd=%s)", " ".join(cmd), engine_dir)
    subprocess.run(cmd, cwd=str(engine_dir), check=True)
    produced = Path(engine_dir) / "samples" / "output" / (
        Path(str(script_path)).stem
        + ("" if micro_token_size == 50 else f"_micro{micro_token_size}")
        + "_graph.json"
    )
    if not produced.is_file():
        raise FileNotFoundError(f"laya engine did not produce {produced}")
    out = Path(out_json)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(produced.read_text(encoding="utf-8"), encoding="utf-8")
    return out


def author_store(sandbox_dir: Path | str, payload: dict[str, Any],
                 project: str) -> Path:
    """Write the v1.5 canonical store (store.db) from a projection payload.

    Laya becomes the authoring path: store.db is truth, the projection is
    derived from the same payload, and every node write leaves a patches row
    (kind=write) so the audit surface stays intact. Spans on edges are Laya
    token offsets (the v1.5 convention is source rows; both are integer
    ranges — see docs/laya-local-ingest.md).
    """
    import sqlite3
    from datetime import datetime, timezone

    sandbox = Path(sandbox_dir)
    store = sandbox / "store.db"
    if store.exists():
        store.unlink()
    created_at = datetime.now(timezone.utc).isoformat()

    con = sqlite3.connect(store)
    try:
        con.executescript(_SCHEMA_SQL.read_text(encoding="utf-8"))
        con.executemany(
            "INSERT INTO nodes (guid, cid, project, run, type, wave, scope, "
            "authored_by, version, is_current, fields, body, locked, stale, "
            "stale_reason, cid_history, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, '', '[]', 0, '', '[]', ?)",
            [
                (
                    n["guid"], n["cid"], project, n["run"], n["type"],
                    str(n.get("wave") or "1"), n.get("scope"),
                    n.get("authored_by") or AUTHORED_BY,
                    int(n.get("version") or 1),
                    json.dumps(n.get("fields") or {}, ensure_ascii=False),
                    created_at,
                )
                for n in payload.get("nodes") or []
            ],
        )
        con.executemany(
            "INSERT INTO edges (project, from_cid, to_cid, type, evidence, "
            "span_from, span_to, authored_by, run) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    project, e["from_cid"], e["to_cid"], e["type"],
                    e.get("evidence") or "", e.get("span_from"), e.get("span_to"),
                    e.get("authored_by") or AUTHORED_BY, e.get("run") or "",
                )
                for e in payload.get("edges") or []
            ],
        )
        con.executemany(
            "INSERT INTO patches (project, node_cid, field, before, after, "
            "author, kind, run, at) VALUES (?, ?, ?, NULL, ?, ?, 'write', ?, ?)",
            [
                (
                    project, n["cid"], "fields",
                    json.dumps(n.get("fields") or {}, ensure_ascii=False),
                    f"agent:{AUTHORED_BY}", n["run"], created_at,
                )
                for n in payload.get("nodes") or []
            ],
        )
        con.commit()
    finally:
        con.close()
    LOGGER.info("laya store authored: %s nodes, %s edges -> %s",
                len(payload.get("nodes") or []), len(payload.get("edges") or []), store)
    return store


def write_source_grid(sandbox_dir: Path | str, script_text: str,
                      source_name: str) -> Path:
    """Project the raw script into storyatom.grid/v1.5 so the sandbox is a
    full citizen (source rows addressable the way v1.5 expects)."""
    sandbox = Path(sandbox_dir)
    source_dir = sandbox / "source"
    source_dir.mkdir(parents=True, exist_ok=True)
    (source_dir / source_name).write_text(script_text, encoding="utf-8")
    lines = script_text.splitlines() or [""]
    grid = {
        "format": "storyatom.grid/v1.5",
        "row_width": GRID_ROW_WIDTH,
        "files": [source_name],
        "rows": [
            {
                "r": i + 1,
                "indent": len(line) - len(line.lstrip()),
                "text": line[:GRID_ROW_WIDTH].ljust(GRID_ROW_WIDTH),
                "file": source_name,
            }
            for i, line in enumerate(lines)
        ],
    }
    dest = source_dir / "grid.json"
    dest.write_text(json.dumps(grid, ensure_ascii=False, indent=2) + "\n",
                    encoding="utf-8")
    return dest
def ingest_laya_graph(laya_graph_json: Path | str, sandbox_dir: Path | str,
                      project: str | None = None,
                      script_text: str | None = None,
                      source_name: str = "script.txt",
                      author_store_db: bool = True) -> Path:
    """Write a Laya export into a v1.5 sandbox as the canonical story graph.

    Laya is the authoring path (replacing the v1.5 build): it writes
    ``store.db`` (nodes/edges/patches), the ``graph/project_graph.json``
    projection, and — when ``script_text`` is given — the ``storyatom.grid/v1.5``
    source grid, so every existing consumer (graph handle, consumption,
    loaders) reads the sandbox through the same contract, unchanged.

    Provenance: the raw Laya export is kept under ``source/laya_export.json``.
    """
    sandbox = Path(sandbox_dir)
    laya = json.loads(Path(laya_graph_json).read_text(encoding="utf-8"))
    payload = laya_to_v15(laya)
    project = project or Path(laya_graph_json).stem.replace("_graph", "")
    source_dir = sandbox / "source"
    source_dir.mkdir(parents=True, exist_ok=True)
    (source_dir / "laya_export.json").write_text(
        json.dumps(laya, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if author_store_db:
        author_store(sandbox, payload, project)
    if script_text:
        write_source_grid(sandbox, script_text, source_name)
    dest = write_project_graph(sandbox, payload)
    LOGGER.info("laya ingest: %s nodes, %s edges -> %s",
                payload["counts"]["nodes"], payload["counts"]["edges"], dest)
    return dest
