"""Roll up context-delivery telemetry for a Story Atom folder.

Three streams are written while a run works through a local CLI:

- `<sandbox>/context/telemetry.jsonl` — one line per call the runner assembled:
  what the inline payload would have sent, what was sent, the pack it wrote or reused.
- `<sandbox>/context/<pack>/queries.jsonl` — one line per `query.py` call a model made.
- `<story_atom>/telemetry/cli_calls.jsonl` — one line per CLI call the gateway ran:
  provider, prompt size, delivery mode, time, outcome, tool calls, pack queries.

    python -m storyatom.context.telemetry <project>/story_atom [--json]
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

DELIVERY_FILE = "telemetry.jsonl"
QUERY_FILE = "queries.jsonl"
CLI_FILE = Path("telemetry") / "cli_calls.jsonl"


def _lines(path: Path) -> list[dict[str, Any]]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return []
    out = []
    for line in text.splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def collect(root: Path, *, since: float = 0.0) -> dict[str, list[dict[str, Any]]]:
    """Every record under `root` (a story_atom folder or one sandbox), newer than `since`."""
    root = Path(root)
    sandboxes = [root] if (root / "context").is_dir() else [p for p in root.iterdir() if (p / "context").is_dir()] if root.is_dir() else []
    deliveries, queries = [], []
    for sandbox in sandboxes:
        deliveries += [dict(r, sandbox=sandbox.name) for r in _lines(sandbox / "context" / DELIVERY_FILE)]
        queries += _lines(sandbox / "context" / QUERY_FILE)  # pooled store: one log per context
        for log in sorted((sandbox / "context").glob(f"*/{QUERY_FILE}")):  # v1 packs: one log per pack
            queries += [dict(r, pack=log.parent.name) for r in _lines(log)]
    calls, directors = [], []
    for folder in {root, root.parent}:
        calls += _lines(folder / CLI_FILE)
        for name, kind in (("director_calls.jsonl", "chat"), ("director_runtime_calls.jsonl", "runtime")):
            directors += [dict(r, kind=kind) for r in _lines(folder / "telemetry" / name)]
    keep = lambda rows: [r for r in rows if float(r.get("ts", 0) or 0) >= since]  # noqa: E731
    return {"deliveries": keep(deliveries), "queries": keep(queries), "calls": keep(calls),
            "directors": keep(directors)}


def summarize(data: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    deliveries, queries, calls = data["deliveries"], data["queries"], data["calls"]
    by_agent: dict[str, dict[str, Any]] = defaultdict(lambda: {"calls": 0, "inline_chars": 0, "delivered_chars": 0, "max_delivered": 0})
    for d in deliveries:
        key = f"{d.get('wave', '?')} {d.get('agent', '?')}"
        row = by_agent[key]
        row["calls"] += 1
        row["inline_chars"] += int(d.get("inline_chars", 0))
        row["delivered_chars"] += int(d.get("delivered_chars", 0))
        row["max_delivered"] = max(row["max_delivered"], int(d.get("delivered_chars", 0)))
    inline = sum(int(d.get("inline_chars", 0)) for d in deliveries)
    sent = sum(int(d.get("delivered_chars", 0)) for d in deliveries)
    ok = [c for c in calls if c.get("status") == "ok"]
    elapsed = [int(c["elapsed_ms"]) for c in calls if c.get("elapsed_ms") is not None]
    file_calls = [c for c in calls if c.get("delivery") == "files"]
    # Benchmark: per agent, what inline delivery would have sent vs what was sent and then read.
    reads: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])  # agent -> [read chars, queries, ms]
    for c in calls:
        agent = c.get("agent")
        if agent:
            reads[agent][0] += int(c.get("read_chars") or 0)
            reads[agent][1] += int(c.get("pack_queries") or 0)
            reads[agent][2] += int(c.get("elapsed_ms") or 0)
    if not any(r[0] for r in reads.values()):
        for q in queries:  # older logs: attribute reads by the agent the query tool recorded
            if q.get("agent"):
                reads[q["agent"]][0] += int(q.get("out_chars") or 0)
                reads[q["agent"]][1] += 1
    bench = []
    for key, row in by_agent.items():
        agent = key.split(" ", 1)[1] if " " in key else key
        read_chars, nq, ms = reads.get(agent, [0, 0, 0])
        bench.append({
            "agent": key, "calls": row["calls"],
            "inline_tokens": row["inline_chars"] // 4, "sent_tokens": row["delivered_chars"] // 4,
            "read_tokens": read_chars // 4, "queries": nq, "elapsed_ms": ms,
        })
    directors = data.get("directors") or []
    director_summary = {}
    for kind in ("chat", "runtime"):
        rows = [d for d in directors if d.get("kind") == kind]
        if rows:
            ms = [int(d["elapsed_ms"]) for d in rows if d.get("elapsed_ms") is not None]
            director_summary[kind] = {
                "calls": len(rows),
                "status": dict(Counter(str(d.get("status", "?")) for d in rows)),
                "median_ms": round(statistics.median(ms)) if ms else None,
                "max_prompt_chars": max((int(d.get("prompt_chars") or 0) for d in rows), default=0),
                "with_story_graph": sum(1 for d in rows if d.get("story_graph")),
            }
    return {
        "directors": director_summary,
        "benchmark": bench,
        "delivery": {
            "calls": len(deliveries),
            "packs_written": sum(1 for d in deliveries if not d.get("pack_reused")),
            "packs_reused": sum(1 for d in deliveries if d.get("pack_reused")),
            "slices_spilled": sum(1 for d in deliveries if d.get("slice_spilled")),
            "inline_chars": inline,
            "delivered_chars": sent,
            "reduction": round(1 - sent / inline, 3) if inline else None,
            "max_delivered_chars": max((int(d.get("delivered_chars", 0)) for d in deliveries), default=0),
            "by_agent": dict(sorted(by_agent.items(), key=lambda kv: float(kv[0].split()[0]) if kv[0].split()[0].replace('.', '', 1).isdigit() else 99)),
        },
        "cli": {
            "calls": len(calls),
            "status": dict(Counter(str(c.get("status", "?")) for c in calls)),
            "providers": dict(Counter(f"{c.get('provider')}/{c.get('model')}/{c.get('effort')}" for c in calls)),
            "delivery": dict(Counter(str(c.get("delivery", "?")) for c in calls)),
            "elapsed_ms": {
                "median": round(statistics.median(elapsed)) if elapsed else None,
                "max": max(elapsed) if elapsed else None,
            },
            "max_user_chars": max((int(c.get("user_chars", 0)) for c in calls), default=0),
            "tool_calls": sum(int(c.get("tool_calls") or 0) for c in ok),
            "pack_queries": sum(int(c.get("pack_queries") or 0) for c in calls),
            "file_calls_without_reads": sum(
                1 for c in file_calls if c.get("status") == "ok" and not c.get("tool_calls") and not c.get("pack_queries")
            ),
            "errors": [str(c.get("error"))[:200] for c in calls if c.get("status") not in {"ok", None}][:10],
        },
        "queries": {
            "calls": len(queries),
            "by_command": dict(Counter(str(q.get("cmd")) for q in queries)),
            "out_chars": sum(int(q.get("out_chars", 0)) for q in queries),
        },
    }


def render(summary: dict[str, Any]) -> str:
    d, c, q = summary["delivery"], summary["cli"], summary["queries"]
    lines = ["# Story Atom context telemetry", ""]
    lines.append(
        f"Delivery: {d['calls']} calls, packs written {d['packs_written']}, reused {d['packs_reused']}, "
        f"slices spilled {d['slices_spilled']}"
    )
    if d["inline_chars"]:
        lines.append(
            f"  inline would have sent {d['inline_chars']:,} chars; sent {d['delivered_chars']:,} "
            f"({d['reduction']:.0%} less); largest prompt {d['max_delivered_chars']:,}"
        )
    for key, row in d["by_agent"].items():
        lines.append(f"  {key:32s} {row['calls']:>3} calls  {row['inline_chars']:>10,} -> {row['delivered_chars']:>9,}  max {row['max_delivered']:,}")
    lines.append("")
    lines.append(f"CLI calls: {c['calls']}  status {c['status']}  delivery {c['delivery']}")
    lines.append(f"  providers {c['providers']}")
    lines.append(f"  elapsed median {c['elapsed_ms']['median']} ms, max {c['elapsed_ms']['max']} ms; largest prompt {c['max_user_chars']:,} chars")
    lines.append(f"  tool calls {c['tool_calls']}, pack queries {c['pack_queries']}, file-delivered calls with no reads {c['file_calls_without_reads']}")
    for err in c["errors"]:
        lines.append(f"  error: {err}")
    lines.append("")
    lines.append(f"Pack queries: {q['calls']} {q['by_command']}, {q['out_chars']:,} chars returned")
    for kind, row in (summary.get("directors") or {}).items():
        label = "Director chat" if kind == "chat" else "Director runtime"
        lines.append(f"{label}: {row['calls']} calls {row['status']}, median {row['median_ms']} ms, "
                     f"largest prompt {row['max_prompt_chars']:,}"
                     + (f", {row['with_story_graph']} with the story graph" if kind == "chat" else ""))
    bench = summary.get("benchmark") or []
    if bench:
        lines += ["", "Token benchmark (≈4 chars/token): inline would send | sent | read from pack | sent+read vs inline"]
        tot = [0, 0, 0]
        for b in bench:
            used = b["sent_tokens"] + b["read_tokens"]
            tot = [tot[0] + b["inline_tokens"], tot[1] + b["sent_tokens"], tot[2] + b["read_tokens"]]
            ratio = f"{used / b['inline_tokens']:.0%}" if b["inline_tokens"] else "-"
            lines.append(f"  {b['agent']:32s} {b['inline_tokens']:>8,} | {b['sent_tokens']:>7,} | {b['read_tokens']:>7,} "
                         f"({b['queries']} q) | {ratio}")
        if tot[0]:
            lines.append(f"  {'total':32s} {tot[0]:>8,} | {tot[1]:>7,} | {tot[2]:>7,} | {(tot[1] + tot[2]) / tot[0]:.0%}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m storyatom.context.telemetry")
    parser.add_argument("root", help="a project's story_atom folder, or one sandbox inside it")
    parser.add_argument("--since", type=float, default=0.0, help="only records at or after this epoch second")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    summary = summarize(collect(Path(args.root), since=args.since))
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    print(json.dumps(summary, indent=2) if args.json else render(summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
