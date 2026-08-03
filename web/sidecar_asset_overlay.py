"""Asset-index overlay helpers for sidecar workspace refresh."""
from __future__ import annotations

import json
import logging
import os
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from core.logging import log_event as _default_log_event
from media.paths import (
    cast_age_identity_path,
    cast_composite_path,
    cast_state_variant_rel,
    entity_descriptor_from_relative_path,
    frame_image_path,
    location_photo_grid_path,
    location_primary_path,
    prop_image_path,
    prop_state_grid_path,
    prop_variant_path,
)
from pipeline.graph.v5.models import NarrativeGraphV5, stamp_content_hash
from web.workspace_graph_v5 import is_direct_graph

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


def _write_graph_atomic(graph_path: Path, graph: dict[str, Any]) -> None:
    descriptor, temporary = tempfile.mkstemp(
        dir=str(graph_path.parent),
        prefix="asset_overlay_",
        suffix=".tmp",
    )
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(graph, stream, indent=2, ensure_ascii=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, graph_path)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def _append_artifact(node: dict[str, Any], field: str, logical_path: str) -> bool:
    values = [
        str(item)
        for item in node.get(field) or []
        if str(item).strip()
    ]
    if logical_path in values:
        return False
    node[field] = [*values, logical_path]
    return True


def _direct_node_index(
    graph: dict[str, Any],
    collection: str,
    id_field: str,
) -> dict[str, dict[str, Any]]:
    return {
        str(item.get(id_field)): item
        for item in graph.get(collection) or []
        if isinstance(item, dict) and str(item.get(id_field) or "").strip()
    }


def _patch_direct_graph_asset(
    graph: dict[str, Any],
    *,
    asset_kind: str,
    logical_path: str,
) -> tuple[bool, str]:
    """Restore graph-v5 media stamps from one durable asset-index row.

    The direct graph stores project-relative artifact ids, not Supabase object
    keys. This recovery path is intentionally driven by logical_path after the
    row has proved that the file reached Storage.
    """
    cast = _direct_node_index(graph, "cast", "cast_id")
    ages = _direct_node_index(graph, "ages", "age_id")
    locations = _direct_node_index(graph, "locations", "location_id")
    sublocations = _direct_node_index(graph, "sublocations", "location_id")
    props = _direct_node_index(graph, "props", "prop_id")
    frames = _direct_node_index(graph, "frames", "frame_id")
    clips = _direct_node_index(graph, "video_clips", "clip_id")
    beats = _direct_node_index(graph, "beats", "beat_id")

    if asset_kind == "cast_asset":
        for cast_id, cast_node in cast.items():
            states = [
                item for item in cast_node.get("states") or [] if isinstance(item, dict)
            ]
            if logical_path == cast_composite_path(cast_id):
                if not states:
                    return False, f"skip_direct_cast_no_states:{cast_id}"
                changed = _append_artifact(
                    states[0], "reference_artifact_ids", logical_path
                )
                return changed, (
                    f"patched_direct_cast:{cast_id}"
                    if changed
                    else f"already_direct_cast:{cast_id}"
                )

            cast_ages = [
                item
                for item in ages.values()
                if str(item.get("cast_id") or "") == cast_id
            ]
            for age in cast_ages:
                source_age = str(
                    age.get("source_age_id") or age.get("age_id") or ""
                ).strip()
                if logical_path == cast_age_identity_path(cast_id, source_age):
                    changed = _append_artifact(
                        age, "reference_artifact_ids", logical_path
                    )
                    return changed, (
                        f"patched_direct_cast_age:{age.get('age_id')}"
                        if changed
                        else f"already_direct_cast_age:{age.get('age_id')}"
                    )
                for state in age.get("states") or []:
                    if not isinstance(state, dict):
                        continue
                    state_id = str(state.get("state_id") or "").strip()
                    expected = cast_state_variant_rel(
                        cast_id,
                        state,
                        state_id=state_id,
                        age_id=source_age,
                    )
                    if logical_path != expected:
                        continue
                    changed = _append_artifact(
                        state, "reference_artifact_ids", logical_path
                    )
                    for mirror in states:
                        if str(mirror.get("state_id") or "") == state_id:
                            changed = (
                                _append_artifact(
                                    mirror, "reference_artifact_ids", logical_path
                                )
                                or changed
                            )
                    return changed, (
                        f"patched_direct_cast_state:{cast_id}/{state_id}"
                        if changed
                        else f"already_direct_cast_state:{cast_id}/{state_id}"
                    )
            for state in states:
                state_id = str(state.get("state_id") or "").strip()
                if logical_path == cast_state_variant_rel(
                    cast_id, state, state_id=state_id
                ):
                    changed = _append_artifact(
                        state, "reference_artifact_ids", logical_path
                    )
                    return changed, (
                        f"patched_direct_cast_state:{cast_id}/{state_id}"
                        if changed
                        else f"already_direct_cast_state:{cast_id}/{state_id}"
                    )
        return False, f"skip_direct_cast_unmatched:{logical_path}"

    if asset_kind == "location_asset":
        all_locations = {**locations, **sublocations}
        for location_id, node in all_locations.items():
            if logical_path == location_primary_path(location_id):
                if node.get("uploaded_base_identity") == logical_path:
                    return False, f"already_direct_location_base:{location_id}"
                node["uploaded_base_identity"] = logical_path
                return True, f"patched_direct_location_base:{location_id}"
            grid_paths = {
                location_photo_grid_path(location_id),
                location_photo_grid_path(location_id, view_class="interior"),
                location_photo_grid_path(location_id, view_class="exterior"),
            }
            if logical_path in grid_paths:
                spatial = (
                    node.get("spatial")
                    if isinstance(node.get("spatial"), dict)
                    else {}
                )
                node["spatial"] = spatial
                changed = _append_artifact(
                    spatial, "grid_artifact_ids", logical_path
                )
                return changed, (
                    f"patched_direct_location_grid:{location_id}"
                    if changed
                    else f"already_direct_location_grid:{location_id}"
                )
        return False, f"skip_direct_location_unmatched:{logical_path}"

    if asset_kind == "prop_asset":
        for prop_id, node in props.items():
            states = [
                item for item in node.get("states") or [] if isinstance(item, dict)
            ]
            if logical_path == prop_image_path(prop_id):
                if not states:
                    return False, f"skip_direct_prop_no_states:{prop_id}"
                changed = _append_artifact(
                    states[0], "reference_artifact_ids", logical_path
                )
                return changed, (
                    f"patched_direct_prop:{prop_id}"
                    if changed
                    else f"already_direct_prop:{prop_id}"
                )
            state_ids = [str(state.get("state_id") or "") for state in states]
            if logical_path == prop_state_grid_path(prop_id, state_ids):
                # The grid is the prop's one final image, so it stamps onto
                # every state — base included.
                changed = False
                for state in states:
                    if _append_artifact(state, "reference_artifact_ids", logical_path):
                        changed = True
                return changed, (
                    f"patched_direct_prop_state_grid:{prop_id}"
                    if changed
                    else f"already_direct_prop_state_grid:{prop_id}"
                )
            for state in states:
                state_id = str(state.get("state_id") or "").strip()
                if logical_path != prop_variant_path(prop_id, state_id):
                    continue
                changed = _append_artifact(
                    state, "reference_artifact_ids", logical_path
                )
                return changed, (
                    f"patched_direct_prop_state:{prop_id}/{state_id}"
                    if changed
                    else f"already_direct_prop_state:{prop_id}/{state_id}"
                )
        return False, f"skip_direct_prop_unmatched:{logical_path}"

    if asset_kind == "frame_image":
        for frame_id, node in frames.items():
            if logical_path != frame_image_path(frame_id):
                continue
            if node.get("image_artifact_id") == logical_path:
                return False, f"already_direct_frame:{frame_id}"
            node["image_artifact_id"] = logical_path
            return True, f"patched_direct_frame:{frame_id}"
        return False, f"skip_direct_frame_unmatched:{logical_path}"

    if asset_kind == "video_clip":
        descriptor = entity_descriptor_from_relative_path(logical_path)
        frame_id = descriptor[1] if descriptor and descriptor[0] == "video_clip" else ""
        clip = next(
            (
                item
                for item in clips.values()
                if str(item.get("hero_frame_id") or "") == frame_id
            ),
            None,
        )
        if clip is None:
            return False, f"skip_direct_clip_unmatched:{logical_path}"
        changed = False
        if clip.get("video_artifact_id") != logical_path:
            clip["video_artifact_id"] = logical_path
            changed = True
        if clip.get("status") != "complete":
            clip["status"] = "complete"
            changed = True
        beat = beats.get(str(clip.get("beat_id") or ""))
        if beat is not None:
            beat_clip = (
                beat.get("clip") if isinstance(beat.get("clip"), dict) else {}
            )
            beat["clip"] = beat_clip
            if beat_clip.get("asset_ref") != logical_path:
                beat_clip["asset_ref"] = logical_path
                changed = True
            if beat_clip.get("status") != "complete":
                beat_clip["status"] = "complete"
                changed = True
            timeline = (
                beat.get("timeline_slot")
                if isinstance(beat.get("timeline_slot"), dict)
                else {}
            )
            beat["timeline_slot"] = timeline
            if timeline.get("clip_id") != clip.get("clip_id"):
                timeline["clip_id"] = clip.get("clip_id")
                changed = True
        return changed, (
            f"patched_direct_clip:{clip.get('clip_id')}"
            if changed
            else f"already_direct_clip:{clip.get('clip_id')}"
        )

    return False, f"skip_direct_kind:{asset_kind or 'unknown'}"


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
    graph_dir = project_dir / "graph"
    v5_path = graph_dir / "narrative_graph.v5.json"
    legacy_path = graph_dir / "narrative_graph.json"
    graph_path = v5_path if v5_path.exists() else legacy_path
    if not graph_path.exists():
        try:
            snapshot = await persistence.fetch_graph_snapshot(project_id)
        except Exception as exc:  # noqa: BLE001 - persistence boundary is best-effort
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
        graph_path = (
            v5_path
            if snapshot_graph.get("schema_version") == 5
            else legacy_path
        )
        graph_path.parent.mkdir(parents=True, exist_ok=True)
        _write_graph_atomic(graph_path, snapshot_graph)
        log_event(
            logging.getLogger("AssetIndexOverlay"),
            logging.WARNING,
            "asset_index_overlay_graph_hydrated_from_snapshot",
            project_id=project_id,
        )
    try:
        graph = json.loads(graph_path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001 - malformed hydrated graph must not fail refresh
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

    direct_graph = is_direct_graph(graph)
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
        bucket = str(row.get("storage_bucket") or "").strip()
        object_path = str(row.get("storage_object_path") or "").strip()
        if not bucket or not object_path:
            decisions.append(f"skip_no_bucket_or_path:{logical}")
            continue
        if direct_graph:
            row_changed, decision = _patch_direct_graph_asset(
                graph,
                asset_kind=str(row.get("asset_kind") or "").strip(),
                logical_path=logical_norm,
            )
            changed = row_changed or changed
            decisions.append(decision)
            continue
        parsed = parse_logical_path_for_overlay(logical_norm)
        if parsed is None:
            decisions.append(f"skip_unparsed:{logical}")
            continue
        collection_name, node_id = parsed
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
        if direct_graph:
            try:
                graph = stamp_content_hash(
                    NarrativeGraphV5.model_validate(graph)
                ).model_dump(mode="json")
            except Exception as exc:  # noqa: BLE001 - validation failure is logged and contained
                log_event(
                    logging.getLogger("AssetIndexOverlay"),
                    logging.ERROR,
                    "asset_index_overlay_direct_graph_validation_failed",
                    project_id=project_id,
                    error_type=type(exc).__name__,
                )
                return
        _write_graph_atomic(graph_path, graph)
        try:
            await persistence.upsert_graph_snapshot(project_dir, reason="asset_index_overlay")
        except Exception as exc:  # noqa: BLE001 - snapshot sync must not fail workspace refresh
            logging.getLogger("ScaffoldRefresh").warning(
                "Asset-index graph snapshot sync failed for %s: %s",
                project_id,
                exc,
                extra={"event": "asset_index_graph_snapshot_sync_failed", "project_id": project_id},
            )
        try:
            await persistence.ensure_asset_synced(
                project_dir,
                graph_path.relative_to(project_dir).as_posix(),
                local_path=graph_path,
            )
        except Exception as exc:  # noqa: BLE001 - object resync is best-effort recovery
            logging.getLogger("ScaffoldRefresh").warning(
                "Asset-index graph object resync failed for %s: %s",
                project_id,
                exc,
                extra={"event": "asset_index_graph_object_resync_failed", "project_id": project_id},
            )
