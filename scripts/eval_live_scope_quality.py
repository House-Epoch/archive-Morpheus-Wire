"""Evaluate quality / drops across live scope sandboxes for the same source.

Usage:
  python scripts/eval_live_scope_quality.py sandboxes/ik-ep1-trailer-* sandboxes/ik-ep1-short-film-* ...
  python scripts/eval_live_scope_quality.py --glob "sandboxes/ik-ep1-*"
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

DIRECTIONAL_VIEWS = (
    "northwest_view",
    "north_view",
    "northeast_view",
    "southeast_view",
    "south_view",
    "southwest_view",
)


def load(path: Path) -> dict | list | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        return {"_error": str(e)}


def count_directional_views(entities: dict) -> dict:
    locs = (entities or {}).get("locations") or {}
    if not isinstance(locs, dict):
        return {"locations": 0, "sub_locations": 0, "views_filled": 0, "views_expected": 0, "fill_pct": 0.0}
    sub_n = 0
    filled = 0
    expected = 0
    for loc in locs.values():
        if not isinstance(loc, dict):
            continue
        for zone in ("interior", "exterior"):
            z = loc.get(zone)
            if not isinstance(z, dict):
                continue
            for sub in z.get("sub_locations") or []:
                if not isinstance(sub, dict):
                    continue
                sub_n += 1
                expected += len(DIRECTIONAL_VIEWS)
                for v in DIRECTIONAL_VIEWS:
                    val = sub.get(v)
                    if isinstance(val, str) and val.strip() and "not detailed" not in val.lower():
                        filled += 1
    pct = (100.0 * filled / expected) if expected else 0.0
    return {
        "locations": len(locs),
        "sub_locations": sub_n,
        "views_filled": filled,
        "views_expected": expected,
        "fill_pct": round(pct, 1),
    }


def frame_stats(frames_doc: dict | None, project_graph: dict | None) -> dict:
    frames = []
    if isinstance(frames_doc, dict):
        frames = frames_doc.get("frames") or []
    if not frames and isinstance(project_graph, dict):
        # nested under scenes
        for sc in project_graph.get("scenes") or []:
            for beat in sc.get("beats") or []:
                frames.extend(beat.get("frames") or [])
    n = len(frames)
    with_shot = 0
    with_facing = 0
    with_view_edge = 0
    with_view_desc = 0
    with_cast = 0
    with_depth = 0
    short_shots = 0
    errors = 0
    for fr in frames:
        if not isinstance(fr, dict):
            continue
        shot = (fr.get("shot_description") or "").strip()
        if shot:
            with_shot += 1
            if len(shot) < 80:
                short_shots += 1
        cam = fr.get("camera") if isinstance(fr.get("camera"), dict) else {}
        cfd = fr.get("camera_facing_direction") if isinstance(fr.get("camera_facing_direction"), dict) else {}
        if not cfd and isinstance(fr.get("edges"), dict):
            maybe = fr["edges"].get("camera_facing_direction")
            if isinstance(maybe, dict):
                cfd = maybe
        if cam.get("facing_direction") or cfd.get("direction") or cfd.get("view"):
            with_facing += 1
        edge = cam.get("sublocation_view") if isinstance(cam.get("sublocation_view"), dict) else {}
        view_field = cfd.get("view") or edge.get("field")
        view_desc = cfd.get("description") if isinstance(cfd.get("description"), str) else None
        if not view_desc:
            view_desc = edge.get("description") if isinstance(edge.get("description"), str) else None
        if view_field:
            with_view_edge += 1
        if isinstance(view_desc, str) and view_desc.strip():
            with_view_desc += 1
        vis = fr.get("visible") if isinstance(fr.get("visible"), dict) else {}
        cast = vis.get("cast_age_state") or fr.get("entities_visible") or []
        if cast:
            with_cast += 1
        for c in cast if isinstance(cast, list) else []:
            if not isinstance(c, dict):
                continue
            pos = c.get("position") if isinstance(c.get("position"), dict) else {}
            if pos.get("depth") or pos.get("ground_depth"):
                with_depth += 1
                break
        if fr.get("error"):
            errors += 1
    def pct(x: int) -> float:
        return round(100.0 * x / n, 1) if n else 0.0
    return {
        "frames": n,
        "shot_pct": pct(with_shot),
        "facing_pct": pct(with_facing),
        "view_edge_pct": pct(with_view_edge),
        "view_desc_pct": pct(with_view_desc),
        "cast_pct": pct(with_cast),
        "depth_pct": pct(with_depth),
        "short_shot_pct": pct(short_shots),
        "errors": errors,
    }


def scene_beat_counts(project: Path) -> dict:
    scenes = load(project / "graph" / "scenes.json") or {}
    beats = load(project / "graph" / "beats.json") or {}
    sc_list = scenes.get("scenes") if isinstance(scenes, dict) else []
    sc_n = len(sc_list or [])
    beat_n = 0
    event_n = 0
    by_scene = beats.get("by_scene") if isinstance(beats, dict) else {}
    if isinstance(by_scene, dict):
        for doc in by_scene.values():
            for b in (doc or {}).get("beats") or []:
                beat_n += 1
                event_n += len(b.get("events") or [])
    return {"scenes": sc_n, "beats": beat_n, "events": event_n}


def evaluate(project: Path) -> dict:
    st = load(project / "status.json") or {}
    entities = load(project / "graph" / "entities.json") or {}
    frames = load(project / "graph" / "frames.json")
    pg = load(project / "graph" / "project_graph.json")
    usage = load(project / "usage.json") or {}
    counts = scene_beat_counts(project)
    views = count_directional_views(entities if isinstance(entities, dict) else {})
    fr = frame_stats(frames if isinstance(frames, dict) else None, pg if isinstance(pg, dict) else None)
    cost = None
    if isinstance(usage, dict):
        cost = usage.get("total_usd") or (usage.get("totals") or {}).get("usd")
    drops = []
    if st.get("status") not in ("completed", "running"):
        drops.append(f"status={st.get('status')}")
    if st.get("status") == "failed" or st.get("error"):
        drops.append(f"error={str(st.get('error') or '')[:200]}")
    if counts["scenes"] == 0 and st.get("phase") not in ("world", "story", "enrich"):
        drops.append("zero_scenes")
    if views["sub_locations"] and views["fill_pct"] < 80:
        drops.append(f"location_view_fill={views['fill_pct']}%")
    if fr["frames"] and fr["facing_pct"] < 50:
        drops.append(f"camera_facing_fill={fr['facing_pct']}%")
    if fr["frames"] and fr["view_desc_pct"] < 40:
        drops.append(f"camera_view_edge_desc={fr['view_desc_pct']}%")
    if fr["frames"] and fr["short_shot_pct"] > 25:
        drops.append(f"short_shots={fr['short_shot_pct']}%")
    if fr["errors"]:
        drops.append(f"frame_errors={fr['errors']}")
    return {
        "project_id": project.name,
        "scope": st.get("scope"),
        "status": st.get("status"),
        "phase": st.get("phase"),
        "progress_pct": st.get("progress_pct"),
        "counts": counts,
        "views": views,
        "frames": fr,
        "total_usd": cost,
        "drops": drops,
        "wiki_pdf": (project / "wiki" / "project_wiki.pdf").exists(),
        "project_graph": (project / "graph" / "project_graph.json").exists(),
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("projects", nargs="*", type=Path)
    ap.add_argument("--glob", default=None)
    args = ap.parse_args(argv)
    paths: list[Path] = []
    if args.glob:
        paths.extend(sorted(Path().glob(args.glob)))
    paths.extend(args.projects)
    # de-dupe dirs only
    dirs = []
    seen = set()
    for p in paths:
        p = p.resolve()
        if p.is_dir() and p.name not in seen:
            seen.add(p.name)
            dirs.append(p)
    if not dirs:
        print("No projects found", file=sys.stderr)
        return 2
    rows = [evaluate(d) for d in dirs]
    print(json.dumps(rows, indent=2))
    print("\n=== SUMMARY ===")
    for r in rows:
        c = r["counts"]
        v = r["views"]
        f = r["frames"]
        print(
            f"{r['project_id']}: scope={r['scope']} status={r['status']} phase={r['phase']} "
            f"pct={r['progress_pct']} scenes={c['scenes']} beats={c['beats']} events={c['events']} "
            f"frames={f['frames']} view_fill={v['fill_pct']}% facing={f['facing_pct']}% "
            f"edge_desc={f['view_desc_pct']}% drops={r['drops'] or 'none'} cost={r['total_usd']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
