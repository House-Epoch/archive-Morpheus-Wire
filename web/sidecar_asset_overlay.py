"""Asset-index overlay helpers for sidecar workspace refresh."""
from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from core.logging import log_event as _default_log_event
from pipeline.storyatom.production_state import (
    ensure_production_style,
    indexed_asset_cids,
    load_production_state,
    production_state_path,
    save_production_state,
    stamp_indexed_asset,
)

LogEvent = Callable[..., None]


# Asset kinds whose storage pointers should be overlaid onto production state
# so the snapshot builder can hand out signed URLs even when the worker's
# artifact stamp raced with the Storage upload.
ASSET_KINDS_FOR_GRAPH_OVERLAY: tuple[str, ...] = (
    "frame_image",
    "video_clip",
    "comic_page",
    "cast_asset",
    "location_asset",
    "prop_asset",
)


@dataclass
class _OverlayPreparation:
    """Everything the row pass needs, computed off the event loop."""

    story_atom_graph: dict[str, Any] | None
    production: dict[str, Any]
    style_before: tuple[str, str]
    style_after: tuple[str, str] | Any


def _prepare_overlay(
    project_id: str,
    project_dir: Path,
    *,
    log_event: LogEvent,
) -> _OverlayPreparation:
    """Decode the authored graph and load production state (blocking I/O).

    Runs in a worker thread: every call here opens files and, for a Story Atom
    project, decodes the packaged graph. On the gateway loop that decode was
    the ``blocking_call_on_loop`` stall the LoopWatchdog kept reporting under
    ``project_ws._refresh_snapshot`` (live 2026-09-04, ~1 s per tick per
    open workspace).
    """
    from web.workspace_sockets import storyatom_sandbox_dir

    story_atom_sandbox = storyatom_sandbox_dir(project_dir)
    story_atom_graph: dict[str, Any] | None = None
    if story_atom_sandbox is not None:
        try:
            from pipeline.storyatom.v15_graph import load_project_graph

            # The asset index can contain hundreds of media rows. Resolving each
            # one used to decode the same authored graph again, synchronously,
            # which starved the sidecar event loop until the gateway returned
            # 504. One refresh has one immutable graph view; share it across the
            # complete overlay pass.
            story_atom_graph = load_project_graph(story_atom_sandbox)
        except Exception:  # noqa: BLE001 - row resolution retains lazy fallback
            logging.getLogger("AssetIndexOverlay").warning(
                "Story Atom graph preload failed for %s", project_id, exc_info=True
            )
    production = load_production_state(project_dir)
    # A Story Atom project may already contain media drawn and paid for by the
    # retiring runtime under its longer translated ids. Adopt those files onto
    # their authoritative cids before any asset-index patch is applied; saving
    # production state unions with disk, so this cannot erase concurrent rows.
    try:
        from pipeline.media.adopt import adopt_legacy_media_once, has_legacy_media_candidates
        from pipeline.storyatom.graph_handle import open_story_atom_graph

        if has_legacy_media_candidates(project_dir):
            sa = open_story_atom_graph(project_dir)
            if sa.ready:
                adoption = adopt_legacy_media_once(sa)
                if adoption["pictures"] or adoption["clips"]:
                    production = load_production_state(project_dir)
                    log_event(
                        logging.getLogger("AssetIndexOverlay"),
                        logging.INFO,
                        "asset_index_legacy_media_adopted",
                        project_id=project_id,
                        pictures=len(adoption["pictures"]),
                        clips=len(adoption["clips"]),
                    )
    except Exception:  # noqa: BLE001 - overlay must remain best-effort
        logging.getLogger("AssetIndexOverlay").warning(
            "Legacy media adoption failed for %s", project_id, exc_info=True
        )
    style_before = (
        str(production.get("media_style") or ""),
        str(production.get("media_style_prefix") or ""),
    )
    style_after = ensure_production_style(project_dir, production)
    return _OverlayPreparation(
        story_atom_graph=story_atom_graph,
        production=production,
        style_before=style_before,
        style_after=style_after,
    )


def _stamp_rows_onto_production(
    project_dir: Path,
    production: dict[str, Any],
    rows: list[dict[str, Any]],
    story_atom_graph: dict[str, Any] | None,
) -> tuple[bool, list[str]]:
    """Resolve every asset row to its cid(s) and stamp the pointer (CPU-bound).

    Runs in a worker thread; ``indexed_asset_cids`` walks every production
    row's artifact paths per asset row, which is quadratic in project size.
    """
    production_changed = False
    production_decisions: list[str] = []
    for row in rows:
        logical = str(row.get("logical_path") or "")
        logical_norm = Path(logical).as_posix().lstrip("./")
        bucket = str(row.get("storage_bucket") or "").strip()
        object_path = str(row.get("storage_object_path") or "").strip()
        asset_kind = str(row.get("asset_kind") or "").strip()
        if not bucket or not object_path:
            production_decisions.append(f"skip_no_bucket_or_path:{logical}")
            continue
        cids = indexed_asset_cids(
            project_dir,
            production,
            asset_kind=asset_kind,
            logical_path=logical_norm,
            story_atom_graph=story_atom_graph,
        )
        if not cids:
            production_decisions.append(f"skip_no_storyatom_cid:{logical_norm}")
            continue
        for cid in cids:
            production_changed = (
                stamp_indexed_asset(
                    production,
                    cid,
                    asset_kind=asset_kind,
                    logical_path=logical_norm,
                    storage_bucket=bucket,
                    storage_object_path=object_path,
                )
                or production_changed
            )
        production_decisions.append(
            f"production_state:{logical_norm}:{','.join(cids)}"
        )
    return production_changed, production_decisions


async def overlay_asset_index_onto_local_graph(
    project_id: str,
    persistence: Any,
    projects_root: Path,
    *,
    log_event: LogEvent = _default_log_event,
) -> None:
    """Patch production-state pointers from the indexed project assets.

    The blocking parts (graph decode, production-state load/save, the per-row
    cid resolution) run in worker threads; only the Supabase calls stay on the
    loop. AGENTS.md rule 7: never open a Story Atom graph on the gateway loop.
    """
    project_dir = projects_root / project_id
    prepared = await asyncio.to_thread(
        _prepare_overlay, project_id, project_dir, log_event=log_event
    )
    production = prepared.production
    story_atom_graph = prepared.story_atom_graph
    style_before = prepared.style_before
    style_after = prepared.style_after
    rows = await persistence.list_project_assets(
        project_id,
        asset_kinds=list(ASSET_KINDS_FOR_GRAPH_OVERLAY),
    )
    if not rows:
        production_path = production_state_path(project_dir)
        if production.get("artifacts") and (
            not production_path.is_file() or style_before != style_after
        ):
            await asyncio.to_thread(save_production_state, project_dir, production)
        if production_path.is_file():
            try:
                await persistence.ensure_asset_synced(
                    project_dir,
                    production_path.relative_to(project_dir).as_posix(),
                    local_path=production_path,
                )
            except Exception as exc:  # noqa: BLE001 - refresh remains best-effort
                logging.getLogger("ScaffoldRefresh").warning(
                    "Production-state object sync failed for %s: %s",
                    project_id,
                    exc,
                )
        log_event(
            logging.getLogger("AssetIndexOverlay"),
            logging.DEBUG,
            "asset_index_overlay_no_rows",
            project_id=project_id,
        )
        return
    production_changed, production_decisions = await asyncio.to_thread(
        _stamp_rows_onto_production,
        project_dir,
        production,
        list(rows),
        story_atom_graph,
    )

    production_path = production_state_path(project_dir)
    if production_changed or (
        production.get("artifacts") and not production_path.is_file()
    ):
        await asyncio.to_thread(save_production_state, project_dir, production)
    if production_path.is_file():
        try:
            await persistence.ensure_asset_synced(
                project_dir,
                production_path.relative_to(project_dir).as_posix(),
                local_path=production_path,
            )
        except Exception as exc:  # noqa: BLE001 - recovery remains best-effort
            logging.getLogger("ScaffoldRefresh").warning(
                "Production-state object sync failed for %s: %s",
                project_id,
                exc,
                extra={
                    "event": "asset_index_production_state_sync_failed",
                    "project_id": project_id,
                },
            )
    log_event(
        logging.getLogger("AssetIndexOverlay"),
        logging.WARNING if production_changed else logging.INFO,
        "asset_index_production_state_summary",
        project_id=project_id,
        changed=production_changed,
        artifact_count=len(production.get("artifacts") or {}),
        decisions=production_decisions[:30],
    )

    # Story Atom's cid-keyed production state is the only carrier for these
    # media facts. The narrative-graph overlay that used to run below (and
    # rewrote / re-uploaded the whole graph on every refresh) died with the
    # graphs it patched.
