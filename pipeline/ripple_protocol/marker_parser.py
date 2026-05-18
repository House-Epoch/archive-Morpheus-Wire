"""Marker-grammar parser for REP-overlay worker output.

Replaces JSON output with the project's `///` `//:` `/:` grammar (the same
Stage 1 manifest agents use). Eliminates JSON parse failures since the
parser is regex-driven and tolerant of partial / truncated output.

Grammar:
  - `///<NodeType> <header>`  → start a new top-level node
  - `//:<EmbeddedType>`       → start a new embedded child under the last
                                main node
  - `/:<field>=<value>`       → set a field on the current node (main OR
                                embedded — whichever was most recent)
  - `<value>` may be:
        plain text
        comma-separated list (split on `,`, strip whitespace)
        empty (becomes empty string / empty list per field shape)

Each worker has a WorkerSchema declaring which markers map to which output
buckets and which fields are list-typed.

Output shape matches what `_parse_json_response` returned, so call sites
don't need to change beyond the parser-selection switch.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any


# ─── Worker schemas ─────────────────────────────────────────────────────────


@dataclass
class _NodeSlot:
    """Where a marker's payload lands in the output dict."""

    output_path: str            # dotted path: "decisions" or "blocking_preferences.position_sensitivities"
    kind: str                   # "list_of_obj" | "object" | "text_list"
    parent_node_type: str = ""  # for embedded: the main-node type this attaches to (empty = any)


@dataclass
class WorkerSchema:
    """Per-worker marker → output mapping."""

    # main markers: "///CAST" → output_path
    main: dict[str, _NodeSlot] = field(default_factory=dict)
    # embedded markers: "//:Blocking" → slot describing where it lands on the current main
    embedded: dict[str, _NodeSlot] = field(default_factory=dict)
    # list-typed fields (values comma-split into lists)
    list_fields: set[str] = field(default_factory=set)
    # accepted misc top-level buckets the parser may populate even without main markers
    bootstrap_buckets: tuple[str, ...] = ("decisions", "sensitivities", "findings", "physical_tensions")


# Markers map node-type-name (case-insensitive) to where the new dict lands.

# Canonical marker case: lowercase. Schema dict keys MUST be lowercase.
# `parse_marker_output` normalizes incoming marker names to lowercase before
# lookup so the parser tolerates UPPER, TitleCase, and mixed-case variants
# from the model (common LLM error mode) without losing the lookup.
WORKER_SCHEMAS: dict[str, WorkerSchema] = {
    "entity_rep": WorkerSchema(
        main={
            "cast": _NodeSlot("decisions", "list_of_obj"),
        },
        embedded={
            "identity": _NodeSlot("identity", "object"),
            "sensitivity": _NodeSlot("sensitivities", "list_of_obj"),
            "tension": _NodeSlot("physical_tensions", "text_list"),
        },
        list_fields={"relationships"},
    ),
    "physical_detail_rep": WorkerSchema(
        main={"cast": _NodeSlot("decisions", "list_of_obj")},
        embedded={
            "fields": _NodeSlot("fields", "object"),
            "sensitivity": _NodeSlot("sensitivities", "list_of_obj"),
            "tension": _NodeSlot("physical_tensions", "text_list"),
        },
    ),
    "state_variant_rep": WorkerSchema(
        main={"statevariant": _NodeSlot("decisions", "list_of_obj")},
        embedded={
            "fields": _NodeSlot("fields", "object"),
            "sensitivity": _NodeSlot("sensitivities", "list_of_obj"),
            "tension": _NodeSlot("physical_tensions", "text_list"),
        },
    ),
    "frame_position_rep": WorkerSchema(
        main={"framecast": _NodeSlot("decisions", "list_of_obj")},
        embedded={
            "blocking": _NodeSlot("blocking_preferences", "object"),
            "position_sensitivity": _NodeSlot("blocking_preferences.position_sensitivities", "list_of_obj"),
            "sensitivity": _NodeSlot("sensitivities", "list_of_obj"),
            "tension": _NodeSlot("physical_tensions", "text_list"),
            "blocking_break": _NodeSlot("blocking_break", "object"),
        },
        list_fields={
            "clothing_current", "props_held", "props_interacted",
            "relational_position",
        },
    ),
    "shot_composition": WorkerSchema(
        main={"frameshot": _NodeSlot("decisions", "list_of_obj")},
        embedded={
            "composition": _NodeSlot("composition", "object"),
            "depth": _NodeSlot("composition.depth", "object"),
            "sensitivity": _NodeSlot("sensitivities", "list_of_obj"),
            "tension": _NodeSlot("physical_tensions", "text_list"),
        },
    ),
    "frame_atmosphere_rep": WorkerSchema(
        main={"frameatm": _NodeSlot("decisions", "list_of_obj")},
        embedded={
            "fields": _NodeSlot("fields", "object"),
            "sensitivity": _NodeSlot("sensitivities", "list_of_obj"),
            "tension": _NodeSlot("physical_tensions", "text_list"),
        },
    ),
    "location_description_rep": WorkerSchema(
        main={"location": _NodeSlot("decisions", "list_of_obj")},
        embedded={
            "fields": _NodeSlot("fields", "object"),
            "sensitivity": _NodeSlot("sensitivities", "list_of_obj"),
            "tension": _NodeSlot("physical_tensions", "text_list"),
        },
    ),
    "prop_description_rep": WorkerSchema(
        main={"prop": _NodeSlot("decisions", "list_of_obj")},
        embedded={
            "fields": _NodeSlot("fields", "object"),
            "sensitivity": _NodeSlot("sensitivities", "list_of_obj"),
            "tension": _NodeSlot("physical_tensions", "text_list"),
        },
    ),
    "cast_continuity": WorkerSchema(
        main={"continuity": _NodeSlot("decisions", "list_of_obj")},
        embedded={
            "observation": _NodeSlot("observations", "list_of_obj"),
            "correction": _NodeSlot("continuity_corrections", "list_of_obj"),
            "sensitivity": _NodeSlot("sensitivities", "list_of_obj"),
            "tension": _NodeSlot("physical_tensions", "text_list"),
        },
    ),
    "rational_logic": WorkerSchema(
        main={"finding": _NodeSlot("findings", "list_of_obj")},
        embedded={
            "tension": _NodeSlot("physical_tensions", "text_list"),
        },
    ),
    "socratic_probe": WorkerSchema(
        main={"probe": _NodeSlot("findings", "list_of_obj")},
        embedded={
            "tension": _NodeSlot("physical_tensions", "text_list"),
        },
        list_fields={"candidate_resolutions"},
    ),
    "aggregator": WorkerSchema(
        main={
            "theta": _NodeSlot("_root", "object"),  # special: writes into the root output dict
        },
        embedded={
            "physics_state_factor": _NodeSlot("physics_state_factors", "kv_object"),
        },
        list_fields={
            "cross_entity_coherence_pressure", "continuity_pressures", "unresolved_tensions",
        },
    ),
}


# ─── Regex helpers ──────────────────────────────────────────────────────────

_MAIN_RE = re.compile(r"^/{3}([A-Za-z_]\w*)\s*(.*)$")
_EMBED_RE = re.compile(r"^/{2}:([A-Za-z_]\w*)\s*(.*)$")
_FIELD_RE = re.compile(r"^/:([A-Za-z_]\w*)\s*=\s*(.*)$")


def _split_list(raw: str) -> list[str]:
    if raw is None:
        return []
    raw = raw.strip()
    if not raw:
        return []
    return [item.strip() for item in raw.split(",") if item.strip()]


def _resolve_path(root: dict, path: str, kind: str) -> Any:
    """Navigate `root` along dotted `path`, creating containers as needed,
    returning the leaf container that the caller will write into.
    """
    parts = path.split(".")
    cur = root
    for i, p in enumerate(parts):
        is_last = i == len(parts) - 1
        if is_last:
            if kind == "list_of_obj":
                cur.setdefault(p, [])
                new = {}
                cur[p].append(new)
                return new
            elif kind == "object":
                cur.setdefault(p, {})
                return cur[p]
            elif kind == "text_list":
                cur.setdefault(p, [])
                return cur[p]
            elif kind == "kv_object":
                cur.setdefault(p, {})
                return cur[p]
        else:
            cur.setdefault(p, {})
            cur = cur[p]
    return cur


# ─── Parser ─────────────────────────────────────────────────────────────────


def parse_marker_output(text: str, worker_name: str) -> dict[str, Any]:
    """Parse marker-grammar text into the output dict expected by the rest
    of the harness. Returns at minimum:
      {"decisions": [...], "sensitivities": [...], "findings": [...], "physical_tensions": [...]}
    Worker-specific keys (composition, blocking_preferences, etc.) sit
    inside the relevant decision dicts.
    """
    schema = WORKER_SCHEMAS.get(worker_name)
    if schema is None:
        return {"decisions": [], "sensitivities": [], "findings": [], "physical_tensions": []}

    result: dict[str, Any] = {b: ([] if b != "_root" else {}) for b in schema.bootstrap_buckets}
    # Aggregator's `theta` marker writes directly into the root, so seed it
    if "theta" in schema.main and schema.main["theta"].output_path == "_root":
        pass  # root is already the result dict

    current_main: dict | None = None
    current_target: dict | list | None = None  # the dict (or text_list) into which /: fields write

    for raw_line in text.splitlines():
        line = raw_line.rstrip()
        if not line or line.lstrip().startswith("#"):
            continue

        m = _MAIN_RE.match(line)
        if m:
            # Canonical schema keys are lowercase; normalize the matched
            # marker name so UPPER, TitleCase, and mixed-case variants all
            # resolve to the same slot. This is the "helper variant"
            # tolerance for common LLM case-error modes.
            node_type = m.group(1).lower()
            header = m.group(2).strip()
            slot = schema.main.get(node_type)
            if slot is None:
                # unknown main marker — skip but don't fail
                continue
            if slot.output_path == "_root":
                current_main = result
                current_target = result
            elif slot.kind == "list_of_obj":
                new_node = {}
                result.setdefault(slot.output_path, []).append(new_node)
                current_main = new_node
                current_target = new_node
                # Optional header parsing: e.g. "///FRAMECAST cast_drew @ f_002"
                # → set cast_id + frame_id
                _apply_main_header(node_type, header, new_node)
            else:
                current_main = {}
                current_target = current_main
            continue

        m = _EMBED_RE.match(line)
        if m:
            # Canonical embedded keys are lowercase too; tolerate UPPER /
            # TitleCase / mixed by normalizing.
            node_type = m.group(1).lower()
            slot = schema.embedded.get(node_type)
            if slot is None or current_main is None:
                continue
            if slot.kind == "text_list":
                # The /:text= field on this node will get appended directly,
                # OR the embedded header itself can carry the text
                inline_text = m.group(2).strip()
                target_list = _resolve_in(current_main if slot.output_path[0].islower() or "." in slot.output_path else result, slot.output_path)
                if inline_text:
                    target_list.append(inline_text)
                # subsequent /:text= lines append too — handled in field branch
                current_target = {"__text_list_target__": target_list}
            elif slot.kind == "list_of_obj":
                base = result if slot.output_path.startswith(("decisions", "sensitivities", "findings", "physical_tensions")) else current_main
                # If it's a top-level bucket, write into result; otherwise nest under current_main
                if "." in slot.output_path:
                    new_node = _resolve_path(current_main, slot.output_path, "list_of_obj")
                else:
                    new_node = _resolve_path(result if slot.output_path in schema.bootstrap_buckets else current_main, slot.output_path, "list_of_obj")
                current_target = new_node
            elif slot.kind == "object":
                if "." in slot.output_path:
                    new_node = _resolve_path(current_main, slot.output_path, "object")
                else:
                    new_node = _resolve_path(current_main, slot.output_path, "object")
                current_target = new_node
            elif slot.kind == "kv_object":
                # Subsequent /:key=value lines write into the kv map
                kv = _resolve_path(current_main if "." in slot.output_path else result, slot.output_path, "kv_object")
                current_target = kv
            continue

        m = _FIELD_RE.match(line)
        if m and current_target is not None:
            field_name = m.group(1)
            field_value_raw = m.group(2)
            # text_list target: append the value
            if isinstance(current_target, dict) and "__text_list_target__" in current_target:
                current_target["__text_list_target__"].append(field_value_raw.strip())
                continue
            # list field: split on comma
            if field_name in schema.list_fields:
                value: Any = _split_list(field_value_raw)
            elif field_value_raw.strip() == "":
                value = ""
            else:
                # try numeric (confidence floats, ints)
                stripped = field_value_raw.strip()
                if re.fullmatch(r"-?\d+", stripped):
                    value = int(stripped)
                elif re.fullmatch(r"-?\d*\.\d+", stripped):
                    value = float(stripped)
                else:
                    value = stripped
            if isinstance(current_target, dict):
                current_target[field_name] = value
            continue

    # Cleanup the special text_list target placeholders that may linger
    return result


def _resolve_in(container: dict, path: str) -> list:
    """For text_list: resolve a list inside container; create if missing."""
    parts = path.split(".")
    cur = container
    for i, p in enumerate(parts):
        is_last = i == len(parts) - 1
        if is_last:
            cur.setdefault(p, [])
            return cur[p]
        cur.setdefault(p, {})
        cur = cur[p]
    return cur  # type: ignore[return-value]


# ─── Main-header parsing ────────────────────────────────────────────────────

_HEADER_FRAMECAST_RE = re.compile(r"^([a-z_]\w*)\s*@\s*([a-z_]\w*)\s*$")
_HEADER_AT_RE = re.compile(r"^([a-z_]\w*)\s*$")


def _apply_main_header(node_type: str, header: str, target: dict) -> None:
    """Parse the optional header after `///<NodeType>` into identity fields."""
    h = header.strip()
    if not h:
        return
    # FRAMECAST cast_drew @ f_002
    if node_type.upper() == "FRAMECAST":
        m = _HEADER_FRAMECAST_RE.match(h)
        if m:
            target["cast_id"] = m.group(1)
            target["frame_id"] = m.group(2)
            return
    # STATEVARIANT cast_drew/work_grill
    if node_type.upper() == "STATEVARIANT":
        if "/" in h:
            cid, _, tag = h.partition("/")
            target["cast_id"] = cid.strip()
            target["state_tag"] = tag.strip()
            return
    # FRAMESHOT f_002, FRAMEATM f_002
    if node_type.upper() in ("FRAMESHOT", "FRAMEATM"):
        m = _HEADER_AT_RE.match(h)
        if m:
            target["frame_id"] = m.group(1)
            return
    # CAST cast_drew, LOCATION loc_x, PROP prop_x
    if node_type.upper() in ("CAST", "LOCATION", "PROP"):
        m = _HEADER_AT_RE.match(h)
        if m:
            key = "cast_id" if node_type.upper() == "CAST" else f"{node_type.lower()}_id"
            target[key] = m.group(1)
            return
    # CONTINUITY frame_window=f_002→f_003 (or freeform)
    if node_type.upper() == "CONTINUITY":
        target["scene_or_window"] = h
        return
    # FINDING <path>
    if node_type.upper() == "FINDING":
        target["field_path"] = h
        return
    # PROBE <kind>:<scope>
    if node_type.upper() == "PROBE":
        if ":" in h:
            k, _, s = h.partition(":")
            target["kind"] = k.strip()
            target["scope"] = s.strip()
        else:
            target["kind"] = h
        return


__all__ = ["parse_marker_output", "WORKER_SCHEMAS"]
