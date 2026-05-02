"""One-shot backfill: lift world-lock fields from outline_skeleton.md
onto the structured cast/location/prop nodes in narrative_graph.json.

Background — AUDIT-2 from 2026-05-02 fine-tuning audit. Phase 2
entity_enrichment writes era / cultural_grounding into the
outline_skeleton.md ///CAST/LOCATION/PROP tags but the cc_parser
that built each project's narrative_graph.json never read those
fields, so the structured CastIdentity / LocationNode / PropNode
nodes shipped with empty era + cultural_grounding even when the
outline carried them.

This script walks every project under user_projects, downloads
its outline_skeleton.md and narrative_graph.json from Supabase
Storage, re-parses the cast/loc/prop tags, and patches the era +
cultural_grounding fields onto the graph in place. It does NOT
re-run Phase 2 enrichment — it only lifts data that's already in
the outline.

Run this AFTER deploying the cc_parser update so future runs lift
naturally; this fills in the gap for already-shipped graphs.

  USAGE
    python scripts/backfill_world_lock_2026_05_02.py [--dry-run]
                                                     [--project-id <id>]

  ENV
    MORPHEUSWIRE_SUPABASE_URL
    MORPHEUSWIRE_SUPABASE_SERVICE_ROLE_KEY
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path


def _env(key: str) -> str:
    p = Path.home() / ".claude" / ".env"
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.startswith(f"{key}="):
                return line[len(key) + 1:].strip()
    return os.environ.get(key, "")


SUPA = _env("MORPHEUSWIRE_SUPABASE_URL").rstrip("/") or "https://ecemhjaqlfzbirxwtudc.supabase.co"
KEY = _env("MORPHEUSWIRE_SUPABASE_SERVICE_ROLE_KEY")

if not KEY:
    print("ERROR: MORPHEUSWIRE_SUPABASE_SERVICE_ROLE_KEY required", file=sys.stderr)
    sys.exit(2)

HEADERS = {
    "apikey": KEY,
    "Authorization": f"Bearer {KEY}",
    "User-Agent": "morpheuse-wire-tooling/1.0",
}


def _http_json(url: str) -> object:
    req = urllib.request.Request(url, headers={**HEADERS, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode())


def _http_text(url: str) -> str | None:
    try:
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.read().decode()
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise


def _http_put(url: str, payload: bytes, *, content_type: str = "application/json") -> bool:
    req = urllib.request.Request(
        url,
        data=payload,
        method="PUT",
        headers={**HEADERS, "Content-Type": content_type, "x-upsert": "true"},
    )
    try:
        with urllib.request.urlopen(req, timeout=60):
            return True
    except urllib.error.HTTPError as exc:
        print(f"  [warn] upload failed: {exc.code} {exc.read()[:200]!r}", file=sys.stderr)
        return False


# ─── Tag parsing — minimal copy of graph/cc_parser._parse_tag_fields ─────

_RE_CAST = re.compile(r"^///CAST:\s*(.+)$", re.MULTILINE)
_RE_LOCATION = re.compile(r"^///LOCATION:\s*(.+)$", re.MULTILINE)
_RE_PROP = re.compile(r"^///PROP:\s*(.+)$", re.MULTILINE)
_RE_KV = re.compile(r"([\w\-]+)\s*=\s*(.*)$")


def _parse_tag_fields(line_body: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    segs = line_body.split(" | ") if " | " in line_body else line_body.split("|")
    for seg in segs:
        seg = seg.strip()
        m = _RE_KV.match(seg)
        if m:
            fields[m.group(1).strip()] = m.group(2).strip()
    return fields


def _world_lock_from_outline(outline_text: str) -> tuple[
    dict[str, dict[str, str]],
    dict[str, dict[str, str]],
    dict[str, dict[str, str]],
]:
    """Returns (cast_lock, loc_lock, prop_lock) keyed by id."""
    casts: dict[str, dict[str, str]] = {}
    locs: dict[str, dict[str, str]] = {}
    props: dict[str, dict[str, str]] = {}
    for m in _RE_CAST.finditer(outline_text):
        f = _parse_tag_fields(m.group(1))
        if f.get("id"):
            casts[f["id"]] = {
                "era": f.get("era", "").strip(),
                "cultural_grounding": f.get("cultural_grounding", "").strip(),
            }
    for m in _RE_LOCATION.finditer(outline_text):
        f = _parse_tag_fields(m.group(1))
        if f.get("id"):
            locs[f["id"]] = {
                "era": f.get("era", "").strip(),
                "cultural_grounding": f.get("cultural_grounding", "").strip(),
            }
    for m in _RE_PROP.finditer(outline_text):
        f = _parse_tag_fields(m.group(1))
        if f.get("id"):
            props[f["id"]] = {
                "era": f.get("era", "").strip(),
                "cultural_grounding": f.get("cultural_grounding", "").strip(),
            }
    return casts, locs, props


# ─── Backfill one project ────────────────────────────────────────────────

def _patch_project(project_id: str, *, dry_run: bool) -> dict[str, object]:
    base = f"{SUPA}/storage/v1/object/project-assets/{project_id}"
    outline = _http_text(f"{base}/creative_output/outline_skeleton.md")
    if outline is None:
        return {"project_id": project_id, "skipped": "no_outline"}

    cast_lock, loc_lock, prop_lock = _world_lock_from_outline(outline)
    has_any = any(any(v.values()) for v in {**cast_lock, **loc_lock, **prop_lock}.values())
    if not has_any:
        return {"project_id": project_id, "skipped": "no_world_lock_in_outline"}

    graph_url = f"{base}/graph/narrative_graph.json"
    raw = _http_text(graph_url)
    if raw is None:
        return {"project_id": project_id, "skipped": "no_graph"}

    try:
        graph = json.loads(raw)
    except json.JSONDecodeError as exc:
        return {"project_id": project_id, "skipped": f"graph_parse_error:{exc}"}

    changes = {"cast": 0, "locations": 0, "props": 0}

    cast = graph.get("cast") or {}
    for cid, lock in cast_lock.items():
        node = cast.get(cid)
        if not isinstance(node, dict):
            continue
        identity = node.setdefault("identity", {})
        before = (identity.get("era") or "", identity.get("cultural_grounding") or "")
        if lock.get("era"):
            identity["era"] = lock["era"]
        if lock.get("cultural_grounding"):
            identity["cultural_grounding"] = lock["cultural_grounding"]
        after = (identity.get("era") or "", identity.get("cultural_grounding") or "")
        if before != after:
            changes["cast"] += 1

    locs = graph.get("locations") or {}
    for lid, lock in loc_lock.items():
        node = locs.get(lid)
        if not isinstance(node, dict):
            continue
        before = (node.get("era") or "", node.get("cultural_grounding") or "")
        if lock.get("era"):
            node["era"] = lock["era"]
        if lock.get("cultural_grounding"):
            node["cultural_grounding"] = lock["cultural_grounding"]
        after = (node.get("era") or "", node.get("cultural_grounding") or "")
        if before != after:
            changes["locations"] += 1

    props = graph.get("props") or {}
    for pid, lock in prop_lock.items():
        node = props.get(pid)
        if not isinstance(node, dict):
            continue
        before = (node.get("era") or "", node.get("cultural_grounding") or "")
        if lock.get("era"):
            node["era"] = lock["era"]
        if lock.get("cultural_grounding"):
            node["cultural_grounding"] = lock["cultural_grounding"]
        after = (node.get("era") or "", node.get("cultural_grounding") or "")
        if before != after:
            changes["props"] += 1

    total_changes = sum(changes.values())
    if total_changes == 0:
        return {"project_id": project_id, "skipped": "already_locked"}

    if dry_run:
        return {"project_id": project_id, "would_patch": changes}

    payload = json.dumps(graph, ensure_ascii=False, indent=2).encode()
    ok = _http_put(graph_url, payload, content_type="application/json")
    return {"project_id": project_id, "patched": changes, "uploaded": ok}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--project-id", help="Backfill a single project (test)")
    parser.add_argument("--limit", type=int, default=500)
    args = parser.parse_args()

    if args.project_id:
        ids = [args.project_id]
    else:
        rows = _http_json(
            f"{SUPA}/rest/v1/user_projects"
            f"?select=id&order=updated_at.desc&limit={args.limit}"
        )
        ids = [r["id"] for r in rows if isinstance(r, dict) and r.get("id")]

    print(f"[backfill] {len(ids)} project(s), dry_run={args.dry_run}")
    summary = {"total": 0, "patched": 0, "skipped": 0}
    for pid in ids:
        try:
            result = _patch_project(pid, dry_run=args.dry_run)
        except Exception as exc:
            print(f"  [{pid}] ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
            summary["skipped"] += 1
            continue
        summary["total"] += 1
        action = "patched" if "patched" in result or "would_patch" in result else "skipped"
        if action == "patched":
            summary["patched"] += 1
        else:
            summary["skipped"] += 1
        print(f"  [{pid}] {result}")

    print(f"[backfill] summary: {summary}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
