"""Evaluate a live sandbox against v1.5 northstar checks."""
from __future__ import annotations

import json
import sqlite3
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else
            "sandboxes/bluedoor-live-validate-1783a6227d")


def load_nodes(db: Path) -> list[dict]:
    con = sqlite3.connect(db)
    con.row_factory = sqlite3.Row
    rows = con.execute(
        "SELECT cid, type, wave, authored_by, scope, fields FROM nodes "
        "WHERE is_current = 1"
    ).fetchall()
    con.close()
    out = []
    for r in rows:
        fields = json.loads(r["fields"] or "{}")
        out.append({
            "cid": r["cid"],
            "type": r["type"],
            "wave": r["wave"],
            "authored_by": r["authored_by"],
            "scope": r["scope"],
            "fields": fields,
        })
    return out


def main() -> None:
    db = ROOT / "store.db"
    nodes = load_nodes(db)
    by_prefix: dict[str, list[dict]] = defaultdict(list)
    for n in nodes:
        pref = n["cid"].split("_", 1)[0] + "_"
        # better: until first digit or known
        for p in ("chr_", "scene_", "beat_", "evt_", "frame_", "dlg_", "dlgx_",
                  "nar_", "state_", "cast_", "panel_", "page_", "cut_"):
            if n["cid"].startswith(p):
                by_prefix[p].append(n)
                break
        else:
            by_prefix["other"].append(n)

    print(f"=== {ROOT.name} ===")
    print("counts:")
    for p in ("chr_", "scene_", "beat_", "evt_", "frame_", "dlg_", "dlgx_",
              "nar_", "state_", "panel_", "page_"):
        print(f"  {p:8} {len(by_prefix[p])}")

    # mode A: dialogue claims on chr_
    dlg_ids = {n["cid"] for n in by_prefix["dlg_"]}
    claimed: set[str] = set()
    chr_claim_rows = []
    for n in sorted(by_prefix["chr_"], key=lambda x: x["cid"]):
        d = n["fields"].get("dialogue") or []
        if isinstance(d, str):
            d = [d]
        ids = [x for x in d if isinstance(x, str)]
        claimed.update(ids)
        chr_claim_rows.append((n["cid"], n["fields"].get("line", "")[:60], ids))
    unclaimed = sorted(dlg_ids - claimed)
    print("\nmode A dialogue:")
    print(f"  dlg_ total:     {len(dlg_ids)}")
    print(f"  claimed on chr: {len(claimed)}")
    print(f"  unclaimed:      {len(unclaimed)} {unclaimed[:10]}")
    for cid, line, ids in chr_claim_rows:
        print(f"  {cid}: dialogue={ids}  line={line!r}")

    # scene hub
    print("\nscene hub:")
    for n in sorted(by_prefix["scene_"], key=lambda x: x["cid"]):
        f = n["fields"]
        events = f.get("events") or []
        narratives = f.get("narratives") or f.get("narrative") or []
        dialogue = f.get("dialogue")
        summary = f.get("summary")
        keys = sorted(f.keys())
        print(f"  {n['cid']}: events={events} narratives={narratives}")
        print(f"    keys={keys}")
        if dialogue:
            print(f"    !! still has dialogue={dialogue}")
        if summary and isinstance(summary, str) and len(summary) > 80:
            print(f"    !! fat summary len={len(summary)}")

    # multi-chr scenes
    multi = sum(1 for n in by_prefix["scene_"]
                if len(n["fields"].get("events") or []) > 1)
    print(f"  multi-chr scenes: {multi}/{len(by_prefix['scene_'])}")

    # frames emphasis: count frames per evt_
    of_counts: Counter[str] = Counter()
    for n in by_prefix["frame_"]:
        of = n["fields"].get("of") or n["fields"].get("evt_id") or ""
        of_counts[str(of)] += 1
    seconds = sum(1 for c in of_counts.values() if c >= 2)
    print("\nemphasis:")
    print(f"  frames: {len(by_prefix['frame_'])}  unique of/evt: {len(of_counts)}")
    print(f"  events with 2+ frames: {seconds}")
    if seconds:
        for k, v in of_counts.items():
            if v >= 2:
                print(f"    {k}: {v}")

    # wave 7 patches
    print("\nwave 7 patch fields on frames:")
    fields_hit = Counter()
    for n in by_prefix["frame_"]:
        for k in ("position", "bearing", "light", "weather", "sound", "state"):
            if k in n["fields"]:
                fields_hit[k] += 1
    for k, v in fields_hit.items():
        print(f"  {k}: {v}/{len(by_prefix['frame_'])}")
    print(f"  state_tracker nodes: {sum(1 for n in nodes if n['authored_by']=='state_tracker_agent')}")

    # states
    print(f"\nstates authored: {len(by_prefix['state_'])}")
    for n in by_prefix["state_"][:5]:
        f = n["fields"]
        print(f"  {n['cid']}: cause={f.get('cause')!r} applies={f.get('applies')!r}")

    # cost
    usage = ROOT / "usage.json"
    if usage.exists():
        u = json.loads(usage.read_text(encoding="utf-8"))
        totals = u.get("totals") or {}
        print("\nusage totals:", {k: totals.get(k) for k in
              ("calls", "total_tokens", "total_cost_usd", "input_tokens", "output_tokens")})

    # report snippet
    report = ROOT / "REPORT.md"
    if report.exists():
        text = report.read_text(encoding="utf-8")
        if "Emphasis rate" in text or "emphasis" in text.lower():
            for line in text.splitlines():
                if "emphasis" in line.lower() or "frame_" in line and "asked" not in line:
                    if any(x in line.lower() for x in ("emphasis", "frames per", "budget")):
                        print("report:", line.strip()[:120])


if __name__ == "__main__":
    main()
