#!/usr/bin/env python3
"""Score Stage 1 graph quality for Inter Knotted ep1 (Lucid-lines eval port).

Usage:
  py -3 scripts/eval_ep1_graph_quality.py --project-dir PATH
  py -3 scripts/eval_ep1_graph_quality.py --extract-only --source PATH
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Ground truth for ep1 prose (chapter source)
GT = {
    "characters": [
        {"name": "Lyra", "aliases": []},
        {"name": "Petey", "aliases": []},
        {"name": "Lyron", "aliases": ["Commander Lyron Alsire", "Lyron Alsire", "Alsire"]},
        {"name": "Masles", "aliases": []},
        {"name": "Ssiwo", "aliases": []},
        {"name": "Watanabe", "aliases": ["Dr. Watanabe", "Dr. Watanabe Watanabe"]},
    ],
    "locations": [
        {"name": "Earth", "aliases": []},
        {"name": "Japan", "aliases": []},
        {"name": "Tokyo", "aliases": []},
        {"name": "Starlight Weaver", "aliases": ["Starlight", "Weaver"]},
        {"name": "Mikasa", "aliases": ["Mikasa Radio Observatory"]},
    ],
    "must_not": [
        "Tonight", "Thirty", "Wait", "Three", "Six", "Hello", "World",
        "Japanese", "Thank", "Yes", "Can", "Way", "Well", "Though",
        "Air", "Inside", "Octopus", "Pants",
    ],
}


def _norm(s: str) -> str:
    import re

    t = (s or "").lower().strip()
    t = re.sub(r"^(the|a|an)\s+", "", t)
    t = re.sub(r"[^\w\s'-]", "", t)
    return re.sub(r"\s+", " ", t).strip()


def _surface_map(entities: list[dict]) -> dict[str, str]:
    m: dict[str, str] = {}
    for e in entities:
        m[_norm(e["name"])] = e["name"]
        for a in e.get("aliases") or []:
            m[_norm(a)] = e["name"]
    return m


def match_gt(gt_list: list[dict], extracted: list[dict]) -> dict:
    surfaces = _surface_map(extracted)
    found, missed, matched_as = [], [], {}
    for gt in gt_list:
        candidates = [_norm(gt["name"])] + [_norm(a) for a in gt.get("aliases") or []]
        hit = None
        for c in candidates:
            if c in surfaces:
                hit = surfaces[c]
                break
        if not hit:
            for surface, canon in surfaces.items():
                if any(c in surface or surface in c for c in candidates if c):
                    hit = canon
                    break
        if hit:
            found.append(gt["name"])
            matched_as[gt["name"]] = hit
        else:
            missed.append(gt["name"])
    return {"found": found, "missed": missed, "matched_as": matched_as}


def score_extract(source: str) -> dict:
    from pipeline.graph.extract.api import run_deterministic_extract

    prop = run_deterministic_extract(source)
    cast = [
        {
            "name": str(c.get("display_name") or ""),
            "aliases": list(c.get("merged_from") or []),
            "kind": "cast",
        }
        for c in prop.get("candidates") or []
        if c.get("kind_guess") == "cast"
    ]
    locs = [
        {
            "name": str(c.get("display_name") or ""),
            "aliases": list(c.get("merged_from") or []),
            "kind": "location",
        }
        for c in prop.get("candidates") or []
        if c.get("kind_guess") == "location"
    ]
    cast_names = { _norm(c["name"]) for c in cast }
    noise_hits = [n for n in GT["must_not"] if _norm(n) in cast_names]
    char_m = match_gt(GT["characters"], cast)
    loc_m = match_gt(GT["locations"], locs)
    return {
        "counts": prop.get("counts"),
        "cast": [c["name"] for c in cast],
        "locations": [c["name"] for c in locs],
        "characters_match": char_m,
        "locations_match": loc_m,
        "noise_hits": noise_hits,
        "scene_titles": [s.get("title") for s in (prop.get("scenes") or [])],
        "scores": {
            "char_recall": len(char_m["found"]) / max(len(GT["characters"]), 1),
            "loc_recall": len(loc_m["found"]) / max(len(GT["locations"]), 1),
            "noise_clean": 1.0 if not noise_hits else 0.0,
            "multi_scene": 1.0 if int((prop.get("counts") or {}).get("scenes") or 0) >= 4 else 0.0,
        },
    }


def score_graph(project_dir: Path) -> dict:
    from pipeline.graph.store import GraphStore
    from web.workspace_outline import _build_skeleton_plan

    store = GraphStore(project_dir)
    g = store.load()
    cast = []
    for cid, n in (g.cast or {}).items():
        st = str(getattr(n, "sketch_status", "") or "")
        if st == "dropped":
            continue
        cast.append(
            {
                "name": str(getattr(n, "display_name", None) or getattr(n, "name", None) or cid),
                "aliases": list(getattr(n, "aliases", None) or []),
                "id": cid,
                "status": st,
            }
        )
    locs = [
        {
            "name": str(getattr(n, "name", None) or lid),
            "aliases": list(getattr(n, "aliases", None) or []),
            "id": lid,
        }
        for lid, n in (g.locations or {}).items()
    ]
    cast_names = {_norm(c["name"]) for c in cast}
    noise_hits = [n for n in GT["must_not"] if _norm(n) in cast_names]
    char_m = match_gt(GT["characters"], cast)
    loc_m = match_gt(GT["locations"], locs)
    plan = _build_skeleton_plan(project_dir)
    spine = g.story_spine
    return {
        "graph_counts": {
            "cast": len(cast),
            "locations": len(locs),
            "props": len(g.props or {}),
            "beats": len(g.beats or {}),
            "frames": len(g.frames or {}),
        },
        "cast": cast,
        "locations": locs,
        "characters_match": char_m,
        "locations_match": loc_m,
        "noise_hits": noise_hits,
        "spine": {
            "logline": spine.logline,
            "throughline": spine.throughline,
            "arc": list(spine.arc or []),
        },
        "beats": [
            {
                "id": bid,
                "title": getattr(b, "title", None),
                "intent": getattr(b, "beat_intent", None),
                "what": (getattr(b, "what_happens", None) or "")[:160],
                "cast": list(getattr(b, "cast_present", None) or []),
                "loc": getattr(b, "primary_location", None),
            }
            for bid, b in ((i, (g.beats or {}).get(i)) for i in (g.beat_order or list((g.beats or {}).keys())))
            if b is not None
        ],
        "script_scenes": len(plan.get("scenes") or []),
        "scores": {
            "char_recall": len(char_m["found"]) / max(len(GT["characters"]), 1),
            "loc_recall": len(loc_m["found"]) / max(len(GT["locations"]), 1),
            "noise_clean": 1.0 if not noise_hits else max(0.0, 1.0 - 0.2 * len(noise_hits)),
            "multi_beat": 1.0 if len(g.beats or {}) >= 4 else 0.0,
            "spine_filled": 1.0 if (spine.logline or "").strip() else 0.0,
            "canonical_cast": 1.0
            if len(cast) <= 8 and not any("alsire" in _norm(c["name"]) and c["name"] != "Commander Lyron Alsire" for c in cast if "alsire" in _norm(c["name"]) or "lyron" in _norm(c["name"]))
            else 0.5,
        },
        "beat_roster_notes": _beat_roster_notes(g),
    }


def _beat_roster_notes(g) -> list[dict]:
    """Heuristic beat-level presence checks for ep1 chapter arcs."""
    notes = []
    # Expected rough presence by beat index (1-based heuristics)
    expect = {
        1: {"cast": {"watanabe"}, "loc": "mikasa", "forbid": {"lyra", "petey"}},
        2: {"cast": {"watanabe"}, "loc": "mikasa", "forbid": {"lyra"}},  # first contact; petey only at ch1 end cutaway
        3: {"cast": {"petey"}, "loc": "shop", "forbid": {"lyra", "watanabe"}},
        4: {"cast": {"petey"}, "loc": "shop", "forbid": {"lyra"}},
        5: {"cast": set(), "loc": "armada", "forbid": {"petey", "watanabe"}},
        6: {"cast": {"lyra"}, "loc": "armada", "forbid": {"petey"}},
        7: {"cast": {"masles", "ssiwo"}, "loc": "starlight", "forbid": {"petey"}},
        8: {"cast": {"lyra", "lyron", "alsire"}, "loc": "starlight", "forbid": {"petey"}},
        9: {"cast": {"lyra"}, "loc": "starlight", "forbid": {"petey"}},
        10: {"cast": {"lyra"}, "loc": "starlight", "forbid": {"petey"}},
        11: {"cast": {"lyra"}, "loc": {"earth", "tokyo", "starlight"}, "forbid": {"petey"}},
        12: {"cast": {"lyra"}, "loc": {"earth", "tokyo", "shop"}, "forbid": set()},
    }
    order = list(g.beat_order or list((g.beats or {}).keys()))
    for i, bid in enumerate(order, start=1):
        b = (g.beats or {}).get(bid)
        if b is None:
            continue
        cast_blob = " ".join(list(getattr(b, "cast_present", None) or [])).lower()
        loc = str(getattr(b, "primary_location", "") or "").lower()
        exp = expect.get(i) or {}
        need = exp.get("cast") or set()
        forbid = exp.get("forbid") or set()
        loc_need = exp.get("loc")
        ok_cast = all(any(tok in cast_blob for tok in ([need] if isinstance(need, str) else need)) for _ in [0]) if need else True
        # simpler: each required token appears in cast_blob
        if isinstance(need, set):
            ok_cast = all(any(tok in cast_blob for tok in [n]) for n in need) if need else True
            # empty need means empty cast preferred
            if not need:
                ok_cast = cast_blob.strip() == ""
        ok_forbid = not any(f in cast_blob for f in forbid)
        if isinstance(loc_need, set):
            ok_loc = any(x in loc for x in loc_need)
        elif loc_need:
            ok_loc = loc_need in loc
        else:
            ok_loc = True
        notes.append(
            {
                "beat": bid,
                "index": i,
                "cast": list(getattr(b, "cast_present", None) or []),
                "loc": getattr(b, "primary_location", None),
                "ok_required_cast": ok_cast,
                "ok_forbid": ok_forbid,
                "ok_loc": ok_loc,
                "pass": bool(ok_cast and ok_forbid and ok_loc),
            }
        )
    return notes


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--project-dir", default="")
    ap.add_argument("--source", default=r"C:\Users\Nikoles\Dropbox\Inter_Knotted\ep1.txt")
    ap.add_argument("--extract-only", action="store_true")
    ap.add_argument("--out", default="")
    args = ap.parse_args()

    report: dict = {"gt": GT}
    if args.extract_only or not args.project_dir:
        src_path = Path(args.source)
        text = src_path.read_text(encoding="utf-8", errors="replace")
        cut = text.find("Next Episode Hello World")
        if cut > 0:
            text = text[:cut]
        report["extract"] = score_extract(text)
    if args.project_dir:
        report["graph"] = score_graph(Path(args.project_dir))

    # Composite
    scores = (report.get("graph") or report.get("extract") or {}).get("scores") or {}
    if scores:
        vals = list(scores.values())
        report["composite"] = round(sum(vals) / max(len(vals), 1), 3)

    print(json.dumps(report, indent=2, ensure_ascii=False)[:12000])
    if args.out:
        Path(args.out).write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"Wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
