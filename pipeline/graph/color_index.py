"""Entity identity / color registry — the deterministic blocking palette.

The directional engine renders each frame as a top-down / 3D blocking diagram of
colored shapes (one per visible cast member, prop, and set object). To tie a
colored shape back to the named subject it represents, every entity is assigned a
STABLE, nameable color from a fixed palette. This module is the single source of
truth for that assignment.

Two families keep cast visually distinct from objects:

  * ``CAST_PALETTE``   — saturated, primary-ish hues (blue / crimson / gold / …)
    for cast members (the subjects the viewer tracks).
  * ``OBJECT_PALETTE`` — earthier, muted hues (sage / amber / slate / …) for props
    and set objects (the things in the room).

Assignment is fully DETERMINISTIC: entities are walked in a stable order and the
``index % len(palette)`` color is pinned. The same inputs always yield the same
registry, so the per-frame color key and the rendered shapes never disagree across
re-runs. ``overrides`` lets a caller pin a specific node to a named color.

Additive + fail-safe: this module computes a registry from ids; it never mutates
the graph and never raises on ordinary input. Callers that have no registry fall
back to the engine's legacy hardcoded colors.
"""
from __future__ import annotations

from typing import Iterable, Mapping, Optional, Sequence

# ── Palettes ───────────────────────────────────────────────────────────────────
# Each entry is (name, hex). Names are deliberately ones a human can say out loud
# ("blue", "crimson", "sage") so the frame-prompt color key reads naturally and a
# stamping pass can label the shape. Cast vs object families are chosen to be
# visually separable at a glance (vivid subjects, muted environment).

CAST_PALETTE: list[tuple[str, str]] = [
    ("blue", "#3b82f6"),
    ("crimson", "#e0654f"),
    ("gold", "#e0b341"),
    ("violet", "#8b5cf6"),
    ("teal", "#2dd4bf"),
    ("orange", "#f97316"),
    ("magenta", "#d946a6"),
    ("cyan", "#22d3ee"),
    ("lime", "#84cc16"),
    ("rose", "#fb7185"),
]

OBJECT_PALETTE: list[tuple[str, str]] = [
    ("sage", "#5fbf8f"),
    ("amber", "#c8923a"),
    ("slate", "#64748b"),
    ("plum", "#7d5a7a"),
    ("ochre", "#b08d3a"),
    ("clay", "#a86b53"),
    ("moss", "#6b7c45"),
    ("stone", "#8c8377"),
    ("rust", "#9c5a3c"),
    ("fern", "#4f8a6b"),
]

# Lookup tables: color-name -> hex, per family (used by ``overrides``).
_CAST_BY_NAME: dict[str, str] = {name: hex_ for name, hex_ in CAST_PALETTE}
_OBJECT_BY_NAME: dict[str, str] = {name: hex_ for name, hex_ in OBJECT_PALETTE}
# A combined lookup so an override can pin an object node to a cast color (or vice
# versa) when a caller really wants to — names are unique across both families.
_ALL_BY_NAME: dict[str, str] = {**_CAST_BY_NAME, **_OBJECT_BY_NAME}


def _palette_for(node_type: str) -> list[tuple[str, str]]:
    return CAST_PALETTE if node_type == "cast" else OBJECT_PALETTE


def build_identity_registry(
    cast_ids: Iterable[str],
    prop_ids: Iterable[str],
    set_object_ids: Iterable[str] = (),
    *,
    order: Optional[Sequence[str]] = None,
    overrides: Optional[Mapping[str, str]] = None,
    names: Optional[Mapping[str, str]] = None,
    types: Optional[Mapping[str, str]] = None,
    rationales: Optional[Mapping[str, str]] = None,
) -> dict[str, dict]:
    """Build the deterministic ``{node_id: identity}`` registry.

    Each identity is::

        {
            "name": str,                  # display name (falls back to the id)
            "type": "cast"|"prop"|"set_object",
            "color": {"name": str, "hex": str},
            "rationale": str,             # why the entity exists (optional)
        }

    Color assignment is deterministic and per-family:

      * cast ids draw from :data:`CAST_PALETTE`,
      * prop + set-object ids draw from :data:`OBJECT_PALETTE`,

    walked in a stable order (insertion order of ``cast_ids``, then ``prop_ids``,
    then ``set_object_ids``; or the explicit ``order`` if given) and wrapped with
    ``index % len(palette)`` so any number of entities gets a color.

    ``overrides`` pins ``node_id -> color-name`` (looked up in either family).
    A pinned color is RESERVED within its family, so the rolling auto-assignment
    skips it — no two entities in a scene collide on a color. ``names`` / ``types``
    / ``rationales`` supply optional per-node metadata; absent values fall back to
    sensible defaults (name -> the id, type -> inferred from which bucket the id
    came from, rationale -> "").

    Deterministic + fail-safe: duplicate ids collapse to first occurrence; unknown
    override color-names are ignored (the node auto-assigns instead).
    """
    overrides = dict(overrides or {})
    names = dict(names or {})
    types = dict(types or {})
    rationales = dict(rationales or {})

    # Infer a default type per id from the bucket it was supplied in. An explicit
    # ``types`` entry wins (e.g. a "set_object" that was passed via prop_ids).
    inferred_type: dict[str, str] = {}
    for cid in cast_ids:
        cid = str(cid)
        if cid and cid not in inferred_type:
            inferred_type[cid] = "cast"
    for pid in prop_ids:
        pid = str(pid)
        if pid and pid not in inferred_type:
            inferred_type[pid] = "prop"
    for sid in set_object_ids:
        sid = str(sid)
        if sid and sid not in inferred_type:
            inferred_type[sid] = "set_object"

    # Stable assignment order: explicit ``order`` first (only ids we know about),
    # then any remaining ids in bucket order. This keeps a caller-pinned ordering
    # authoritative while never dropping an entity.
    assignment_order: list[str] = []
    seen: set[str] = set()
    for node_id in list(order or []) + list(inferred_type.keys()):
        node_id = str(node_id)
        if node_id and node_id in inferred_type and node_id not in seen:
            assignment_order.append(node_id)
            seen.add(node_id)

    # Colors a valid override has reserved, per family — auto-assignment skips
    # these so no two entities in a scene collide on a color.
    reserved: dict[str, set[str]] = {"cast": set(), "object": set()}
    for node_id in assignment_order:
        override_name = overrides.get(node_id)
        if override_name and override_name in _ALL_BY_NAME:
            node_type = str(types.get(node_id) or inferred_type.get(node_id) or "prop")
            family = "cast" if node_type == "cast" else "object"
            reserved[family].add(override_name)

    registry: dict[str, dict] = {}
    # Per-family rolling index so cast and object colors advance independently.
    family_index: dict[str, int] = {"cast": 0, "object": 0}

    for node_id in assignment_order:
        node_type = str(types.get(node_id) or inferred_type.get(node_id) or "prop")
        family = "cast" if node_type == "cast" else "object"
        palette = _palette_for(node_type)

        override_name = overrides.get(node_id)
        if override_name and override_name in _ALL_BY_NAME:
            color_name = override_name
            color_hex = _ALL_BY_NAME[override_name]
        else:
            # Advance to the next palette color not already reserved by an
            # override in this family (bounded scan — wraps if all are reserved).
            for _ in range(len(palette)):
                cand_name, cand_hex = palette[family_index[family] % len(palette)]
                family_index[family] += 1
                if cand_name not in reserved[family]:
                    color_name, color_hex = cand_name, cand_hex
                    break
            else:  # all palette colors reserved — fall back to the rolling slot
                color_name, color_hex = palette[(family_index[family] - 1) % len(palette)]

        registry[node_id] = {
            "name": str(names.get(node_id) or node_id),
            "type": node_type,
            "color": {"name": color_name, "hex": color_hex},
            "rationale": str(rationales.get(node_id) or ""),
        }

    return registry


def color_key_line(
    registry: Mapping[str, dict],
    visible_ids: Iterable[str],
    names: Optional[Mapping[str, str]] = None,
) -> str:
    """Build the frame-prompt blocking color-key legend string.

    Returns e.g.::

        Blocking color key (match each colored shape to the named subject):
        Mei = blue; Lin = crimson; Go Board = sage

    Only entities present in BOTH ``registry`` and ``visible_ids`` are listed, in
    ``visible_ids`` order. ``names`` overrides the registry name for the legend
    label. Returns "" when nothing is visible/registered (so the caller can drop
    the line entirely and the legacy prompt is unchanged).
    """
    names = dict(names or {})
    parts: list[str] = []
    seen: set[str] = set()
    for node_id in visible_ids:
        node_id = str(node_id)
        if node_id in seen:
            continue
        seen.add(node_id)
        entry = registry.get(node_id)
        if not isinstance(entry, Mapping):
            continue
        label = str(names.get(node_id) or entry.get("name") or node_id)
        color = entry.get("color") or {}
        color_name = str(color.get("name") or "") if isinstance(color, Mapping) else ""
        if not color_name:
            continue
        parts.append(f"{label} = {color_name}")
    if not parts:
        return ""
    return (
        "Blocking color key (match each colored shape to the named subject): "
        + "; ".join(parts)
    )


def entity_color(registry: Mapping[str, dict], node_id: str) -> Optional[dict]:
    """Return the ``{"name", "hex"}`` color for a node, or None when unregistered.

    Optional stamp helper: lets the directional renderer look up an entity's
    registered color (``e.color``) and label (``e.label``) instead of its
    hardcoded default. Fail-safe: an unknown node returns None.
    """
    entry = registry.get(str(node_id))
    if not isinstance(entry, Mapping):
        return None
    color = entry.get("color")
    return dict(color) if isinstance(color, Mapping) else None


def stamp_entities(
    registry: Mapping[str, dict],
    entities: Sequence[Mapping],
) -> list[dict]:
    """Stamp ``color`` (hex) + ``label`` (name) onto engine entity dicts.

    Optional stamp helper for the directional renderer: returns copies of the
    entity dicts with ``color``/``label`` filled in from the registry where a
    matching ``id`` exists. Entities with no registry entry pass through
    unchanged so the renderer's hardcoded default applies. Never mutates inputs.
    """
    out: list[dict] = []
    for ent in entities or []:
        if not isinstance(ent, Mapping):
            continue
        stamped = dict(ent)
        entry = registry.get(str(ent.get("id") or ""))
        if isinstance(entry, Mapping):
            color = entry.get("color") or {}
            if isinstance(color, Mapping) and color.get("hex"):
                stamped["color"] = color["hex"]
            if entry.get("name"):
                stamped["label"] = entry["name"]
        out.append(stamped)
    return out


__all__ = [
    "CAST_PALETTE",
    "OBJECT_PALETTE",
    "build_identity_registry",
    "color_key_line",
    "entity_color",
    "stamp_entities",
]
