"""Ask a Story Atom context pack for what a call needs: scoped, budgeted, logged.

A context pack (see `storyatom.context.pack`) is the graph one agent call may read,
kept on disk so a CLI model pulls what it needs instead of receiving all of it inline.
This file runs on the standard library alone; it is stored once in the pooled context
store and every pack's INDEX.md names it:

    python query.py --pack <pack> subgraph "Xiao Hong begging" [--dfs] [--depth 2] [--budget 2000]
    python query.py --pack <pack> search "Xiao Hong begging" [--prefix chr_]
    python query.py --pack <pack> node cast_mei [chr_0012 …]
    python query.py --pack <pack> neighbors cast_mei [--hops 2] [--type participates_in]
    python query.py --pack <pack> path cast_mei loc_flower_shop
    python query.py --pack <pack> community c03          # or: communities
    python query.py --pack <pack> rows r0120-r0180
    python query.py --pack <pack> registry chr_ [--brief] [--from 200]
    python query.py --pack <pack> hubs | stats | index

Every answer is cut at a token budget (`--budget`, ~4 characters a token) with a hint
for the next page, because a CLI truncates long tool output silently. Edges carry
provenance the way Graphify labels them: EXTRACTED (declared by an agent), INFERRED
(an id named in a node's fields), AMBIGUOUS (declared toward an id this pack lacks).
Each call appends one line to the context's queries.jsonl, tagged with the CLI call
that made it (STORYATOM_CALL_ID), so a run can show what every agent actually read.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import time
from collections import Counter, defaultdict, deque
from pathlib import Path

ROW_RE = re.compile(r"^r(\d{4,})\|")
SPAN_RE = re.compile(r"^r?(\d+)(?:\s*[-:]\s*r?(\d+))?$")
WORD_RE = re.compile(r"[A-Za-z0-9À-￿]+(?:'[A-Za-z]+)?")
STOP = frozenset(
    "a an and are as at be by for from has have he her his in is it its of on or she that the their them they this to was were with what who where when how why does did".split()
)
QUERY_LOG = "queries.jsonl"
INDEX_FILE = "INDEX.md"
CHARS_PER_TOKEN = 4
DEFAULT_BUDGET = 2000
NODE_BUDGET = 4000
MAX_BUDGET = 20000
ROWS_PER_CALL = 400
EXTRACTED, INFERRED, AMBIGUOUS = "EXTRACTED", "INFERRED", "AMBIGUOUS"


class Pack:
    """One pack: a v2 manifest over the pooled store, or a v1 folder holding its own files."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        manifest = self.root / "manifest.json"
        self.manifest = json.loads(manifest.read_text(encoding="utf-8")) if manifest.is_file() else None
        # v2 packs live at <context>/packs/<digest>; objects are relative to <context>.
        self.context = self.root.parent.parent if self.manifest else self.root
        self._nodes: dict[str, dict] | None = None
        self._edges: list[tuple[str, str, str, str]] | None = None
        self._rows: list[str] | None = None
        self._communities: dict | None = None

    # ---- loading ---------------------------------------------------------

    def _object(self, rel: str) -> Path:
        return self.context / rel

    @property
    def nodes(self) -> dict[str, dict]:
        if self._nodes is None:
            self._load_graph()
        return self._nodes  # type: ignore[return-value]

    @property
    def edges(self) -> list[tuple[str, str, str, str]]:
        """(from, to, type, provenance), each once."""
        if self._edges is None:
            self._load_graph()
        return self._edges  # type: ignore[return-value]

    def _load_graph(self) -> None:
        nodes: dict[str, dict] = {}
        raw_edges: list[tuple[str, str, str]] = []
        mentions: list[tuple[str, str]] = []
        if self.manifest:
            for prefix, entry in self.manifest.get("namespaces", {}).items():
                data = json.loads(self._object(entry["json"]).read_text(encoding="utf-8"))
                for n in data.get("nodes", []):
                    nodes[n["cid"]] = {"cid": n["cid"], "prefix": prefix, "label": n.get("label", ""), "text": n.get("text", "")}
                    raw_edges += [(n["cid"], to, etype) for etype, to in n.get("edges", [])]
                    mentions += [(n["cid"], m) for m in n.get("mentions", [])]
        else:
            path = self.root / "graph.json"
            data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {"nodes": [], "edges": []}
            for n in data.get("nodes", []):
                nodes[n["cid"]] = n
            for e in data.get("edges", []):
                if e["type"] == "mentions":
                    mentions.append((e["from"], e["to"]))
                else:
                    raw_edges.append((e["from"], e["to"], e["type"]))
        edges, seen = [], set()
        for a, b, etype in raw_edges:
            if (a, b, etype) in seen:
                continue
            seen.add((a, b, etype))
            edges.append((a, b, etype, EXTRACTED if b in nodes else AMBIGUOUS))
        declared = {(a, b) for a, b, _ in raw_edges}
        for a, b in mentions:
            if b in nodes and (a, b) not in declared and (a, b, "mentions") not in seen:
                seen.add((a, b, "mentions"))
                edges.append((a, b, "mentions", INFERRED))
        self._nodes, self._edges = nodes, edges

    @property
    def rows(self) -> list[str]:
        if self._rows is None:
            path = self._object(self.manifest["source"]) if self.manifest else self.root / "source.txt"
            text = path.read_text(encoding="utf-8") if path.is_file() else ""
            self._rows = [line for line in text.splitlines() if ROW_RE.match(line)]
        return self._rows

    @property
    def communities(self) -> dict:
        if self._communities is None:
            path = self.root / "communities.json"
            self._communities = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {"communities": [], "hubs": []}
        return self._communities

    def community_of(self) -> dict[str, str]:
        return {m: c["id"] for c in self.communities.get("communities", []) for m in c.get("members", [])}

    def adjacency(self) -> dict[str, list[tuple[str, str, str, str]]]:
        """cid -> [(direction, type, other, provenance)] over edges between known nodes."""
        adj: dict[str, list[tuple[str, str, str, str]]] = defaultdict(list)
        for a, b, etype, prov in self.edges:
            if b not in self.nodes:
                continue
            adj[a].append(("->", etype, b, prov))
            adj[b].append(("<-", etype, a, prov))
        return adj

    def degree(self) -> Counter:
        deg: Counter[str] = Counter()
        for a, b, _, _ in self.edges:
            if b in self.nodes:
                deg[a] += 1
                deg[b] += 1
        return deg


# ---- ranking -----------------------------------------------------------------

def tokens(text: str) -> list[str]:
    return [w.lower() for w in WORD_RE.findall(text or "") if w.lower() not in STOP]


def _bm25(docs: list[tuple[str, str]], query: str, limit: int) -> list[tuple[float, str]]:
    """Okapi BM25 over (key, text) documents. Deterministic: ties break on key."""
    terms = tokens(query)
    if not terms or not docs:
        return []
    toks = [(key, tokens(text)) for key, text in docs]
    n = len(toks)
    avg = sum(len(t) for _, t in toks) / n or 1.0
    df: Counter[str] = Counter()
    for _, t in toks:
        df.update(set(t))
    scored = []
    for key, t in toks:
        tf = Counter(t)
        score = 0.0
        for term in terms:
            if term not in tf:
                continue
            idf = math.log(1 + (n - df[term] + 0.5) / (df[term] + 0.5))
            score += idf * tf[term] * 2.2 / (tf[term] + 1.2 * (0.25 + 0.75 * len(t) / avg))
        if score > 0:
            scored.append((score, key))
    scored.sort(key=lambda s: (-s[0], s[1]))
    return scored[:limit]


def _node_docs(pack: Pack, prefix: str = "") -> list[tuple[str, str]]:
    # Label and id weigh twice: they name the thing; the text only describes it.
    return [(cid, f"{cid} {n.get('label', '')} {cid} {n.get('label', '')} {n.get('text', '')}")
            for cid, n in pack.nodes.items() if cid.startswith(prefix)]


# ---- output ------------------------------------------------------------------

def _cut(text: str, budget: int, hint: str) -> str:
    limit = max(1, min(int(budget), MAX_BUDGET)) * CHARS_PER_TOKEN
    if len(text) <= limit:
        return text
    return text[:limit].rsplit("\n", 1)[0] + f"\n… cut at ~{budget} tokens; {hint}"


def _label(pack: Pack, cid: str) -> str:
    return (pack.nodes.get(cid) or {}).get("label", "")


# ---- commands ----------------------------------------------------------------

def cmd_index(pack: Pack, args: argparse.Namespace) -> str:
    path = pack.root / INDEX_FILE
    text = path.read_text(encoding="utf-8") if path.is_file() else "(this pack has no INDEX.md)"
    return _cut(text, args.budget or 6000, "read INDEX.md directly for the rest")


def cmd_search(pack: Pack, args: argparse.Namespace) -> str:
    hits = _bm25(_node_docs(pack, args.prefix or ""), args.query, args.limit)
    out = [f"# search {args.query!r}" + (f" in {args.prefix}" if args.prefix else ""), f"## nodes ({len(hits)})"]
    comm = pack.community_of()
    for score, cid in hits:
        n = pack.nodes[cid]
        out.append(f"{cid}  «{n.get('label', '')}»  [{n.get('prefix', '')}{', ' + comm[cid] if cid in comm else ''}]  {score:.2f}")
    if not args.prefix and not args.nodes_only:
        rows = [(line.split("|", 1)[0], line) for line in pack.rows]
        row_hits = _bm25(rows, args.query, args.limit)
        by_key = dict(rows)
        out.append(f"## source rows ({len(row_hits)})")
        out.extend(by_key[key][:240] for _, key in sorted(row_hits, key=lambda s: s[1]))
    if not hits:
        out.append("(no node matched — try other words, `--prefix`, or `registry <prefix> --brief`)")
    return _cut("\n".join(out), args.budget or DEFAULT_BUDGET, "narrow with --prefix or fewer --limit")


def cmd_node(pack: Pack, args: argparse.Namespace) -> str:
    out = []
    comm = pack.community_of()
    for cid in args.cids:
        n = pack.nodes.get(cid)
        if n is None:
            near = [c for c in pack.nodes if c.startswith(cid)][:10]
            out.append(f"{cid}: not in this pack" + (f" (did you mean: {', '.join(near)})" if near else ""))
            continue
        lines = [n.get("text") or cid]
        if cid in comm:
            lines.append(f"  community {comm[cid]}")
        incoming = [(a, etype, prov) for a, b, etype, prov in pack.edges if b == cid]
        lines += [f"  edge {etype} <- {a}  [{prov}]" for a, etype, prov in incoming[:60]]
        if len(incoming) > 60:
            lines.append(f"  … {len(incoming) - 60} more incoming edges (use `neighbors {cid}`)")
        out.append("\n".join(lines))
    return _cut("\n\n".join(out), args.budget or NODE_BUDGET, "ask for fewer ids per call")


def cmd_neighbors(pack: Pack, args: argparse.Namespace) -> str:
    if args.cid not in pack.nodes:
        return f"{args.cid}: not in this pack"
    adj = pack.adjacency()
    hops = max(1, min(int(args.hops), 4))
    seen = {args.cid: 0}
    queue = deque([args.cid])
    lines = [f"# neighbours of {args.cid} «{_label(pack, args.cid)}» within {hops} hop(s)"]
    while queue:
        cur = queue.popleft()
        if seen[cur] >= hops:
            continue
        for direction, etype, other, prov in sorted(adj.get(cur, [])):
            if args.type and etype != args.type:
                continue
            if other in seen:
                continue
            seen[other] = seen[cur] + 1
            queue.append(other)
            arrow = f"-[{etype}]->" if direction == "->" else f"<-[{etype}]-"
            lines.append(f"{'  ' * (seen[cur])}{cur} {arrow} {other}  «{_label(pack, other)}»  [{prov}]")
    return _cut("\n".join(lines), args.budget or DEFAULT_BUDGET, "narrow with --type or fewer --hops")


def cmd_subgraph(pack: Pack, args: argparse.Namespace) -> str:
    """Graphify's query_graph: best-matching seeds, BFS (broad) or DFS (a thread), cut at a budget."""
    seeds = [cid for _, cid in _bm25(_node_docs(pack, args.prefix or ""), args.question, 3)]
    if not seeds:
        return f"No node matched {args.question!r}. Try `search` with other words."
    adj = pack.adjacency()
    depth = max(1, min(int(args.depth), 6))
    visited: dict[str, int] = {}
    edges: list[tuple[str, str, str, str]] = []
    if args.dfs:
        stack = [(s, 0) for s in reversed(seeds)]
        while stack:
            cur, d = stack.pop()
            if cur in visited or d > depth:
                continue
            visited[cur] = d
            for direction, etype, other, prov in sorted(adj.get(cur, []), reverse=True):
                if other not in visited:
                    stack.append((other, d + 1))
                    edges.append((cur, other, etype, prov) if direction == "->" else (other, cur, etype, prov))
    else:
        frontier = list(seeds)
        for s in seeds:
            visited[s] = 0
        for d in range(1, depth + 1):
            nxt = []
            for cur in frontier:
                for direction, etype, other, prov in sorted(adj.get(cur, [])):
                    if other not in visited:
                        visited[other] = d
                        nxt.append(other)
                        edges.append((cur, other, etype, prov) if direction == "->" else (other, cur, etype, prov))
            frontier = nxt
    deg = pack.degree()
    comm = pack.community_of()
    head = (f"# subgraph {args.question!r} — {'DFS' if args.dfs else 'BFS'} depth {depth}; "
            f"seeds: {', '.join(f'{s} «{_label(pack, s)}»' for s in seeds)}; {len(visited)} nodes")
    lines = [head]
    for cid in sorted(visited, key=lambda c: (visited[c], -deg[c], c)):
        lines.append(f"NODE {cid} «{_label(pack, cid)}» [{pack.nodes[cid].get('prefix', '')}"
                     f"{', ' + comm[cid] if cid in comm else ''}, degree {deg[cid]}, hop {visited[cid]}]")
    # Every edge among the returned nodes (the induced subgraph), nearest first —
    # not only the ones the walk happened to cross.
    induced = [(a, b, t, p) for a, b, t, p in pack.edges if a in visited and b in visited]
    for a, b, etype, prov in sorted(induced, key=lambda e: (max(visited[e[0]], visited[e[1]]), e[0], e[1])):
        lines.append(f"EDGE {a} -[{etype}|{prov}]-> {b}")
    return _cut("\n".join(lines), args.budget or DEFAULT_BUDGET,
                "raise --budget, lower --depth, or open single nodes with `node`")


def cmd_path(pack: Pack, args: argparse.Namespace) -> str:
    for cid in (args.source, args.target):
        if cid not in pack.nodes:
            return f"{cid}: not in this pack"
    adj = pack.adjacency()
    prev: dict[str, tuple[str, str, str, str] | None] = {args.source: None}
    queue = deque([args.source])
    while queue and args.target not in prev:
        cur = queue.popleft()
        for direction, etype, other, prov in sorted(adj.get(cur, [])):
            if other not in prev:
                prev[other] = (cur, direction, etype, prov)
                queue.append(other)
    if args.target not in prev:
        return f"No path between {args.source} and {args.target}."
    steps = []
    cur = args.target
    while prev[cur] is not None:
        frm, direction, etype, prov = prev[cur]
        steps.append(f"{frm} {'-[' + etype + ']->' if direction == '->' else '<-[' + etype + ']-'} {cur}  [{prov}]")
        cur = frm
    steps.reverse()
    if len(steps) > args.max_hops:
        return f"Path exceeds --max-hops {args.max_hops} ({len(steps)} hops)."
    lines = [f"# path {args.source} «{_label(pack, args.source)}» → {args.target} «{_label(pack, args.target)}» ({len(steps)} hops)", *steps]
    return _cut("\n".join(lines), args.budget or DEFAULT_BUDGET, "the path is longer than the budget")


def cmd_community(pack: Pack, args: argparse.Namespace) -> str:
    path = pack.root / "communities" / f"{args.id}.md"
    if not path.is_file():
        known = ", ".join(c["id"] for c in pack.communities.get("communities", [])[:40])
        return f"{args.id}: no such community. Known: {known or '(none)'}"
    return _cut(path.read_text(encoding="utf-8"), args.budget or 3000, f"open {path.name} directly for the rest")


def cmd_communities(pack: Pack, args: argparse.Namespace) -> str:
    comms = pack.communities.get("communities", [])
    lines = [f"# {len(comms)} communities (id, size, cohesion — label)"]
    lines += [f"{c['id']} ({c['size']}, {c['cohesion']}) — {c['label']}" for c in comms]
    hubs = pack.communities.get("hubs", [])
    if hubs:
        lines.append("hubs held out of clustering: " + ", ".join(hubs))
    return _cut("\n".join(lines), args.budget or DEFAULT_BUDGET, "use `community <id>`")


def cmd_hubs(pack: Pack, args: argparse.Namespace) -> str:
    deg = pack.degree()
    top = sorted(deg, key=lambda c: (-deg[c], c))[: args.top]
    return "\n".join([f"# {len(top)} most connected nodes"] + [f"{c} «{_label(pack, c)}» — {deg[c]} links" for c in top])


def cmd_stats(pack: Pack, _args: argparse.Namespace) -> str:
    prov = Counter(p for _, _, _, p in pack.edges)
    total = sum(prov.values()) or 1
    by_prefix = Counter(n.get("prefix", "?") for n in pack.nodes.values())
    return "\n".join([
        f"nodes {len(pack.nodes)}  edges {len(pack.edges)}  communities {len(pack.communities.get('communities', []))}  source rows {len(pack.rows)}",
        "provenance " + "  ".join(f"{k} {round(v * 100 / total)}%" for k, v in sorted(prov.items())),
        "namespaces " + "  ".join(f"{p} {c}" for p, c in sorted(by_prefix.items())),
    ])


def cmd_rows(pack: Pack, args: argparse.Namespace) -> str:
    out = []
    total = len(pack.rows)
    for spec in args.spans:
        m = SPAN_RE.match(spec.strip().lower())
        if not m:
            out.append(f"{spec}: not a row span (use r0120-r0180)")
            continue
        lo = int(m.group(1))
        asked = int(m.group(2) or m.group(1))
        lo, hi = max(1, lo), min(total, asked, lo + ROWS_PER_CALL - 1)
        out.append(f"# rows r{lo:04d}-r{hi:04d} of {total}")
        out.extend(pack.rows[lo - 1:hi])
        if asked > hi and hi < total:
            out.append(f"… capped at {ROWS_PER_CALL} rows; continue with `rows r{hi + 1:04d}-r{min(total, hi + ROWS_PER_CALL):04d}`")
    return "\n".join(out)


def cmd_registry(pack: Pack, args: argparse.Namespace) -> str:
    nodes = [n for n in pack.nodes.values() if n.get("prefix") == args.prefix or n["cid"].startswith(args.prefix)]
    start = max(0, int(args.start))
    page = nodes[start:start + max(1, args.limit)]
    out = [f"# {args.prefix} — {len(nodes)} declared; showing {start + 1 if page else 0}-{start + len(page)}"]
    out += [f"{n['cid']}  «{n.get('label', '')}»" for n in page] if args.brief else [n.get("text") or n["cid"] for n in page]
    if start + len(page) < len(nodes):
        out.append(f"… more: `registry {args.prefix} --from {start + len(page)}`")
    return _cut("\n".join(out), args.budget or (DEFAULT_BUDGET if args.brief else 6000),
                f"page with --from and a smaller --limit")


COMMANDS = {
    "index": cmd_index, "search": cmd_search, "node": cmd_node, "neighbors": cmd_neighbors,
    "subgraph": cmd_subgraph, "path": cmd_path, "community": cmd_community, "communities": cmd_communities,
    "hubs": cmd_hubs, "stats": cmd_stats, "rows": cmd_rows, "registry": cmd_registry,
}


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="query.py", description=__doc__.split("\n\n")[0])
    parser.add_argument("--pack", default=str(Path(__file__).resolve().parent), help="pack directory")
    parser.add_argument("--budget", type=int, default=0, help="answer budget in tokens (~4 chars each)")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("index")
    s = sub.add_parser("search")
    s.add_argument("query")
    s.add_argument("--prefix", default="")
    s.add_argument("--limit", type=int, default=20)
    s.add_argument("--nodes-only", action="store_true")
    n = sub.add_parser("node")
    n.add_argument("cids", nargs="+")
    nb = sub.add_parser("neighbors")
    nb.add_argument("cid")
    nb.add_argument("--hops", type=int, default=1)
    nb.add_argument("--type", default="")
    g = sub.add_parser("subgraph")
    g.add_argument("question")
    g.add_argument("--dfs", action="store_true")
    g.add_argument("--depth", type=int, default=2)
    g.add_argument("--prefix", default="")
    p = sub.add_parser("path")
    p.add_argument("source")
    p.add_argument("target")
    p.add_argument("--max-hops", type=int, default=8)
    c = sub.add_parser("community")
    c.add_argument("id")
    sub.add_parser("communities")
    h = sub.add_parser("hubs")
    h.add_argument("--top", type=int, default=15)
    sub.add_parser("stats")
    r = sub.add_parser("rows")
    r.add_argument("spans", nargs="+")
    reg = sub.add_parser("registry")
    reg.add_argument("prefix")
    reg.add_argument("--from", dest="start", type=int, default=0)
    reg.add_argument("--limit", type=int, default=40)
    reg.add_argument("--brief", action="store_true")
    # `--budget` is accepted after the subcommand too, where models tend to put it.
    for sp in sub.choices.values():
        sp.add_argument("--budget", type=int, default=argparse.SUPPRESS)
    return parser


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    args = _parser().parse_args(argv)
    started = time.time()
    pack = Pack(Path(args.pack))
    text = COMMANDS[args.cmd](pack, args)
    _log(pack, argv, args.cmd, len(text), started)
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except (AttributeError, ValueError):
        pass
    sys.stdout.write(text + "\n")
    return 0


def _log(pack: Pack, argv: list[str], cmd: str, out_chars: int, started: float) -> None:
    """One line per query, tagged with the CLI call that ran it, so a run shows what each agent read."""
    record = {
        "ts": round(started, 3),
        "call_id": os.environ.get("STORYATOM_CALL_ID", ""),
        "agent": os.environ.get("STORYATOM_CALL_AGENT", ""),
        "pack": pack.root.name,
        "cmd": cmd,
        "argv": [a for a in argv if a not in (str(pack.root), "--pack")][:12],
        "out_chars": out_chars,
        "elapsed_ms": round((time.time() - started) * 1000, 1),
    }
    try:
        with (pack.context / QUERY_LOG).open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError:
        pass


if __name__ == "__main__":
    raise SystemExit(main())
