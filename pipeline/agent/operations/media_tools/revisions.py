from __future__ import annotations

import asyncio
import shutil
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

import httpx

from core.storage_policy import require_cloud_project_storage, supabase_configured
from persistence import get_assets_persistence
from persistence.client import SupabaseSettings
from persistence.media_revisions import restore_revision_at_index, revision_paths


def resolve_project_media_path(project_dir: Path, rel_path: str) -> Path:
    """Resolve one media path without permitting access outside its project.

    Media references originate in both HTTP requests and model tool arguments,
    so containment belongs at the shared filesystem boundary rather than only
    in a route validator. Logical asset paths are POSIX-relative; Windows drive
    and UNC forms are rejected explicitly so behavior stays safe on Linux too.
    """
    raw = str(rel_path or "").strip()
    if not raw:
        raise ValueError("media path is required")

    windows_path = PureWindowsPath(raw)
    logical_path = PurePosixPath(raw.replace("\\", "/"))
    if Path(raw).is_absolute() or windows_path.is_absolute() or windows_path.drive:
        raise ValueError(f"media path must be project-relative: {rel_path}")
    if not logical_path.parts:
        raise ValueError("media path is required")
    if any(part == ".." for part in logical_path.parts):
        raise ValueError(f"media path traversal is not allowed: {rel_path}")

    project_root = Path(project_dir).resolve()
    resolved = (project_root / Path(*logical_path.parts)).resolve()
    try:
        resolved.relative_to(project_root)
    except ValueError as exc:
        raise ValueError(f"media path escapes project sandbox: {rel_path}") from exc
    return resolved


def _mirror_remote_asset_to_cache_sync(project_dir: Path, rel_path: str) -> Path:
    project_dir = Path(project_dir).resolve()
    target = resolve_project_media_path(project_dir, rel_path)
    normalized_rel = target.relative_to(project_dir).as_posix()
    settings = SupabaseSettings.from_env()
    if settings is None:
        raise FileNotFoundError(normalized_rel)

    if target.exists():
        return target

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
    project_dir = Path(project_dir).resolve()
    target = resolve_project_media_path(project_dir, rel_path)
    normalized_rel = target.relative_to(project_dir).as_posix()
    if target.exists():
        return target

    assets = persistence or get_assets_persistence()
    if assets is None:
        raise FileNotFoundError(normalized_rel)
    mirrored = await assets.mirror_remote_asset_to_cache(project_dir, normalized_rel)
    if mirrored != target:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(mirrored, target)
    return target


def ensure_media_head_local_sync(project_dir: Path, rel_path: str) -> Path:
    """Blocking twin of :func:`ensure_media_head_local` for tool threads.

    Cloud storage is the primary copy: a pod holds the graph, not the
    pictures. Callers run from any thread -- the Morpheus tool executor is an
    ``asyncio.to_thread`` worker, the media CLI runs inside its own loop --
    and the shared persistence client is bound to the web loop, so handing
    it to ``asyncio.run`` on another thread produced "TCPTransport closed"
    and "Event bound to a different event loop" live on 2026-09-04 (9 of 19
    Bowen frames refused at random). The sync path therefore talks to
    Supabase with a plain ``httpx.Client`` and never touches the loop-bound
    client. The bytes are copied to the canonical project path, so every
    later check (pre-swap copy, replace-in-place, ``sync_project_tree``)
    sees the head where the graph says it is; the cache copy is left as an
    integrity mirror.
    """
    project_dir = Path(project_dir).resolve()
    target = resolve_project_media_path(project_dir, rel_path)
    normalized_rel = target.relative_to(project_dir).as_posix()
    if target.exists():
        return target

    mirrored: Path | None = None
    if SupabaseSettings.from_env() is not None:
        mirrored = _mirror_remote_asset_to_cache_sync(project_dir, normalized_rel)
    else:
        # No service credentials in this process (tests, a bare local run):
        # fall back to the configured persistence, but only where no loop is
        # running on this thread, because that client belongs to the loop.
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            mirrored = asyncio.run(ensure_media_head_local(project_dir, normalized_rel))
        else:
            raise FileNotFoundError(normalized_rel)
    if mirrored is None or not mirrored.is_file():
        raise FileNotFoundError(normalized_rel)
    if mirrored != target:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(mirrored, target)
    return target


async def sync_media_head_to_cloud(
    project_dir: Path,
    rel_path: str,
    *,
    local_path: Path | None = None,
    persistence: Any | None = None,
) -> dict[str, Any] | None:
    assets = persistence or get_assets_persistence()
    if assets is None:
        if require_cloud_project_storage() and supabase_configured():
            raise RuntimeError("Supabase asset persistence is required for web media commits")
        return None
    published = await assets.ensure_asset_synced(
        project_dir,
        rel_path,
        local_path=local_path or (project_dir / rel_path),
    )
    if published is None and require_cloud_project_storage() and supabase_configured():
        raise RuntimeError(f"Supabase did not confirm media persistence for {rel_path}")
    return published


async def sync_media_commit_to_cloud(
    project_dir: Path,
    committed_pairs: list[Any],
    *,
    persistence: Any | None = None,
) -> dict[str, dict[str, Any] | None]:
    """Publish committed heads and their Story Atom production pointer.

    A media mutation is not durable until both sides of the reference are in
    Supabase: the head bytes and ``graph/production_state.json``.  Callers must
    await this function before returning a successful web/agent receipt.
    """
    rel_paths = [
        str(getattr(pair, "head_rel_path", "") or "").strip()
        for pair in committed_pairs
    ]
    rel_paths = [rel for rel in rel_paths if rel]
    if rel_paths:
        rel_paths.append("graph/production_state.json")
    published: dict[str, dict[str, Any] | None] = {}
    for rel_path in dict.fromkeys(rel_paths):
        published[rel_path] = await sync_media_head_to_cloud(
            project_dir,
            rel_path,
            persistence=persistence,
        )
    return published

__all__ = [
    "ensure_media_head_local",
    "ensure_media_head_local_sync",
    "resolve_project_media_path",
    "_mirror_remote_asset_to_cache_sync",
    "restore_revision_at_index",
    "revision_paths",
    "sync_media_commit_to_cloud",
    "sync_media_head_to_cloud",
]
