from __future__ import annotations

import asyncio
import shutil
from pathlib import Path
from typing import Any

import httpx

from persistence import get_assets_persistence
from persistence.assets import _normalize_rel_path
from persistence.client import SupabaseSettings
from persistence.media_revisions import restore_revision_at_index, revision_paths


def _mirror_remote_asset_to_cache_sync(project_dir: Path, rel_path: str) -> Path:
    settings = SupabaseSettings.from_env()
    if settings is None:
        raise FileNotFoundError(rel_path)

    normalized_rel = _normalize_rel_path(rel_path)
    local_path = project_dir / normalized_rel
    if local_path.exists():
        return local_path

    headers = {
        "apikey": settings.service_role_key,
        "Authorization": f"Bearer {settings.service_role_key}",
    }
    params = {
        "project_id": f"eq.{project_dir.name}",
        "logical_path": f"eq.{normalized_rel}",
        "select": "storage_bucket,storage_object_path",
        "limit": "1",
    }
    with httpx.Client(timeout=60.0) as client:
        response = client.get(
            f"{settings.url}/rest/v1/morpheuswire_project_assets",
            params=params,
            headers=headers,
        )
        response.raise_for_status()
        rows = response.json()
        if not isinstance(rows, list) or not rows:
            raise FileNotFoundError(normalized_rel)
        row = rows[0]
        bucket = str(row["storage_bucket"])
        object_path = str(row["storage_object_path"])
        storage_response = client.get(
            f"{settings.url}/storage/v1/object/{bucket}/{object_path}",
            headers=headers,
        )
        storage_response.raise_for_status()

    cache_path = project_dir / ".cache" / "supabase_mirror" / normalized_rel
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_bytes(storage_response.content)
    return cache_path


async def ensure_media_head_local(
    project_dir: Path,
    rel_path: str,
    *,
    persistence: Any | None = None,
) -> Path:
    target = project_dir / rel_path
    if target.exists():
        return target

    assets = persistence or get_assets_persistence()
    if assets is None:
        raise FileNotFoundError(rel_path)
    mirrored = await assets.mirror_remote_asset_to_cache(project_dir, rel_path)
    if mirrored != target:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(mirrored, target)
    return target


def ensure_media_head_local_sync(project_dir: Path, rel_path: str) -> Path:
    target = project_dir / rel_path
    if target.exists():
        return target

    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(ensure_media_head_local(project_dir, rel_path))
    return _mirror_remote_asset_to_cache_sync(project_dir, rel_path)


async def sync_media_head_to_cloud(
    project_dir: Path,
    rel_path: str,
    *,
    local_path: Path | None = None,
    persistence: Any | None = None,
) -> dict[str, Any] | None:
    assets = persistence or get_assets_persistence()
    if assets is None:
        return None
    return await assets.ensure_asset_synced(
        project_dir,
        rel_path,
        local_path=local_path or (project_dir / rel_path),
    )

__all__ = [
    "ensure_media_head_local",
    "ensure_media_head_local_sync",
    "_mirror_remote_asset_to_cache_sync",
    "restore_revision_at_index",
    "revision_paths",
    "sync_media_head_to_cloud",
]
