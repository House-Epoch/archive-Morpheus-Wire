"""Asset-index overlay helpers for sidecar workspace refresh."""
from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any, Callable

from core.logging import log_event as _default_log_event
from media.paths import entity_descriptor_from_relative_path

LogEvent = Callable[..., None]


# Asset kinds whose storage pointers should be overlaid onto the local
# narrative graph so the snapshot builder can hand out signed URLs even
# when the worker's graph PATCH raced with the Storage upload.
ASSET_KINDS_FOR_GRAPH_OVERLAY: tuple[str, ...] = (
    "frame_image",
    "video_clip",
    "cast_asset",
    "location_asset",
    "prop_asset",
)


def parse_logical_path_for_overlay(logical_path: str) -> tuple[str, str] | None:
    """Parse a logical_path into (collection_name, node_id) for graph overlay."""
    descriptor = entity_descriptor_from_relative_path(logical_path)
    if descriptor is None:
        return None
    asset_kind, entity_id = descriptor
    if asset_kind == "frame_image":
        return ("frames", entity_id)
    if asset_kind == "video_clip":
        return ("frames_video", entity_id)
    if asset_kind == "cast_asset":
        return ("cast", entity_id)
    if asset_kind == "location_asset":
        return ("locations", entity_id)
    if asset_kind == "prop_asset":
        return ("props", entity_id)
    return None


async def overlay_asset_index_onto_local_graph(
    project_id: str,
    persistence: Any,
    projects_root: Path,
    *,
    log_event: LogEvent = _default_log_event,
) -> None:
    """Patch local graph storage pointers from the indexed project assets."""
    rows = await persistence.list_project_assets(
        project_id,
        asset_kinds=list(ASSET_KINDS_FOR_GRAPH_OVERLAY),
    )
    if not rows:
        log_event(
            logging.getLogger("AssetIndexOverlay"),
            logging.DEBUG,
            "asset_index_overlay_no_rows",
            project_id=project_id,
        )
        return
    project_dir = projects_root / project_id
    graph_path = project_dir / "graph" / "narrative_graph.json"
    if not graph_path.exists():
        try:
            snapshot = await persistence.fetch_graph_snapshot(project_id)
        except Exception as exc:
            log_event(
                logging.getLogger("AssetIndexOverlay"),
                logging.WARNING,
                "asset_index_overlay_graph_fetch_failed",
                project_id=project_id,
                error_type=type(exc).__name__,
            )
            return
        snapshot_graph = (snapshot or {}).get("graph") if isinstance(snapshot, dict) else None
        if not isinstance(snapshot_graph, dict):
            log_event(
                logging.getLogger("AssetIndexOverlay"),
                logging.WARNING,
                "asset_index_overlay_graph_missing",
                project_id=project_id,
                graph_path=str(graph_path),
                snapshot_returned=bool(snapshot),
            )
            return
        graph_path.parent.mkdir(parents=True, exist_ok=True)
        graph_path.write_text(
            json.dumps(snapshot_graph, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        log_event(
            logging.getLogger("AssetIndexOverlay"),
            logging.WARNING,
            "asset_index_overlay_graph_hydrated_from_snapshot",
            project_id=project_id,
        )
    try:
        graph = json.loads(graph_path.read_text(encoding="utf-8"))
    except Exception as exc:
        log_event(
            logging.getLogger("AssetIndexOverlay"),
            logging.WARNING,
            "asset_index_overlay_graph_parse_failed",
            project_id=project_id,
            error_type=type(exc).__name__,
        )
        return
    if not isinstance(graph, dict):
        return

    collections = {
        "frames": graph.get("frames") if isinstance(graph.get("frames"), dict) else None,
        "cast": graph.get("cast") if isinstance(graph.get("cast"), dict) else None,
        "locations": graph.get("locations") if isinstance(graph.get("locations"), dict) else None,
        "props": graph.get("props") if isinstance(graph.get("props"), dict) else None,
    }

    changed = False
    decisions: list[str] = []
    for row in rows:
        logical = str(row.get("logical_path") or "")
        logical_norm = Path(logical).as_posix().lstrip("./")
        parsed = parse_logical_path_for_overlay(logical_norm)
        if parsed is None:
            decisions.append(f"skip_unparsed:{logical}")
            continue
        collection_name, node_id = parsed
        bucket = str(row.get("storage_bucket") or "").strip()
        object_path = str(row.get("storage_object_path") or "").strip()
        if not bucket or not object_path:
            decisions.append(f"skip_no_bucket_or_path:{logical}")
            continue
        if collection_name == "frames_video":
            frames = collections.get("frames")
            if not isinstance(frames, dict):
                decisions.append(f"skip_no_frames_coll:{logical}")
                continue
            node = frames.get(node_id)
            if not isinstance(node, dict):
                decisions.append(f"skip_frame_node_missing:{node_id}")
                continue
            if not node.get("video_storage_object_path"):
                node["video_storage_object_path"] = object_path
                changed = True
                decisions.append(f"patched_vsop:{node_id}")
            if not node.get("video_storage_bucket"):
                node["video_storage_bucket"] = bucket
                changed = True
            continue
        coll = collections.get(collection_name)
        if not isinstance(coll, dict):
            decisions.append(f"skip_no_coll:{collection_name}/{node_id}")
            continue
        node = coll.get(node_id)
        if not isinstance(node, dict):
            decisions.append(f"skip_node_missing:{collection_name}/{node_id}")
            continue
        entity_path_field = {
            "cast": "composite_path",
            "locations": "primary_image_path",
            "props": "image_path",
        }.get(collection_name)
        if entity_path_field:
            canonical_rel = Path(str(node.get(entity_path_field) or "").strip()).as_posix().lstrip("./")
            if canonical_rel and canonical_rel != logical_norm:
                decisions.append(f"skip_noncanonical_entity_asset:{collection_name}/{node_id}:{logical_norm}")
                continue
        existing_sop = node.get("storage_object_path")
        if not existing_sop or (entity_path_field and existing_sop != object_path):
            node["storage_object_path"] = object_path
            changed = True
            decisions.append(f"patched_sop:{collection_name}/{node_id}")
        else:
            decisions.append(f"already_set:{collection_name}/{node_id}")
        if not node.get("storage_bucket"):
            node["storage_bucket"] = bucket
            changed = True

    summary_level = logging.WARNING if changed or len(rows) == 0 else logging.INFO
    log_event(
        logging.getLogger("AssetIndexOverlay"),
        summary_level,
        "asset_index_overlay_iteration_summary",
        project_id=project_id,
        row_count=len(rows),
        changed=changed,
        decisions=decisions[:30],
    )

    if changed:
        graph_path.write_text(
            json.dumps(graph, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        try:
            await persistence.upsert_graph_snapshot(project_dir, reason="asset_index_overlay")
        except Exception as exc:
            logging.getLogger("ScaffoldRefresh").warning(
                "Asset-index graph snapshot sync failed for %s: %s",
                project_id,
                exc,
                extra={"event": "asset_index_graph_snapshot_sync_failed", "project_id": project_id},
            )
        try:
            await persistence.ensure_asset_synced(
                project_dir,
                "graph/narrative_graph.json",
                local_path=graph_path,
            )
        except Exception as exc:
            logging.getLogger("ScaffoldRefresh").warning(
                "Asset-index graph object resync failed for %s: %s",
                project_id,
                exc,
                extra={"event": "asset_index_graph_object_resync_failed", "project_id": project_id},
            )
