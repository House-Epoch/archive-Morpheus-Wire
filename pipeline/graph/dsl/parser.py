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
_RE_FIELD = re.compile(r"^/:\s*(.+)$")


def _split_tag_value(raw: str) -> tuple[str, str]:
    """Split ``TAG_value_part`` into (TAG, value) or (TAG, '') if no value."""
    raw = raw.strip()
    parts = raw.split("_", 1)
    if len(parts) == 1:
        return parts[0], ""
    # Heuristic: if the first segment is all-uppercase it is a tag prefix
    if parts[0] == parts[0].upper():
        return raw, ""
    return parts[0], parts[1]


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
        line = raw_line.rstrip()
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
            current_l2 = _new_container(m_l2.group(1))
            current_l3 = None
            if current_top is not None:
                current_top["_children"].append(current_l2)
            continue

        m_l3 = _RE_L3.match(line)
        if m_l3:
            current_l3 = _new_container(m_l3.group(1))
            if current_l2 is not None:
                current_l2["_children"].append(current_l3)
            continue

        m_field = _RE_FIELD.match(line)
        if m_field:
            field_raw = m_field.group(1).strip()
            # Parse as key_value — first token is the field name, rest is value
            parts = field_raw.split("_", 1)
            fname = parts[0]
            fvalue = parts[1] if len(parts) > 1 else ""
            # Attach to deepest open container
            target = current_l3 or current_l2 or current_top
            if target is not None:
                target["_fields"][fname] = fvalue

    return entities


def extract_entities_by_prefix(entities: list[dict[str, Any]], prefix: str) -> list[dict[str, Any]]:
    """Filter parsed entities whose ``_tag`` starts with *prefix*."""
    return [e for e in entities if e["_tag"].startswith(prefix)]
