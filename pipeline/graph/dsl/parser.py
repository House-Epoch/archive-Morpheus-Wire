"""DSL parser — reads the four-prefix Morpheus DSL into structured dicts.

The parser is deterministic and uses no LLM.  It reads lines of DSL text
produced by any agent and yields a list of top-level entity dicts, each
containing nested second-level and third-level children plus leaf fields.

Hierarchy:
    /// → top-level entity  (dict with ``_tag``, ``_fields``, ``_children``)
    //: → second-level child of nearest ///
    /:: → third-level child of nearest //:
    /:  → leaf field attached to whichever container is open

The scope rule from §3.2 is enforced: a new container at any level closes
its own level and every deeper level.
"""

from __future__ import annotations

import re
from typing import Any


_RE_TOP = re.compile(r"^///\s*(.+)$")
_RE_L2 = re.compile(r"^//:\s*(.+)$")
_RE_L3 = re.compile(r"^/::\s*(.+)$")
_RE_BARE_L3 = re.compile(r"^::\s*(.+)$")
_RE_FIELD = re.compile(r"^/:\s*(.+)$")


_KNOWN_FIELD_NAMES = {
    "active_age",
    "active_state",
    "additional_hints",
    "advancement",
    "age",
    "anatomy",
    "appearance",
    "aspect_ratio",
    "act_id",
    "act_ids",
    "beat_intent_for_frames",
    "beat_id",
    "body_facing",
    "bottom",
    "build",
    "camera_intent",
    "capabilities",
    "cast_id",
    "cast_facing_end",
    "cast_facing_start",
    "cast_positions_summary",
    "cast_state_id",
    "chapter_id",
    "chapter_ids",
    "condition",
    "delta_summary",
    "description",
    "dialogue",
    "dialogue_cast_id",
    "dialogue_orientation",
    "distance",
    "east_view",
    "era",
    "event",
    "eye_color",
    "facing",
    "film_stock",
    "final_facing",
    "final_facing_end",
    "final_facing_start",
    "final_states_summary",
    "final_sub_location",
    "fixed_or_movable",
    "footware",
    "frame_count",
    "frame_id",
    "frame_position",
    "gender",
    "general",
    "genre_register",
    "hair_color",
    "hair_length",
    "head",
    "head_facing",
    "height",
    "involved_cast",
    "lighting_style",
    "mood_at_end",
    "north_view",
    "palette",
    "parent_act",
    "parent_beat_id",
    "parent_chapter",
    "parent_series",
    "pose",
    "prose",
    "scene_id",
    "scene_ids",
    "series_id",
    "shot_description",
    "south_view",
    "spatial_relations",
    "spatial_relation",
    "species",
    "state_transitions",
    "state_visible_summary",
    "sub_location",
    "summary",
    "summary_of_action",
    "tag",
    "to_frame_agents",
    "to_frame_agents_kind",
    "to_next_beat",
    "to_next_beat_kind",
    "to_next_frame",
    "to_next_frame_kind",
    "to_prev_beat",
    "to_prev_beat_directive_kind",
    "to_prev_frame",
    "to_prev_frame_directive_kind",
    "to_self_next_pass",
    "to_self_next_pass_kind",
    "top",
    "transition_during_beat",
    "unresolved_threads",
    "visible_description_interaction",
    "visible_direction",
    "visible_direction_chosen",
    "visual_description",
    "wall_or_floor",
    "wave",
    "west_view",
    "when",
}

_INDEXED_FIELD_PREFIXES = {
    "act",
    "chapter",
    "key_plot",
    "scene",
    "spatial_relation",
}

_FIELDISH_TOP_TAGS = {
    "BEAT_WRITER",
    "BLOCKING",
    "LOCATION_TRACKER",
    "SHOT_DESCRIPTION",
    "STATE_MANAGER",
}


def _append_field(target: dict[str, Any], name: str, value: str) -> None:
    """Append repeated DSL leaf fields without losing earlier values."""
    if name not in target:
        target[name] = value
        return
    current = target[name]
    if isinstance(current, list):
        current.append(value)
        return
    target[name] = [current, value]


def _split_field(raw: str) -> tuple[str, str]:
    """Split ``field_value`` while allowing schema field names with underscores."""
    raw = raw.strip()
    if "_" not in raw:
        return raw.lower(), ""

    lowered = raw.lower()
    indexed_match = re.match(r"^([a-z_]+)_(\d+)_(.*)$", lowered, flags=re.IGNORECASE)
    if indexed_match:
        prefix = indexed_match.group(1).lower()
        if prefix in _INDEXED_FIELD_PREFIXES:
            field_name = f"{prefix}_{indexed_match.group(2)}"
            value_start = len(field_name) + 1
            return field_name, raw[value_start:]

    for field_name in sorted(_KNOWN_FIELD_NAMES, key=len, reverse=True):
        prefix = f"{field_name}_"
        if lowered.startswith(prefix):
            return field_name, raw[len(prefix):]

    first, rest = raw.split("_", 1)
    return first.lower(), rest


def parse_dsl(text: str) -> list[dict[str, Any]]:
    """Parse DSL text into a list of top-level entity dicts.

    Each dict has:
        ``_tag``      — the full tag string after ``///``
        ``_fields``   — dict of ``field_name → value`` from ``/:`` lines
        ``_children``  — list of second-level dicts, each with:
            ``_tag``      — tag string after ``//:``
            ``_fields``   — dict of leaf fields
            ``_children``  — list of third-level dicts
    """
    entities: list[dict[str, Any]] = []
    current_top: dict[str, Any] | None = None
    current_l2: dict[str, Any] | None = None
    current_l3: dict[str, Any] | None = None

    def _new_container(tag: str) -> dict[str, Any]:
        return {"_tag": tag.strip(), "_fields": {}, "_children": []}

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line == "///":
            continue

        m_top = _RE_TOP.match(line)
        if m_top:
            current_top = _new_container(m_top.group(1))
            current_l2 = None
            current_l3 = None
            entities.append(current_top)
            continue

        m_l2 = _RE_L2.match(line)
        if m_l2:
            raw = m_l2.group(1).strip()
            if current_top is not None and str(current_top.get("_tag") or "").upper() in _FIELDISH_TOP_TAGS:
                fname, fvalue = _split_field(raw)
                if fvalue or fname in _KNOWN_FIELD_NAMES:
                    _append_field(current_top["_fields"], fname, fvalue)
                    current_l2 = None
                    current_l3 = None
                    continue
            current_l2 = _new_container(raw)
            current_l3 = None
            if current_top is not None:
                current_top["_children"].append(current_l2)
            continue

        m_l3 = _RE_L3.match(line)
        if m_l3:
            current_l3 = _new_container(m_l3.group(1))
            if current_l2 is not None:
                current_l2["_children"].append(current_l3)
            elif current_top is not None:
                current_top["_children"].append(current_l3)
            continue

        m_bare_l3 = _RE_BARE_L3.match(line)
        if m_bare_l3:
            current_l3 = _new_container(m_bare_l3.group(1))
            if current_top is not None:
                current_top["_children"].append(current_l3)
            elif current_l2 is not None:
                current_l2["_children"].append(current_l3)
            continue

        m_field = _RE_FIELD.match(line)
        if m_field:
            field_raw = m_field.group(1).strip()
            fname, fvalue = _split_field(field_raw)
            # Attach to deepest open container
            target = current_l3 or current_l2 or current_top
            if target is not None:
                _append_field(target["_fields"], fname, fvalue)

    return entities


def extract_entities_by_prefix(entities: list[dict[str, Any]], prefix: str) -> list[dict[str, Any]]:
    """Filter parsed entities whose ``_tag`` starts with *prefix*."""
    return [e for e in entities if e["_tag"].startswith(prefix)]
