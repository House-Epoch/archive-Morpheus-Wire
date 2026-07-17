"""Workspace entity snapshot builders and reference completion counters."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from media.paths import location_grid_provenance_path, location_variant_path
from pipeline.spatial.location_contract import (
    CARDINAL_2X2,
    LOCATION_GRID_CONTRACT_VERSION,
    infer_location_grid_mode,
    location_grid_dimensions,
    location_view_specs,
)

from web.workspace_assets import project_file_url as _project_file_url
from web.workspace_media import (
    _asset_available,
    _resolve_entity_image_display_rel,
    _resolve_entity_image_rel,
)
from web.workspace_graph_data import load_workspace_graph_data as _load_graph_data
from web.workspace_utils import _graph_registry, _sentence_limited_summary


def _graph_entity_records(graph: dict[str, Any], registry_name: str, id_field: str) -> list[dict[str, Any]]:
    registry = _graph_registry(graph, registry_name)
    return [
        {id_field: entity_id, **item}
        for entity_id, item in registry.items()
    ]


def _entity_story_summary(entity_type: str, graph_item: dict[str, Any], manifest_item: dict[str, Any] | None = None) -> str:
    summary = str(graph_item.get("story_summary") or "").strip()
    if summary:
        return _sentence_limited_summary(summary)

    manifest_item = manifest_item or {}
    if entity_type == "cast":
        return _sentence_limited_summary(
            graph_item.get("arc_summary"),
            graph_item.get("role"),
            graph_item.get("personality"),
        )
    if entity_type == "location":
        return _sentence_limited_summary(
            graph_item.get("description"),
            graph_item.get("appearance"),
            graph_item.get("structures"),
            manifest_item.get("name"),
        )
    return _sentence_limited_summary(
        graph_item.get("story_summary"),
        graph_item.get("description"),
        graph_item.get("appearance"),
        graph_item.get("use"),
        manifest_item.get("name"),
    )


def _expected_reference_entity_count(project_dir: Path, manifest: dict[str, Any], graph: dict[str, Any]) -> int:
    cast_items = list(manifest.get("cast") or []) or _graph_entity_records(graph, "cast", "castId")
    location_items = list(manifest.get("locations") or []) or _graph_entity_records(graph, "locations", "locationId")
    prop_items = list(manifest.get("props") or []) or _graph_entity_records(graph, "props", "propId")
    return sum(
        1
        for item in [*cast_items, *location_items, *prop_items]
        if isinstance(item, dict)
    )


def _completed_reference_entity_count(project_dir: Path, manifest: dict[str, Any], graph: dict[str, Any]) -> int:
    # A cold web pod intentionally hydrates scaffold metadata without bulk
    # media downloads. Count the same deploy-signable entity image paths that
    # _build_entities exposes to the UI, and do not treat declared-only
    # manifest paths as remotely available without Storage backing.

    def _graph_storage_lookup(registry: str) -> dict[str, str]:
        out: dict[str, str] = {}
        records = _graph_registry(graph, registry) if registry in {"cast", "locations", "props"} else {}
        if isinstance(records, dict):
            for entity_id, record in records.items():
                path = ""
                if isinstance(record, dict):
                    path = str(record.get("storage_object_path") or "").strip()
                if path:
                    out[str(entity_id)] = path
        return out

    storage_by_cast = _graph_storage_lookup("cast")
    storage_by_location = _graph_storage_lookup("locations")
    storage_by_prop = _graph_storage_lookup("props")

    def _count(
        items: list[dict[str, Any]],
        entity_type: str,
        id_key: str,
        path_key: str,
        storage_lookup: dict[str, str],
    ) -> int:
        completed = 0
        for item in items:
            if not isinstance(item, dict):
                continue
            entity_id = str(item.get(id_key) or "").strip()
            if not entity_id:
                continue
            declared = str(item.get(path_key) or "").strip()
            storage_object_path = storage_lookup.get(entity_id)
            rel_path = _resolve_entity_image_rel(
                project_dir,
                entity_type,
                entity_id,
                declared,
                storage_object_path=storage_object_path,
            )
            if rel_path:
                if _asset_available(project_dir, rel_path, storage_object_path):
                    completed += 1
        return completed

    cast_items = list(manifest.get("cast") or []) or _graph_entity_records(graph, "cast", "castId")
    location_items = list(manifest.get("locations") or []) or _graph_entity_records(graph, "locations", "locationId")
    prop_items = list(manifest.get("props") or []) or _graph_entity_records(graph, "props", "propId")
    return (
        _count(cast_items, "cast", "castId", "compositePath", storage_by_cast)
        + _count(location_items, "location", "locationId", "primaryImagePath", storage_by_location)
        + _count(prop_items, "prop", "propId", "imagePath", storage_by_prop)
    )


def _build_cast_variant_entities(
    project_dir: Path,
    cast_id: str,
    base_name: str,
    graph_item: dict[str, Any],
) -> list[dict[str, Any]]:
    """Emit one top-level entity row per non-base cast state_variant."""
    state_variants = graph_item.get("state_variants") or {}
    base_composite_path = (
        graph_item.get("composite_path")
        or graph_item.get("storage_object_path")
        or ""
    )
    base_available = bool((base_composite_path or "").strip())
    rows: list[dict[str, Any]] = []
    if not isinstance(state_variants, dict):
        state_variants = {}

    def _append_variant(
        tag: str,
        raw: dict[str, Any],
        *,
        age_tag: str = "default",
        base_path: str | None = None,
    ) -> None:
        tag_clean = str(tag or "").strip()
        if not tag_clean or tag_clean == "base":
            return
        variant_image_path = (raw.get("media_path") or raw.get("image_path") or "").strip() or None
        variant_base_available = bool((base_path or base_composite_path or "").strip())
        if variant_image_path:
            status = "ready"
        elif not variant_base_available:
            status = "skipped"
        else:
            status = "pending"
        is_age_variant = age_tag not in {"", "default"}
        row_tag = f"{age_tag}:{tag_clean}" if is_age_variant else tag_clean
        pretty_tag = tag_clean.replace("_", " ")
        pretty_age = age_tag.replace("_", " ")
        display_suffix = f"{pretty_age} / {pretty_tag}" if is_age_variant else pretty_tag
        display_name = f"{base_name} ({display_suffix})" if base_name else f"{cast_id} ({display_suffix})"
        image_url = (
            _project_file_url(project_dir, variant_image_path)
            if variant_image_path
            else None
        )
        rows.append(
            {
                "id": f"{cast_id}:{row_tag}",
                "type": "cast_variant",
                "parentId": cast_id,
                "tag": row_tag,
                "name": display_name,
                "description": str(raw.get("description") or "").strip()
                or f"State variant of {base_name or cast_id}: {display_suffix}",
                "storySummary": str(raw.get("summary") or raw.get("description") or "").strip(),
                "imageUrl": image_url,
                "status": status,
                "triggerFrame": raw.get("trigger_frame") or None,
                "metadata": {
                    "parent_cast_id": cast_id,
                    "parent_name": base_name,
                    "age_tag": age_tag,
                    "state_tag": tag_clean,
                    "derived_from": raw.get("derived_from") or "base",
                    "media_path": variant_image_path,
                    "image_path": variant_image_path,
                    "storage_object_path": raw.get("storage_object_path"),
                },
            }
        )

    for tag, raw in sorted(state_variants.items()):
        if isinstance(raw, dict):
            _append_variant(str(tag), raw)

    age_variants = graph_item.get("age_variants") or {}
    if isinstance(age_variants, dict):
        for age_tag, age_raw in sorted(age_variants.items()):
            if not isinstance(age_raw, dict):
                continue
            age_clean = str(age_raw.get("tag") or age_tag or "").strip()
            if not age_clean:
                age_clean = "default"
            age_base_path = (
                str(age_raw.get("media_path") or age_raw.get("image_path") or "").strip()
                or str(base_composite_path or "").strip()
            )
            states = age_raw.get("states") if isinstance(age_raw.get("states"), dict) else {}
            for tag, raw in sorted(states.items()):
                if isinstance(raw, dict):
                    _append_variant(str(tag), raw, age_tag=age_clean, base_path=age_base_path)
    return rows


def _build_cast_state_variants(
    project_dir: Path,
    cast_id: str,
    graph_item: dict[str, Any],
) -> list[dict[str, Any]]:
    """Build the per-variant payload the frontend renders as placeholder cards."""
    state_variants = graph_item.get("state_variants") or {}
    base_composite_path = (
        graph_item.get("composite_path")
        or graph_item.get("storage_object_path")
        or ""
    )
    base_available = bool((base_composite_path or "").strip())
    variants: list[dict[str, Any]] = []

    def _append_variant(
        tag: str,
        raw: dict[str, Any],
        *,
        age_tag: str = "default",
        base_path: str | None = None,
    ) -> None:
        tag_clean = str(tag or "").strip()
        if not tag_clean or tag_clean == "base":
            return
        variant_image_path = (raw.get("media_path") or raw.get("image_path") or "").strip() or None
        variant_base_available = bool((base_path or base_composite_path or "").strip())
        if variant_image_path:
            status = "ready"
        elif not variant_base_available:
            status = "skipped"
        else:
            status = "pending"
        is_age_variant = age_tag not in {"", "default"}
        row_tag = f"{age_tag}:{tag_clean}" if is_age_variant else tag_clean
        variants.append(
            {
                "tag": row_tag,
                "ageTag": age_tag,
                "stateTag": tag_clean,
                "summary": (str(raw.get("summary") or "").strip() or None),
                "description": (str(raw.get("description") or "").strip() or None),
                "imageUrl": _project_file_url(project_dir, variant_image_path) if variant_image_path else None,
                "mediaPath": variant_image_path,
                "status": status,
                "triggerFrame": raw.get("trigger_frame") or None,
            }
        )
    if isinstance(state_variants, dict):
        for tag, raw in sorted(state_variants.items()):
            if isinstance(raw, dict):
                _append_variant(str(tag), raw)

    age_variants = graph_item.get("age_variants") or {}
    if isinstance(age_variants, dict):
        for age_tag, age_raw in sorted(age_variants.items()):
            if not isinstance(age_raw, dict):
                continue
            age_clean = str(age_raw.get("tag") or age_tag or "").strip()
            if not age_clean:
                age_clean = "default"
            age_base_path = (
                str(age_raw.get("media_path") or age_raw.get("image_path") or "").strip()
                or str(base_composite_path or "").strip()
            )
            states = age_raw.get("states") if isinstance(age_raw.get("states"), dict) else {}
            for tag, raw in sorted(states.items()):
                if isinstance(raw, dict):
                    _append_variant(str(tag), raw, age_tag=age_clean, base_path=age_base_path)
    return variants


def _build_location_grid_artifact(
    project_dir: Path,
    location_id: str,
    *,
    primary_rel_path: str = "",
    primary_storage_path: str = "",
    direction_variants: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Project persisted grid artifacts into the versioned Studio contract."""

    variants = direction_variants if isinstance(direction_variants, dict) else {}
    provenance_rel = location_grid_provenance_path(location_id)
    provenance_path = project_dir / provenance_rel
    provenance: dict[str, Any] = {}
    try:
        if provenance_path.is_file():
            loaded = json.loads(provenance_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                provenance = loaded
    except Exception:
        provenance = {}

    persisted_cells = [str(key) for key in provenance.get("cells") or []]
    mode = infer_location_grid_mode(
        persisted_mode=provenance.get("grid_mode"),
        variant_keys=tuple(variants) + tuple(persisted_cells),
    )
    columns, rows = location_grid_dimensions(mode)
    primary_rel = str(primary_rel_path or f"locations/primary/{location_id}.png")
    primary_available = _asset_available(
        project_dir,
        primary_rel,
        primary_storage_path or None,
    )

    cells: list[dict[str, Any]] = []
    for spec in location_view_specs(mode):
        record = variants.get(spec.key) if isinstance(variants.get(spec.key), dict) else {}
        persisted_rel = str(
            (record or {}).get("media_path")
            or (record or {}).get("image_path")
            or ""
        ).strip()
        rel = persisted_rel or location_variant_path(location_id, spec.key)
        available = bool(
            _asset_available(project_dir, rel, None)
            or persisted_rel
            or spec.key in persisted_cells
            or (mode == CARDINAL_2X2 and not provenance and primary_available)
        )
        cells.append(
            {
                "key": spec.key,
                "label": spec.label,
                "column": spec.column,
                "row": spec.row,
                "shotScale": spec.shot_scale or None,
                "elevation": spec.elevation or None,
                "cardinal": spec.cardinal or None,
                "relPath": rel,
                "imageUrl": _project_file_url(project_dir, rel),
                "available": available,
            }
        )

    rough_rel = f"locations/rough_location_{location_id}_grid.png"
    # The solid-lit build-up is rendered by the same location-grid handler
    # that produces the primary grid, so the primary's storage-reached hint
    # also vouches for the rough grid once local copies are unlinked.
    rough_available = _asset_available(project_dir, rough_rel, primary_storage_path or None)
    ready_count = sum(1 for cell in cells if cell["available"])
    if cells and ready_count == len(cells):
        status = "ready"
    elif primary_available or ready_count:
        status = "degraded"
    else:
        status = "pending"

    return {
        "contractVersion": LOCATION_GRID_CONTRACT_VERSION,
        "mode": mode,
        "status": status,
        "columns": columns,
        "rows": rows,
        "primary": {
            "relPath": primary_rel,
            "imageUrl": _project_file_url(project_dir, primary_rel),
            "available": primary_available,
        },
        "buildUp": {
            "kind": "media3d_solid_lit",
            "relPath": rough_rel,
            "imageUrl": _project_file_url(project_dir, rough_rel),
            "available": rough_available,
        },
        "cells": cells,
        "provenance": {
            "relPath": provenance_rel,
            "available": provenance_path.is_file(),
            "cutAt": provenance.get("cut_at"),
            "declaredCells": persisted_cells,
        },
    }


def _location_grid_entity_fields(
    project_dir: Path,
    location_id: str,
    *,
    primary_rel_path: str = "",
    primary_storage_path: str = "",
    direction_variants: dict[str, Any] | None = None,
) -> dict[str, Any]:
    artifact = _build_location_grid_artifact(
        project_dir,
        location_id,
        primary_rel_path=primary_rel_path,
        primary_storage_path=primary_storage_path,
        direction_variants=direction_variants,
    )
    legacy_cells: list[dict[str, Any]] = []
    if artifact["mode"] == CARDINAL_2X2:
        legacy_cells = [
            {
                "direction": cell["key"],
                "label": cell["label"],
                "relPath": cell["relPath"],
                "imageUrl": cell["imageUrl"],
                "available": cell["available"],
            }
            for cell in artifact["cells"]
        ]
    return {
        "locationGrid": artifact,
        "directionalCells": legacy_cells,
    }


def _build_prop_state_variants(
    project_dir: Path,
    graph_item: dict[str, Any],
) -> list[dict[str, Any]]:
    state_variants = graph_item.get("state_variants") or {}
    if not isinstance(state_variants, dict):
        return []
    base_image_path = graph_item.get("image_path") or graph_item.get("storage_object_path") or ""
    base_available = bool(str(base_image_path or "").strip())
    variants: list[dict[str, Any]] = []
    for tag, raw in sorted(state_variants.items()):
        if not isinstance(raw, dict):
            continue
        tag_clean = str(tag or raw.get("state_tag") or "").strip()
        if not tag_clean or tag_clean == "base":
            continue
        variant_image_path = str(raw.get("media_path") or raw.get("image_path") or "").strip() or None
        if variant_image_path:
            status = "ready"
        elif not base_available:
            status = "skipped"
        else:
            status = "pending"
        variants.append(
            {
                "tag": tag_clean,
                "stateTag": tag_clean,
                "description": (
                    str(raw.get("description") or raw.get("appearance") or raw.get("operation") or "").strip()
                    or None
                ),
                "imageUrl": _project_file_url(project_dir, variant_image_path) if variant_image_path else None,
                "mediaPath": variant_image_path,
                "status": status,
                "triggerFrame": raw.get("trigger_frame") or None,
            }
        )
    return variants


def _build_entities(project_dir: Path, manifest: dict[str, Any]) -> list[dict[str, Any]]:
    graph = _load_graph_data(project_dir)
    entities: list[dict[str, Any]] = []

    graph_cast = _graph_registry(graph, "cast")
    seen_ids: set[tuple[str, str]] = set()

    for item in manifest.get("cast") or []:
        cast_id = item.get("castId")
        if not cast_id:
            continue
        graph_item = graph_cast.get(cast_id, {})
        ready_rel_path = _resolve_entity_image_rel(
            project_dir,
            "cast",
            cast_id,
            item.get("compositePath"),
            storage_object_path=graph_item.get("storage_object_path"),
        )
        display_rel_path = _resolve_entity_image_display_rel(
            project_dir,
            "cast",
            cast_id,
            item.get("compositePath"),
            storage_object_path=graph_item.get("storage_object_path"),
        )
        cast_display_name = graph_item.get("display_name") or graph_item.get("name") or item.get("name") or cast_id
        entities.append(
            {
                "id": cast_id,
                "type": "cast",
                "name": cast_display_name,
                "description": graph_item.get("description") or graph_item.get("personality") or item.get("description") or "",
                "storySummary": _entity_story_summary("cast", graph_item, item),
                "imageUrl": _project_file_url(project_dir, display_rel_path),
                "status": item.get("compositeStatus") or graph_item.get("composite_status") or ("complete" if _asset_available(project_dir, ready_rel_path, graph_item.get("storage_object_path")) else "pending"),
                "stateVariants": _build_cast_state_variants(project_dir, cast_id, graph_item),
                "metadata": graph_item,
            }
        )
        entities.extend(
            _build_cast_variant_entities(
                project_dir, cast_id, cast_display_name, graph_item
            )
        )
        seen_ids.add(("cast", cast_id))

    for cast_id, graph_item in graph_cast.items():
        if ("cast", cast_id) in seen_ids:
            continue
        ready_rel_path = _resolve_entity_image_rel(
            project_dir,
            "cast",
            cast_id,
            graph_item.get("composite_path"),
            storage_object_path=graph_item.get("storage_object_path"),
        )
        display_rel_path = _resolve_entity_image_display_rel(
            project_dir,
            "cast",
            cast_id,
            graph_item.get("composite_path"),
            storage_object_path=graph_item.get("storage_object_path"),
        )
        cast_display_name = graph_item.get("display_name") or graph_item.get("name") or cast_id
        entities.append(
            {
                "id": cast_id,
                "type": "cast",
                "name": cast_display_name,
                "description": graph_item.get("description") or graph_item.get("personality") or "",
                "storySummary": _entity_story_summary("cast", graph_item),
                "imageUrl": _project_file_url(project_dir, display_rel_path),
                "status": graph_item.get("composite_status") or ("complete" if _asset_available(project_dir, ready_rel_path, graph_item.get("storage_object_path")) else "pending"),
                "stateVariants": _build_cast_state_variants(project_dir, cast_id, graph_item),
                "metadata": graph_item,
            }
        )
        entities.extend(
            _build_cast_variant_entities(
                project_dir, cast_id, cast_display_name, graph_item
            )
        )
        seen_ids.add(("cast", cast_id))

    graph_locations = _graph_registry(graph, "locations")
    for item in manifest.get("locations") or []:
        location_id = item.get("locationId")
        if not location_id:
            continue
        graph_item = graph_locations.get(location_id, {})
        ready_rel_path = _resolve_entity_image_rel(
            project_dir,
            "location",
            location_id,
            item.get("primaryImagePath"),
            storage_object_path=graph_item.get("storage_object_path"),
        )
        display_rel_path = _resolve_entity_image_display_rel(
            project_dir,
            "location",
            location_id,
            item.get("primaryImagePath"),
            storage_object_path=graph_item.get("storage_object_path"),
        )
        entities.append(
            {
                "id": location_id,
                "type": "location",
                "name": graph_item.get("name") or item.get("name") or location_id,
                "description": graph_item.get("description") or graph_item.get("appearance") or item.get("description") or "",
                "storySummary": _entity_story_summary("location", graph_item, item),
                "imageUrl": _project_file_url(project_dir, display_rel_path),
                "status": item.get("imageStatus") or graph_item.get("image_status") or ("complete" if _asset_available(project_dir, ready_rel_path, graph_item.get("storage_object_path")) else "pending"),
                **_location_grid_entity_fields(
                    project_dir,
                    location_id,
                    primary_rel_path=ready_rel_path,
                    primary_storage_path=str(graph_item.get("storage_object_path") or ""),
                    direction_variants=graph_item.get("direction_variants"),
                ),
                "metadata": graph_item,
            }
        )
        seen_ids.add(("location", location_id))

    for location_id, graph_item in graph_locations.items():
        if ("location", location_id) in seen_ids:
            continue
        ready_rel_path = _resolve_entity_image_rel(
            project_dir,
            "location",
            location_id,
            graph_item.get("primary_image_path"),
            storage_object_path=graph_item.get("storage_object_path"),
        )
        display_rel_path = _resolve_entity_image_display_rel(
            project_dir,
            "location",
            location_id,
            graph_item.get("primary_image_path"),
            storage_object_path=graph_item.get("storage_object_path"),
        )
        entities.append(
            {
                "id": location_id,
                "type": "location",
                "name": graph_item.get("name") or location_id,
                "description": graph_item.get("description") or graph_item.get("appearance") or "",
                "storySummary": _entity_story_summary("location", graph_item),
                "imageUrl": _project_file_url(project_dir, display_rel_path),
                "status": graph_item.get("image_status") or ("complete" if _asset_available(project_dir, ready_rel_path, graph_item.get("storage_object_path")) else "pending"),
                **_location_grid_entity_fields(
                    project_dir,
                    location_id,
                    primary_rel_path=ready_rel_path,
                    primary_storage_path=str(graph_item.get("storage_object_path") or ""),
                    direction_variants=graph_item.get("direction_variants"),
                ),
                "metadata": graph_item,
            }
        )
        seen_ids.add(("location", location_id))

    graph_sublocations = _graph_registry(graph, "sublocations")
    for sublocation_id, graph_item in graph_sublocations.items():
        if ("location", sublocation_id) in seen_ids:
            continue
        if not isinstance(graph_item, dict):
            continue
        parent_id = str(graph_item.get("parent_location_id") or "").strip()
        ready_rel_path = _resolve_entity_image_rel(
            project_dir,
            "location",
            sublocation_id,
            graph_item.get("primary_image_path") or graph_item.get("media_path"),
            storage_object_path=graph_item.get("storage_object_path"),
        )
        display_rel_path = _resolve_entity_image_display_rel(
            project_dir,
            "location",
            sublocation_id,
            graph_item.get("primary_image_path") or graph_item.get("media_path"),
            storage_object_path=graph_item.get("storage_object_path"),
        )
        metadata = dict(graph_item)
        metadata.setdefault("parent_location_id", parent_id)
        metadata.setdefault("is_sublocation", True)
        entities.append(
            {
                "id": sublocation_id,
                "type": "location",
                "parentId": parent_id or None,
                "tag": sublocation_id,
                "name": graph_item.get("name") or sublocation_id,
                "description": graph_item.get("description") or graph_item.get("appearance") or "",
                "storySummary": _entity_story_summary("location", graph_item),
                "imageUrl": _project_file_url(project_dir, display_rel_path),
                "status": graph_item.get("image_status") or ("complete" if _asset_available(project_dir, ready_rel_path, graph_item.get("storage_object_path")) else "pending"),
                **_location_grid_entity_fields(
                    project_dir,
                    sublocation_id,
                    primary_rel_path=ready_rel_path,
                    primary_storage_path=str(graph_item.get("storage_object_path") or ""),
                    direction_variants=graph_item.get("direction_variants"),
                ),
                "metadata": metadata,
            }
        )
        seen_ids.add(("location", sublocation_id))

    graph_props = _graph_registry(graph, "props")
    for item in manifest.get("props") or []:
        prop_id = item.get("propId")
        if not prop_id:
            continue
        graph_item = graph_props.get(prop_id, {})
        ready_rel_path = _resolve_entity_image_rel(
            project_dir,
            "prop",
            prop_id,
            item.get("imagePath"),
            storage_object_path=graph_item.get("storage_object_path"),
        )
        display_rel_path = _resolve_entity_image_display_rel(
            project_dir,
            "prop",
            prop_id,
            item.get("imagePath"),
            storage_object_path=graph_item.get("storage_object_path"),
        )
        entities.append(
            {
                "id": prop_id,
                "type": "prop",
                "name": graph_item.get("name") or item.get("name") or prop_id,
                "description": graph_item.get("description") or graph_item.get("appearance") or item.get("description") or "",
                "storySummary": _entity_story_summary("prop", graph_item, item),
                "imageUrl": _project_file_url(project_dir, display_rel_path),
                "status": item.get("imageStatus") or graph_item.get("image_status") or ("complete" if _asset_available(project_dir, ready_rel_path, graph_item.get("storage_object_path")) else "pending"),
                "stateVariants": _build_prop_state_variants(project_dir, graph_item),
                "metadata": graph_item,
            }
        )
        seen_ids.add(("prop", prop_id))

    for prop_id, graph_item in graph_props.items():
        if ("prop", prop_id) in seen_ids:
            continue
        ready_rel_path = _resolve_entity_image_rel(
            project_dir,
            "prop",
            prop_id,
            graph_item.get("image_path"),
            storage_object_path=graph_item.get("storage_object_path"),
        )
        display_rel_path = _resolve_entity_image_display_rel(
            project_dir,
            "prop",
            prop_id,
            graph_item.get("image_path"),
            storage_object_path=graph_item.get("storage_object_path"),
        )
        entities.append(
            {
                "id": prop_id,
                "type": "prop",
                "name": graph_item.get("name") or prop_id,
                "description": graph_item.get("description") or graph_item.get("appearance") or "",
                "storySummary": _entity_story_summary("prop", graph_item),
                "imageUrl": _project_file_url(project_dir, display_rel_path),
                "status": graph_item.get("image_status") or ("complete" if _asset_available(project_dir, ready_rel_path, graph_item.get("storage_object_path")) else "pending"),
                "stateVariants": _build_prop_state_variants(project_dir, graph_item),
                "metadata": graph_item,
            }
        )

    return entities
