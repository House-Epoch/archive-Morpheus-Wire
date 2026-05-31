#!/usr/bin/env python3
"""Directional grid → cut → assign → frame-reference contact tracer.

Mechanical debug instrument for the directional location-grid pipeline. It
answers, for a real project, the exact question "does the grid get generated, get
cut into four directions, and does each frame call its direction-targeted CELL as
a reference (not the grid)?" — by reconciling EXPECTED contacts against ACTUAL
state across three sources:

  1. the project GRAPH (which (sub)locations have directional geometry; which
     frames live in which (sub)location);
  2. on-DISK media (locations/primary/{id}.png grids + locations/variants/
     {id}_{facing}.png cells);
  3. the continuity CONTACT log (``continuity_contacts.jsonl`` — CP_LOCATION_GRID_CUT,
     CP_CARDINAL_LOCATION, CP_CAMERA_FACING, CP_DIRECTIONAL_SOLVE, CP_BLOCKING),
     gated by ``MORPHEUSWIRE_CONTINUITY_REPORT_DIR``.

Unless ``--no-resolve`` is passed, it first DRIVES the production resolver
(``ReferenceImageCollector._resolve_location``) once per frame so the per-frame
CP_CARDINAL_LOCATION contacts are populated WITHOUT a (costly) frame-image
generation — the contact fires during reference assembly, not image gen.

Usage:
  MORPHEUSWIRE_CONTINUITY_REPORT_DIR=<dir> \
    python scripts/directional_contact_trace.py --project-dir <dir> [--report-dir <dir>] \
    [--no-resolve] [--out report.md]

Forensic, non-interpretive: prints EXPECTED vs ACTUAL and flags every gap.
"""
from __future__ import annotations

import argparse
import os
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from media.paths import location_primary_path, location_variant_path  # noqa: E402

_CARDINALS = ("north", "east", "west", "south")


def _geometry_bearing(graph: Any) -> dict[str, str]:
    """Return {(sub)location_id: 'root'|'sub'} for ids that SHOULD get a grid.

    A root location qualifies when it authors a floorplan. A sub-location
    qualifies when it (or its parent root) carries a floorplan — sub-locations are
    first-class and get their OWN grid positioned at their authored anchor.
    """
    locs = getattr(graph, "locations", {}) or {}
    subs = getattr(graph, "sublocations", {}) or {}
    out: dict[str, str] = {}
    for lid, l in locs.items():
        if getattr(l, "floorplan", None) is not None:
            out[lid] = "root"
    for sid, s in subs.items():
        parent = locs.get(str(getattr(s, "parent_location_id", "") or ""))
        if getattr(s, "floorplan", None) is not None or (parent is not None and getattr(parent, "floorplan", None) is not None):
            out[sid] = "sub"
    return out


def _disk_state(project_dir: Path, loc_id: str) -> dict[str, Any]:
    grid = project_dir / location_primary_path(loc_id)
    variants = {d: (project_dir / location_variant_path(loc_id, d)) for d in _CARDINALS}
    return {
        "grid_exists": grid.exists(),
        "grid_path": location_primary_path(loc_id),
        "variants_on_disk": sorted(d for d, p in variants.items() if p.exists()),
    }


def _resolve_all_frames(graph: Any, project_dir: Path) -> dict[str, dict[str, Any]]:
    """Drive the production resolver once per frame (populates CP_CARDINAL_LOCATION
    + camera-facing contacts) and capture the actual resolved reference."""
    from pipeline.graph.reference_collector import ReferenceImageCollector

    rc = ReferenceImageCollector(graph, project_dir)
    out: dict[str, dict[str, Any]] = {}
    frames = getattr(graph, "frames", {}) or {}
    for fid, f in frames.items():
        loc_id = str(getattr(f, "location_id", "") or "")
        try:
            resolved = rc._resolve_location(fid)
        except Exception as exc:  # noqa: BLE001
            out[fid] = {"location_id": loc_id, "error": repr(exc)[:200]}
            continue
        rel = None
        kind = "none"
        if resolved is not None:
            try:
                rel = str(Path(resolved).relative_to(project_dir)).replace("\\", "/")
            except Exception:  # noqa: BLE001
                rel = str(resolved)
            if "locations/variants/" in rel:
                kind = "cell"
            elif "locations/primary/" in rel:
                kind = "grid"
            else:
                kind = "other"
        out[fid] = {"location_id": loc_id, "resolved_rel": rel, "kind": kind}
    return out


def _index_contacts(records: list[dict[str, Any]]):
    cuts_by_loc: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))  # loc -> source -> [direction/rough]
    cardinal_by_frame: dict[str, dict[str, Any]] = {}
    by_cp_source: dict[str, Counter] = defaultdict(Counter)
    for r in records:
        cp = str(r.get("contact_point", ""))
        src = str(r.get("source", "")) or "?"
        pl = r.get("payload", {}) or {}
        by_cp_source[cp][src] += 1
        if cp == "location_grid_cut":
            lid = str(pl.get("location_id", "") or "")
            tag = str(pl.get("direction") or ("rough:" + str(pl.get("rough_grid", "")) if pl.get("rough_grid") else "?"))
            cuts_by_loc[lid][src].append(tag)
        elif cp == "cardinal_location_ref":
            fid = str(r.get("frame_id", "") or "")
            # keep the SELECTED record if present, else the last
            if pl.get("selected") or fid not in cardinal_by_frame:
                cardinal_by_frame[fid] = {
                    "source": src,
                    "location_id": pl.get("location_id"),
                    "facing": pl.get("facing"),
                    "variant": pl.get("variant"),
                    "grid_source": pl.get("grid_source"),
                    "selected": pl.get("selected"),
                    "note": pl.get("note"),
                }
    return cuts_by_loc, cardinal_by_frame, by_cp_source


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--project-dir", required=True)
    ap.add_argument("--report-dir", default=os.getenv("MORPHEUSWIRE_CONTINUITY_REPORT_DIR", ""))
    ap.add_argument("--no-resolve", action="store_true", help="do NOT drive _resolve_location per frame")
    ap.add_argument("--out", default="", help="optional path to write the markdown report")
    args = ap.parse_args()

    project_dir = Path(args.project_dir).resolve()
    report_dir = args.report_dir or os.getenv("MORPHEUSWIRE_CONTINUITY_REPORT_DIR", "")
    if report_dir:
        os.environ["MORPHEUSWIRE_CONTINUITY_REPORT_DIR"] = report_dir

    from pipeline.graph.store import GraphStore
    from observability.continuity_report import read_records, summarize

    graph = GraphStore(str(project_dir)).load()
    geometry = _geometry_bearing(graph)
    frames = getattr(graph, "frames", {}) or {}
    frame_locs = Counter(str(getattr(f, "location_id", "") or "") for f in frames.values())

    resolved: dict[str, dict[str, Any]] = {}
    if not args.no_resolve:
        if not report_dir:
            print("WARN: no MORPHEUSWIRE_CONTINUITY_REPORT_DIR — resolving frames but contacts won't be logged.")
        resolved = _resolve_all_frames(graph, project_dir)

    records = read_records(report_dir) if report_dir else []
    cuts_by_loc, cardinal_by_frame, by_cp_source = _index_contacts(records)

    L: list[str] = []
    def w(s: str = "") -> None:
        L.append(s)

    w(f"# Directional contact trace — {project_dir.name}")
    w("")
    w(f"- geometry-bearing (sub)locations expected to get a grid: **{len(geometry)}**")
    w(f"- frames total: **{len(frames)}**  | report-dir: `{report_dir or '<unset>'}`  | contact records: **{len(records)}**")
    w("")
    w("## Contact summary (CP × source)")
    summ = summarize(report_dir) if report_dir else {"by_contact_point": {}}
    for cp, by_src in sorted(summ.get("by_contact_point", {}).items()):
        w(f"- `{cp}`: " + ", ".join(f"{s}={n}" for s, n in sorted(by_src.items())))
    if not summ.get("by_contact_point"):
        w("- (no contacts — was the run done with MORPHEUSWIRE_CONTINUITY_REPORT_DIR set?)")
    w("")

    # ── GRID → CUT (per geometry-bearing (sub)location) ──────────────────────
    w("## Grid → cut (per (sub)location)")
    w("")
    w("| (sub)location | kind | grid on disk | cells on disk | cut contacts (mechanical) | skeleton (engine) | status |")
    w("|---|---|---|---|---|---|---|")
    grid_gaps: list[str] = []
    for lid, kind in sorted(geometry.items()):
        disk = _disk_state(project_dir, lid)
        cuts = cuts_by_loc.get(lid, {})
        mech = sorted(set(t for t in cuts.get("mechanical", []) if t in _CARDINALS))
        eng = len(cuts.get("engine", []))
        cells = disk["variants_on_disk"]
        # CONTACT LOG IS AUTHORITATIVE: after unlink-after-sync the variants live in
        # storage and are gone from local disk, so disk-absence is NOT a gap when the
        # mechanical cut contacts recorded all 4 cardinals. Disk is only supplementary.
        cut_ok = len(mech) == 4
        disk_ok = disk["grid_exists"] and len(cells) == 4
        ok = cut_ok or disk_ok
        if disk_ok:
            status = "OK"
        elif cut_ok:
            status = "OK (cut; synced — local unlinked)" if not disk["grid_exists"] else f"OK (cut; {len(cells)}/4 local)"
        else:
            status = f"INCOMPLETE (cut {len(mech)}/4, local cells {len(cells)}/4, grid_on_disk={disk['grid_exists']})"
        if not ok:
            grid_gaps.append(f"{lid} ({status})")
        w(f"| `{lid}` | {kind} | {'yes' if disk['grid_exists'] else 'no(synced?)'} | {len(cells)}/4 {cells} | {len(mech)}/4 {mech} | {eng} | {status} |")
    w("")

    # ── FRAME REFERENCE (per frame: cell vs grid) ────────────────────────────
    w("## Frame → reference (cell targeting)")
    w("")
    kind_counts = Counter()
    gridsrc_counts = Counter()
    facing_src_counts = Counter()
    frame_gaps: list[str] = []
    w("| frame | location | resolved kind | resolved ref | grid_source | facing | facing src | selected | basis |")
    w("|---|---|---|---|---|---|---|---|---|")
    for fid in sorted(frames.keys()):
        r = resolved.get(fid, {})
        c = cardinal_by_frame.get(fid, {})
        # CONTACT LOG IS AUTHORITATIVE: the recorded cardinal_location_ref captures
        # the real run's resolution. Re-driving _resolve_location here checks LOCAL
        # disk, which is empty after sync → false 'fallback'. So prefer the recorded
        # contact; only use the live re-drive when no contact exists (fresh project).
        if c:
            variant = str(c.get("variant") or "")
            kind = "cell" if c.get("selected") and "locations/primary" not in variant else (
                "grid" if "primary" in variant or variant.endswith(f"{r.get('location_id','')}.png") else "fallback"
            )
            ref = variant; basis = "contact"
        else:
            kind = r.get("kind", "?"); ref = str(r.get("resolved_rel") or ""); basis = "live-resolve"
        kind_counts[kind] += 1
        gridsrc_counts[str(c.get("grid_source") or "?")] += 1
        facing_src_counts[str(c.get("source") or "?")] += 1
        if kind != "cell":
            frame_gaps.append(f"{fid} -> {kind} ({ref})")
        w(f"| `{fid}` | `{r.get('location_id','') or (c.get('location_id') or '')}` | **{kind}** | `{ref}` | {c.get('grid_source','')} | {c.get('facing','')} | {c.get('source','')} | {c.get('selected','')} | {basis} |")
    w("")

    # ── EXPECTED vs ACTUAL verdict ───────────────────────────────────────────
    w("## Expected vs actual")
    w("")
    w(f"- (sub)locations with a complete grid+4 cells: **{len(geometry)-len(grid_gaps)}/{len(geometry)}**")
    if grid_gaps:
        w(f"  - GAPS: {grid_gaps}")
    w(f"- frames resolving the direction-targeted CELL: **{kind_counts.get('cell',0)}/{len(frames)}**")
    w(f"  - by resolved kind: {dict(kind_counts)}")
    w(f"  - by grid_source (sub vs root): {dict(gridsrc_counts)}")
    w(f"  - by facing source (engine/llm/fallback): {dict(facing_src_counts)}")
    if frame_gaps:
        w(f"  - FRAMES NOT ON A CELL ({len(frame_gaps)}): {frame_gaps[:20]}")
    w("")
    verdict_ok = (not grid_gaps) and kind_counts.get("cell", 0) == len(frames) and len(frames) > 0
    w(f"### VERDICT: {'PASS — grid cut into 4 per (sub)location; every frame calls its direction cell' if verdict_ok else 'PARTIAL — see gaps above'}")

    report = "\n".join(L)
    print(report)
    if args.out:
        Path(args.out).write_text(report, encoding="utf-8")
        print(f"\n[wrote {args.out}]")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
