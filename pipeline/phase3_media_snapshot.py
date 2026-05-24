"""Preserve entity media fields across Phase 3 graph rebuilds."""

from __future__ import annotations

from typing import Any


def graph_media_snapshot(graph: Any) -> dict[str, Any]:
    def variant_media(variants: Any) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        for tag, variant in (variants or {}).items():
            out[str(tag)] = {
                "image_path": getattr(variant, "image_path", None),
                "media_path": getattr(variant, "media_path", None),
                "storage_object_path": getattr(variant, "storage_object_path", None),
                "storage_bucket": getattr(variant, "storage_bucket", None),
            }
        return out

    def age_variant_media(age_variants: Any) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        for tag, age_variant in (age_variants or {}).items():
            out[str(tag)] = {
                "image_path": getattr(age_variant, "image_path", None),
                "media_path": getattr(age_variant, "media_path", None),
                "states": variant_media(getattr(age_variant, "states", None)),
            }
        return out

    return {
        "cast": {
            cast_id: {
                "composite_path": getattr(node, "composite_path", None),
                "composite_status": getattr(node, "composite_status", None),
                "storage_object_path": getattr(node, "storage_object_path", None),
                "storage_bucket": getattr(node, "storage_bucket", None),
                "state_variants": variant_media(getattr(node, "state_variants", None)),
                "age_variants": age_variant_media(getattr(node, "age_variants", None)),
            }
            for cast_id, node in (getattr(graph, "cast", None) or {}).items()
        },
        "locations": {
            loc_id: {
                "primary_image_path": getattr(node, "primary_image_path", None),
                "image_status": getattr(node, "image_status", None),
                "storage_object_path": getattr(node, "storage_object_path", None),
                "storage_bucket": getattr(node, "storage_bucket", None),
                "media_path": getattr(node, "media_path", None),
            }
            for loc_id, node in {
                **(getattr(graph, "locations", None) or {}),
                **(getattr(graph, "sublocations", None) or {}),
            }.items()
        },
        "props": {
            prop_id: {
                "image_path": getattr(node, "image_path", None),
                "image_status": getattr(node, "image_status", None),
                "storage_object_path": getattr(node, "storage_object_path", None),
                "storage_bucket": getattr(node, "storage_bucket", None),
                "state_variants": variant_media(getattr(node, "state_variants", None)),
            }
            for prop_id, node in (getattr(graph, "props", None) or {}).items()
        },
    }


def apply_graph_media_snapshot(graph: Any, snapshot: dict[str, Any]) -> int:
    if not snapshot:
        return 0
    applied = 0

    def set_if_present(node: Any, field: str, value: Any) -> None:
        nonlocal applied
        if value not in (None, "", [], {}) and hasattr(node, field):
            if getattr(node, field, None) != value:
                setattr(node, field, value)
                applied += 1

    for cast_id, data in (snapshot.get("cast") or {}).items():
        node = (getattr(graph, "cast", None) or {}).get(cast_id)
        if node is None:
            continue
        for field in ("composite_path", "composite_status", "storage_object_path", "storage_bucket"):
            set_if_present(node, field, data.get(field))
        for tag, variant_data in (data.get("state_variants") or {}).items():
            variant = (getattr(node, "state_variants", None) or {}).get(tag)
            if variant is None:
                continue
            for field in ("image_path", "media_path", "storage_object_path", "storage_bucket"):
                set_if_present(variant, field, variant_data.get(field))
        for age_tag, age_data in (data.get("age_variants") or {}).items():
            age_variant = (getattr(node, "age_variants", None) or {}).get(age_tag)
            if age_variant is None:
                continue
            for field in ("image_path", "media_path"):
                set_if_present(age_variant, field, age_data.get(field))
            for state_tag, variant_data in (age_data.get("states") or {}).items():
                variant = (getattr(age_variant, "states", None) or {}).get(state_tag)
                if variant is None:
                    continue
                for field in ("image_path", "media_path", "storage_object_path", "storage_bucket"):
                    set_if_present(variant, field, variant_data.get(field))

    for loc_id, data in (snapshot.get("locations") or {}).items():
        node = (
            (getattr(graph, "locations", None) or {}).get(loc_id)
            or (getattr(graph, "sublocations", None) or {}).get(loc_id)
        )
        if node is None:
            continue
        for field in ("primary_image_path", "image_status", "storage_object_path", "storage_bucket", "media_path"):
            set_if_present(node, field, data.get(field))

    for prop_id, data in (snapshot.get("props") or {}).items():
        node = (getattr(graph, "props", None) or {}).get(prop_id)
        if node is None:
            continue
        for field in ("image_path", "image_status", "storage_object_path", "storage_bucket"):
            set_if_present(node, field, data.get(field))
        for tag, variant_data in (data.get("state_variants") or {}).items():
            variant = (getattr(node, "state_variants", None) or {}).get(tag)
            if variant is None:
                continue
            for field in ("image_path", "media_path", "storage_object_path", "storage_bucket"):
                set_if_present(variant, field, variant_data.get(field))

    return applied
