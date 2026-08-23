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


def _production_location_grid(
    project_dir: Path,
    location_id: str,
    production: dict[str, Any] | None = None,
) -> tuple[list[str], dict[str, dict[str, Any]]]:
    """Grid sheet + view crops stamped on the production-state loc row."""
    try:
        from pipeline.storyatom.production_state import get_artifact, load_production_state

        state = (
            production
            if isinstance(production, dict)
            else load_production_state(project_dir)
        )
        row = get_artifact(state, location_id)
    except Exception:
        return [], {}
    grids: list[str] = []
    for item in row.get("grid_artifact_ids") or []:
        rel = str(item or "").replace("\\", "/").lstrip("./")
        if rel and rel not in grids:
            grids.append(rel)
    variants: dict[str, dict[str, Any]] = {}
    declared = row.get("direction_variants")
    if isinstance(declared, dict):
        for key, value in declared.items():
            cell = str(key or "").strip()
            if cell and isinstance(value, dict):
                variants[cell] = dict(value)
    for view in row.get("camera_views") or []:
        if not isinstance(view, dict):
            continue
        cell = str(view.get("view_id") or "").strip()
        rel = str(view.get("asset_path") or "").replace("\\", "/").lstrip("./")
        if cell.startswith(("rad_", "orb_")) and rel:
            variants.setdefault(cell, {"media_path": rel})
    objects = row.get("storage_objects") if isinstance(row.get("storage_objects"), dict) else {}
    prefix = f"{location_id}_"
    for rel in objects:
        cleaned = str(rel or "").replace("\\", "/").lstrip("./")
        if not cleaned:
            continue
        if _is_photo_grid_rel(cleaned) and cleaned not in grids:
            grids.append(cleaned)
        stem = Path(cleaned).stem
        if not stem.startswith(prefix):
            continue
        key = stem[len(prefix) :]
        if key.startswith(("rad_", "orb_")):
            variants.setdefault(key, {"media_path": cleaned})
    for key, value in _package_variant_cells(state, location_id).items():
        variants.setdefault(key, value)
    return grids, variants


def _package_variant_cells(
    state: dict[str, Any],
    location_id: str,
) -> dict[str, dict[str, Any]]:
    """Degree cells stamped on their own rows rather than the location's.

    The package lane gives every view its own artifact row
    (``pkg_loc_x_rad_000``) and aliases it under the bare ``rad_000``, which
    collides across locations. The location's own row carries just the base
    plate and the contact sheet, so reading only that row found no cells, and
    the Studio grid fell back to compass keys -- probing
    ``locations/variants/{id}_north.png``, a name nothing ever writes. Live
    projects rendered all six views and still showed six "pending" tiles.
    """
    artifacts = state.get("artifacts") if isinstance(state.get("artifacts"), dict) else {}
    found: dict[str, dict[str, Any]] = {}
    prefix = f"{location_id}_"
    for row in artifacts.values():
        if not isinstance(row, dict):
            continue
        objects = row.get("storage_objects")
        if not isinstance(objects, dict):
            continue
        for rel in objects:
            cleaned = str(rel or "").replace("\\", "/").lstrip("./")
            parent, _, name = cleaned.rpartition("/")
            # Scoped by the full filename prefix, never by the bare alias key,
            # because two locations both stamp an ``orb_000``.
            if parent != "locations/variants" or not name.startswith(prefix):
                continue
            key = Path(name).stem[len(prefix) :]
            if key.startswith(("rad_", "orb_")):
                found.setdefault(key, {"media_path": cleaned})
    return found


def _state_variant_image_path(raw: dict[str, Any]) -> str | None:
    """Resolve a state-variant image path for Studio cards.

    Legacy state_variants use media_path/image_path. Graph-v5 stores the same
    bytes on reference_artifact_ids after reference_build (and may unlink the
    local file after cloud sync). Prefer explicit media keys, then artifacts.
    """
    for key in ("media_path", "image_path"):
        value = str(raw.get(key) or "").strip()
        if value:
            return value
    for artifact in raw.get("reference_artifact_ids") or []:
        value = str(artifact or "").strip()
        if value:
            return value
    return None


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
        # Prefer authored story fields, then SA station, then description.
        # Role + personality compose the classic ensemble cast blurb when no
        # station/story_summary is present (Studio entity cards).
        return _sentence_limited_summary(
            graph_item.get("arc_summary"),
            graph_item.get("role"),
            graph_item.get("personality"),
            graph_item.get("station"),
            graph_item.get("description"),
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
        variant_image_path = _state_variant_image_path(raw)
        variant_base_available = bool((base_path or base_composite_path or "").strip())
        if variant_image_path:
            status = "ready"
        elif not variant_base_available:
            status = "skipped"
        else:
            status = "pending"
        is_age_variant = age_tag not in {"", "default"}
        row_tag = f"{age_tag}:{tag_clean}" if is_age_variant else tag_clean
        human_state = str(raw.get("label") or raw.get("name") or "").strip() or tag_clean.replace("_", " ")
        pretty_age = age_tag.replace("_", " ")
        display_suffix = f"{pretty_age} / {human_state}" if is_age_variant else human_state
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
                "storySummary": str(raw.get("summary") or raw.get("description") or human_state).strip(),
                "imageUrl": image_url,
                "status": status,
                "triggerFrame": raw.get("trigger_frame") or None,
                "metadata": {
                    "parent_cast_id": cast_id,
                    "parent_name": base_name,
                    "age_tag": age_tag,
                    "state_tag": tag_clean,
                    "state_label": human_state,
                    "derived_from": raw.get("derived_from") or "base",
                    "media_path": variant_image_path,
                    "image_path": variant_image_path,
                    "storage_object_path": raw.get("storage_object_path") or variant_image_path,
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
        variant_image_path = _state_variant_image_path(raw)
        variant_base_available = bool((base_path or base_composite_path or "").strip())
        if variant_image_path:
            status = "ready"
        elif not variant_base_available:
            status = "skipped"
        else:
            status = "pending"
        is_age_variant = age_tag not in {"", "default"}
        row_tag = f"{age_tag}:{tag_clean}" if is_age_variant else tag_clean
        human_state = str(raw.get("label") or raw.get("name") or "").strip() or None
        variants.append(
            {
                "tag": row_tag,
                "ageTag": age_tag,
                "stateTag": tag_clean,
                "summary": (
                    str(raw.get("summary") or "").strip()
                    or human_state
                    or None
                ),
                "description": (
                    str(raw.get("description") or "").strip()
                    or human_state
                    or None
                ),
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


def _discover_location_cell_variants(
    project_dir: Path,
    location_id: str,
    declared: dict[str, Any] | None = None,
    declared_grid_artifacts: list[str] | None = None,
) -> dict[str, dict[str, Any]]:
    """Merge graph-declared cell paths with on-disk cut cells.

    Ensemble location grids write ``locations/variants/{id}_{cell}.png``.
    Graph-v5 projection only recovers a cell key when the filename still looks
    like ``{id}_{cell}``; full-grid stamps (``{id}_grid.png``) leave the map
    empty. Scanning the variants dir restores the 3D/grid tab after hydrate.
    """
    merged: dict[str, dict[str, Any]] = {}
    if isinstance(declared, dict):
        for key, raw in declared.items():
            if not isinstance(raw, dict):
                continue
            cell_key = str(key or "").strip()
            if not cell_key or cell_key in {"grid", "primary", "ref"}:
                continue
            media = str(raw.get("media_path") or raw.get("image_path") or "").strip()
            if media:
                merged[cell_key] = {"media_path": media}

    # When the direct graph declares the current grid artifacts, it is the
    # source of truth. In particular, an empty list means an old root grid
    # must not reappear merely because stale PNGs remain on disk.
    declared_grid_paths = {
        str(value or "").replace("\\", "/").lstrip("./")
        for value in (declared_grid_artifacts or [])
        if str(value or "").strip()
    } if declared_grid_artifacts is not None else None
    declared_has_grid = bool(
        declared_grid_paths
        and any(_is_photo_grid_rel(value) for value in declared_grid_paths)
    )
    # Empty grid_artifact_ids means "no dual exterior/interior authoring" for
    # roots — not "ignore every on-disk tour". Recover cells when a single
    # tour composite or provenance sidecar is present (stamp-loss / mid-job).
    if declared_grid_paths is not None and not declared_has_grid:
        tour_evidence = (
            (project_dir / f"locations/{location_id}_grid.png").is_file()
            or (project_dir / f"locations/{location_id}_grid.jpg").is_file()
            or (project_dir / f"locations/{location_id}_grid.jpeg").is_file()
            or (project_dir / f"locations/{location_id}_grid.webp").is_file()
            or (project_dir / location_grid_provenance_path(location_id)).is_file()
            or (project_dir / "locations" / "variants" / f"{location_id}.grid.json").is_file()
        )
        if not tour_evidence:
            return merged

    # Canonical: locations/variants/. Legacy bug path: project/variants/ when
    # the ensemble grid lived at locations/{id}_grid.png and the tagger walked
    # parent.parent incorrectly.
    scan_roots = [
        (project_dir / "locations" / "variants", "locations/variants"),
        (project_dir / "variants", "variants"),
    ]
    prefix = f"{location_id}_"
    for directory, rel_prefix in scan_roots:
        if not directory.is_dir() or not location_id:
            continue
        for path in directory.iterdir():
            if not path.is_file():
                continue
            if path.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}:
                continue
            stem = path.stem
            if not stem.startswith(prefix):
                continue
            cell_key = stem[len(prefix) :].strip()
            if not cell_key or cell_key in {"grid", "primary", "ref"}:
                continue
            rel = f"{rel_prefix}/{path.name}"
            # Prefer the canonical locations/variants path when both exist.
            if rel_prefix == "locations/variants":
                merged[cell_key] = {"media_path": rel}
            else:
                merged.setdefault(cell_key, {"media_path": rel})
    return merged


def _resolve_location_primary_rel(
    project_dir: Path,
    location_id: str,
    *,
    primary_rel_path: str = "",
    primary_storage_path: str = "",
) -> str:
    """Pick the best project-relative primary/base plate path for status/legacy."""
    candidates = [
        str(primary_rel_path or "").strip(),
        str(primary_storage_path or "").strip(),
        f"locations/primary/{location_id}.png",
        f"locations/{location_id}_grid.png",
        f"locations/{location_id}_grid.jpg",
    ]
    for rel in candidates:
        if not rel:
            continue
        if (project_dir / rel).is_file():
            return rel
    # Fall back to declared storage path, then canonical primary.
    for rel in candidates:
        if rel:
            return rel
    return f"locations/primary/{location_id}.png"


def _location_spatial_previs_enabled() -> bool:
    """Whether the runtime is configured to emit optional spatial build-ups."""
    try:
        from pipeline.handlers.location_grid import location_previs_enabled
        from pipeline.spatial.preferred_path import preferred_spatial_enabled

        return bool(preferred_spatial_enabled() and location_previs_enabled())
    except Exception:
        return False


def _is_photo_grid_rel(rel: str) -> bool:
    name = Path(str(rel or "").replace("\\", "/")).name.lower()
    if not name or "rough_location_" in name:
        return False
    return name.endswith("_grid.png") or name.endswith("_grid.jpg") or name.endswith("_grid.jpeg") or name.endswith("_grid.webp")


def _photo_grid_kind(rel: str) -> str | None:
    """Classify a photo-grid path as exterior / interior when the name is explicit."""
    name = Path(str(rel or "").replace("\\", "/")).name.lower()
    if not _is_photo_grid_rel(name):
        return None
    if "_exterior_grid" in name or name.endswith("_exterior_grid.png"):
        return "exterior"
    if "_interior_grid" in name or name.endswith("_interior_grid.png"):
        return "interior"
    return None


def _resolve_location_photo_grids(
    project_dir: Path,
    location_id: str,
    *,
    primary_rel_path: str = "",
    primary_storage_path: str = "",
    provenance: dict[str, Any] | None = None,
    declared_grid_artifacts: list[str] | None = None,
) -> dict[str, dict[str, Any]]:
    """Resolve exterior + interior photographic tour grids.

    Plan path: base plate + dual nano grids (exterior, interior). Legacy single
    ``locations/{id}_grid.png`` maps to the interior slot (shot-spectrum default).
    """
    exterior_rel = f"locations/{location_id}_exterior_grid.png"
    interior_rel = f"locations/{location_id}_interior_grid.png"
    legacy_rel = f"locations/{location_id}_grid.png"
    declared = [
        str(primary_rel_path or "").strip(),
        str(primary_storage_path or "").strip(),
        str((provenance or {}).get("grid_primary") or "").strip(),
    ]
    # Normalize bare filenames from provenance into locations/ paths.
    normalized_declared: list[str] = []
    for value in declared:
        if not value:
            continue
        cleaned = value.replace("\\", "/").lstrip("./")
        if "/" not in cleaned and _is_photo_grid_rel(cleaned):
            cleaned = f"locations/{cleaned}"
        if cleaned not in normalized_declared:
            normalized_declared.append(cleaned)

    declared_grid_paths = [
        str(value or "").replace("\\", "/").lstrip("./")
        for value in (declared_grid_artifacts or [])
        if str(value or "").strip()
    ] if declared_grid_artifacts is not None else None
    # Empty declared list: do not invent dual exterior/interior availability
    # from leftover dual-role PNGs (see test_graph_empty_location_grid_*), but
    # still recover the single tour composite ``locations/{id}_grid.*``.
    empty_declared = declared_grid_paths is not None and len(declared_grid_paths) == 0
    if declared_grid_paths is None:
        exterior_candidates = [exterior_rel]
        interior_candidates = [interior_rel]
        legacy_candidates = [legacy_rel, f"locations/{location_id}_grid.jpg"]
    elif empty_declared:
        exterior_candidates = []
        interior_candidates = [legacy_rel, f"locations/{location_id}_grid.jpg"]
        legacy_candidates = [legacy_rel, f"locations/{location_id}_grid.jpg"]
    else:
        exterior_candidates = [
            value for value in declared_grid_paths if _photo_grid_kind(value) == "exterior"
        ] or [exterior_rel]
        interior_candidates = [
            value for value in declared_grid_paths if _photo_grid_kind(value) == "interior"
        ] or [interior_rel]
        legacy_candidates = [
            value
            for value in declared_grid_paths
            if _is_photo_grid_rel(value) and _photo_grid_kind(value) is None
        ] or [legacy_rel, f"locations/{location_id}_grid.jpg"]
    declared_set = set(normalized_declared) | set(declared_grid_paths or [])

    for rel in normalized_declared:
        kind = _photo_grid_kind(rel)
        if kind == "exterior" and rel not in exterior_candidates:
            exterior_candidates.insert(0, rel)
        elif kind == "interior" and rel not in interior_candidates:
            interior_candidates.insert(0, rel)
        elif _is_photo_grid_rel(rel) and rel not in legacy_candidates:
            legacy_candidates.insert(0, rel)

    def _pick(candidates: list[str]) -> tuple[str, bool]:
        """Mark available only for local files or *declared* cloud paths.

        Canonical empty slots (e.g. exterior when only a legacy single grid
        exists) must stay pending — never treat a default relative path as a
        storage object just because the string is non-empty.

        When the graph declares an empty grid list, local dual-role files are
        ignored unless they appear in the candidate list (legacy single tour).
        """
        for rel in candidates:
            if not rel:
                continue
            local = (project_dir / rel).is_file()
            if local and (
                declared_grid_paths is None
                or empty_declared
                or rel in declared_set
            ):
                return rel, True
            if rel in declared_set:
                # Declared in graph/provenance → cloud-first ready even if the
                # local bytes were unlinked after sync.
                return rel, True
        return (candidates[0] if candidates else ""), False

    exterior_path, exterior_ok = _pick(exterior_candidates)
    interior_path, interior_ok = _pick(interior_candidates)
    legacy_path, legacy_ok = _pick(legacy_candidates)

    # Legacy single composite → interior slot (default spectrum is interior tour).
    if not exterior_ok and not interior_ok and legacy_ok:
        interior_path, interior_ok = legacy_path, True
    elif not interior_ok and legacy_ok and not _photo_grid_kind(legacy_path):
        interior_path, interior_ok = legacy_path, True

    if not exterior_path:
        exterior_path = exterior_rel
    if not interior_path:
        interior_path = interior_rel

    return {
        "exterior": {
            "kind": "exterior",
            "label": "Exterior",
            "relPath": exterior_path,
            "imageUrl": _project_file_url(project_dir, exterior_path),
            "available": exterior_ok,
        },
        "interior": {
            "kind": "interior",
            "label": "Interior",
            "relPath": interior_path,
            "imageUrl": _project_file_url(project_dir, interior_path),
            "available": interior_ok,
        },
    }


def _resolve_location_buildup_rel(
    project_dir: Path,
    location_id: str,
    *,
    untagged_hints: list[str] | None = None,
) -> tuple[str, bool]:
    """Resolve the solid-lit Media3D / rough grid build-up card.

    Only mark available when the rough file exists locally or an *explicit*
    untagged path points at a real rough/build-up asset — never vouch with the
    photographic primary (that made build-up cards "ready" with broken URLs).
    """
    rough_rel = f"locations/rough_location_{location_id}_grid.png"
    candidates: list[str] = [rough_rel]
    for hint in untagged_hints or []:
        value = str(hint or "").strip()
        if not value:
            continue
        # Full photographic grid is not a 3D build-up.
        if value.endswith("_grid.png") and "rough_location_" not in value:
            continue
        if value not in candidates:
            candidates.append(value)

    for rel in candidates:
        if (project_dir / rel).is_file():
            return rel, True
    # No local rough — keep the canonical rough path as the pending target.
    return rough_rel, False


def _build_location_grid_artifact(
    project_dir: Path,
    location_id: str,
    *,
    primary_rel_path: str = "",
    primary_storage_path: str = "",
    direction_variants: dict[str, Any] | None = None,
    untagged_asset_hints: list[str] | None = None,
    declared_grid_artifacts: list[str] | None = None,
) -> dict[str, Any]:
    """Project persisted grid artifacts into the versioned Studio contract."""

    variants = _discover_location_cell_variants(
        project_dir,
        location_id,
        direction_variants if isinstance(direction_variants, dict) else {},
        declared_grid_artifacts=declared_grid_artifacts,
    )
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
    primary_rel = _resolve_location_primary_rel(
        project_dir,
        location_id,
        primary_rel_path=primary_rel_path,
        primary_storage_path=primary_storage_path,
    )
    primary_available = _asset_available(
        project_dir,
        primary_rel,
        primary_storage_path or primary_rel or None,
    )
    photo_grids = _resolve_location_photo_grids(
        project_dir,
        location_id,
        primary_rel_path=primary_rel_path,
        primary_storage_path=primary_storage_path,
        provenance=provenance,
        declared_grid_artifacts=declared_grid_artifacts,
    )
    # Prefer an available photo-grid composite for the legacy primary slot when
    # the declared primary is only the base plate (locations/primary/...).
    for slot in ("interior", "exterior"):
        grid = photo_grids.get(slot) or {}
        if grid.get("available") and grid.get("relPath"):
            if not primary_available or not _is_photo_grid_rel(primary_rel):
                primary_rel = str(grid["relPath"])
                primary_available = True
            break

    cells: list[dict[str, Any]] = []
    degree_keys = [
        str(key)
        for key in variants
        if str(key).startswith(("rad_", "orb_"))
    ]
    if degree_keys:
        from pipeline.storyatom.location_degree_views import (
            DEGREE_BEARINGS,
            degree_view_specs,
            normalize_bearing,
        )

        ordered = []
        for prefix in ("rad_", "orb_"):
            family = [key for key in degree_keys if key.startswith(prefix)]
            if not family:
                continue
            family.sort(
                key=lambda key: (
                    DEGREE_BEARINGS.index(normalize_bearing(key))
                    if normalize_bearing(key) in DEGREE_BEARINGS
                    else 99
                )
            )
            ordered = [(key, "") for key in family]
            break
        specs = degree_view_specs(ordered) or location_view_specs(mode)
    else:
        specs = location_view_specs(mode)
    for spec in specs:
        record = variants.get(spec.key) if isinstance(variants.get(spec.key), dict) else {}
        persisted_rel = str(
            (record or {}).get("media_path")
            or (record or {}).get("image_path")
            or ""
        ).strip()
        rel = persisted_rel or location_variant_path(location_id, spec.key)
        available = bool(
            _asset_available(project_dir, rel, persisted_rel or None)
            or (persisted_rel and (project_dir / persisted_rel).is_file())
            or spec.key in persisted_cells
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

    rough_rel, rough_available = _resolve_location_buildup_rel(
        project_dir,
        location_id,
        untagged_hints=untagged_asset_hints,
    )
    spatial_previs_enabled = _location_spatial_previs_enabled()
    any_grid_available = any(bool((photo_grids.get(k) or {}).get("available")) for k in ("exterior", "interior"))
    ready_count = sum(1 for cell in cells if cell["available"])
    if cells and ready_count == len(cells) and (primary_available or any_grid_available):
        status = "ready"
    elif primary_available or ready_count or rough_available or any_grid_available:
        # Partial grid coverage is expected until every orbital view lands.
        # "degraded" read as a failure to operators and clients.
        status = "partial"
    else:
        status = "pending"

    return {
        "contractVersion": LOCATION_GRID_CONTRACT_VERSION,
        "mode": mode,
        "status": status,
        "columns": columns,
        "rows": rows,
        "spatialPrevisEnabled": spatial_previs_enabled,
        "primary": {
            "relPath": primary_rel,
            "imageUrl": _project_file_url(project_dir, primary_rel),
            "available": primary_available,
        },
        "grids": {
            "exterior": photo_grids["exterior"],
            "interior": photo_grids["interior"],
        },
        "buildUp": {
            "kind": "media3d_solid_lit",
            "relPath": rough_rel,
            "imageUrl": _project_file_url(project_dir, rough_rel) if rough_available else _project_file_url(project_dir, rough_rel),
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


def _merged_location_grid_inputs(
    project_dir: Path,
    location_id: str,
    graph_item: dict[str, Any],
) -> tuple[dict[str, Any], list[str] | None]:
    """Prefer graph pointers, then production-state grid + rad_/orb_ crops."""
    prod_grids, prod_variants = _production_location_grid(project_dir, location_id)
    graph_variants = (
        graph_item.get("direction_variants")
        if isinstance(graph_item.get("direction_variants"), dict)
        else {}
    )
    variants = {**prod_variants, **graph_variants}
    spatial = graph_item.get("spatial") if isinstance(graph_item.get("spatial"), dict) else None
    if spatial is None:
        graph_grids = None
    else:
        graph_grids = [
            str(item).replace("\\", "/").lstrip("./")
            for item in spatial.get("grid_artifact_ids") or []
            if str(item or "").strip()
        ]
    if graph_grids:
        declared = list(dict.fromkeys([*graph_grids, *prod_grids]))
    elif prod_grids:
        declared = list(prod_grids)
    else:
        declared = graph_grids
    return variants, declared


def _location_grid_entity_fields(
    project_dir: Path,
    location_id: str,
    *,
    primary_rel_path: str = "",
    primary_storage_path: str = "",
    direction_variants: dict[str, Any] | None = None,
    untagged_asset_hints: list[str] | None = None,
    declared_grid_artifacts: list[str] | None = None,
) -> dict[str, Any]:
    artifact = _build_location_grid_artifact(
        project_dir,
        location_id,
        primary_rel_path=primary_rel_path,
        primary_storage_path=primary_storage_path,
        direction_variants=direction_variants,
        untagged_asset_hints=untagged_asset_hints,
        declared_grid_artifacts=declared_grid_artifacts,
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
        variant_image_path = _state_variant_image_path(raw)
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


def _build_entities(
    project_dir: Path,
    manifest: dict[str, Any],
    entity_surface: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    # Story Atom owns authored identity; production_state owns rendered media.
    # Keep the Studio entity contract unchanged while removing graph-v5 from
    # the read path. Non-Story-Atom legacy projects continue below.
    from pipeline.storyatom.production_state import load_production_state
    from web.workspace_entity_sockets import entities_from_sockets
    from web.workspace_sockets import surface_for_project

    sockets = (
        entity_surface
        if isinstance(entity_surface, dict)
        else surface_for_project(project_dir, "entities")
    )
    if sockets.get("ready"):
        return entities_from_sockets(
            sockets,
            project_dir=project_dir,
            production=load_production_state(project_dir),
        )

    graph = _load_graph_data(project_dir)
    entities: list[dict[str, Any]] = []

    graph_cast = _graph_registry(graph, "cast")
    graph_ages = _graph_registry(graph, "ages")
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
        cast_role = str(
            graph_item.get("role")
            or (graph_item.get("genotype") or {}).get("role")
            or item.get("role")
            or ""
        ).strip()
        cast_station = str(
            graph_item.get("station")
            or (graph_item.get("genotype") or {}).get("station")
            or graph_item.get("description")
            or item.get("description")
            or ""
        ).strip()
        cast_tier = str(graph_item.get("tier") or "key").strip().lower() or "key"
        if cast_tier not in {"key", "extra", "crowd"}:
            cast_tier = "key"
        entities.append(
            {
                "id": cast_id,
                "type": "cast",
                "name": cast_display_name,
                "role": cast_role,
                "station": cast_station,
                "tier": cast_tier,
                "description": cast_station,
                # Prefer explicit story_summary over station/description so
                # Studio shows the authored blurb, not the identity station.
                "storySummary": (
                    str(graph_item.get("story_summary") or "").strip()
                    or cast_station
                    or _entity_story_summary("cast", graph_item, item)
                ),
                "imageUrl": _project_file_url(project_dir, display_rel_path),
                "status": item.get("compositeStatus") or graph_item.get("composite_status") or ("complete" if _asset_available(project_dir, ready_rel_path, graph_item.get("storage_object_path")) else "pending"),
                "stateVariants": (
                    []
                    if cast_tier == "crowd"
                    else _build_cast_state_variants(project_dir, cast_id, graph_item)
                ),
                "metadata": {
                    **graph_item,
                    "role": cast_role,
                    "station": cast_station,
                    "tier": cast_tier,
                },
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
        cast_role = str(
            graph_item.get("role")
            or (graph_item.get("genotype") or {}).get("role")
            or ""
        ).strip()
        cast_station = str(
            graph_item.get("station")
            or (graph_item.get("genotype") or {}).get("station")
            or graph_item.get("description")
            or ""
        ).strip()
        cast_tier = str(graph_item.get("tier") or "key").strip().lower() or "key"
        if cast_tier not in {"key", "extra", "crowd"}:
            cast_tier = "key"
        entities.append(
            {
                "id": cast_id,
                "type": "cast",
                "name": cast_display_name,
                "role": cast_role,
                "station": cast_station,
                "tier": cast_tier,
                "description": cast_station,
                "storySummary": (
                    str(graph_item.get("story_summary") or "").strip()
                    or cast_station
                    or _entity_story_summary("cast", graph_item)
                ),
                "imageUrl": _project_file_url(project_dir, display_rel_path),
                "status": graph_item.get("composite_status") or ("complete" if _asset_available(project_dir, ready_rel_path, graph_item.get("storage_object_path")) else "pending"),
                "stateVariants": (
                    []
                    if cast_tier == "crowd"
                    else _build_cast_state_variants(project_dir, cast_id, graph_item)
                ),
                "metadata": {
                    **graph_item,
                    "role": cast_role,
                    "station": cast_station,
                    "tier": cast_tier,
                },
            }
        )
        entities.extend(
            _build_cast_variant_entities(
                project_dir, cast_id, cast_display_name, graph_item
            )
        )
        seen_ids.add(("cast", cast_id))

    # First-class cast ages (edged from cast; states hang on age).
    for age_id, age_item in graph_ages.items():
        if ("cast_age", age_id) in seen_ids:
            continue
        parent_cast = str(age_item.get("cast_id") or age_item.get("parent_cast_id") or "")
        parent_name = (
            age_item.get("parent_name")
            or (graph_cast.get(parent_cast) or {}).get("display_name")
            or (graph_cast.get(parent_cast) or {}).get("name")
            or parent_cast
        )
        label = str(age_item.get("label") or age_item.get("source_age_id") or age_id)
        years = str(age_item.get("years") or "").strip()
        display = str(age_item.get("display_name") or age_item.get("name") or "")
        if not display:
            display = f"{parent_name} · {label}" + (f" ({years})" if years else "")
        media = str(
            age_item.get("media_path")
            or age_item.get("image_path")
            or age_item.get("storage_object_path")
            or ""
        ).strip()
        entities.append(
            {
                "id": age_id,
                "type": "cast_age",
                "parentId": parent_cast,
                "name": display,
                "description": age_item.get("description") or "",
                "storySummary": f"Age of {parent_name}: {label}"
                + (f", {years}" if years else ""),
                "imageUrl": _project_file_url(project_dir, media) if media else None,
                "status": "complete" if media and _asset_available(project_dir, media, media) else "pending",
                "stateVariants": _build_cast_state_variants(
                    project_dir,
                    parent_cast or age_id,
                    {
                        "state_variants": age_item.get("state_variants") or {},
                        "composite_path": media,
                        "storage_object_path": media,
                    },
                ),
                "metadata": {
                    **age_item,
                    "parent_cast_id": parent_cast,
                    "source_age_id": age_item.get("source_age_id") or "",
                    "species": (graph_cast.get(parent_cast) or {}).get("species") or "",
                },
            }
        )
        seen_ids.add(("cast_age", age_id))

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
        untagged_hints = [
            str(view.get("untagged_asset_path") or "").strip()
            for view in (graph_item.get("camera_views") or [])
            if isinstance(view, dict)
        ]
        merged_variants, merged_grids = _merged_location_grid_inputs(
            project_dir, location_id, graph_item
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
                    primary_rel_path=ready_rel_path or str(graph_item.get("primary_image_path") or graph_item.get("storage_object_path") or ""),
                    primary_storage_path=str(graph_item.get("storage_object_path") or graph_item.get("primary_image_path") or ""),
                    direction_variants=merged_variants,
                    untagged_asset_hints=untagged_hints,
                    declared_grid_artifacts=merged_grids,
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
        untagged_hints = [
            str(view.get("untagged_asset_path") or "").strip()
            for view in (graph_item.get("camera_views") or [])
            if isinstance(view, dict)
        ]
        merged_variants, merged_grids = _merged_location_grid_inputs(
            project_dir, location_id, graph_item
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
                    primary_rel_path=ready_rel_path or str(graph_item.get("primary_image_path") or graph_item.get("storage_object_path") or ""),
                    primary_storage_path=str(graph_item.get("storage_object_path") or graph_item.get("primary_image_path") or ""),
                    direction_variants=merged_variants,
                    untagged_asset_hints=untagged_hints,
                    declared_grid_artifacts=merged_grids,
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
        merged_variants, merged_grids = _merged_location_grid_inputs(
            project_dir, sublocation_id, graph_item
        )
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
                    primary_rel_path=ready_rel_path or str(graph_item.get("primary_image_path") or graph_item.get("storage_object_path") or ""),
                    primary_storage_path=str(graph_item.get("storage_object_path") or graph_item.get("primary_image_path") or ""),
                    direction_variants=merged_variants,
                    untagged_asset_hints=[
                        str(view.get("untagged_asset_path") or "").strip()
                        for view in (graph_item.get("camera_views") or [])
                        if isinstance(view, dict)
                    ],
                    declared_grid_artifacts=merged_grids,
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
