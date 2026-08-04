"""Audit project_graph field coverage vs design expectations."""

from __future__ import annotations

import json
import sys
from pathlib import Path


def emptyish(v) -> bool:
    if v is None:
        return True
    if isinstance(v, str) and not v.strip():
        return True
    if isinstance(v, (list, dict)) and len(v) == 0:
        return True
    return False


def walk_empty(obj, path: str = "") -> list[str]:
    miss: list[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            p = f"{path}.{k}" if path else k
            if emptyish(v):
                miss.append(p)
            else:
                miss.extend(walk_empty(v, p))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            miss.extend(walk_empty(v, f"{path}[{i}]"))
    return miss


def scan_placeholders(obj, path: str = "", bad: list | None = None) -> list:
    if bad is None:
        bad = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            scan_placeholders(v, f"{path}.{k}" if path else k, bad)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            scan_placeholders(v, f"{path}[{i}]", bad)
    elif isinstance(obj, str):
        low = obj.strip().lower()
        if low in {"unknown", "n/a", "none", "tbd", "unspecified", "null", "?"}:
            bad.append((path, obj))
    return bad


def has_excerpt(obj) -> bool:
    if not isinstance(obj, dict):
        return False
    return "in" in obj and "out" in obj


def main() -> int:
    root = Path(sys.argv[1] if len(sys.argv) > 1 else "sandboxes/blue-door-smoke-afb271d8b4")
    graph = json.loads((root / "graph/project_graph.json").read_text(encoding="utf-8"))
    status = json.loads((root / "status.json").read_text(encoding="utf-8"))
    usage = json.loads((root / "usage.json").read_text(encoding="utf-8")) if (root / "usage.json").exists() else {}

    print("=== STATUS ===")
    print(json.dumps({k: status.get(k) for k in ["status", "phase", "progress_pct", "error", "usage_summary"]}, indent=2))
    print("\n=== STATS ===")
    print(json.dumps(graph.get("stats"), indent=2))

    world = graph.get("world") or {}
    story = graph.get("story") or {}
    scenes = graph.get("scenes") or []

    # Design checklist coverage
    checklist = {
        "world.era": not emptyish(world.get("era")),
        "world.advancements": not emptyish(world.get("advancements")),
        "world.principles": len(world.get("principles") or []) > 0,
        "world.species": not emptyish(world.get("species")),
        "cast_count": len(world.get("cast") or []),
        "location_count": len(world.get("locations") or []),
        "prop_count": len(world.get("props") or []),
        "faction_count": len(world.get("factions") or []),
        "culture_count": len(world.get("cultures") or []),
        "story.logline": not emptyish(story.get("logline")),
        "story.time_span": not emptyish(story.get("time_span")),
        "story.narratives": len(story.get("narratives") or []),
        "story.dialogue": len(story.get("dialogue") or []),
        "story.key_events": len(story.get("key_events") or []),
        "scenes": len(scenes),
    }
    print("\n=== DESIGN CHECKLIST ===")
    for k, v in checklist.items():
        print(f"  {k}: {v}")

    print("\n=== CAST COVERAGE ===")
    cast_req = ["id", "name", "genotype", "ages", "relations"]
    geno_req = ["gender", "eyes", "hair", "skin", "species"]
    for c in world.get("cast") or []:
        missing = [f for f in cast_req if emptyish(c.get(f))]
        g = c.get("genotype") or {}
        gmiss = [f for f in geno_req if emptyish(g.get(f))]
        enr = c.get("enrichment")
        ages = (enr or {}).get("ages") if isinstance(enr, dict) else None
        state_n = 0
        state_fields_ok = 0
        state_fields_total = 0
        wardrobe_fields = ["headware", "top", "bottoms", "footware"]
        phys_blocks = ["hair", "stature", "facial", "voice"]
        if ages:
            for a in ages:
                for st in a.get("states") or []:
                    state_n += 1
                    w = ((st.get("wardrobe") or {}).get("custom") or {})
                    for f in wardrobe_fields:
                        state_fields_total += 1
                        if not emptyish(w.get(f)):
                            state_fields_ok += 1
                    phys = st.get("physiological") or {}
                    for b in phys_blocks:
                        state_fields_total += 1
                        if not emptyish(phys.get(b)):
                            state_fields_ok += 1
        print(
            f"- {c.get('id')} {c.get('name')!r} "
            f"missing_top={missing or '-'} geno_miss={gmiss or '-'} "
            f"ages={len(c.get('ages') or [])} relations={len(c.get('relations') or [])} "
            f"enrich={'yes' if enr else 'NO'} states={state_n} "
            f"state_fill={state_fields_ok}/{state_fields_total}"
        )

    cultures = world.get("cultures") or []
    if cultures:
        # Declared is not the number that matters: a culture with no dress, or one
        # nobody belongs to, reaches no shot in the finished piece.
        from storyatom.graph.culture import culture_flags, members_of

        print("\n=== CULTURE COVERAGE ===")
        for culture in cultures:
            registers = list((culture.get("dress") or {}).keys())
            print(
                f"- {culture.get('id')} {culture.get('name')!r} "
                f"dress={registers or 'NO'} "
                f"aesthetic={len(culture.get('aesthetic') or {})} fields "
                f"codes={len(culture.get('codes') or [])} "
                f"worn_by={len(members_of(culture, world.get('cast') or []))}"
            )
        for flag in culture_flags(cultures, world.get("cast") or []):
            print(f"  ! {flag['code']}: {flag['path']}")

    print("\n=== LOCATION COVERAGE ===")
    for loc in world.get("locations") or []:
        enr = loc.get("enrichment") or {}
        print(
            f"- {loc.get('id')} {loc.get('name')!r} "
            f"desc={'yes' if not emptyish(loc.get('description')) else 'NO'} "
            f"excerpt={'yes' if has_excerpt(loc.get('source_excerpt') or {}) else 'NO'} "
            f"enrich={'yes' if enr else 'NO'} "
            f"interior={'yes' if not emptyish(enr.get('interior')) else 'empty'} "
            f"exterior={'yes' if not emptyish(enr.get('exterior')) else 'empty'} "
            f"scale={enr.get('scale')}"
        )

    print("\n=== PROP COVERAGE ===")
    for p in world.get("props") or []:
        enr = p.get("enrichment") or {}
        print(
            f"- {p.get('id')} {p.get('name')!r} "
            f"function={'yes' if not emptyish(p.get('function')) else 'NO'} "
            f"operation={'yes' if not emptyish(p.get('operation')) else 'NO'} "
            f"appearance={p.get('appearance')} "
            f"enrich_states={len(enr.get('states') or [])}"
        )

    print("\n=== FACTION COVERAGE ===")
    for f in world.get("factions") or []:
        print(f"- {f.get('id')} {f.get('name')!r} attire={f.get('attire')!r} desc_len={len(f.get('description') or '')}")

    print("\n=== STORY DETAIL ===")
    print("logline:", (story.get("logline") or "")[:220])
    print("time_span:", story.get("time_span"))
    for n in story.get("narratives") or []:
        edges = n.get("edges") or {}
        print(
            f"  narrative {n.get('id')} {n.get('title')!r} "
            f"synopsis_len={len(n.get('synopsis') or '')} "
            f"edges cast={len(edges.get('cast') or [])} props={len(edges.get('props') or [])} "
            f"locs={len(edges.get('locations') or [])} fac={len(edges.get('factions') or [])}"
        )
    dlg_with_excerpt = 0
    for d in story.get("dialogue") or []:
        if has_excerpt(d.get("excerpt") or {}):
            dlg_with_excerpt += 1
        print(
            f"  dialogue cast={d.get('cast_id')} excerpt={d.get('excerpt')} note={(d.get('note') or '')[:60]}"
        )
    print(f"dialogue with excerpts: {dlg_with_excerpt}/{len(story.get('dialogue') or [])}")
    for e in story.get("key_events") or []:
        print(
            f"  key_event {e.get('id')}: {(e.get('summary') or '')[:90]} excerpt={e.get('source_excerpt')}"
        )

    print("\n=== SCENE / BEAT / FRAME COVERAGE ===")
    total_beats = total_events = total_frames = 0
    scenes_with_excerpts = 0
    events_with_cast_state = 0
    frames_with_shot = 0
    frames_with_entities = 0
    frames_with_camera = 0
    for sc in scenes:
        beats = sc.get("beats") or []
        nframes = sum(len(b.get("frames") or []) for b in beats)
        total_beats += len(beats)
        ex = sc.get("excerpts") or {}
        has_ex = bool(ex) and (
            has_excerpt(ex.get("scene") or {})
            or any(has_excerpt(x) for x in (ex.get("dialogue") or []) if isinstance(x, dict))
        )
        if has_ex:
            scenes_with_excerpts += 1
        print(
            f"scene {sc.get('id')} #{sc.get('number')} {sc.get('title')!r} "
            f"summary_len={len(sc.get('summary') or '')} beats={len(beats)} frames={nframes} "
            f"entities={sc.get('entities')} narrative_edges={sc.get('narrative_edges')} "
            f"excerpts={'yes' if has_ex else 'weak/missing'}"
        )
        print(f"  excerpts raw={ex}")
        for b in beats:
            evs = b.get("events") or []
            frs = b.get("frames") or []
            total_events += len(evs)
            total_frames += len(frs)
            print(
                f"  beat {b.get('id')} order={b.get('order')} tod={b.get('time_of_day')!r} "
                f"loc={b.get('location_id')!r} tension={b.get('tension')} events={len(evs)} frames={len(frs)}"
            )
            for e in evs:
                ent = e.get("entities") or {}
                present = ent.get("present") if isinstance(ent, dict) else None
                has_state = False
                if isinstance(present, list):
                    for p in present:
                        if isinstance(p, dict) and (p.get("age_id") or p.get("state_id")):
                            has_state = True
                if has_state:
                    events_with_cast_state += 1
                print(
                    f"    event {e.get('id')}: {(e.get('description') or '')[:80]}"
                )
                print(f"      present={present} interactions={(ent.get('interactions') if isinstance(ent, dict) else None)!r}")
                print(f"      edges={e.get('edges')}")
            for f in frs:
                shot = f.get("shot_description") or ""
                if shot.strip():
                    frames_with_shot += 1
                if f.get("entities_visible"):
                    frames_with_entities += 1
                if f.get("camera"):
                    frames_with_camera += 1
                print(
                    f"    frame {f.get('event_id')}: shot_len={len(shot)} "
                    f"camera={f.get('camera')} visible={len(f.get('entities_visible') or [])} "
                    f"tod={f.get('time_of_day')!r}"
                )
                if shot:
                    print(f"      shot: {shot[:180].replace(chr(10), ' ')}")

    print("\n=== ROLLUP ===")
    print(f"scenes={len(scenes)} beats={total_beats} events={total_events} frames={total_frames}")
    print(f"scenes_with_usable_excerpts={scenes_with_excerpts}/{len(scenes)}")
    print(f"events_with_cast_age_state={events_with_cast_state}/{total_events}")
    print(f"frames_with_shot={frames_with_shot}/{total_frames}")
    print(f"frames_with_entities_visible={frames_with_entities}/{total_frames}")
    print(f"frames_with_camera={frames_with_camera}/{total_frames}")

    bad = scan_placeholders(graph)
    print(f"\n=== PLACEHOLDER STRINGS (unknown/n/a/…) === {len(bad)}")
    for p, v in bad[:40]:
        print(f"  {p} = {v!r}")

    empties = [
        e
        for e in walk_empty(graph)
        if "assumptions" not in e and not e.endswith(".raw")
    ]
    print(f"\n=== EMPTY PATHS (non-assumptions) === {len(empties)}")
    # group by top section
    buckets: dict[str, int] = {}
    for e in empties:
        top = e.split(".")[0].split("[")[0]
        buckets[top] = buckets.get(top, 0) + 1
    print("by top-level:", buckets)
    for e in empties[:80]:
        print(f"  {e}")

    # expected design fields often missing in v1
    gaps = []
    if not story.get("dialogue"):
        gaps.append("story.dialogue empty or missing")
    if not any((c.get("enrichment") for c in world.get("cast") or [])):
        gaps.append("cast enrichment missing")
    # facial subfields, voice, etc.
    facial_missing = 0
    facial_total = 0
    for c in world.get("cast") or []:
        enr = c.get("enrichment") or {}
        for a in enr.get("ages") or []:
            for st in a.get("states") or []:
                facial = ((st.get("physiological") or {}).get("facial") or {})
                for f in ["head_shape", "jaw", "ears", "eyes", "brow"]:
                    facial_total += 1
                    if emptyish(facial.get(f)):
                        facial_missing += 1
    gaps.append(f"cast facial subfields empty: {facial_missing}/{facial_total}")
    if total_frames < total_events:
        gaps.append(f"frames < events ({total_frames}<{total_events}) — some events lack frames")
    if total_events == 0:
        gaps.append("no beat events")

    print("\n=== NOTABLE GAPS / OMISSIONS ===")
    for g in gaps:
        print(f"  - {g}")

    # density: source lines vs graph richness
    grid_path = root / "source/source_grid.json"
    if grid_path.exists():
        grid = json.loads(grid_path.read_text(encoding="utf-8"))
        print("\n=== SOURCE VS GRAPH DENSITY ===")
        print(f"source lines: {grid.get('line_count')}")
        print(f"source files: {grid.get('files')}")
        print(f"cast/loc/prop/scene/beat/frame: "
              f"{checklist['cast_count']}/{checklist['location_count']}/{checklist['prop_count']}/"
              f"{checklist['scenes']}/{total_beats}/{total_frames}")

    if usage:
        t = usage.get("totals") or {}
        print("\n=== USAGE ===")
        print(
            f"calls={t.get('calls')} tokens={t.get('total_tokens')} "
            f"cost=${t.get('total_cost_usd')} by_provider={list((usage.get('by_provider') or {}).keys())}"
        )

    print("\n=== ARTIFACT SIZES ===")
    for p in sorted(root.rglob("*")):
        if p.is_file() and p.suffix in {".json", ".pdf", ".md", ".txt"}:
            print(f"  {p.relative_to(root)}: {p.stat().st_size:,} bytes")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
