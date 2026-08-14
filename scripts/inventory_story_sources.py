#!/usr/bin/env python3
"""Classify live user_projects by story source.

S0 of Architecture — SA-only vendor and stall-safe reads. Nothing is
deleted here. Each row is:

  sa_v15       Story Atom sandbox with project_graph.json nodes
  sa_v1_legacy Story Atom v1 folder (world/story/scenes) without nodes[]
  v5_only      narrative_graph.v5.json (or sealed story_source) and no SA
  empty        neither graph is present

Usage:
    python scripts/inventory_story_sources.py [--limit N] [--owner-email EMAIL]

Reads MORPHEUSWIRE_SUPABASE_URL / MORPHEUSWIRE_SUPABASE_SERVICE_ROLE_KEY
(or SUPABASE_*). Prints a markdown table to stdout.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

TREE_PREFIX = "_fs"
USER_MEDIA_BUCKET = os.getenv("SUPABASE_USER_MEDIA_BUCKET") or "user-media"
PROJECT_ASSETS_BUCKET = os.getenv("SUPABASE_PROJECT_ASSET_BUCKET") or "project-assets"


def _load_dotenv() -> None:
    for candidate in (
        Path(__file__).resolve().parent.parent / ".env.local",
        Path(__file__).resolve().parent.parent / ".env",
    ):
        if not candidate.is_file():
            continue
        for line in candidate.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#") or "=" not in stripped:
                continue
            key, value = stripped.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def _env(name: str, *alts: str) -> str:
    for key in (name, *alts):
        value = (os.getenv(key) or "").strip()
        if value:
            return value
    return ""


def _credentials() -> tuple[str, str]:
    url = _env("MORPHEUSWIRE_SUPABASE_URL", "SUPABASE_URL").rstrip("/")
    key = _env("MORPHEUSWIRE_SUPABASE_SERVICE_ROLE_KEY", "SUPABASE_SERVICE_ROLE_KEY")
    if not url or not key:
        raise SystemExit("Need SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY")
    return url, key


def _headers(key: str) -> dict[str, str]:
    return {
        "apikey": key,
        "Authorization": f"Bearer {key}",
        "Accept": "application/json",
        "Content-Type": "application/json",
    }


def _list_projects(client: httpx.Client, url: str, headers: dict[str, str], limit: int, owner_email: str) -> list[dict[str, Any]]:
    params = {
        "select": "id,name,owner_user_id,owner_email,status,progress,updated_at",
        "order": "updated_at.desc",
        "limit": str(limit),
    }
    if owner_email:
        params["owner_email"] = f"eq.{owner_email}"
    response = client.get(f"{url}/rest/v1/user_projects", headers=headers, params=params, timeout=30.0)
    response.raise_for_status()
    rows = response.json() or []
    return rows if isinstance(rows, list) else []


def _list_prefix(
    client: httpx.Client,
    url: str,
    headers: dict[str, str],
    prefix: str,
    *,
    bucket: str,
    recurse: bool = False,
) -> list[str]:
    names: list[str] = []
    offset = 0
    while True:
        response = client.post(
            f"{url}/storage/v1/object/list/{bucket}",
            headers=headers,
            json={"prefix": prefix, "limit": 1000, "offset": offset},
            timeout=30.0,
        )
        if response.status_code >= 400:
            break
        page = response.json() or []
        if not isinstance(page, list) or not page:
            break
        for item in page:
            if not isinstance(item, dict) or not item.get("name"):
                continue
            name = str(item["name"]).strip("/")
            if not name:
                continue
            full = f"{prefix}{name}"
            if item.get("id") is None:
                folder = f"{full}/"
                names.append(folder)
                if recurse:
                    names.extend(_list_prefix(client, url, headers, folder, bucket=bucket, recurse=True))
            else:
                names.append(full)
        if len(page) < 1000:
            break
        offset += 1000
    return names


def _story_keys(client: httpx.Client, url: str, headers: dict[str, str], owner: str, project_id: str) -> list[str]:
    """Walk story folders in both Storage layouts.

    Live 2026-08-12: graphs live in ``project-assets/{project_id}/graph`` and
    ``project-assets/{project_id}/story_atom``. ``user-media`` only mirrors a
    scaffold subset under ``{owner}/{project_id}/_fs``.
    """
    keys: list[str] = []
    for bucket, prefixes in (
        (
            PROJECT_ASSETS_BUCKET,
            (f"{project_id}/graph/", f"{project_id}/story_atom/"),
        ),
        (
            USER_MEDIA_BUCKET,
            (
                f"{owner}/{project_id}/{TREE_PREFIX}/graph/",
                f"{owner}/{project_id}/{TREE_PREFIX}/story_atom/",
            ),
        ),
    ):
        for prefix in prefixes:
            listed = _list_prefix(client, url, headers, prefix, bucket=bucket)
            keys.extend(listed)
            for entry in listed:
                if entry.endswith("/"):
                    keys.extend(_list_prefix(client, url, headers, f"{entry}graph/", bucket=bucket))
                    keys.extend(_list_prefix(client, url, headers, entry, bucket=bucket))
    return keys


def _classify(names: list[str]) -> str:
    joined = "\n".join(names)
    has_v15 = "project_graph.json" in joined
    has_v1 = any(token in joined for token in ("/world.json", "/story.json", "/scenes.json", "world.json", "story.json"))
    has_v5 = any(
        token in joined
        for token in (
            "narrative_graph.v5.json",
            "narrative_graph.json",
            "legacy_v5.snapshot.json",
            "story_source.json",
        )
    )
    if has_v15:
        return "sa_v15"
    if has_v1:
        return "sa_v1_legacy"
    if has_v5:
        return "v5_only"
    return "empty"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument(
        "--owner-email",
        default="thrivingnik@gmail.com",
        help="Only this owner's projects (test proof bed). Pass empty to refuse.",
    )
    args = parser.parse_args()

    _load_dotenv()
    if not str(args.owner_email or "").strip():
        raise SystemExit("owner-email is required — live inventory is scoped to the test proof bed")
    url, key = _credentials()
    headers = _headers(key)
    with httpx.Client() as client:
        projects = _list_projects(client, url, headers, args.limit, args.owner_email)
        rows: list[dict[str, str]] = []
        counts = {"sa_v15": 0, "sa_v1_legacy": 0, "v5_only": 0, "empty": 0}
        for project in projects:
            owner = str(project.get("owner_user_id") or "")
            project_id = str(project.get("id") or "")
            names = _story_keys(client, url, headers, owner, project_id)
            source = _classify(names)
            counts[source] = counts.get(source, 0) + 1
            rows.append(
                {
                    "id": project_id,
                    "name": str(project.get("name") or ""),
                    "status": str(project.get("status") or ""),
                    "progress": str(project.get("progress") or ""),
                    "source": source,
                    "updated": str(project.get("updated_at") or "")[:19],
                }
            )

    print("| id | name | status | progress | source | updated |")
    print("|---|---|---|---|---|---|")
    for row in rows:
        print(
            f"| `{row['id']}` | {row['name']} | {row['status']} | {row['progress']} | **{row['source']}** | {row['updated']} |"
        )
    print()
    print("Counts:", json.dumps(counts, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
