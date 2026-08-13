#!/usr/bin/env python3
"""Import thrivingnik@gmail.com legacy graphs into Story Atom sandboxes.

Only this owner's projects are touched. Downloads ``narrative_graph.json`` /
``.v5.json`` from project-assets, runs :func:`import_legacy_v5` in a temp
dir, and uploads the sandbox + story_source back. Nothing is deleted.

Usage:
    python scripts/import_legacy_v5.py [--dry-run] [--limit N]
    python scripts/import_legacy_v5.py --project-id <id>
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path
from typing import Any

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline.storyatom.import_v5 import import_legacy_v5  # noqa: E402
from scripts.inventory_story_sources import (  # noqa: E402
    PROJECT_ASSETS_BUCKET,
    USER_MEDIA_BUCKET,
    _classify,
    _credentials,
    _headers,
    _list_projects,
    _load_dotenv,
    _story_keys,
)

PROOF_OWNER_EMAIL = "thrivingnik@gmail.com"


def _download(client: httpx.Client, url: str, headers: dict[str, str], bucket: str, key: str) -> bytes | None:
    response = client.get(f"{url}/storage/v1/object/{bucket}/{key}", headers=headers, timeout=60.0)
    if response.status_code != 200:
        return None
    return response.content


def _upload(client: httpx.Client, url: str, headers: dict[str, str], bucket: str, key: str, data: bytes) -> None:
    put_headers = dict(headers)
    put_headers["Content-Type"] = "application/json"
    put_headers["x-upsert"] = "true"
    response = client.post(
        f"{url}/storage/v1/object/{bucket}/{key}",
        headers=put_headers,
        content=data,
        timeout=60.0,
    )
    if response.status_code >= 400:
        raise RuntimeError(f"upload {bucket}/{key} failed: HTTP {response.status_code} {response.text[:200]}")


def _load_legacy_graph(client: httpx.Client, url: str, headers: dict[str, str], project_id: str) -> tuple[str, dict[str, Any]] | None:
    for relative in (
        "graph/narrative_graph.v5.json",
        "graph/narrative_graph.json",
        "graph/legacy_v5.snapshot.json",
    ):
        raw = _download(client, url, headers, PROJECT_ASSETS_BUCKET, f"{project_id}/{relative}")
        if not raw:
            continue
        payload = json.loads(raw.decode("utf-8"))
        if isinstance(payload, dict) and payload:
            return relative, payload
    return None


def import_one(
    client: httpx.Client,
    url: str,
    headers: dict[str, str],
    *,
    project_id: str,
    owner_user_id: str,
    dry_run: bool,
) -> dict[str, Any]:
    loaded = _load_legacy_graph(client, url, headers, project_id)
    if loaded is None:
        return {"id": project_id, "action": "skip", "reason": "no legacy graph in project-assets"}
    relative, graph = loaded
    with tempfile.TemporaryDirectory(prefix="mw-import-v5-") as tmp:
        root = Path(tmp)
        dest = root / relative
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(graph, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        result = import_legacy_v5(root)
        result["id"] = project_id
        result["from"] = relative
        if dry_run or not result.get("ok"):
            return result
        sandbox = root / "story_atom" / "imported_v5" / "graph" / "project_graph.json"
        source = root / "graph" / "story_source.json"
        archive = root / "graph" / "legacy_v5.snapshot.json"
        uploads = [
            (PROJECT_ASSETS_BUCKET, f"{project_id}/story_atom/imported_v5/graph/project_graph.json", sandbox),
            (PROJECT_ASSETS_BUCKET, f"{project_id}/graph/story_source.json", source),
            (
                USER_MEDIA_BUCKET,
                f"{owner_user_id}/{project_id}/_fs/story_atom/imported_v5/graph/project_graph.json",
                sandbox,
            ),
            (
                USER_MEDIA_BUCKET,
                f"{owner_user_id}/{project_id}/_fs/graph/story_source.json",
                source,
            ),
        ]
        if archive.is_file():
            uploads.append((PROJECT_ASSETS_BUCKET, f"{project_id}/graph/legacy_v5.snapshot.json", archive))
        for bucket, key, path in uploads:
            if path.is_file():
                _upload(client, url, headers, bucket, key, path.read_bytes())
        result["uploaded"] = [key for _bucket, key, path in uploads if path.is_file()]
        return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--owner-email", default=PROOF_OWNER_EMAIL)
    parser.add_argument("--project-id", default="")
    parser.add_argument("--limit", type=int, default=40)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if str(args.owner_email or "").strip().lower() != PROOF_OWNER_EMAIL:
        raise SystemExit(f"refusing to import: owner must be {PROOF_OWNER_EMAIL}")

    _load_dotenv()
    url, key = _credentials()
    headers = _headers(key)
    with httpx.Client() as client:
        projects = _list_projects(client, url, headers, args.limit, PROOF_OWNER_EMAIL)
        if args.project_id:
            projects = [row for row in projects if row.get("id") == args.project_id]
            if not projects:
                raise SystemExit(f"project {args.project_id} is not owned by {PROOF_OWNER_EMAIL}")
        for project in projects:
            email = str(project.get("owner_email") or "").strip().lower()
            if email != PROOF_OWNER_EMAIL:
                continue
            project_id = str(project.get("id") or "")
            names = _story_keys(client, url, headers, str(project.get("owner_user_id") or ""), project_id)
            source = _classify(names)
            if source == "sa_v15":
                print(f"skip {project_id} ({project.get('name')}): already sa_v15")
                continue
            result = import_one(
                client,
                url,
                headers,
                project_id=project_id,
                owner_user_id=str(project.get("owner_user_id") or ""),
                dry_run=args.dry_run,
            )
            print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
