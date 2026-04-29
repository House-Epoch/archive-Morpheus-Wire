"""Deterministic position block token builders."""

from __future__ import annotations

import re
from typing import Any


def _slug(value: Any, fallback: str = "default") -> str:
    text = str(value or "").strip().lower()
    if not text:
        text = fallback
    text = text.replace("_", "-")
    text = re.sub(r"[^a-z0-9-]+", "-", text)
    text = re.sub(r"-{2,}", "-", text).strip("-")
    return text or fallback


def _cast_tag(cast_id: str) -> str:
    compact = str(cast_id or "").strip()
    if compact.startswith("cast_"):
        compact = compact[len("cast_") :]
    return "cast" + _slug(compact, "unknown")


class CastPositionBlock:
    """Build tokens such as
    ``///castmei_base_variant-base_center-frame_face-right_head-turned-right_looking-at-book``.
    """

    @staticmethod
    def build_token(cast_node: Any, cast_frame_state: Any) -> str:
        cast_id = getattr(cast_frame_state, "cast_id", "") or getattr(cast_node, "cast_id", "")
        active_state = getattr(cast_frame_state, "active_state_tag", "") or "base"
        parts = [
            _cast_tag(cast_id),
            _slug(active_state, "base"),
            f"variant-{_slug(active_state, 'base')}",
            _slug(getattr(cast_frame_state, "screen_position", None), "center-frame"),
            f"face-{_slug(getattr(cast_frame_state, 'facing_direction', None), 'forward')}",
            f"head-turned-{_slug(getattr(cast_frame_state, 'eye_direction', None), 'forward')}",
            f"looking-at-{_slug(getattr(cast_frame_state, 'looking_at', None), 'camera')}",
        ]
        return "///" + "_".join(parts)


class PropPositionBlock:
    """Build tokens such as ``///prop-book_center-frame_to-cast-mei_open-page``."""

    @staticmethod
    def build_token(prop_node: Any, prop_frame_state: Any) -> str:
        prop_name = getattr(prop_node, "name", "") or getattr(prop_frame_state, "prop_id", "")
        condition = getattr(prop_frame_state, "condition", None) or "intact"
        spatial = getattr(prop_frame_state, "spatial_position", None) or "default"
        parts = [
            f"prop-{_slug(prop_name, 'unknown')}",
            _slug(getattr(prop_frame_state, "screen_position", None), "center-frame"),
            f"to-cast-{_slug(getattr(prop_frame_state, 'holder_cast_id', None), 'none')}",
            f"{_slug(condition, 'intact')}-{_slug(spatial, 'default')}",
        ]
        return "///" + "_".join(parts)


class LocationPositionBlock:
    """Build tokens such as
    ``///location-library_East-View_large-bookshelf_populated-with-students``.
    """

    @staticmethod
    def build_token(location_node: Any, location_frame_state: Any, camera_facing: str | None = None) -> str:
        facing = _slug(camera_facing or "front", "front")
        directions = getattr(location_node, "directions", None)
        direction_view = None
        if directions is not None:
            direction_view = getattr(directions, facing.replace("-", "_"), None)
            if direction_view is None and isinstance(directions, dict):
                direction_view = directions.get(facing) or directions.get(facing.replace("-", "_"))
        features = getattr(direction_view, "key_features", None) if direction_view is not None else None
        if isinstance(direction_view, dict):
            features = direction_view.get("key_features")
        first_feature = ""
        if isinstance(features, list) and features:
            first_feature = str(features[0])
        modifiers = getattr(location_frame_state, "condition_modifiers", None) or []
        if not isinstance(modifiers, list):
            modifiers = [str(modifiers)]
        location_name = getattr(location_node, "name", "") or getattr(location_frame_state, "location_id", "")
        parts = [
            f"location-{_slug(location_name, 'unknown')}",
            f"{facing.capitalize()}-View",
            _slug(first_feature, "default"),
            _slug("-".join(str(item) for item in modifiers if str(item).strip()), "default"),
        ]
        return "///" + "_".join(parts)


__all__ = ["CastPositionBlock", "LocationPositionBlock", "PropPositionBlock"]
