#!/usr/bin/env python3
"""Live audit: Story Atom project_graph → MW narrative graph must not drop ids.

Usage:
  python scripts/audit_sa_translate_drops.py --sandbox <path>
  python scripts/audit_sa_translate_drops.py --sandbox ... --json out.json

Exit 0 only when the audit reports zero drops for the tracked inventories.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

# Repo root on path
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pipeline.storyatom.translate import translate_stage1, translate_stage4
from pipeline.storyatom.v15_graph import (
    load_project_graph,
    project_frames,
    _nodes_by_prefix,
)


# Every Story Atom node kind, and what Morpheus is supposed to do with it.
#
# This registry exists because a count-only audit cannot see a kind it was never
# told about. The v1.5 pin introduced first-class ``state_`` nodes and this audit
# reported "zero drops" while every wardrobe state was being dropped on the
# floor: cast cards rendered empty and the phase-4 references gate could not
# open. A new SA pin that adds a kind now fails here instead.
#
#   consumed  — lands in the MW graph and is inventory-checked below
#   rewritten — lands in the MW graph under Morpheus ids (count-checked, not id-checked)
#   folded    — carried as prose/fields on another node rather than as its own node
#   internal  — deliberately agent-side only; must NOT reach the graph or the UI
SA_NODE_KINDS: dict[str, str] = {
    "age": "consumed",
    "cast": "consumed",
    "crd": "consumed",       # crowd plate -> CastNode(tier="crowd")
    "xtra": "consumed",      # named walk-on -> CastNode(tier="extra")
    "state": "consumed",     # wardrobe state -> ages[].states + cast[].states mirror
    "loc": "consumed",
    "subloc": "consumed",
    "prop": "consumed",
    "scene": "consumed",
    "dlg": "consumed",
    "dlgx": "consumed",
    "spc": "consumed",
    "nar": "consumed",
    "ke": "consumed",
    "chr": "consumed",       # chronicle rows -> scene outline + beat citations
    "beat": "rewritten",
    "frame": "rewritten",
    "panel": "rewritten",
    "page": "rewritten",
    "vw": "rewritten",       # -> LocationCameraView
    "evt": "folded",         # beat events -> beat/frame prose
    "mov": "folded",         # movement phases -> frame motion
    "aes": "folded",         # -> project media style
    "vis": "folded",         # -> world/visual register
    "syn": "folded",         # -> project synopsis
    "thm": "folded",
    "arc": "folded",
    "rel": "folded",
    "lore": "folded",
    "lane": "folded",
    "mode": "folded",
    "cfl": "folded",
    "cul": "internal",       # cultures feed wardrobe authoring only
    "image": "internal",
    "sound": "internal",
    "video": "internal",
    "media": "internal",
}


def _cid(node: dict[str, Any]) -> str:
    return str(node.get("cid") or node.get("id") or "").strip()


def _field_bag(node: dict[str, Any]) -> dict[str, Any]:
    fields = node.get("fields") if isinstance(node.get("fields"), dict) else {}
    if fields:
        return fields
    return {k: v for k, v in node.items() if k not in {"tags", "rehydrated"}}


def inventory_sa(sa: dict[str, Any]) -> dict[str, Any]:
    by_type: Counter[str] = Counter()
    by_prefix: Counter[str] = Counter()
    nodes = [n for n in (sa.get("nodes") or []) if isinstance(n, dict)]
    for n in nodes:
        by_type[str(n.get("type") or "?")] += 1
        cid = _cid(n)
        if "_" in cid:
            by_prefix[cid.split("_", 1)[0] + "_"] += 1

    dlg_ids = {
        _cid(n)
        for n in nodes
        if _cid(n).startswith(("dlg_", "dlgx_"))
    }
    cast_ids = {_cid(n) for n in nodes if _cid(n).startswith("cast_")}
    crd_ids = {_cid(n) for n in nodes if _cid(n).startswith("crd_")}
    xtra_ids = {_cid(n) for n in nodes if _cid(n).startswith("xtra_")}
    loc_ids = {_cid(n) for n in nodes if _cid(n).startswith("loc_")}
    subloc_ids = {_cid(n) for n in nodes if _cid(n).startswith("subloc_")}
    scene_ids = {_cid(n) for n in nodes if _cid(n).startswith("scene_")}
    beat_ids = {_cid(n) for n in nodes if _cid(n).startswith("beat_")}
    frame_ids = {_cid(n) for n in nodes if _cid(n).startswith("frame_")}
    panel_ids = {_cid(n) for n in nodes if _cid(n).startswith("panel_")}
    page_ids = {_cid(n) for n in nodes if _cid(n).startswith("page_")}
    prop_ids = {_cid(n) for n in nodes if _cid(n).startswith("prop_")}

    # Frame-referenced dialogue
    frame_dlg: set[str] = set()
    for fr in project_frames(sa):
        for raw in fr.get("dialogue") or []:
            if isinstance(raw, str) and raw.startswith(("dlg_", "dlgx_")):
                frame_dlg.add(raw)
            elif isinstance(raw, dict):
                did = str(raw.get("id") or raw.get("dialogue_id") or "").strip()
                if did.startswith(("dlg_", "dlgx_")):
                    frame_dlg.add(did)

    # Direction tokens on frames (rad_/orb_)
    frame_views: set[str] = set()
    for fr in project_frames(sa):
        view = str(fr.get("view") or "").strip()
        if view:
            frame_views.add(view)

    # Location orbital/radial keys authored by SA
    loc_view_keys: dict[str, list[str]] = {}
    for item in _nodes_by_prefix(sa, "loc_"):
        cid = str(item.get("cid") or item.get("id") or "")
        keys: list[str] = []
        for kind, prefix in (("radial", "rad_"), ("orbital", "orb_")):
            bag = item.get(kind)
            if isinstance(bag, dict):
                for k in bag:
                    token = f"{prefix}{str(k).zfill(3)}" if str(k).isdigit() else f"{prefix}{k}"
                    # SA frames use rad_240 / orb_000 style
                    if str(k).isdigit():
                        token = f"{prefix}{int(k):03d}"
                    keys.append(token)
        if keys:
            loc_view_keys[cid] = keys

    return {
        "node_count": len(nodes),
        "by_type": dict(by_type),
        "by_prefix": dict(by_prefix),
        "dlg_ids": sorted(dlg_ids),
        "cast_ids": sorted(cast_ids),
        "crd_ids": sorted(crd_ids),
        "xtra_ids": sorted(xtra_ids),
        "loc_ids": sorted(loc_ids),
        "subloc_ids": sorted(subloc_ids),
        "scene_ids": sorted(scene_ids),
        "beat_ids": sorted(beat_ids),
        "frame_ids": sorted(frame_ids),
        "panel_ids": sorted(panel_ids),
        "page_ids": sorted(page_ids),
        "prop_ids": sorted(prop_ids),
        "frame_dlg_ids": sorted(frame_dlg),
        "frame_views": sorted(frame_views),
        "loc_view_keys": loc_view_keys,
    }


def inventory_mw(graph: Any) -> dict[str, Any]:
    mw_dlg = {d.dialogue_id: d for d in graph.dialogue}
    mw_frame_dlg: set[str] = set()
    for f in graph.frames:
        mw_frame_dlg.update(f.dialogue_ids or [])
    mw_views: set[str] = set()
    for f in graph.frames:
        view = str(getattr(f.authored_camera, "facing_view", "") or "").strip()
        direction = str(getattr(f.authored_camera, "facing_direction", "") or "").strip()
        # Also retain raw view tokens when facing_view is empty — source_frame path
        # stores view on authored_camera.facing_view when set from SA view field.
        if view:
            mw_views.add(view)
        if direction:
            mw_views.add(direction)
    # Recover rad_/orb_ from image prompts / source when camera view missing
    # Prefer camera.facing_view; also scan frame source ids not needed.

    # Cast includes crd_ when mapped as crowd plates
    cast_ids = {c.cast_id for c in graph.cast}
    cast_by_tier = Counter(str(c.tier) for c in graph.cast)

    return {
        "cast": len(graph.cast),
        "cast_ids": sorted(cast_ids),
        "cast_by_tier": dict(cast_by_tier),
        "ages": len(graph.ages),
        "locations": len(graph.locations),
        "loc_ids": sorted(loc.location_id for loc in graph.locations),
        "sublocations": len(graph.sublocations),
        "subloc_ids": sorted(s.location_id for s in graph.sublocations),
        "scenes": len(graph.scenes),
        "scene_ids": sorted(s.scene_id for s in graph.scenes),
        "beats": len(graph.beats),
        "beat_ids": sorted(b.beat_id for b in graph.beats),
        "frames": len(graph.frames),
        "frame_source_ids": sorted(
            {str(f.source_frame_id or f.frame_id) for f in graph.frames}
        ),
        "pages": len(graph.pages),
        "props": len(graph.props),
        "prop_ids": sorted(p.prop_id for p in graph.props),
        "dialogue": len(graph.dialogue),
        "dlg_ids": sorted(mw_dlg),
        "dlg_empty_text": sorted(
            did for did, row in mw_dlg.items() if not str(row.text or "").strip()
        ),
        "frame_dlg_ids": sorted(mw_frame_dlg),
        "frames_with_cast_blocking": sum(1 for f in graph.frames if f.cast_blocking),
        "frames_with_image_prompt": sum(
            1 for f in graph.frames if str(f.image_prompt or "").strip()
        ),
        "frame_views": sorted(mw_views),
        "loc_camera_views": sum(len(loc.camera_views) for loc in graph.locations)
        + sum(len(s.camera_views) for s in graph.sublocations),
    }


def diff_sets(name: str, sa: set[str], mw: set[str]) -> dict[str, Any]:
    missing = sorted(sa - mw)
    extra = sorted(mw - sa)
    return {
        "name": name,
        "sa": len(sa),
        "mw": len(mw),
        "missing": missing,
        "extra_in_mw": extra,
        "ok": not missing,
    }


def audit(sandbox: Path, *, scope: str = "short_story") -> dict[str, Any]:
    sa = load_project_graph(sandbox)
    if not sa:
        raise SystemExit(f"no project_graph.json under {sandbox}")

    sa_inv = inventory_sa(sa)
    stage1 = translate_stage1(
        sandbox,
        project_name=sandbox.name,
        project_id=sandbox.name,
        scope=scope,
        creative_freedom="creative",
        media_style="live_clear",
        media_style_prefix="cinematic live action",
    )
    graph = translate_stage4(sandbox, stage1)
    mw_inv = inventory_mw(graph)

    checks: list[dict[str, Any]] = []

    # Dialogue nodes
    checks.append(
        diff_sets(
            "dialogue_nodes_dlg_dlgx",
            set(sa_inv["dlg_ids"]),
            set(mw_inv["dlg_ids"]),
        )
    )
    # Frame-referenced dialogue must bind
    checks.append(
        diff_sets(
            "frame_referenced_dialogue",
            set(sa_inv["frame_dlg_ids"]),
            set(mw_inv["frame_dlg_ids"]),
        )
    )
    # Cast principals
    checks.append(
        diff_sets("cast_ids", set(sa_inv["cast_ids"]), set(mw_inv["cast_ids"]))
    )
    # Crowds / extras as cast (allow crd_ / xtra_ ids on MW cast)
    crowd_extra_sa = set(sa_inv["crd_ids"]) | set(sa_inv["xtra_ids"])
    # Accept either raw crd_/xtra_ id or cast_ rewritten form
    mw_cast = set(mw_inv["cast_ids"])
    crowd_ok_missing = []
    for cid in sorted(crowd_extra_sa):
        if cid in mw_cast:
            continue
        alt = f"cast_{cid}" if not cid.startswith("cast_") else cid
        if alt not in mw_cast:
            crowd_ok_missing.append(cid)
    checks.append(
        {
            "name": "crowd_extra_crd_xtra",
            "sa": len(crowd_extra_sa),
            "mw": len(crowd_extra_sa) - len(crowd_ok_missing),
            "missing": crowd_ok_missing,
            "extra_in_mw": [],
            "ok": not crowd_ok_missing,
        }
    )
    checks.append(
        diff_sets("locations", set(sa_inv["loc_ids"]), set(mw_inv["loc_ids"]))
    )
    checks.append(
        diff_sets("sublocations", set(sa_inv["subloc_ids"]), set(mw_inv["subloc_ids"]))
    )
    checks.append(
        diff_sets("scenes", set(sa_inv["scene_ids"]), set(mw_inv["scene_ids"]))
    )
    # Beats: MW may re-prefix; compare counts + source beat machine ids loosely
    checks.append(
        {
            "name": "beats_count",
            "sa": len(sa_inv["beat_ids"]),
            "mw": mw_inv["beats"],
            "missing": [],
            "extra_in_mw": [],
            "ok": mw_inv["beats"] >= len(sa_inv["beat_ids"]),
            "note": "count must not thin",
        }
    )
    checks.append(
        {
            "name": "frames_count",
            "sa": len(sa_inv["frame_ids"]) + len(sa_inv["panel_ids"]),
            "mw": mw_inv["frames"],
            "missing": [],
            "extra_in_mw": [],
            "ok": mw_inv["frames"]
            >= len(sa_inv["frame_ids"]) + len(sa_inv["panel_ids"]),
            "note": "film frames + comic panels",
        }
    )
    checks.append(
        {
            "name": "dialogue_empty_text",
            "sa": 0,
            "mw": len(mw_inv["dlg_empty_text"]),
            "missing": mw_inv["dlg_empty_text"],
            "extra_in_mw": [],
            "ok": not mw_inv["dlg_empty_text"],
        }
    )
    checks.append(
        {
            "name": "frames_image_prompt",
            "sa": mw_inv["frames"],
            "mw": mw_inv["frames_with_image_prompt"],
            "missing": [],
            "extra_in_mw": [],
            "ok": mw_inv["frames_with_image_prompt"] == mw_inv["frames"]
            and mw_inv["frames"] > 0,
        }
    )
    # Direction views: SA frame view tokens must still be recoverable on MW frames
    # (facing_view or the raw SA token preserved somewhere on authored_camera)
    sa_views = set(sa_inv["frame_views"])
    # Build MW view set from authored_camera facing_view + any rad_/orb_ in facing_direction
    mw_view_tokens: set[str] = set()
    for f in graph.frames:
        fv = str(f.authored_camera.facing_view or "").strip()
        fd = str(f.authored_camera.facing_direction or "").strip()
        if fv:
            mw_view_tokens.add(fv)
        if fd.startswith(("rad_", "orb_")):
            mw_view_tokens.add(fd)
        # Also accept when facing_view was rewritten to north_view etc — track loss
        # of SA token specifically:
    missing_views = sorted(sa_views - mw_view_tokens)
    checks.append(
        {
            "name": "frame_direction_view_tokens",
            "sa": len(sa_views),
            "mw": len(sa_views) - len(missing_views),
            "missing": missing_views,
            "extra_in_mw": [],
            "ok": not missing_views,
            "note": "SA rad_/orb_ tokens must not be replaced away",
        }
    )

    # Wardrobe states: SA authors them as first-class state_ nodes that point up
    # at their owner (cast_id + age_id). Regression guard for the v1.5 pin, which
    # dropped all of them because project_world only read age.states downward.
    sa_state_ids = {_cid(n) for n in (sa.get("nodes") or []) if _cid(n).startswith("state_")}
    mw_state_ids: set[str] = set()
    for age in graph.ages:
        mw_state_ids.update(str(s.state_id) for s in (age.states or []))
    checks.append(diff_sets("cast_states", sa_state_ids, mw_state_ids))

    # The mirror the studio cast cards and the phase-4 gate both read.
    mirrored = {str(s.state_id) for c in graph.cast for s in (c.states or [])}
    checks.append(
        {
            "name": "cast_states_mirror",
            "sa": len(sa_state_ids),
            "mw": len(mirrored),
            "missing": sorted(sa_state_ids - mirrored),
            "extra_in_mw": [],
            "ok": not (sa_state_ids - mirrored),
            "note": "cast[].states mirror — empty here renders empty cast cards",
        }
    )

    sa_age_ids = {_cid(n) for n in (sa.get("nodes") or []) if _cid(n).startswith("age_")}
    checks.append(
        {
            "name": "ages_count",
            "sa": len(sa_age_ids),
            "mw": mw_inv["ages"],
            "missing": [],
            "extra_in_mw": [],
            "ok": mw_inv["ages"] >= len(sa_age_ids),
            "note": "MW re-ids ages as {cast_id}_{source_age_id}",
        }
    )

    # Unknown node kinds: a new SA pin must declare its intent in SA_NODE_KINDS
    # rather than silently vanishing between the package and the graph.
    seen_kinds = {
        _cid(n).split("_", 1)[0] for n in (sa.get("nodes") or []) if "_" in _cid(n)
    }
    unknown = sorted(seen_kinds - set(SA_NODE_KINDS))
    checks.append(
        {
            "name": "known_node_kinds",
            "sa": len(seen_kinds),
            "mw": len(seen_kinds) - len(unknown),
            "missing": unknown,
            "extra_in_mw": [],
            "ok": not unknown,
            "note": "undeclared SA node kind — map it or mark it internal",
        }
    )

    drops = [c for c in checks if not c["ok"]]
    report = {
        "sandbox": str(sandbox),
        "sa": {
            "node_count": sa_inv["node_count"],
            "by_type": sa_inv["by_type"],
            "dlg": len(sa_inv["dlg_ids"]),
            "cast": len(sa_inv["cast_ids"]),
            "crd": len(sa_inv["crd_ids"]),
            "xtra": len(sa_inv["xtra_ids"]),
            "loc": len(sa_inv["loc_ids"]),
            "subloc": len(sa_inv["subloc_ids"]),
            "frames": len(sa_inv["frame_ids"]),
            "panels": len(sa_inv["panel_ids"]),
            "frame_views": sa_inv["frame_views"],
        },
        "mw": {
            "cast": mw_inv["cast"],
            "cast_by_tier": mw_inv["cast_by_tier"],
            "locations": mw_inv["locations"],
            "sublocations": mw_inv["sublocations"],
            "scenes": mw_inv["scenes"],
            "beats": mw_inv["beats"],
            "frames": mw_inv["frames"],
            "dialogue": mw_inv["dialogue"],
            "frames_with_cast_blocking": mw_inv["frames_with_cast_blocking"],
            "loc_camera_views": mw_inv["loc_camera_views"],
        },
        "checks": checks,
        "drop_count": len(drops),
        "zero_drops": len(drops) == 0,
    }
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sandbox", required=True, type=Path)
    parser.add_argument("--scope", default="short_story")
    parser.add_argument("--json", type=Path, default=None)
    args = parser.parse_args()
    report = audit(args.sandbox.resolve(), scope=args.scope)
    if args.json:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("sandbox", "sa", "mw", "drop_count", "zero_drops")}, indent=2))
    print("--- checks ---")
    for c in report["checks"]:
        status = "OK" if c["ok"] else "DROP"
        missing = c.get("missing") or []
        print(
            f"[{status}] {c['name']}: sa={c['sa']} mw={c['mw']}"
            + (f" missing={missing[:8]}{'…' if len(missing) > 8 else ''}" if missing else "")
        )
    return 0 if report["zero_drops"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
