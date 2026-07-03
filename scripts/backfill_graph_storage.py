#!/usr/bin/env python3
"""
Backfill narrative_graph.json storage pointers from morpheuswire_project_assets.

Existing projects may have frame PNGs (and video clips) already uploaded to
Supabase Storage with rows in morpheuswire_project_assets, but their
narrative_graph.json has no storage_object_path / storage_bucket set on the
FrameNode dicts.  The Wave-2 resolver in workspace_api.py needs those fields
to build signed-URL redirects when the local file no longer exists on disk.

This script:
  1. Downloads narrative_graph.json from the project-assets Storage bucket.
  2. Queries morpheuswire_project_assets for frame_image (and optionally
     video_clip) rows belonging to the given project.
  3. For each asset row, derives the frame_id from logical_path and patches
     the matching graph frame node in-memory.
  4. Uploads the patched graph back to Storage (atomic upsert) and refreshes
     the SQL graph-snapshot row.

Idempotent: running twice is a no-op (already-set pointers are detected and
skipped without touching the graph).

Usage:
    python3 scripts/backfill_graph_storage.py <project_id> [--dry-run] [--include-video]

Env vars (in priority order):
    MORPHEUSWIRE_SUPABASE_URL            (falls back to SUPABASE_URL)
    MORPHEUSWIRE_SUPABASE_SERVICE_ROLE_KEY (falls back to SUPABASE_SERVICE_ROLE_KEY)
    SUPABASE_PROJECT_ASSET_BUCKET        (defaults to "project-assets")
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from media.paths import (  # noqa: E402
    frame_id_from_frame_image_path,
    frame_id_from_frame_video_path,
    storage_kind_for_relative_path,
)


# ─── Env / credentials ────────────────────────────────────────────────────────


def _resolve_credentials() -> tuple[str, str, str]:
    """Return (supabase_url, service_role_key, asset_bucket).

    Preference order:
      1. MORPHEUSWIRE_SUPABASE_URL / MORPHEUSWIRE_SUPABASE_SERVICE_ROLE_KEY
      2. SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY
    """
    url = (
        os.getenv("MORPHEUSWIRE_SUPABASE_URL")
        or os.getenv("SUPABASE_URL")
        or ""
    ).strip().rstrip("/")

    key = (
        os.getenv("MORPHEUSWIRE_SUPABASE_SERVICE_ROLE_KEY")
        or os.getenv("SUPABASE_SERVICE_ROLE_KEY")
        or ""
    ).strip()

    bucket = (
        os.getenv("SUPABASE_PROJECT_ASSET_BUCKET")
        or "project-assets"
    ).strip() or "project-assets"

    return url, key, bucket


def _auth_headers(key: str, extra: dict[str, str] | None = None) -> dict[str, str]:
    headers: dict[str, str] = {
        "apikey": key,
        "Authorization": f"Bearer {key}",
    }
    if extra:
        headers.update(extra)
    return headers


# ─── Supabase Storage helpers (synchronous httpx) ────────────────────────────


def _storage_download(
    client: httpx.Client,
    url: str,
    key: str,
    bucket: str,
    object_path: str,
) -> bytes:
    """Download a Storage object; raises httpx.HTTPStatusError on failure."""
    encoded = quote(object_path, safe="/")
    resp = client.get(
        f"{url}/storage/v1/object/authenticated/{bucket}/{encoded}",
        headers=_auth_headers(key),
    )
    resp.raise_for_status()
    return resp.content


def _storage_upload(
    client: httpx.Client,
    url: str,
    key: str,
    bucket: str,
    object_path: str,
    content: bytes,
    *,
    content_type: str = "application/json",
    cache_control: str = "3600",
) -> None:
    """Upsert a Storage object (POST with x-upsert: true)."""
    encoded = quote(object_path, safe="/")
    resp = client.post(
        f"{url}/storage/v1/object/{bucket}/{encoded}",
        headers=_auth_headers(
            key,
            {
                "x-upsert": "true",
                "content-type": content_type,
                "cache-control": cache_control,
            },
        ),
        content=content,
    )
    resp.raise_for_status()


# ─── PostgREST helpers ────────────────────────────────────────────────────────


def _postgrest_select(
    client: httpx.Client,
    url: str,
    key: str,
    table: str,
    filters: dict[str, str],
    *,
    columns: str = "*",
) -> list[dict[str, Any]]:
    params: dict[str, str] = {"select": columns}
    params.update(filters)
    resp = client.get(
        f"{url}/rest/v1/{table}",
        params=params,
        headers=_auth_headers(key),
    )
    resp.raise_for_status()
    data = resp.json()
    return data if isinstance(data, list) else []


def _postgrest_upsert(
    client: httpx.Client,
    url: str,
    key: str,
    table: str,
    payload: dict[str, Any],
    *,
    on_conflict: str,
) -> None:
    resp = client.post(
        f"{url}/rest/v1/{table}",
        params={"on_conflict": on_conflict},
        headers=_auth_headers(
            key,
            {"Prefer": "resolution=merge-duplicates,return=minimal"},
        ),
        json=payload,
    )
    resp.raise_for_status()


# ─── SQL snapshot refresh ─────────────────────────────────────────────────────


def _refresh_graph_snapshot(
    client: httpx.Client,
    url: str,
    key: str,
    project_id: str,
    graph: dict[str, Any],
) -> None:
    """Write the patched graph dict into morpheuswire_project_graph_snapshots."""
    raw = json.dumps(graph, indent=2) + "\n"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    now_iso = datetime.now(timezone.utc).isoformat()
    payload: dict[str, Any] = {
        "project_id": project_id,
        "snapshot_kind": "current",
        "graph": graph,
        "graph_checksum": digest,
        "metadata": {"reason": "backfill_graph_storage"},
        "updated_at": now_iso,
    }
    _postgrest_upsert(
        client,
        url,
        key,
        "morpheuswire_project_graph_snapshots",
        payload,
        on_conflict="project_id,snapshot_kind",
    )


# ─── Frame-ID extraction ──────────────────────────────────────────────────────


def _frame_id_from_asset(logical_path: str, asset_kind: str) -> str | None:
    """Derive a frame_id from a morpheuswire_project_assets logical_path.

    frame_image patterns:
        frames/composed/{frame_id}_gen.png  →  frame_id  (strips _gen suffix)
        frames/composed/{frame_id}.png      →  frame_id  (no suffix to strip)

    video_clip patterns:
        video/clips/{frame_id}.mp4          →  frame_id  (canonical, current code)
        frames/video/{frame_id}_final.mp4   →  frame_id  (legacy fallback)
        frames/video/{frame_id}.mp4         →  frame_id  (legacy fallback, no suffix)

    Returns None if the path structure is unrecognised.
    """
    if asset_kind == "frame_image":
        if storage_kind_for_relative_path(logical_path) == "frames":
            return frame_id_from_frame_image_path(logical_path) or None
        return None

    if asset_kind == "video_clip":
        if storage_kind_for_relative_path(logical_path) == "clips":
            return frame_id_from_frame_video_path(logical_path) or None
        # Legacy: frames/video/{frame_id}[_final].mp4
        parts = logical_path.split("/")
        stem = Path(logical_path).stem
        if len(parts) >= 3 and parts[0] == "frames" and parts[1] == "video":
            frame_id = stem[:-6] if stem.endswith("_final") else stem
            return frame_id or None
        return None

    return None


# ─── Core backfill ────────────────────────────────────────────────────────────


def run_backfill(
    project_id: str,
    *,
    dry_run: bool,
    include_video: bool,
) -> None:
    url, key, bucket = _resolve_credentials()

    if not url or not key:
        print(
            "ERROR: Supabase credentials not set.\n"
            "Export MORPHEUSWIRE_SUPABASE_URL and "
            "MORPHEUSWIRE_SUPABASE_SERVICE_ROLE_KEY\n"
            "(or the bare SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY equivalents).",
            file=sys.stderr,
        )
        sys.exit(1)

    graph_object_path = f"{project_id}/graph/narrative_graph.json"

    print("=" * 64)
    print(f"  project_id : {project_id}")
    print(f"  bucket     : {bucket}")
    print(f"  graph path : {graph_object_path}")
    print(f"  dry_run    : {dry_run}")
    print(f"  video      : {include_video}")
    print("=" * 64)
    print()

    with httpx.Client(timeout=60.0) as client:

        # ── 1. Download graph JSON from Storage ───────────────────────────
        print(f"[1/4] Downloading graph from Storage …")
        try:
            raw_bytes = _storage_download(client, url, key, bucket, graph_object_path)
        except httpx.HTTPStatusError as exc:
            print(
                f"      ERROR: Storage returned HTTP {exc.response.status_code}.\n"
                f"      Ensure the graph has been uploaded to {bucket}/{graph_object_path}.",
                file=sys.stderr,
            )
            sys.exit(1)

        try:
            graph: dict[str, Any] = json.loads(raw_bytes)
        except json.JSONDecodeError as exc:
            print(f"      ERROR: Graph JSON is malformed: {exc}", file=sys.stderr)
            sys.exit(1)

        frames: dict[str, Any] = graph.get("frames") or {}
        if not isinstance(frames, dict):
            print(
                "      ERROR: 'frames' key is absent or not a dict in the graph JSON.",
                file=sys.stderr,
            )
            sys.exit(1)

        print(f"      OK — {len(frames)} FrameNodes loaded.\n")

        # ── 2. Query morpheuswire_project_assets ────────────────────────────
        print("[2/4] Querying morpheuswire_project_assets …")

        asset_kinds: list[str] = ["frame_image"]
        if include_video:
            asset_kinds.append("video_clip")

        all_assets: list[dict[str, Any]] = []
        for kind in asset_kinds:
            rows = _postgrest_select(
                client,
                url,
                key,
                "morpheuswire_project_assets",
                {
                    "project_id": f"eq.{project_id}",
                    "asset_kind": f"eq.{kind}",
                    "order": "logical_path.asc",
                },
                columns="logical_path,storage_object_path,storage_bucket,asset_kind",
            )
            print(f"      {kind:12s}: {len(rows)} rows")
            all_assets.extend(rows)

        print()

        # ── 3. Patch frame nodes in-memory ────────────────────────────────
        print("[3/4] Patching frame nodes …")

        patched: int = 0
        already_set: int = 0
        skipped_no_match: int = 0

        for asset in all_assets:
            logical_path = str(asset.get("logical_path") or "").strip()
            sop = str(asset.get("storage_object_path") or "").strip()
            sbucket = str(asset.get("storage_bucket") or "").strip()
            kind = str(asset.get("asset_kind") or "").strip()

            if not logical_path or not sop or not sbucket:
                continue

            frame_id = _frame_id_from_asset(logical_path, kind)

            if frame_id is None or frame_id not in frames:
                msg_fid = f" (derived frame_id={frame_id!r})" if frame_id else ""
                print(f"      SKIP no-match : {logical_path}{msg_fid}")
                skipped_no_match += 1
                continue

            node = frames[frame_id]
            if not isinstance(node, dict):
                skipped_no_match += 1
                continue

            if kind == "frame_image":
                cur_sop = str(node.get("storage_object_path") or "").strip()
                cur_sb = str(node.get("storage_bucket") or "").strip()

                if cur_sop == sop and cur_sb == sbucket:
                    already_set += 1
                    continue

                print(f"      PATCH frame   : {frame_id:20s}  →  {sop}")
                if not dry_run:
                    node["storage_object_path"] = sop
                    node["storage_bucket"] = sbucket
                    # Populate composed_image_path if blank
                    if not node.get("composed_image_path"):
                        node["composed_image_path"] = logical_path
                    # Promote status pending → composed
                    if str(node.get("status") or "pending").strip() == "pending":
                        node["status"] = "composed"
                patched += 1

            elif kind == "video_clip":
                cur_vsop = str(node.get("video_storage_object_path") or "").strip()
                cur_vsb = str(node.get("video_storage_bucket") or "").strip()

                if cur_vsop == sop and cur_vsb == sbucket:
                    already_set += 1
                    continue

                print(f"      PATCH video   : {frame_id:20s}  →  {sop}")
                if not dry_run:
                    node["video_storage_object_path"] = sop
                    node["video_storage_bucket"] = sbucket
                    # Populate video_path if blank
                    if not node.get("video_path"):
                        node["video_path"] = logical_path
                patched += 1

        print()
        print("  ─" * 32)
        print(f"  frames patched       : {patched}")
        print(f"  already set (no-op)  : {already_set}")
        print(f"  no frame_id match    : {skipped_no_match}")
        print("  ─" * 32)
        print()

        if dry_run:
            print("DRY RUN — no changes written to Storage or database.")
            return

        if patched == 0:
            print("Nothing changed — graph is already fully patched.")
            return

        # ── 4. Upload patched graph back to Storage ───────────────────────
        print("[4/4] Writing patched graph …")

        patched_bytes = (json.dumps(graph, indent=2) + "\n").encode("utf-8")
        print(f"      Uploading {len(patched_bytes):,} bytes → {bucket}/{graph_object_path}")
        _storage_upload(
            client,
            url,
            key,
            bucket,
            graph_object_path,
            patched_bytes,
            content_type="application/json",
            cache_control="3600",
        )
        print("      Storage upload : OK")

        # Also refresh the SQL snapshot so fetch_graph_snapshot_sync sees it
        try:
            _refresh_graph_snapshot(client, url, key, project_id, graph)
            print("      SQL snapshot   : OK")
        except Exception as exc:
            # Non-fatal — the Storage upload already succeeded.
            print(f"      SQL snapshot   : WARNING — {exc}")

        print()
        print("Backfill complete.")


# ─── CLI entry point ──────────────────────────────────────────────────────────


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            "Backfill storage_object_path / storage_bucket onto FrameNodes in "
            "narrative_graph.json using existing morpheuswire_project_assets rows."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  python3 scripts/backfill_graph_storage.py balloon_kitten_1776245284330 --dry-run\n"
            "  python3 scripts/backfill_graph_storage.py balloon_kitten_1776245284330\n"
            "  python3 scripts/backfill_graph_storage.py inter_knotted_1776693624221 --include-video\n"
        ),
    )
    parser.add_argument(
        "project_id",
        help="Project ID (e.g. balloon_kitten_1776245284330)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Show what would be changed without writing anything.",
    )
    parser.add_argument(
        "--include-video",
        action="store_true",
        help="Also patch video_storage_object_path / video_storage_bucket from video_clip assets.",
    )
    return parser


def main() -> None:
    parser = _build_parser()
    args = parser.parse_args()
    run_backfill(
        args.project_id,
        dry_run=args.dry_run,
        include_video=args.include_video,
    )


if __name__ == "__main__":
    main()
