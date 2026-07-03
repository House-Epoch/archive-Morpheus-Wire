"""Preserve entity media fields across Phase 3 graph rebuilds."""

from __future__ import annotations

import hashlib
import logging
from typing import Any

_LOGGER = logging.getLogger("morpheuswire-pipeline")

# Fields that describe what the entity LOOKS like. When these change between
# the snapshot and the rebuilt graph, the previously generated image no longer
# depicts the entity and must not be re-marked complete.
_VISUAL_SIGNATURE_FIELDS = ("summary", "description", "appearance")


def _entity_visual_signature(node: Any) -> str:
    """Stable hash of the entity's visual description fields."""
    parts: list[str] = []
    for field in _VISUAL_SIGNATURE_FIELDS:
        parts.append(str(getattr(node, field, "") or "").strip())
    identity = getattr(node, "identity", None)
    if identity is not None and hasattr(identity, "model_dump_json"):
        try:
            parts.append(identity.model_dump_json())
        except Exception:  # noqa: bare-except-ok
            pass
    return hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()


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

    def location_media(node: Any) -> dict[str, Any]:
        return {
            "primary_image_path": getattr(node, "primary_image_path", None),
            "image_status": getattr(node, "image_status", None),
            "storage_object_path": getattr(node, "storage_object_path", None),
            "storage_bucket": getattr(node, "storage_bucket", None),
            "media_path": getattr(node, "media_path", None),
            "visual_signature": _entity_visual_signature(node),
        }

    return {
        "cast": {
            cast_id: {
                "composite_path": getattr(node, "composite_path", None),
                "composite_status": getattr(node, "composite_status", None),
                "storage_object_path": getattr(node, "storage_object_path", None),
                "storage_bucket": getattr(node, "storage_bucket", None),
                "state_variants": variant_media(getattr(node, "state_variants", None)),
                "age_variants": age_variant_media(getattr(node, "age_variants", None)),
                "visual_signature": _entity_visual_signature(node),
            }
            for cast_id, node in (getattr(graph, "cast", None) or {}).items()
        },
        # Locations and sublocations are SEPARATE namespaces: a sublocation
        # sharing an id with a root location must not silently overwrite it.
        "locations": {
            loc_id: location_media(node)
            for loc_id, node in (getattr(graph, "locations", None) or {}).items()
        },
        "sublocations": {
            loc_id: location_media(node)
            for loc_id, node in (getattr(graph, "sublocations", None) or {}).items()
        },
        "props": {
            prop_id: {
                "image_path": getattr(node, "image_path", None),
                "image_status": getattr(node, "image_status", None),
                "storage_object_path": getattr(node, "storage_object_path", None),
                "storage_bucket": getattr(node, "storage_bucket", None),
                "state_variants": variant_media(getattr(node, "state_variants", None)),
                "visual_signature": _entity_visual_signature(node),
            }
            for prop_id, node in (getattr(graph, "props", None) or {}).items()
        },
    }


def _snapshot_entry_is_stale(kind: str, entity_id: str, node: Any, data: dict[str, Any]) -> bool:
    """True when the entity's visual description changed since the snapshot.

    Old-format snapshots (no ``visual_signature``) are applied as before.
    Stale entries are skipped so the old image is NOT re-marked complete —
    the entity regenerates against its new description instead.
    """
    recorded = str(data.get("visual_signature") or "")
    if not recorded:
        return False
    current = _entity_visual_signature(node)
    if recorded == current:
        return False
    _LOGGER.warning(
        "media_snapshot_stale_visual_description kind=%s id=%s", kind, entity_id,
        extra={
            "event": "media_snapshot_stale_visual_description",
            "fields": {
                "kind": kind,
                "entity_id": entity_id,
                "detail": (
                    "visual description changed since the media snapshot; "
                    "leaving prior media unapplied so the image regenerates"
                ),
            },
        },
    )
    return True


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
        if _snapshot_entry_is_stale("cast", cast_id, node, data):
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

    location_fields = (
        "primary_image_path",
        "image_status",
        "storage_object_path",
        "storage_bucket",
        "media_path",
    )

    for loc_id, data in (snapshot.get("locations") or {}).items():
        # New-format snapshots keep root locations here; OLD snapshots merged
        # sublocations into this map too, so fall back tolerantly when the id
        # only exists as a sublocation in the rebuilt graph.
        node = (getattr(graph, "locations", None) or {}).get(loc_id)
        kind = "location"
        if node is None:
            node = (getattr(graph, "sublocations", None) or {}).get(loc_id)
            kind = "sublocation"
        if node is None:
            continue
        if _snapshot_entry_is_stale(kind, loc_id, node, data):
            continue
        for field in location_fields:
            set_if_present(node, field, data.get(field))

    for loc_id, data in (snapshot.get("sublocations") or {}).items():
        node = (getattr(graph, "sublocations", None) or {}).get(loc_id)
        if node is None:
            continue
        if _snapshot_entry_is_stale("sublocation", loc_id, node, data):
            continue
        for field in location_fields:
            set_if_present(node, field, data.get(field))

    for prop_id, data in (snapshot.get("props") or {}).items():
        node = (getattr(graph, "props", None) or {}).get(prop_id)
        if node is None:
            continue
        if _snapshot_entry_is_stale("prop", prop_id, node, data):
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
