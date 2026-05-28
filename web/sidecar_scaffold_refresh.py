"""Scaffold refresh coordination for sidecar workspace reads."""
from __future__ import annotations

import asyncio
import logging
import os
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


SCAFFOLD_REFRESH_TTL_SECONDS = max(
    0.5,
    float(os.environ.get("MORPHEUSWIRE_SCAFFOLD_REFRESH_TTL_SECONDS", "3") or 3),
)


@dataclass
class ScaffoldRefreshState:
    refreshed_at: dict[str, float] = field(default_factory=dict)
    locks: dict[str, asyncio.Lock] = field(default_factory=dict)
    guard: asyncio.Lock = field(default_factory=asyncio.Lock)


async def refresh_project_scaffold(
    project_id: str,
    *,
    state: ScaffoldRefreshState,
    single_project_dir: Path | None,
    spawn_owner_user_id: str | None,
    projects_root: Path,
    get_assets_persistence: Callable[[Any], Any],
    http_client: Any,
    overlay_asset_index_onto_local_graph: Callable[[str, Any, Path], Awaitable[None]],
    ttl_seconds: float = SCAFFOLD_REFRESH_TTL_SECONDS,
    force: bool = False,
    monotonic: Callable[[], float] = time.monotonic,
    logger: logging.Logger | None = None,
) -> None:
    """Hydrate small project files and overlay indexed asset pointers."""
    if single_project_dir is not None and not spawn_owner_user_id:
        return
    persistence = get_assets_persistence(http_client)
    if persistence is None:
        return
    effective_projects_root = single_project_dir.parent if single_project_dir is not None else projects_root
    now = monotonic()
    async with state.guard:
        lock = state.locks.get(project_id)
        if lock is None:
            lock = asyncio.Lock()
            state.locks[project_id] = lock
        stale_cutoff = now - 60.0
        for stale_project_id, last_seen in list(state.refreshed_at.items()):
            if stale_project_id != project_id and last_seen < stale_cutoff:
                state.locks.pop(stale_project_id, None)
                state.refreshed_at.pop(stale_project_id, None)

    async with lock:
        last = state.refreshed_at.get(project_id, 0.0)
        if not force and now - last < ttl_seconds:
            return
        state.refreshed_at[project_id] = monotonic()

    log = logger or logging.getLogger("ScaffoldRefresh")
    try:
        await persistence.hydrate_project_tree(
            project_id,
            effective_projects_root,
            scaffold_only=True,
            force_refresh=True,
        )
    except Exception as exc:
        log.warning(
            "Scaffold refresh failed for %s: %s",
            project_id,
            exc,
            extra={"event": "scaffold_refresh_failed", "project_id": project_id},
        )

    try:
        await overlay_asset_index_onto_local_graph(
            project_id,
            persistence,
            effective_projects_root,
        )
    except Exception as exc:
        log.warning(
            "Asset-index overlay failed for %s: %s",
            project_id,
            exc,
            extra={"event": "asset_index_overlay_failed", "project_id": project_id},
        )
