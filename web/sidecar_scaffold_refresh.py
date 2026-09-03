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

from core.storage_policy import require_cloud_project_storage, supabase_configured

SCAFFOLD_REFRESH_TTL_SECONDS = max(
    0.5,
    float(os.environ.get("MORPHEUSWIRE_SCAFFOLD_REFRESH_TTL_SECONDS", "30") or 30),
)

# The Studio gives a workspace fetch 75s before it gives up
# (ProjectWorkspace.tsx ATTEMPT_TIMEOUT_MS). This refresh runs inline ahead of
# the snapshot, so an unbounded hydrate does not degrade the workspace — it
# denies it entirely, and the project cannot be opened at all. Bound it well
# under that ceiling and let the caller build the snapshot from whatever is
# already on disk; a slightly stale workspace beats an unopenable one.
# The overlay below is deliberately outside this budget: it is the step that
# puts rendered-media pointers on the graph, and it must still run when a
# hydrate times out.
SCAFFOLD_HYDRATE_TIMEOUT_SECONDS = max(
    1.0,
    float(os.environ.get("MORPHEUSWIRE_SCAFFOLD_HYDRATE_TIMEOUT_SECONDS", "15") or 15),
)

SCAFFOLD_OVERLAY_TIMEOUT_SECONDS = max(
    1.0,
    float(os.environ.get("MORPHEUSWIRE_SCAFFOLD_OVERLAY_TIMEOUT_SECONDS", "10") or 10),
)


def _local_scaffold_present(
    single_project_dir: Path | None,
    projects_root: Path,
    project_id: str,
) -> bool:
    """True when a previously hydrated scaffold for the project is on this disk.

    A failed refresh may then serve that copy (stale by at most one TTL, never
    invented) while the failure stays uncached so the next poll retries.
    """
    candidates: list[Path] = []
    if single_project_dir is not None:
        candidates.append(single_project_dir)
    else:
        candidates.append(projects_root / project_id)
        try:
            candidates.extend(
                child / project_id for child in projects_root.iterdir() if child.is_dir()
            )
        except OSError:
            pass
    for candidate in candidates:
        try:
            if (candidate / "project_manifest.json").is_file():
                return True
        except OSError:
            continue
    return False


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
    hydrate_timeout_seconds: float = SCAFFOLD_HYDRATE_TIMEOUT_SECONDS,
    overlay_timeout_seconds: float = SCAFFOLD_OVERLAY_TIMEOUT_SECONDS,
    force: bool = False,
    monotonic: Callable[[], float] = time.monotonic,
    logger: logging.Logger | None = None,
) -> None:
    """Hydrate small project files and overlay indexed asset pointers."""
    cloud_required = require_cloud_project_storage() and supabase_configured()
    if single_project_dir is not None and not spawn_owner_user_id:
        # Flat-layout local runs (project dir directly under projects_root)
        # have no cloud counterpart to refresh from — keep the historical
        # skip. A per-user layout (parent dir is an owner id) means this is
        # a hosted spawn whose MORPHEUSWIRE_OWNER_USER_ID env went missing;
        # hydration only needs the parent root (asset rows carry their full
        # storage paths), and silently skipping here left workspace reads
        # permanently stale on multi-pod deploys (worker wrote new graph,
        # web pod never re-pulled). Proceed, but say so.
        if single_project_dir.parent == projects_root:
            return
        (logger or logging.getLogger("ScaffoldRefresh")).warning(
            "Scaffold refresh proceeding without spawn owner id for %s; "
            "MORPHEUSWIRE_OWNER_USER_ID missing on a per-user layout spawn",
            project_id,
            extra={"event": "scaffold_refresh_missing_owner", "project_id": project_id},
        )
    persistence = get_assets_persistence(http_client)
    if persistence is None:
        if cloud_required:
            raise RuntimeError("Supabase persistence is required to refresh a web project")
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
        last = state.refreshed_at.get(project_id)
        if not force and last is not None and now - last < ttl_seconds:
            return

    log = logger or logging.getLogger("ScaffoldRefresh")
    refresh_completed = False
    try:
        await asyncio.wait_for(
            persistence.hydrate_project_tree(
                project_id,
                effective_projects_root,
                scaffold_only=True,
                force_refresh=True,
            ),
            timeout=hydrate_timeout_seconds,
        )
    except asyncio.TimeoutError:
        # Not a failure of the workspace — a failure to freshen it. Say which,
        # because "timed out" against a silent snapshot is how a stale graph
        # gets read as a missing one.
        log.warning(
            "Scaffold hydrate exceeded %.1fs for %s; serving from local disk",
            hydrate_timeout_seconds,
            project_id,
            extra={
                "event": "scaffold_refresh_timeout",
                "project_id": project_id,
                "timeout_seconds": hydrate_timeout_seconds,
            },
        )
        if cloud_required and not _local_scaffold_present(
            single_project_dir, projects_root, project_id
        ):
            raise RuntimeError(
                f"Supabase scaffold hydrate timed out for {project_id} "
                "and no hydrated scaffold exists on this pod"
            )
    except Exception as exc:
        log.warning(
            "Scaffold refresh failed for %s: %s",
            project_id,
            exc,
            extra={"event": "scaffold_refresh_failed", "project_id": project_id},
        )
        if cloud_required and not _local_scaffold_present(
            single_project_dir, projects_root, project_id
        ):
            raise

    try:
        await asyncio.wait_for(
            overlay_asset_index_onto_local_graph(
                project_id,
                persistence,
                effective_projects_root,
            ),
            timeout=overlay_timeout_seconds,
        )
        refresh_completed = True
    except asyncio.TimeoutError:
        log.warning(
            "Asset-index overlay exceeded %.1fs for %s; serving hydrated scaffold",
            overlay_timeout_seconds,
            project_id,
            extra={
                "event": "asset_index_overlay_timeout",
                "project_id": project_id,
                "timeout_seconds": overlay_timeout_seconds,
            },
        )
        if cloud_required:
            raise RuntimeError(
                f"Supabase asset-index overlay timed out for {project_id}"
            )
    except Exception as exc:
        log.warning(
            "Asset-index overlay failed for %s: %s",
            project_id,
            exc,
            extra={"event": "asset_index_overlay_failed", "project_id": project_id},
        )
        if cloud_required:
            raise
    finally:
        # The TTL measures freshness from completion, not from the instant the
        # refresh began. A 20-35s cold hydrate stamped at entry was already
        # expired when it returned, so the next 15s UI poll immediately began
        # another full refresh and starved ordinary Output/workers requests.
        # Failed required refreshes are deliberately not cached. A later
        # request must retry the cloud authority rather than serve a local
        # snapshot under a misleading freshness TTL.
        if refresh_completed:
            state.refreshed_at[project_id] = monotonic()
