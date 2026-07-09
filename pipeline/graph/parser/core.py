"""
CC-First Deterministic Parser — pipeline/graph/parser/core.py
====================================================

Deterministic, no-LLM parser that reads CC output files and builds the
complete NarrativeGraph. Replaces Morpheus Agents 1–3.

Reads:
  - {project_dir}/creative_output/manifest.md
    or legacy:
  - {project_dir}/creative_output/outline_skeleton.md
  - {project_dir}/creative_output/creative_output.md

Pipeline:
  Step 1: parse_skeleton()     → cast, locations, props, name_map
  Step 2: parse_creative_output() → scenes, frames, dialogue, cast_states
  Step 3: wire_edges()         → all GraphEdge types
  Step 4: validate()           → warnings / errors list

All parsing is pure string/regex — no LLM calls.
Expected wall time: <5 seconds for any project size.
"""

from __future__ import annotations

import logging
import math
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from pipeline.graph.api import get_frame_cast_records
from pipeline.graph.directional import normalize_camera_facing, resolve_camera_facing
from pipeline.graph.frame_dialogue import dialogue_records_by_id
from pipeline.phase3_graph_staleness import STAGE2_PROSE_OVERRIDE_MARKERS
try:
    from pipeline.graph.manifest_parser_v3 import parse_manifest_v3 as _parse_manifest_v3
except Exception:  # pragma: no cover  # noqa: bare-except-ok
    _parse_manifest_v3 = None
from pipeline.graph.schema import (
    NarrativeGraph,
    ProjectNode,
    Provenance,
    WorldContext,
    VisualDirection,
    CastNode,
    CastIdentity,
    CastStateVariant,
    CastFrameRole,
    PropStateVariant,
    PropFrameRole,
    LocationNode,
    SubLocationNode,
    PropNode,
    BeatNode,
    FrameNode,
    FrameCastVisible,
    FramePropVisible,
    FrameSensitivityHints,
    FrameDialogueTurn,
    CastPromptNode,
    LocationPromptNode,
    PropPromptNode,
    BeatPromptNode,
    FramePromptNode,
    EmotionalArc,
    Posture,
    GraphEdge,
    EdgeType,
    NarrativeRole,
    TimeOfDay,
    canonical_edge_id,
)

log = logging.getLogger(__name__)
_CURRENT_CC_SOURCE_PATH = "creative_output/outline_skeleton.md"


# ═══════════════════════════════════════════════════════════════════════════════
# REGEX PATTERNS — Section 2.3 of the spec
# ═══════════════════════════════════════════════════════════════════════════════

RE_CAST_TAG      = re.compile(r'^///CAST:\s*(.*)$', re.MULTILINE)
RE_LOCATION_TAG  = re.compile(r'^///LOCATION:\s*(.*)$', re.MULTILINE)
RE_LOCATION_DIR  = re.compile(r'^///LOCATION_DIR:\s*(.*)$', re.MULTILINE)
RE_PROP_TAG      = re.compile(r'^///PROP:\s*(.*)$', re.MULTILINE)
RE_SETTING_TAG   = re.compile(r'^///SETTING:\s*(.*)$', re.MULTILINE)
RE_SCENE_TAG     = re.compile(r'^///(?:SCENE|BEAT):\s*(.*)$', re.MULTILINE)
RE_DIALOGUE_TAG  = re.compile(r'^///(?:DLG|DIALOGUE):\s*(.*)$', re.MULTILINE)

# Frame marker — lines starting with /// but NOT entity/meta tag keywords
RE_FRAME_MARKER  = re.compile(
    r'^///\s+(?!CAST:|LOCATION:|LOCATION_DIR:|PROP:|SETTING:|SCENE:|SCENE_STAGING:|BEAT:|BEAT_STAGING:|FRAME_CONTRACT:|DIALOGUE:|DIALGOUE:|DLG:|ADDITION_JUSTIFICATION:)(.+)$',
    re.MULTILINE,
)

RE_KV_PAIR   = re.compile(r'(\w+)=([^|]+)')
RE_ENV_FIELD = re.compile(r'(\w+)=([^|,]+)')
RE_DIALOGUE_BLOCK = re.compile(
    r'^\s*([A-Z][A-Z0-9 .\'&-]{1,}(?:\s+\([A-Z0-9 .\'&-]+\))?)\s*$'
    r'(?:\n\s*\(([^)]*)\)\s*)?'
    r'\n((?:\s{4,}.+(?:\n|$))+)',
    re.MULTILINE,
)


# ═══════════════════════════════════════════════════════════════════════════════
# INTERNAL UTILITIES
# ═══════════════════════════════════════════════════════════════════════════════

def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _make_provenance(source_text: str) -> Provenance:
    """Build a parser-stamped Provenance node. source_prose_chunk is always non-empty."""
    return Provenance(
        source_prose_chunk=source_text.strip() or "(cc_parser)",
        generated_by="cc_parser",
        confidence=1.0,
        created_at=_now_iso(),
    )


def _stamp_initial_fields(node: Any, raw_tag: str, fields_map: dict[str, Any]) -> None:
    """Per-field provenance for cc_parser-built nodes.

    Stamps every populated field on a freshly-parsed CastNode /
    LocationNode / PropNode with `writer="cc_parser"` and a source
    pointer back to the originating ///TAG line. Forensics-only —
    has no effect on graph semantics, but means a future audit can
    see exactly which writer set each individual value (parser vs
    Stage 2 node-REP projection vs schema_refresh vs operator).

    Wraps the helper in try/except so a malformed node never crashes
    the parser; missing provenance is recoverable, missing nodes is
    not.
    """
    try:
        from pipeline.graph.field_provenance import stamp_field_provenance
    except Exception:  # pragma: no cover - import path safety  # noqa: bare-except-ok
        return
    tag_id = (fields_map or {}).get("id") or ""
    tag_kind = type(node).__name__.replace("Node", "").upper()
    source_path = f"{_CURRENT_CC_SOURCE_PATH}:///{tag_kind} id={tag_id}" if tag_id else None

    def _is_default(value: Any) -> bool:
        """A field is at its pydantic default when it carries no real
        content. Stamping these with cc_parser provenance is pure
        noise — nothing was written. Skip them so provenance only
        records fields with actual values."""
        if value is None:
            return True
        if isinstance(value, (str, list, dict, tuple, set)) and len(value) == 0:
            return True
        if isinstance(value, (int, float)) and value == 0:
            return True
        return False

    # Note on source_chunk: deliberately omitted on the parser path.
    # source_path already identifies the originating ///CAST/LOCATION/
    # PROP tag uniquely. Including the full ~200-char tag string for
    # every one of the 30+ fields on a single cast node bloated each
    # cast node by ~87% in observed live data (power-rangers,
    # 2026-05-03). Writers whose value DOESN'T live in a tag (Stage 2
    # node-REP projections, operator chat edits) should still pass
    # source_chunk -- that's where it earns its keep.

    # Walk the model_fields and stamp every non-default scalar/list/dict.
    # `field_provenance` itself is excluded via the helper's path check.
    model_fields = getattr(type(node), "model_fields", None)
    if not model_fields:
        return
    for fname in model_fields:
        if fname == "field_provenance":
            continue
        if fname == "provenance":
            # Already covered by the node-level Provenance struct.
            continue
        try:
            current_value = getattr(node, fname, None)
            if _is_default(current_value):
                continue
            stamp_field_provenance(
                node, fname,
                writer="cc_parser",
                source_path=source_path,
            )
        except Exception:  # noqa: bare-except-ok
            continue
    # Stamp canonical nested identity fields explicitly so provenance
    # remains useful without touching removed per-entity world-lock or
    # voice fields.
    nested_paths: list[str] = []
    if isinstance(getattr(node, "identity", None), object) and hasattr(node, "identity"):
        nested_paths.extend([
            "identity.age_descriptor", "identity.gender", "identity.ethnicity",
            "identity.head", "identity.eyes", "identity.hair", "identity.face",
            "identity.skin", "identity.build", "identity.stature",
            "identity.upperbody", "identity.lowerbody",
        ])
    for p in nested_paths:
        try:
            # Resolve dotted path to current value for the default check.
            cursor: Any = node
            for k in p.split("."):
                cursor = getattr(cursor, k, None)
                if cursor is None:
                    break
            if _is_default(cursor):
                continue
            stamp_field_provenance(
                node, p,
                writer="cc_parser",
                source_path=source_path,
            )
        except Exception:  # noqa: bare-except-ok
            continue


def _slugify(name: str) -> str:
    """Convert a display name to a snake_case slug."""
    slug = re.sub(r'(?<=[a-z0-9])(?=[A-Z])', ' ', name).lower().strip()
    slug = re.sub(r'[^a-z0-9\s_]', '', slug)
    slug = re.sub(r'\s+', '_', slug)
    return slug.strip('_')


def _compact_token(name: str) -> str:
    """Collapse a name to alphanumerics for typo-tolerant matching."""
    return re.sub(r'[^a-z0-9]+', '', name.lower())


_LOCATION_NAME_TOKENS: frozenset[str] = frozenset({
    "alabama", "alaska", "arizona", "arkansas", "california", "colorado", "connecticut",
    "delaware", "florida", "georgia", "hawaii", "idaho", "illinois", "indiana", "iowa",
    "kansas", "kentucky", "louisiana", "maine", "maryland", "massachusetts", "michigan",
    "minnesota", "mississippi", "missouri", "montana", "nebraska", "nevada", "hampshire",
    "jersey", "mexico", "new", "york", "carolina", "dakota", "ohio", "oklahoma", "oregon",
    "pennsylvania", "rhode", "island", "tennessee", "texas", "utah", "vermont", "virginia",
    "washington", "wisconsin", "wyoming", "sedona", "topanga", "canyon", "los", "angeles",
})


def _edit_distance_le_one(a: str, b: str) -> bool:
    if a == b:
        return True
    if abs(len(a) - len(b)) > 1:
        return False
    if len(a) > len(b):
        a, b = b, a
    i = j = edits = 0
    while i < len(a) and j < len(b):
        if a[i] == b[j]:
            i += 1
            j += 1
            continue
        edits += 1
        if edits > 1:
            return False
        if len(a) == len(b):
            i += 1
            j += 1
        else:
            j += 1
    if j < len(b) or i < len(a):
        edits += 1
    return edits <= 1


def _title_words(name: str) -> str:
    cleaned = re.sub(r'[^A-Za-z0-9\s\'-]+', ' ', name).strip()
    cleaned = re.sub(r'\s+', ' ', cleaned)
    if not cleaned:
        return ""
    return " ".join(part.capitalize() if not part.isupper() else part for part in cleaned.split())


def _name_quality_score(name: str) -> int:
    tokens = [token for token in re.split(r'\s+', name.strip()) if token]
    if not tokens:
        return -100
    score = 0
    if all(token.isalpha() for token in tokens):
        score += 4
    if not any(char.isdigit() for char in name):
        score += 2
    if len(tokens) <= 2:
        score += 2
    if len(tokens) >= 2 and tokens[-1].lower() in _LOCATION_NAME_TOKENS:
        score -= 4
    return score


def _clean_cast_display_name(raw_name: str, cast_id: str, warnings: list[str]) -> str:
    source_name = _title_words(raw_name)
    fallback_name = _display_name_from_cast_id(cast_id)
    if not source_name:
        warnings.append(f"WARN: cast {cast_id} has empty name — using {fallback_name!r}")
        return fallback_name

    source_compact = _compact_token(source_name)
    fallback_compact = _compact_token(fallback_name)
    if (
        source_compact
        and fallback_compact
        and source_compact != fallback_compact
        and _edit_distance_le_one(source_compact, fallback_compact)
        and len(fallback_compact) >= len(source_compact)
    ):
        warnings.append(
            f"WARN: cast {cast_id} source name {source_name!r} corrected to {fallback_name!r}"
        )
        return fallback_name

    source_tokens = source_name.split()
    if (
        len(source_tokens) >= 2
        and source_tokens[-1].lower() in _LOCATION_NAME_TOKENS
        and _compact_token(source_tokens[0]) == _compact_token(fallback_name.split()[0])
    ):
        warnings.append(
            f"WARN: cast {cast_id} name {source_name!r} looks location-derived — using {fallback_name!r}"
        )
        return fallback_name

    if _name_quality_score(fallback_name) > _name_quality_score(source_name):
        if _compact_token(fallback_name) != _compact_token(source_name):
            warnings.append(
                f"WARN: cast {cast_id} source name {source_name!r} normalized to {fallback_name!r}"
            )
        return fallback_name
    return source_name


def _parse_tag_fields(tag_line: str) -> dict[str, str]:
    """Parse pipe-separated key=value fields from a tag line.

    Splits on ' | ' first (canonical form), falls back to '|'.
    Returns dict of key → stripped value.
    """
    fields: dict[str, str] = {}
    segments = tag_line.split(' | ')
    if len(segments) == 1:
        segments = tag_line.split('|')
    for segment in segments:
        segment = segment.strip()
        m = RE_KV_PAIR.search(segment)
        if m:
            fields[m.group(1).strip()] = m.group(2).strip()
    return fields


def _parse_csv(value: str) -> list[str]:
    """Split a CSV string, strip whitespace, drop empty elements."""
    return [v.strip() for v in value.split(',') if v.strip()]


def _block_after_tag(source_text: str, start_index: int) -> str:
    """Return non-/// text immediately following a tag.

    Stage 1's readable outline can attach bracketed embedded records such as
    `[//:variants /:name=wet ...]` directly after a canonical parser tag. The
    parser still treats the canonical `///` line as the owner and only scans
    until the next parser tag.
    """
    next_tag = re.search(
        r"^///(?:CAST|LOCATION|LOCATION_DIR|PROP|SETTING|SCENE|SCENE_STAGING|BEAT|BEAT_STAGING|FRAME|FRAME_CONTRACT|DIALOGUE|DIALGOUE|DLG|ADDITION_JUSTIFICATION):",
        source_text[start_index:],
        re.MULTILINE | re.IGNORECASE,
    )
    end_index = start_index + next_tag.start() if next_tag else len(source_text)
    return source_text[start_index:end_index]


def _parse_embedded_slash_fields(block: str, group_names: tuple[str, ...]) -> list[dict[str, str]]:
    """Parse bracketed `//:` records with `/:field` children.

    Accepted shapes are intentionally forgiving:
      [//:variants /:name=wet /:appearance=rain-soaked coat]
      [//:sublocations
       /:name: record booth
       /:description: soundproof booth
      ]
    Each bracketed group becomes one item. Multiple items should be emitted as
    multiple bracket groups.
    """
    if not block:
        return []
    group_alt = "|".join(re.escape(name) for name in group_names)
    records: list[dict[str, str]] = []
    for match in re.finditer(rf"\[\s*//:\s*(?:{group_alt})\b(?P<body>.*?)\]", block, re.IGNORECASE | re.DOTALL):
        body = match.group("body")
        fields = _parse_slash_field_pairs(body)
        if fields:
            records.append(fields)
    return records


def _parse_slash_field_pairs(text: str) -> dict[str, str]:
    fields: dict[str, str] = {}
    if not text:
        return fields
    for field_match in re.finditer(
        r"/:\s*([\w\-]+)\s*(?:=|:)?\s*(.*?)(?=(?:\s*/:\s*[\w\-]+\s*(?:=|:)?|\s*//:\s*[\w\-]+|\Z))",
        text,
        re.DOTALL,
    ):
        key = field_match.group(1).strip()
        value = re.sub(r"\s+", " ", field_match.group(2)).strip(" ,;\n\t")
        if key and value:
            fields[key] = value
    return fields


_LOCATION_DIRECTION_ATTRS = {
    "north": "northfacing",
    "north_facing": "northfacing",
    "northfacing": "northfacing",
    "south": "southfacing",
    "south_facing": "southfacing",
    "southfacing": "southfacing",
    "east": "eastfacing",
    "east_facing": "eastfacing",
    "eastfacing": "eastfacing",
    "west": "westfacing",
    "west_facing": "westfacing",
    "westfacing": "westfacing",
    "exterior": "exterior_view",
    "exterior_view": "exterior_view",
}


def _parse_directional_views(value: str) -> dict[str, str]:
    """Parse slash-outline direction text into flat LocationNode fields.

    Accepted compact form:
      north: display wall; south: main floor; east: racks; west: stairs
    """
    parsed: dict[str, str] = {}
    if not value:
        return parsed
    for segment in re.split(r"\s*;\s*", value):
        if not segment.strip() or ":" not in segment:
            continue
        direction, _, description = segment.partition(":")
        attr = _LOCATION_DIRECTION_ATTRS.get(_manifest_norm_key(direction))
        description = re.sub(r"\s+", " ", description).strip()
        if attr and description:
            parsed[attr] = description
    return parsed


def _direction_fields_from_tag_fields(fields: dict[str, str]) -> dict[str, str]:
    result = _parse_directional_views(fields.get("directional_views", "") or fields.get("views", ""))
    explicit = {
        "northfacing": _field_alias(fields, "northfacing", "north_facing"),
        "southfacing": _field_alias(fields, "southfacing", "south_facing"),
        "eastfacing": _field_alias(fields, "eastfacing", "east_facing"),
        "westfacing": _field_alias(fields, "westfacing", "west_facing"),
        "exterior_view": _field_alias(fields, "exterior_view", "exterior"),
    }
    for key, value in explicit.items():
        if value:
            result[key] = value
    return result


def _location_direction_blob(fields: dict[str, str]) -> str:
    return _join_prompt_parts(
        fields.get("description", ""),
        _parse_csv(fields.get("features", "")),
        fields.get("depth", ""),
    )


_MANIFEST_COMPOUND_FIELDS = {
    "head",
    "build",
    "clothing",
    "views",
    "directional_views",
}


def _field_alias(fields: dict[str, str], *keys: str) -> str:
    """Return the first populated field, accepting manifest case/key aliases."""
    if not fields:
        return ""
    for key in keys:
        candidates = {
            key,
            key.replace("-", "_"),
            key.replace("_", "-"),
            _manifest_norm_key(key),
        }
        for candidate in candidates:
            value = fields.get(candidate)
            if value is None:
                continue
            cleaned = str(value).strip()
            if cleaned:
                return cleaned
    return ""


def _backfill_location_direction_fields(location: LocationNode) -> None:
    """Keep simplified location view fields usable even when the manifest is sparse."""
    base = _manifest_collapse(
        location.appearance
        or location.description
        or location.structures
        or location.atmosphere
        or location.name
    )
    if not base:
        base = f"{location.name or location.location_id} visual continuity"

    fallback_labels = {
        "northfacing": "front-facing",
        "southfacing": "reverse",
        "eastfacing": "right-side",
        "westfacing": "left-side",
    }
    for attr, label in fallback_labels.items():
        if not _manifest_collapse(getattr(location, attr, "")):
            setattr(location, attr, f"{label} view of {location.name}: {base}")

    if not _manifest_collapse(getattr(location, "exterior_view", "")):
        location.exterior_view = _join_prompt_parts("Exterior view", base)


def _manifest_norm_key(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (value or "").strip().lower()).strip("_")


def _manifest_collapse(value: str) -> str:
    return re.sub(r"\s+", " ", (value or "")).strip(" ,;\n\t")


def _parse_manifest_field(line: str) -> dict[str, Any]:
    body = line.strip()
    if body.startswith("/:"):
        body = body[2:].strip()
    left, sep, value = body.partition("=")
    left_parts = [part.strip() for part in left.split("::") if part.strip()]
    key = left_parts[0] if left_parts else ""
    tags = left_parts[1:]
    key_norm = _manifest_norm_key(key)
    value = _manifest_collapse(value) if sep else ""
    subfields: dict[str, str] = {}

    if key_norm in _MANIFEST_COMPOUND_FIELDS and sep:
        rest = value
        first_split = re.search(r"::[\w\-]+\s*=", rest)
        first_value = _manifest_collapse(rest[: first_split.start()] if first_split else rest)
        if tags and first_value:
            subfields[_manifest_norm_key(tags[-1])] = first_value
        for match in re.finditer(
            r"::([\w\-]+)\s*=\s*(.*?)(?=::[\w\-]+\s*=|$)",
            rest,
            flags=re.DOTALL,
        ):
            sub_key = _manifest_norm_key(match.group(1))
            sub_val = _manifest_collapse(match.group(2))
            if sub_key and sub_val:
                subfields[sub_key] = sub_val
        if subfields:
            value = "; ".join(f"{k}: {v}" for k, v in subfields.items())

    return {
        "key": key,
        "key_norm": key_norm,
        "tags": tags,
        "value": value,
        "subfields": subfields,
        "raw": line.strip(),
    }


def _manifest_add_field(container: dict[str, Any], line: str) -> None:
    field = _parse_manifest_field(line)
    key = field.get("key_norm") or ""
    if not key:
        return
    container.setdefault("fields", {}).setdefault(key, []).append(field)


def _manifest_first(container: dict[str, Any], *keys: str) -> str:
    fields = container.get("fields") or {}
    for key in keys:
        entries = fields.get(_manifest_norm_key(key)) or []
        if isinstance(entries, str):
            return entries.strip()
        if isinstance(entries, dict):
            entries = [entries]
        for entry in entries:
            if not isinstance(entry, dict):
                value = str(entry or "").strip()
                if value:
                    return value
                continue
            value = str(entry.get("value") or "").strip()
            if value:
                return value
            tags = [str(tag).strip() for tag in entry.get("tags") or [] if str(tag).strip()]
            if tags:
                return ", ".join(tags)
    return ""


def _manifest_entries(container: dict[str, Any], *keys: str) -> list[dict[str, Any]]:
    fields = container.get("fields") or {}
    out: list[dict[str, Any]] = []
    for key in keys:
        out.extend(fields.get(_manifest_norm_key(key)) or [])
    return out


def _manifest_header_kind(raw_header: str) -> tuple[str, str]:
    header = _manifest_collapse(raw_header)
    lowered = header.lower()
    for kind in ("cast", "locations", "location", "props", "prop", "world", "project", "visualdirection", "visual_direction", "visual", "beats", "beat"):
        if lowered == kind:
            return kind, ""
        if lowered.startswith(kind + "_"):
            return kind, header[len(kind) + 1 :].strip()
        if lowered.startswith(kind + " "):
            return kind, header[len(kind) :].strip()
    return _manifest_norm_key(header), ""


_MANIFEST_EMBED_KINDS = {"state", "states", "sub_locations", "sub_location", "sublocations", "frames", "frame", "principles", "principle"}


def _manifest_tolerant_marker_line(stripped: str) -> str:
    if stripped.startswith("|:") or stripped.startswith("#:"):
        return "/:" + stripped[2:]
    if stripped.startswith("//:") and "=" in stripped:
        head = stripped[3 : stripped.index("=")].split("::", 1)[0].strip()
        if head and head[0].islower() and _manifest_norm_key(head) not in _MANIFEST_EMBED_KINDS:
            return "/:" + stripped[3:]
    return stripped


def _manifest_expand_mode_b_sections(text: str) -> str:
    out: list[str] = []
    section_kind: str | None = None
    in_child = False
    child_name = ""
    prefix_by_kind = {"cast": "cast_", "locations": "loc_", "props": "prop_"}
    header_by_kind = {"cast": "///Cast", "locations": "///Locations", "props": "///Props"}

    for raw_line in (text or "").splitlines():
        line = _manifest_tolerant_marker_line(raw_line.strip())
        if line.startswith("///"):
            body = line[3:].strip().split("/:", 1)[0].strip()
            kind, _name_hint = _manifest_header_kind(body)
            if kind.startswith("cast"):
                section_kind = "cast"
            elif kind.startswith("location"):
                section_kind = "locations"
            elif kind.startswith("prop"):
                section_kind = "props"
            else:
                section_kind = None
            in_child = False
            child_name = ""
            out.append(line)
            continue

        if line.startswith("//:"):
            body = line[3:].strip().split("=", 1)[0].split("::", 1)[0].strip()
            child_name = _manifest_norm_key(body)
            in_child = True
            out.append(line)
            continue

        if section_kind and line.startswith("/:"):
            field = _parse_manifest_field(line)
            if field.get("key_norm") == "id":
                value = _manifest_norm_key(str(field.get("value") or ""))
                prefix = prefix_by_kind.get(section_kind, "")
                looks_like_new_entity = not in_child or (
                    child_name == "state" and prefix and value.startswith(prefix)
                )
                if looks_like_new_entity:
                    previous = ""
                    for candidate in reversed(out):
                        if candidate.strip():
                            previous = candidate.strip()
                            break
                    header = header_by_kind[section_kind]
                    if previous != header:
                        out.append(header)
                    in_child = False
                    child_name = ""
        out.append(line)

    return "\n".join(out)


def _manifest_parse_beat_header(line: str, index: int) -> dict[str, Any]:
    header = line.strip()
    if header.startswith("--"):
        header = header[2:].strip()
    match = re.match(r"Beat\s*([0-9]+)?\s*(?::|-|,)?\s*(.*)$", header, flags=re.IGNORECASE)
    number = index
    title = ""
    if match:
        if match.group(1):
            try:
                number = int(match.group(1))
            except ValueError:
                number = index
        title = _manifest_collapse(match.group(2) or "")
    return {
        "kind": "beat",
        "header": line.strip(),
        "number": number,
        "fields": {},
        "frames": [],
        "notes": [],
        "title_hint": title,
    }


def _manifest_parse_frame_header(line: str, index: int) -> dict[str, Any]:
    header = line.strip()
    if header.startswith("---"):
        header = header[3:].strip()
    elif header.startswith("//:"):
        header = header[3:].strip()
    match = re.match(r"Frames?\s*([0-9]+)?\s*(?::|-|,)?\s*(.*)$", header, flags=re.IGNORECASE)
    number = index
    title = ""
    if match:
        if match.group(1):
            try:
                number = int(match.group(1))
            except ValueError:
                number = index
        title = _manifest_collapse(match.group(2) or "")
    return {
        "kind": "frame",
        "header": line.strip(),
        "number": number,
        "fields": {},
        "notes": [],
        "title_hint": title,
    }


def _parse_manifest_document(text: str) -> dict[str, Any]:
    text = _manifest_expand_mode_b_sections(text)
    nodes: list[dict[str, Any]] = []
    beats: list[dict[str, Any]] = []
    current_node: dict[str, Any] | None = None
    current_child: dict[str, Any] | None = None
    current_beat: dict[str, Any] | None = None
    current_frame: dict[str, Any] | None = None

    def current_target() -> dict[str, Any] | None:
        return current_frame or current_child or current_beat or current_node

    for raw_line in text.splitlines():
        line = _manifest_tolerant_marker_line(raw_line.strip())
        if not line:
            continue

        if line.startswith("///"):
            body = line[3:].strip()
            inline_field = ""
            if "/:" in body:
                body, inline_field = body.split("/:", 1)
                inline_field = "/:" + inline_field
            kind, name_hint = _manifest_header_kind(body)
            if kind in {"beat", "beats"}:
                current_beat = _manifest_parse_beat_header(f"Beat {len(beats) + 1}: {name_hint}", len(beats) + 1)
                beats.append(current_beat)
                current_frame = None
                current_child = None
                if inline_field:
                    _manifest_add_field(current_beat, inline_field)
                continue
            current_node = {
                "kind": kind,
                "header": line,
                "name_hint": name_hint,
                "fields": {},
                "children": [],
                "notes": [],
            }
            nodes.append(current_node)
            current_child = None
            current_beat = None
            current_frame = None
            if inline_field:
                _manifest_add_field(current_node, inline_field)
            continue

        if re.match(r"^(?:--)?Beat\b", line, flags=re.IGNORECASE):
            current_beat = _manifest_parse_beat_header(line, len(beats) + 1)
            beats.append(current_beat)
            current_frame = None
            current_child = None
            continue

        if re.match(r"^(?:---)?Frame\b", line, flags=re.IGNORECASE):
            if current_beat is None:
                current_beat = _manifest_parse_beat_header(f"Beat {len(beats) + 1}", len(beats) + 1)
                beats.append(current_beat)
            current_frame = _manifest_parse_frame_header(line, len(current_beat["frames"]) + 1)
            current_beat["frames"].append(current_frame)
            current_child = None
            continue

        if line.startswith("//:"):
            body = line[3:].strip()
            if re.match(r"^Frames?\b", body, flags=re.IGNORECASE):
                if current_beat is None:
                    current_beat = _manifest_parse_beat_header(f"Beat {len(beats) + 1}", len(beats) + 1)
                    beats.append(current_beat)
                current_frame = _manifest_parse_frame_header(line, len(current_beat["frames"]) + 1)
                current_beat["frames"].append(current_frame)
                current_child = None
                continue
            if current_node is not None:
                child_kind, child_name = _manifest_header_kind(body)
                current_child = {
                    "kind": child_kind,
                    "header": line,
                    "name_hint": child_name or body,
                    "fields": {},
                    "notes": [],
                }
                current_node.setdefault("children", []).append(current_child)
                current_frame = None
            continue

        if line.startswith("/:"):
            target = current_target()
            if target is not None:
                _manifest_add_field(target, line)
            continue

        target = current_target()
        if target is not None:
            target.setdefault("notes", []).append(raw_line)

    return {"nodes": nodes, "beats": beats}


def _ensure_prefix_id(value: str, prefix: str, fallback: str) -> str:
    raw = _manifest_norm_key(value) or fallback
    if raw.startswith(prefix + "_"):
        return raw
    return f"{prefix}_{raw}"


def _manifest_entity_id(
    container: dict[str, Any],
    *,
    prefix: str,
    fallback_name: str,
) -> str:
    explicit = _manifest_first(container, "id", f"{prefix}_id")
    return _ensure_prefix_id(explicit or fallback_name, prefix, _manifest_norm_key(fallback_name) or "unknown")


def _manifest_entity_name(container: dict[str, Any], fallback: str, entity_id: str, prefix: str) -> str:
    name = _manifest_first(container, "name", "title")
    if name:
        return name
    if fallback:
        return _title_words(fallback.replace("_", " "))
    return _display_name_from_cast_id(entity_id) if prefix == "cast" else _title_words(entity_id.removeprefix(prefix + "_"))


def _manifest_tags_or_value(entry: dict[str, Any]) -> list[str]:
    tags = [str(tag).strip() for tag in entry.get("tags") or [] if str(tag).strip()]
    if tags:
        return tags
    value = str(entry.get("value") or "").strip()
    if not value:
        return []
    return [part.strip() for part in re.split(r"[,;]", value) if part.strip()]


_MANIFEST_CAST_FRAME_STATE_FIELDS = frozenset({
    "frame_role",
    "posture",
    "eye_direction",
    "looking_at",
    "emotion",
    "emotion_intensity",
    "action",
    "movement",
    "acting_cue",
})


def _manifest_cast_frame_state_maps(
    frame: dict[str, Any],
    name_map: dict[str, str],
    warnings: list[str],
) -> dict[str, dict[str, str]]:
    maps: dict[str, dict[str, str]] = {
        field: {} for field in _MANIFEST_CAST_FRAME_STATE_FIELDS
    }
    for entry in _manifest_entries(frame, "Cast_Frame_State", "Cast_Frame_Detail"):
        tags = [str(tag).strip() for tag in entry.get("tags") or [] if str(tag).strip()]
        if len(tags) < 2:
            continue
        cast_id = _manifest_resolve_entity(tags[0], "cast", name_map)
        field = _manifest_norm_key(tags[1])
        if not cast_id or field not in maps:
            continue
        value = str(entry.get("value") or "").strip()
        if not value:
            continue
        if field == "looking_at":
            value = _resolve_attention_target(value, name_map, warnings)
        elif field in {"frame_role", "posture", "eye_direction"}:
            value = _manifest_norm_key(value)
        else:
            value = _manifest_humanize_text(value)
        if value:
            maps[field][cast_id] = value
    return maps


def _manifest_resolve_entity(token: str, prefix: str, name_map: dict[str, str]) -> str:
    raw = str(token or "").strip()
    if not raw:
        return ""
    lowered = raw.lower()
    for key in (lowered, _slugify(raw), _compact_token(raw)):
        mapped = name_map.get(key)
        if mapped and mapped.startswith(prefix + "_"):
            return mapped
    if lowered.startswith(prefix + "_"):
        return _manifest_norm_key(raw)
    return _ensure_prefix_id(raw, prefix, "unknown")


def _manifest_screen_position(value: str, index: int = 0) -> str:
    lowered = (value or "").lower().replace("-", " ")
    if "left" in lowered:
        return "frame_left"
    if "right" in lowered:
        return "frame_right"
    if "center" in lowered or "middle" in lowered:
        return "frame_center"
    if "foreground" in lowered:
        return "foreground"
    if "background" in lowered:
        return "background"
    return ["frame_left", "frame_center", "frame_right", "foreground", "midground"][index % 5]


def _manifest_depth(value: str) -> str:
    lowered = (value or "").lower()
    if "foreground" in lowered or "close" in lowered:
        return "foreground"
    if "background" in lowered or "distant" in lowered:
        return "background"
    return "midground"


def _manifest_infer_posture(action: str) -> str:
    lowered = (action or "").lower()
    for token in ("sitting", "walking", "running", "kneeling", "crouching", "lying", "leaning", "falling", "striking", "lunging"):
        if token in lowered:
            return token
    if "sit" in lowered:
        return "sitting"
    if "walk" in lowered or "cross" in lowered:
        return "walking"
    if "run" in lowered:
        return "running"
    if "lean" in lowered or "lounge" in lowered:
        return "leaning"
    return "standing"


def _manifest_humanize_text(value: str) -> str:
    cleaned = _manifest_collapse(value)
    if not cleaned:
        return ""
    if "_" in cleaned and " " not in cleaned:
        cleaned = cleaned.replace("_", " ")
    return cleaned


def _manifest_marker_assignment_value(value: str) -> str:
    """Keep open-text values safe inside comma-delimited legacy markers."""
    cleaned = _manifest_humanize_text(value)
    return cleaned.replace("|", "/").replace(",", ";").replace("=", " is ").strip()


_MANIFEST_PLACEHOLDER_RE = re.compile(
    r"\b(?:not[_\s-]*specified|unspecified|story[_\s-]*context|story[_\s-]*scale|closure repair)\b",
    flags=re.IGNORECASE,
)


def _manifest_useful_value(value: str, fallback: str) -> str:
    cleaned = _manifest_humanize_text(value)
    if not cleaned:
        return fallback
    placeholder_chars = sum(len(match.group(0)) for match in _MANIFEST_PLACEHOLDER_RE.finditer(cleaned))
    if placeholder_chars and placeholder_chars >= max(12, len(cleaned) // 3):
        return fallback
    return cleaned


def _manifest_clean_action_value(value: str, state_tag: str = "") -> str:
    raw_cleaned = _manifest_collapse(value)
    if not raw_cleaned:
        return "keeps the frame continuity active"

    # Some model outputs accidentally put the state id inside the action value,
    # e.g. `solstice_ranger=standing_over_fallen_marvin`. Keep the action and
    # drop the leaked manifest token before it contaminates frame-state fields.
    match = re.match(r"^([a-z][a-z0-9_]{1,48})\s*=\s*(.+)$", raw_cleaned)
    if match:
        possible_state = _manifest_norm_key(match.group(1))
        if possible_state in {_manifest_norm_key(state_tag), "state"} or "_" in possible_state:
            raw_cleaned = match.group(2)
    cleaned = _manifest_humanize_text(raw_cleaned)
    return cleaned or "keeps the frame continuity active"


def _manifest_lighting_contract(
    lighting_tags: list[str],
    lighting_text: str,
    time_of_day: str,
    background_visual: str,
    shot_description: str,
) -> dict[str, str]:
    blob = " ".join([*lighting_tags, lighting_text, time_of_day, background_visual, shot_description]).lower()

    direction = "ambient"
    if any(token in blob for token in ("rim", "edge light")):
        direction = "rim"
    elif any(token in blob for token in ("backlight", "back light", "silhouette", "behind")):
        direction = "back"
    elif any(token in blob for token in ("underlight", "under light", "uplight", "from below")):
        direction = "under"
    elif "split" in blob:
        direction = "split"
    elif any(token in blob for token in ("spotlight", "downlight", "arena light", "ceiling", "overhead", "top light", "skylight")):
        direction = "top"
    elif any(token in blob for token in ("glow", "pulse", "energy", "morph", "crystalline", "aura", "portal")):
        direction = "rim"
    elif any(token in blob for token in ("left", "camera left", "stage left")):
        direction = "side_left"
    elif any(token in blob for token in ("right", "camera right", "stage right")):
        direction = "side_right"
    elif any(token in blob for token in ("side", "window", "doorway", "streetlight", "neon", "slant", "raking")):
        direction = "side_raking"

    quality = "soft"
    if any(token in blob for token in ("harsh", "hard light", "stark", "glare", "camera-panel", "camera panel")):
        quality = "harsh"
    elif any(token in blob for token in ("flicker", "candle", "fire", "flame", "sparks", "alarm light", "strobe")):
        quality = "flickering"
    elif any(token in blob for token in ("volumetric", "shaft", "beam", "haze", "smoke", "dust mote")):
        quality = "volumetric"
    elif any(token in blob for token in ("dapple", "leaf", "lattice", "patterned shadow")):
        quality = "dappled"
    elif any(token in blob for token in ("diffused", "overcast", "mist", "fog", "iridescent")):
        quality = "diffused"
    elif any(token in blob for token in ("soft", "gentle", "warm", "golden")):
        quality = "soft"

    if any(token in blob for token in ("cool", "blue", "moon", "fluorescent", "neon")):
        color_temp = "cool"
    elif any(token in blob for token in ("warm", "golden", "amber", "sunset", "candle", "fire")):
        color_temp = "warm"
    elif any(token in blob for token in ("mixed", "iridescent", "neon")):
        color_temp = "mixed"
    else:
        color_temp = "neutral"

    source = _manifest_humanize_text(lighting_tags[0]) if lighting_tags else ""
    if not source:
        if "window" in blob or "sun" in blob or "skylight" in blob:
            source = "window sunlight"
        elif "fluorescent" in blob or "overhead" in blob or "ceiling" in blob:
            source = "overhead practicals"
        elif "neon" in blob:
            source = "neon signage"
        elif "fire" in blob or "candle" in blob:
            source = "flame practicals"
        else:
            source = "scene practical light"

    if quality == "dappled":
        shadow = "patterned shadows"
    elif quality == "flickering":
        shadow = "moving flicker shadows"
    elif quality == "harsh":
        shadow = "hard edged shadows"
    elif direction in {"back", "rim"}:
        shadow = "rimmed silhouette edges"
    elif quality in {"soft", "diffused"}:
        shadow = "soft low contrast shadows"
    else:
        shadow = "ambient depth separation"

    return {
        "direction": direction,
        "quality": quality,
        "color_temp": color_temp,
        "motivated_source": source,
        "shadow_behavior": shadow,
    }


def _manifest_composition_contract(
    shot_description: str,
    background_visual: str,
    action_phrases: list[str],
    frame_cast_ids: list[str],
    frame_prop_ids: list[str],
    frame_location_id: str,
) -> dict[str, str]:
    blob = " ".join([shot_description, background_visual, "; ".join(action_phrases)]).lower()

    if any(token in blob for token in ("dutch", "canted", "tilted angle")):
        angle = "dutch"
    elif any(token in blob for token in ("high angle", "overhead", "bird's eye", "birds eye", "looking down")):
        angle = "high"
    elif any(token in blob for token in ("low angle", "ground level", "looking up", "hero angle")):
        angle = "low"
    else:
        angle = "eye_level"

    if any(token in blob for token in ("locked off", "static", "still frame", "hold on", "holds on")):
        movement = "static"
    elif any(token in blob for token in ("push in", "slow push", "dolly in", "creeps closer")):
        movement = "slow_push"
    elif any(token in blob for token in ("pull back", "dolly out", "widens", "reveals wider")):
        movement = "pull_back"
    elif "pan" in blob:
        movement = "pan"
    elif "tilt" in blob:
        movement = "tilt"
    elif any(token in blob for token in ("handheld", "shaky", "urgent camera")):
        movement = "handheld"
    elif any(token in blob for token in ("tracking", "follows", "walking", "running", "rushes", "crosses", "moves through")):
        movement = "tracking"
    elif action_phrases:
        movement = "action_follow"
    else:
        movement = "static"

    if frame_cast_ids:
        focus = frame_cast_ids[0]
    elif frame_prop_ids:
        focus = frame_prop_ids[0]
    else:
        focus = frame_location_id or "environment"

    if len(frame_cast_ids) >= 2:
        grouping = "two_subject_blocking" if len(frame_cast_ids) == 2 else "ensemble_layering"
    elif frame_prop_ids and frame_cast_ids:
        grouping = "cast_prop_interaction"
    else:
        grouping = "single_subject" if frame_cast_ids else "environmental_insert"

    return {
        "angle": angle,
        "movement": movement,
        "focus": focus,
        "grouping": grouping,
        "blocking": "; ".join(action_phrases) or background_visual or shot_description,
    }


_MANIFEST_LIGHTING_DESCRIPTOR_TAGS = {
    "ambient",
    "soft",
    "diffused",
    "harsh",
    "dappled",
    "volumetric",
    "flickering",
    "warm",
    "cool",
    "neutral",
    "day",
    "night",
    "morning",
    "evening",
    "window",
    "sunlight",
    "overhead",
    "practical",
    "camera_lights",
    "mall_overhead",
}


def _manifest_emotion_from_action(action: str, fallback: str = "watchful") -> str:
    lowered = (action or "").lower()
    patterns = [
        (("argues", "yells", "shouts", "angry", "furious"), "angry"),
        (("attacks", "strikes", "charges", "lunges", "fights", "blast"), "aggressive"),
        (("falls", "wounded", "hurt", "injured", "pained"), "pained"),
        (("fear", "afraid", "panics", "terrified", "flinches"), "fearful"),
        (("worry", "worried", "hesitates", "uncertain"), "anxious"),
        (("smiles", "laughs", "relieved", "softens"), "relieved"),
        (("notices", "recognizes", "watches", "observes", "studies", "looks"), "curious"),
        (("protects", "guards", "shields", "stands between"), "protective"),
        (("waits", "holds", "stands", "listens"), "focused"),
    ]
    for tokens, emotion in patterns:
        if any(token in lowered for token in tokens):
            return emotion
    return fallback


def _manifest_emotion_tag(lighting_tags: list[str]) -> str:
    if not lighting_tags:
        return ""
    for raw_tag in reversed(lighting_tags):
        tag = _manifest_norm_key(raw_tag)
        if not tag or tag in _MANIFEST_LIGHTING_DESCRIPTOR_TAGS:
            continue
        if any(source in tag for source in ("light", "lamp", "sun", "neon", "overhead", "window")):
            continue
        return _manifest_humanize_text(raw_tag)
    return ""


def _manifest_directing_contract(
    *,
    frame_cast_ids: list[str],
    frame_prop_ids: list[str],
    dialogue_blocks: list[tuple[str, str, str]],
    actions: dict[str, str],
    emotions: dict[str, str],
    shot_description: str,
    background_visual: str,
    background_sound: str,
    atmosphere_sound: str,
    composition: dict[str, str],
    lighting: dict[str, str],
    visual_flow: str,
) -> dict[str, str]:
    primary_cast = frame_cast_ids[0] if frame_cast_ids else ""
    primary_prop = frame_prop_ids[0] if frame_prop_ids else ""
    pov_owner = primary_cast or primary_prop or "audience"
    primary_action = actions.get(primary_cast, "") if primary_cast else ""
    if not primary_action and actions:
        primary_action = next(iter(actions.values()))

    if dialogue_blocks:
        _speaker, tone, line = dialogue_blocks[0]
        dramatic_purpose = f"deliver {tone or 'spoken'} turn while preserving visible reaction context"
        beat_turn = f"spoken information lands: {line[:140]}"
        viewer_delta = f"viewer hears {line[:140]}"
        tension_source = tone or emotions.get(primary_cast, "dialogue pressure")
        reaction_target = dialogue_blocks[0][0]
    elif primary_action:
        dramatic_purpose = f"show action beat: {primary_action[:140]}"
        beat_turn = f"physical state changes through {primary_action[:140]}"
        viewer_delta = f"viewer sees {primary_action[:140]}"
        tension_source = emotions.get(primary_cast, "physical action")
        reaction_target = primary_cast or primary_prop or "environment"
    else:
        dramatic_purpose = "establish the environment and story pressure"
        beat_turn = f"environmental context sharpens around {background_visual[:140] or shot_description[:140]}"
        viewer_delta = f"viewer reads the location context: {background_visual[:140] or shot_description[:140]}"
        tension_source = atmosphere_sound or background_sound or "ambient pressure"
        reaction_target = "environment"

    if len(frame_cast_ids) >= 2:
        power_dynamic = f"{frame_cast_ids[0]} and {frame_cast_ids[1]} share the frame tension"
    elif primary_cast:
        power_dynamic = f"{primary_cast} controls the viewer focus"
    else:
        power_dynamic = "environment controls the viewer focus"

    camera_motivation = (
        f"{composition.get('movement', 'static')} {composition.get('angle', 'eye_level')} "
        f"coverage keeps focus on {composition.get('focus', pov_owner)}"
    )
    movement_motivation = primary_action or background_visual or atmosphere_sound or "hold continuity"
    background_life = background_visual or atmosphere_sound or background_sound or "ambient scene life"
    movement_path = primary_action or composition.get("movement", "static")

    return {
        "dramatic_purpose": dramatic_purpose,
        "beat_turn": beat_turn,
        "pov_owner": pov_owner,
        "viewer_knowledge_delta": viewer_delta,
        "power_dynamic": power_dynamic,
        "tension_source": tension_source,
        "camera_motivation": camera_motivation,
        "movement_motivation": movement_motivation,
        "movement_path": movement_path,
        "reaction_target": reaction_target,
        "background_life": background_life,
    }


def _manifest_contract_duration(dialogue_lines: list[str]) -> int:
    if not dialogue_lines:
        return 4
    combined = " ".join(line.strip() for line in dialogue_lines if line.strip())
    word_count = len(re.findall(r"\b[\w']+\b", combined))
    sentence_breaks = len(re.findall(r"[.!?]+", combined))
    clause_breaks = len(re.findall(r"[,;:—-]", combined))
    speech_seconds = max(word_count, 1) / 2.15
    return max(2, min(10, int(math.ceil(speech_seconds + sentence_breaks * 0.55 + clause_breaks * 0.2 + 0.9))))


def _manifest_doc_nodes(text: str) -> list[dict[str, Any]]:
    try:
        return list((_parse_manifest_document(text).get("nodes") or []))
    except Exception:  # noqa: bare-except-ok
        return []


def _manifest_find_node(nodes: list[dict[str, Any]], *kinds: str) -> dict[str, Any] | None:
    wanted = {_manifest_norm_key(kind) for kind in kinds}
    for node in nodes:
        kind = _manifest_norm_key(str(node.get("kind") or ""))
        if kind in wanted:
            return node
    return None


def _manifest_apply_project_fields(project_node: ProjectNode, manifest_text: str) -> ProjectNode:
    nodes = _manifest_doc_nodes(manifest_text)
    project = _manifest_find_node(nodes, "project")
    if project is None:
        return project_node

    updated = project_node.model_copy(deep=True)

    def _set_text(field: str, *keys: str) -> None:
        value = _manifest_first(project, *keys)
        current = getattr(updated, field, "")
        if value and current in (None, "", [], {}):
            setattr(updated, field, value)

    _set_text("project_id", "id", "project_id")
    _set_text("title", "title", "name")
    _set_text("pipeline", "pipeline")
    _set_text("creative_freedom", "creative_freedom")
    _set_text("creative_freedom_permission", "creative_freedom_permission")
    _set_text("creative_freedom_failure_modes", "creative_freedom_failure_modes")
    _set_text("dialogue_policy", "dialogue_policy")
    _set_text("output_size", "output_size")
    _set_text("media_style", "media_style")
    _set_text("media_style_prefix", "media_style_prefix", "style_prefix")
    _set_text("aspect_ratio", "aspect_ratio")

    if updated.frame_budget is None:
        raw_budget = _manifest_first(project, "frame_budget")
        match = re.search(r"\d+", raw_budget or "")
        if match:
            updated.frame_budget = int(match.group(0))

    source_files = _manifest_first(project, "source_files")
    if source_files and not updated.source_files:
        updated.source_files = [part.strip() for part in re.split(r"[,;]", source_files) if part.strip()]

    return updated


def _manifest_visual_direction_from_document(text: str, project_node: ProjectNode) -> VisualDirection:
    nodes = _manifest_doc_nodes(text)
    visual = _manifest_find_node(nodes, "visualdirection", "visual_direction", "visual")
    media_style = project_node.media_style or "live_clear"
    style_prefix = project_node.media_style_prefix or ""
    if visual is not None:
        media_style = _manifest_first(visual, "media_style", "style") or media_style
        style_prefix = _manifest_first(visual, "style_prefix", "prompt_prefix") or style_prefix
    return VisualDirection(media_style=media_style, style_prefix=style_prefix)


def _manifest_build_name_map(doc: dict[str, Any]) -> tuple[dict[str, str], dict[str, dict[str, Any]], dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    """Build name resolution maps and metadata for all entities."""
    nodes = doc["nodes"]
    cast_nodes = [node for node in nodes if node.get("kind") == "cast"]
    location_nodes = [node for node in nodes if node.get("kind") in {"location", "locations"}]
    prop_nodes = [node for node in nodes if node.get("kind") in {"prop", "props"}]

    name_map: dict[str, str] = {}
    cast_meta: dict[str, dict[str, Any]] = {}
    loc_meta: dict[str, dict[str, Any]] = {}
    prop_meta: dict[str, dict[str, Any]] = {}

    for node in cast_nodes:
        cast_id = _manifest_entity_id(node, prefix="cast", fallback_name=node.get("name_hint") or "cast")
        name = _manifest_entity_name(node, node.get("name_hint") or "", cast_id, "cast")
        cast_meta[cast_id] = {"node": node, "name": name}
        for token in {name, cast_id, _slugify(name), _compact_token(name)}:
            if token:
                name_map[str(token).lower()] = cast_id

    for node in location_nodes:
        loc_id = _manifest_entity_id(node, prefix="loc", fallback_name=node.get("name_hint") or "location")
        name = _manifest_entity_name(node, node.get("name_hint") or "", loc_id, "loc")
        loc_meta[loc_id] = {"node": node, "name": name}
        for token in {name, loc_id, _slugify(name), _compact_token(name)}:
            if token:
                name_map[str(token).lower()] = loc_id
        for child in node.get("children") or []:
            if child.get("kind") not in {"sub_locations", "sub_location", "sublocations", "sublocation", "variants", "variant"}:
                continue
            sub_name = _manifest_entity_name(child, child.get("name_hint") or "", loc_id, "loc")
            sub_id = _manifest_first(child, "id", "location_id") or f"{loc_id}_{_slugify(sub_name) or 'sublocation'}"
            sub_id = _ensure_prefix_id(sub_id, "loc", f"{loc_id}_sublocation")
            for token in {sub_name, sub_id, _slugify(sub_name), _compact_token(sub_name)}:
                if token:
                    name_map[str(token).lower()] = sub_id

    for node in prop_nodes:
        prop_id = _manifest_entity_id(node, prefix="prop", fallback_name=node.get("name_hint") or "prop")
        name = _manifest_entity_name(node, node.get("name_hint") or "", prop_id, "prop")
        state_tags = [
            _manifest_norm_key(_manifest_first(child, "state_tag", "id", "name") or child.get("name_hint") or "state")
            for child in (node.get("children") or [])
            if "state" in str(child.get("kind") or "") or "variant" in str(child.get("kind") or "")
        ]
        prop_meta[prop_id] = {"node": node, "name": name, "state_tags": set(tag for tag in state_tags if tag)}
        for token in {name, prop_id, _slugify(name), _compact_token(name)}:
            if token:
                name_map[str(token).lower()] = prop_id

    return name_map, cast_meta, loc_meta, prop_meta


def _manifest_translate_entities(
    doc: dict[str, Any],
    name_map: dict[str, str],
    cast_meta: dict[str, dict[str, Any]],
    loc_meta: dict[str, dict[str, Any]],
    prop_meta: dict[str, dict[str, Any]],
) -> list[str]:
    """Translate world, cast, location, and prop nodes into legacy skeleton lines."""
    nodes = doc["nodes"]
    world_nodes = [node for node in nodes if node.get("kind") == "world"]
    skeleton_lines: list[str] = []
    creative_lines: list[str] = []

    world = world_nodes[0] if world_nodes else {"fields": {}, "children": []}
    world_description = _manifest_first(world, "Description", "World descriptions", "world_description")
    skeleton_lines.append(
        "///SETTING: "
        + " | ".join(
            part
            for part in [
                f"world_description={world_description}",
                f"era={_manifest_first(world, 'Era', 'year')}",
                f"culture={_manifest_first(world, 'Culture')}",
                f"technology_level={_manifest_first(world, 'technology_level', 'technology')}",
                f"architecture_style={_manifest_first(world, 'architecture_style')}",
                f"visuals={_manifest_first(world, 'visuals', 'visual_style', 'visual_aesthetic')}",
            ]
            if not part.endswith("=")
        )
    )
    for principle in world.get("children") or []:
        if "principle" not in str(principle.get("kind") or ""):
            continue
        skeleton_lines.extend([
            "[//:principles",
            f"/:description={_manifest_first(principle, 'description')}",
            f"/:visuals={_manifest_first(principle, 'visuals')}",
            f"/:capabilities={_manifest_first(principle, 'capabilities', 'capabilites', 'rules')}",
            "]",
        ])

    for cast_id, meta in cast_meta.items():
        node = meta["node"]
        head = (_manifest_entries(node, "Head") or [{}])[0].get("subfields") or {}
        build_parts = (_manifest_entries(node, "Build") or [{}])[0].get("subfields") or {}
        hair = _manifest_useful_value(
            head.get("hair") or _manifest_first(node, "hair"),
            f"role-matched hair continuity for {meta['name']}",
        )
        eyes = _manifest_useful_value(
            head.get("eyes") or head.get("eye") or _manifest_first(node, "eyes", "eye"),
            f"role-matched eyes for {meta['name']}",
        )
        face = _manifest_useful_value(
            head.get("face") or _manifest_first(node, "face"),
            f"role-matched facial structure for {meta['name']}",
        )
        head_summary = _manifest_useful_value(
            _manifest_first(node, "head") or "; ".join(
                part for part in [
                    f"eyes: {eyes}" if eyes else "",
                    f"hair: {hair}" if hair else "",
                    f"face: {face}" if face else "",
                ]
                if part
            ),
            f"role-matched head and face continuity for {meta['name']}",
        )
        stature = _manifest_useful_value(
            build_parts.get("stature") or _manifest_first(node, "stature"),
            f"role-matched stature for {meta['name']}",
        )
        upperbody = _manifest_useful_value(
            build_parts.get("upperbody") or build_parts.get("upper_body") or _manifest_first(node, "upperbody", "upper_body"),
            f"role-matched upper body for {meta['name']}",
        )
        lowerbody = _manifest_useful_value(
            build_parts.get("lowerbody") or build_parts.get("lower_body") or _manifest_first(node, "lowerbody", "lower_body"),
            f"role-matched lower body for {meta['name']}",
        )
        build = _manifest_useful_value(
            _manifest_first(node, "build") or " ".join(part for part in [stature, upperbody, lowerbody] if part),
            f"role-matched build and silhouette for {meta['name']}",
        )
        age = _manifest_useful_value(_manifest_first(node, "Age", "age"), "role-consistent age")
        gender = _manifest_useful_value(_manifest_first(node, "Gender", "gender"), "role-consistent presentation")
        ethnicity = _manifest_useful_value(_manifest_first(node, "ethnicity"), "")
        description = _manifest_useful_value(
            _manifest_first(node, "Description", "summary"),
            f"{meta['name']} is a distinct cast entity whose look and behavior follow the referenced frame context.",
        )
        cast_summary = _manifest_useful_value(
            _manifest_first(node, "summary", "description"),
            f"{meta['name']} has story value as a cast identity in the project.",
        )

        def _state_parent_age(child_node: dict[str, Any]) -> str:
            return _manifest_norm_key(
                _manifest_first(child_node, "parent_age_id", "parent_age", "age_id", "age_tag")
            )

        state_children = [
            child
            for child in node.get("children") or []
            if "state" in str(child.get("kind") or "") or "variant" in str(child.get("kind") or "")
        ]
        age_children = [
            child
            for child in node.get("children") or []
            if "age" == str(child.get("kind") or "").strip().lower()
        ]
        skeleton_lines.append(
            "///CAST: "
            + " | ".join(
                part
                for part in [
                    f"id={cast_id}",
                    f"name={meta['name']}",
                    f"age={age}",
                    f"gender={gender}",
                    f"ethnicity={ethnicity}" if ethnicity else "",
                    f"head={head_summary}",
                    f"eyes={eyes}",
                    f"face={face}",
                    f"stature={stature}",
                    f"upperbody={upperbody}",
                    f"lowerbody={lowerbody}",
                    f"build={build}",
                    f"hair=,,{hair}" if hair else "",
                    f"skin={_manifest_first(node, 'skin')}",
                    f"summary={cast_summary}",
                    f"description={description}",
                    f"role={_manifest_first(node, 'role') or 'supporting'}",
                ]
                if part
            )
        )
        # Cast hierarchy is cast -> age -> state. Translate every declared age
        # tier, including the synthetic `default` age, into bracketed age/age_state
        # records so `extract_cast_tags` owns all state variants under
        # CastAgeVariant.states instead of the legacy CastNode.state_variants map.
        explicit_age_tags: set[str] = set()
        for child in age_children:
            tag = _manifest_norm_key(_manifest_first(child, "id", "tag", "age_tag") or child.get("name_hint") or "")
            if tag:
                explicit_age_tags.add(tag)
        has_default_states = any((_state_parent_age(child) in {"", "default"}) for child in state_children)
        if has_default_states and "default" not in explicit_age_tags:
            age_children = [
                {
                    "kind": "age",
                    "fields": {"id": "default", "summary": age or "default age identity"},
                    "children": [],
                },
                *age_children,
            ]

        for child in age_children:
            age_tag = _manifest_norm_key(
                _manifest_first(child, "id", "tag", "age_tag") or child.get("name_hint") or "default"
            ) or "default"
            skeleton_lines.extend([
                "[//:age",
                f"/:tag={age_tag}",
                f"/:owner={_manifest_first(child, 'owner') or ''}",
                f"/:summary={_manifest_useful_value(_manifest_first(child, 'summary', 'description'), '')}",
                f"/:height={_manifest_useful_value(_manifest_first(child, 'height'), '')}",
                f"/:build={_manifest_useful_value(_manifest_first(child, 'build'), '')}",
                f"/:hair_length={_manifest_useful_value(_manifest_first(child, 'hair_length'), '')}",
                f"/:hair_color={_manifest_useful_value(_manifest_first(child, 'hair_color'), '')}",
                "]",
            ])
            for state_child in state_children:
                parent_age = _state_parent_age(state_child) or "default"
                if parent_age != age_tag:
                    continue
                clothing = (_manifest_entries(state_child, "Clothing") or [{}])[0].get("subfields") or {}
                state_tag = _manifest_norm_key(
                    _manifest_first(state_child, "state_tag", "id", "name") or state_child.get("name_hint") or "state"
                )
                if not state_tag:
                    continue
                top = _manifest_useful_value(clothing.get("top") or _manifest_first(state_child, "top"), "")
                bottom = _manifest_useful_value(clothing.get("bottom") or _manifest_first(state_child, "bottom"), "")
                headwear = _manifest_useful_value(
                    clothing.get("headwear") or clothing.get("head_ware") or _manifest_first(state_child, "headwear", "head_ware", "head-ware"),
                    "",
                )
                footwear = _manifest_useful_value(
                    clothing.get("footwear") or clothing.get("foot_ware") or _manifest_first(state_child, "footwear", "foot_ware", "foot-ware"),
                    "",
                )
                accessory = _manifest_useful_value(
                    clothing.get("accessory") or clothing.get("accessories") or _manifest_first(state_child, "accessory", "accessories"),
                    "",
                )
                condition = _manifest_useful_value(
                    clothing.get("condition") or _manifest_first(state_child, "condition"),
                    "",
                )
                state_description = _manifest_useful_value(
                    _manifest_first(state_child, "description", "appearance"),
                    f"{meta['name']} age {age_tag} state {state_tag} follows frame context",
                )
                state_summary = _manifest_useful_value(
                    _manifest_first(state_child, "summary", "description"),
                    f"{meta['name']} age {age_tag} state {state_tag} has story value for the visible action.",
                )
                state_appearance = _manifest_useful_value(
                    _manifest_first(state_child, "appearance", "description"),
                    f"{meta['name']} age {age_tag} state {state_tag} stays visually consistent with frame context",
                )
                state_wardrobe = _manifest_useful_value(
                    "; ".join(part for part in [top, bottom, headwear, footwear, accessory, condition] if part)
                    or "; ".join(part for part in clothing.values() if part)
                    or _manifest_first(state_child, "wardrobe", "clothing"),
                    f"role-matched wardrobe for {meta['name']} age {age_tag} state {state_tag}",
                )
                skeleton_lines.extend([
                    "[//:age_state",
                    f"/:parent_age_id={age_tag}",
                    f"/:state_tag={state_tag}",
                    f"/:name={_manifest_first(state_child, 'name') or _title_words(state_tag.replace('_', ' '))}",
                    f"/:summary={state_summary}",
                    f"/:description={state_description}",
                    f"/:appearance={state_appearance}",
                    f"/:clothing={state_wardrobe}",
                    f"/:top={top}",
                    f"/:bottom={bottom}",
                    f"/:headwear={headwear}",
                    f"/:footwear={footwear}",
                    f"/:accessory={accessory}",
                    f"/:condition={condition}",
                    "]",
                ])

    for loc_id, meta in loc_meta.items():
        node = meta["node"]
        views = (_manifest_entries(node, "views", "directional_views") or [{}])[0].get("subfields") or {}
        directional = "; ".join(
            f"{key.replace('_facing', '')}: {value}" for key, value in views.items() if value
        )
        northfacing = _manifest_useful_value(
            views.get("north_facing") or views.get("northfacing") or _manifest_first(node, "north_facing", "northfacing"),
            "",
        )
        southfacing = _manifest_useful_value(
            views.get("south_facing") or views.get("southfacing") or _manifest_first(node, "south_facing", "southfacing"),
            "",
        )
        eastfacing = _manifest_useful_value(
            views.get("east_facing") or views.get("eastfacing") or _manifest_first(node, "east_facing", "eastfacing"),
            "",
        )
        westfacing = _manifest_useful_value(
            views.get("west_facing") or views.get("westfacing") or _manifest_first(node, "west_facing", "westfacing"),
            "",
        )
        views_summary = _manifest_useful_value(
            _manifest_first(node, "views", "directional_views") or directional,
            "",
        )
        size = _manifest_useful_value(
            _manifest_first(node, "size"),
            f"{meta['name']} is sized to support the visible action.",
        )
        location_architecture = _manifest_useful_value(
            _manifest_first(node, "structures", "structure"),
            f"visible structures that support the action in {meta['name']}",
        )
        location_appearance = _manifest_useful_value(
            _manifest_first(node, "appearance", "description"),
            f"{meta['name']} has visible environmental detail from the referenced story context.",
        )
        location_description = _manifest_useful_value(
            _manifest_first(node, "description", "appearance"),
            f"{meta['name']} environment shaped by the referenced frame background and action.",
        )
        location_summary = _manifest_useful_value(
            _manifest_first(node, "summary", "description"),
            f"{meta['name']} has story value as a location in the project.",
        )
        skeleton_lines.append(
            "///LOCATION: "
            + " | ".join(
                part
                for part in [
                    f"id={loc_id}",
                    f"name={meta['name']}",
                    f"summary={location_summary}",
                    f"size={size}",
                    f"structures={location_architecture}",
                    f"appearance={location_appearance}",
                    f"views={views_summary}",
                    f"northfacing={northfacing}",
                    f"southfacing={southfacing}",
                    f"eastfacing={eastfacing}",
                    f"westfacing={westfacing}",
                    f"description={location_description}",
                ]
                if part
            )
        )
        for child in node.get("children") or []:
            if child.get("kind") not in {"sub_locations", "sub_location", "sublocations", "sublocation", "variants", "variant"}:
                continue
            sub_name = _manifest_entity_name(child, child.get("name_hint") or "", loc_id, "loc")
            sub_id = _manifest_first(child, "id", "location_id") or f"{loc_id}_{_slugify(sub_name) or 'sublocation'}"
            sub_id = _ensure_prefix_id(sub_id, "loc", f"{loc_id}_sublocation")
            sub_views = (_manifest_entries(child, "views", "directional_views") or [{}])[0].get("subfields") or {}
            sub_directional = "; ".join(
                f"{key.replace('_facing', '')}: {value}" for key, value in sub_views.items() if value
            )
            sub_northfacing = _manifest_useful_value(
                sub_views.get("north_facing") or sub_views.get("northfacing") or _manifest_first(child, "north_facing", "northfacing"),
                "",
            )
            sub_southfacing = _manifest_useful_value(
                sub_views.get("south_facing") or sub_views.get("southfacing") or _manifest_first(child, "south_facing", "southfacing"),
                "",
            )
            sub_eastfacing = _manifest_useful_value(
                sub_views.get("east_facing") or sub_views.get("eastfacing") or _manifest_first(child, "east_facing", "eastfacing"),
                "",
            )
            sub_westfacing = _manifest_useful_value(
                sub_views.get("west_facing") or sub_views.get("westfacing") or _manifest_first(child, "west_facing", "westfacing"),
                "",
            )
            sub_views_summary = _manifest_useful_value(
                _manifest_first(child, "views", "directional_views") or sub_directional,
                "",
            )
            sub_size = _manifest_useful_value(
                _manifest_first(child, "size"),
                f"{sub_name} is sized to support the visible action.",
            )
            sub_structures = _manifest_useful_value(
                _manifest_first(child, "structures", "structure"),
                f"visible structures that support the action in {sub_name}",
            )
            sub_appearance = _manifest_useful_value(
                _manifest_first(child, "appearance", "description"),
                f"{sub_name} keeps concrete visual continuity inside {meta['name']}.",
            )
            sub_description = _manifest_useful_value(
                _manifest_first(child, "description", "appearance"),
                f"{sub_name} area shaped by frame background and action.",
            )
            sub_summary = _manifest_useful_value(
                _manifest_first(child, "summary", "description"),
                f"{sub_name} has story value as a concrete staged area inside {meta['name']}.",
            )
            skeleton_lines.extend([
                "[//:sublocations",
                f"/:id={sub_id}",
                f"/:name={sub_name}",
                f"/:summary={sub_summary}",
                f"/:size={sub_size}",
                f"/:structures={sub_structures}",
                f"/:appearance={sub_appearance}",
                f"/:views={sub_views_summary}",
                f"/:northfacing={sub_northfacing}",
                f"/:southfacing={sub_southfacing}",
                f"/:eastfacing={sub_eastfacing}",
                f"/:westfacing={sub_westfacing}",
                f"/:description={sub_description}",
                "]",
            ])
        # PR-86 landmarks (location-level pass).
        #
        # The doc-parser treats every `//:` block as a direct child of
        # the most recent `///` header, so `//:Landmark` blocks under a
        # location land as siblings of `//:Sub_Locations` — not as
        # nested grandchildren. We walk the location's children once
        # more, in document order, tracking the most-recent
        # sub-location id so each landmark routes to the right
        # sub-location during `extract_location_tags`. Locations
        # without any declared sub get a synthetic `default` parent
        # via `loc_lookup`.
        recent_sub_id = ""
        for child in node.get("children") or []:
            kind = str(child.get("kind") or "").strip().lower()
            if kind in {"sub_locations", "sub_location", "sublocations", "sublocation", "variants", "variant"}:
                sub_name_local = _manifest_entity_name(child, child.get("name_hint") or "", loc_id, "loc")
                sub_id_local = _manifest_first(child, "id", "location_id") or f"{loc_id}_{_slugify(sub_name_local) or 'sublocation'}"
                recent_sub_id = _ensure_prefix_id(sub_id_local, "loc", f"{loc_id}_sublocation")
                continue
            if "landmark" not in kind:
                continue
            lm_tag = _manifest_norm_key(
                _manifest_first(child, "id", "tag", "name") or child.get("name_hint") or "landmark"
            )
            if not lm_tag:
                continue
            # If no sub-location preceded this landmark, hang it off a
            # synthetic `<loc>_default` sub-location the cast/parser
            # will materialise on the fly.
            parent_sub = recent_sub_id or _ensure_prefix_id("default", "loc", f"{loc_id}_default")
            skeleton_lines.extend([
                "[//:landmark",
                f"/:parent_location_id={loc_id}",
                f"/:parent_sublocation_id={parent_sub}",
                f"/:parent_sublocation={parent_sub}",
                f"/:tag={lm_tag}",
                f"/:visual_description={_manifest_useful_value(_manifest_first(child, 'visual_description', 'description', 'appearance'), '')}",
                f"/:summary={_manifest_useful_value(_manifest_first(child, 'summary', 'description', 'appearance'), '')}",
                f"/:wall_or_floor={_manifest_useful_value(_manifest_first(child, 'wall_or_floor', 'placement'), '')}",
                f"/:fixed_or_movable={_manifest_useful_value(_manifest_first(child, 'fixed_or_movable', 'mobility'), '')}",
                "]",
            ])

    for prop_id, meta in prop_meta.items():
        node = meta["node"]
        prop_description = _manifest_useful_value(
            _manifest_first(node, "description", "appearance"),
            f"{meta['name']} appears with role-specific visual detail from the frame context.",
        )
        prop_summary = _manifest_useful_value(
            _manifest_first(node, "summary", "description"),
            f"{meta['name']} has story value as a prop in the project.",
        )
        prop_use = _manifest_useful_value(
            _manifest_first(node, "use", "operation"),
            f"{meta['name']} is used according to its referenced frame action.",
        )
        prop_state_tags = [
            _manifest_norm_key(_manifest_first(child, "state_tag", "id", "name") or child.get("name_hint") or "state")
            for child in (node.get("children") or [])
            if "state" in str(child.get("kind") or "") or "variant" in str(child.get("kind") or "")
        ]
        skeleton_lines.append(
            "///PROP: "
            + " | ".join(
                part
                for part in [
                    f"id={prop_id}",
                    f"name={meta['name']}",
                    f"summary={prop_summary}",
                    f"description={prop_description}",
                    f"appearance={prop_description}",
                    f"use={prop_use}",
                    f"states={','.join(dict.fromkeys(prop_state_tags))}" if prop_state_tags else "",
                ]
                if part
            )
        )
        for child in node.get("children") or []:
            if "state" not in str(child.get("kind") or "") and "variant" not in str(child.get("kind") or ""):
                continue
            state_tag = _manifest_norm_key(_manifest_first(child, "state_tag", "id", "name") or child.get("name_hint") or "state")
            prop_state_description = _manifest_useful_value(
                _manifest_first(child, "description", "appearance"),
                f"{meta['name']} state {state_tag} keeps prop continuity for frame action.",
            )
            prop_state_summary = _manifest_useful_value(
                _manifest_first(child, "summary", "description"),
                f"{meta['name']} state {state_tag} has story value for the prop's visible use.",
            )
            prop_state_appearance = _manifest_useful_value(
                _manifest_first(child, "appearance", "description"),
                f"{meta['name']} state {state_tag} remains visually consistent with frame context.",
            )
            prop_state_operation = _manifest_useful_value(
                _manifest_first(child, "operation", "use"),
                f"{meta['name']} state {state_tag} supports the referenced prop action.",
            )
            skeleton_lines.extend([
                "[//:variants",
                f"/:state_tag={state_tag}",
                f"/:name={_manifest_first(child, 'name') or _title_words(state_tag.replace('_', ' '))}",
                f"/:summary={prop_state_summary}",
                f"/:description={prop_state_description}",
                f"/:appearance={prop_state_appearance}",
                f"/:operation={prop_state_operation}",
                f"/:use={prop_state_operation}",
                "]",
            ])

    return skeleton_lines


def _manifest_translate_beats(
    doc: dict[str, Any],
    name_map: dict[str, str],
    cast_meta: dict[str, dict[str, Any]],
    loc_meta: dict[str, dict[str, Any]],
    prop_meta: dict[str, dict[str, Any]],
    warnings: list[str],
    skeleton_lines: list[str],
) -> list[str]:
    """Translate beats and frames into legacy creative text lines."""
    beats = doc["beats"]
    creative_lines: list[str] = []
    global_frame_index = 0
    for beat_index, beat in enumerate(beats, start=1):
        scene_id = _ensure_prefix_id(_manifest_first(beat, "id") or f"scene_{beat_index:02d}", "scene", f"{beat_index:02d}")
        title = _manifest_first(beat, "title") or beat.get("title_hint") or f"Beat {beat_index}"
        time_of_day = (_manifest_first(beat, "Time_of_Day", "time_of_day") or "midday").lower()
        cast_ids: list[str] = []
        for entry in _manifest_entries(beat, "Cast_Present", "cast_present"):
            for token in _manifest_tags_or_value(entry):
                resolved = _manifest_resolve_entity(token, "cast", name_map)
                if resolved:
                    cast_ids.append(resolved)
        prop_ids: list[str] = []
        for entry in _manifest_entries(beat, "Props_Present", "props_present"):
            for token in _manifest_tags_or_value(entry):
                resolved = _manifest_resolve_entity(token, "prop", name_map)
                if resolved:
                    prop_ids.append(resolved)
        location_entries = _manifest_entries(beat, "Primary_Location", "location")
        location_id = ""
        for entry in location_entries:
            tokens = _manifest_tags_or_value(entry)
            if tokens:
                location_id = _manifest_resolve_entity(tokens[-1], "loc", name_map)
                break
        if not location_id and loc_meta:
            location_id = next(iter(loc_meta.keys()))
        beat_intent = (
            _manifest_first(beat, "beat_intent", "scene_intent") or ""
        ).strip()
        entry_state = (
            _manifest_first(beat, "entry_state", "entry_conditions") or ""
        ).strip()
        exit_state = (
            _manifest_first(beat, "exit_state", "exit_conditions") or ""
        ).strip()
        arc_position = (_manifest_first(beat, "arc_position") or "").strip()
        kind_hint = (_manifest_first(beat, "kind_hint", "visual_flow_element") or "").strip()
        line_text = (_manifest_first(beat, "line", "what_happens") or "").strip()
        what_happens = (_manifest_first(beat, "what_happens", "line") or line_text).strip()
        dialogue_gist = (_manifest_first(beat, "dialogue_gist") or "").strip()
        pacing = (_manifest_first(beat, "pacing") or "").strip()
        env_kw = (_manifest_first(beat, "environment_keywords") or "").strip()
        # Pipe-safe values for legacy ///BEAT tag (no raw pipes)
        def _pipe_safe(value: str) -> str:
            return re.sub(r"\s*\|\s*", " / ", value or "").strip()

        scene_parts = [
            f"id={scene_id}",
            f"title={_pipe_safe(title)}",
            f"location={location_id}",
            f"time_of_day={time_of_day}",
            "int_ext=INT",
            f"cast={','.join(dict.fromkeys(cast_ids))}",
            f"props={','.join(dict.fromkeys(prop_ids))}",
        ]
        if beat_intent:
            scene_parts.append(f"beat_intent={_pipe_safe(beat_intent)}")
        if entry_state:
            scene_parts.append(f"entry_state={_pipe_safe(entry_state)}")
        if exit_state:
            scene_parts.append(f"exit_state={_pipe_safe(exit_state)}")
        if arc_position:
            scene_parts.append(f"arc_position={_pipe_safe(arc_position)}")
        if kind_hint:
            scene_parts.append(f"kind_hint={_pipe_safe(kind_hint)}")
        if line_text:
            scene_parts.append(f"line={_pipe_safe(line_text)}")
        if what_happens and what_happens != line_text:
            scene_parts.append(f"what_happens={_pipe_safe(what_happens)}")
        if dialogue_gist:
            scene_parts.append(f"dialogue_gist={_pipe_safe(dialogue_gist)}")
        has_dialogue = _manifest_first(beat, "has_dialogue") or ""
        if has_dialogue:
            scene_parts.append(f"has_dialogue={_pipe_safe(str(has_dialogue).strip())}")
        # Q2c story-bullet hints (cast/prop subsets for stager visibility)
        cast_hint_vals: list[str] = []
        for entry in _manifest_entries(beat, "cast_hint", "Cast_Hint"):
            for token in _manifest_tags_or_value(entry):
                resolved = _manifest_resolve_entity(token, "cast", name_map)
                if resolved and resolved not in cast_hint_vals:
                    cast_hint_vals.append(resolved)
        prop_hint_vals: list[str] = []
        for entry in _manifest_entries(beat, "prop_hint", "Prop_Hint"):
            for token in _manifest_tags_or_value(entry):
                resolved = _manifest_resolve_entity(token, "prop", name_map)
                if resolved and resolved not in prop_hint_vals:
                    prop_hint_vals.append(resolved)
        if cast_hint_vals:
            scene_parts.append(f"cast_hint={','.join(cast_hint_vals)}")
        if prop_hint_vals:
            scene_parts.append(f"prop_hint={','.join(prop_hint_vals)}")
        if pacing:
            scene_parts.append(f"pacing={_pipe_safe(pacing)}")
        if env_kw:
            scene_parts.append(f"environment_keywords={_pipe_safe(env_kw)}")
        scene_line = "///BEAT: " + " | ".join(scene_parts)
        skeleton_lines.append(scene_line)
        creative_lines.append(scene_line)

        for local_frame_index, frame in enumerate(beat.get("frames") or [], start=1):
            global_frame_index += 1
            cast_entries = _manifest_entries(frame, "Cast_Visible", "visible")
            frame_cast_ids: list[str] = []
            screen_positions: dict[str, str] = {}
            looking_at: dict[str, str] = {}
            facing: dict[str, str] = {}
            eyes: dict[str, str] = {}
            state_tags_by_cast: dict[str, str] = {}
            frame_roles: dict[str, str] = {}
            postures: dict[str, str] = {}
            emotions: dict[str, str] = {}
            intensities: dict[str, str] = {}
            active_ages_by_cast: dict[str, str] = {}
            actions: dict[str, str] = {}
            movements: dict[str, str] = {}
            acting_cues: dict[str, str] = {}
            voice_quality: dict[str, str] = {}
            action_phrases: list[str] = []
            authored_cast_frame_state = _manifest_cast_frame_state_maps(frame, name_map, warnings)

            for cast_index, entry in enumerate(cast_entries):
                tags = [str(tag).strip() for tag in entry.get("tags") or []]
                if not tags:
                    continue
                cast_id = _manifest_resolve_entity(tags[0], "cast", name_map)
                if not cast_id:
                    continue
                frame_cast_ids.append(cast_id)
                position = tags[1] if len(tags) > 1 else ""
                depth = tags[2] if len(tags) > 2 else ""
                head = tags[3] if len(tags) > 3 else ""
                body = tags[4] if len(tags) > 4 else ""
                state_tag = _manifest_norm_key(tags[5]) if len(tags) > 5 else "base"
                active_age = _manifest_norm_key(tags[6]) if len(tags) > 6 else ""
                action = _manifest_clean_action_value(str(entry.get("value") or ""), state_tag)
                screen_positions[cast_id] = _manifest_screen_position(position, cast_index)
                facing[cast_id] = _manifest_norm_key(body) or "toward_camera"
                eyes[cast_id] = _manifest_norm_key(head) or "forward"
                state_tags_by_cast[cast_id] = state_tag or "base"
                if active_age:
                    active_ages_by_cast[cast_id] = active_age
                frame_roles[cast_id] = "subject" if cast_index == 0 else ("object" if cast_index == 1 else "background")
                postures[cast_id] = _manifest_infer_posture(action)
                emotions[cast_id] = _manifest_emotion_from_action(action)
                intensities[cast_id] = "0.6"
                actions[cast_id] = action
                movements[cast_id] = action
                acting_cues[cast_id] = action
                voice_quality[cast_id] = "quiet_reacting"
                action_phrases.append(f"{cast_id} {action}")

            if len(frame_cast_ids) >= 2:
                for idx, cast_id in enumerate(frame_cast_ids):
                    looking_at[cast_id] = frame_cast_ids[1 - idx] if idx < 2 else "distance"
            else:
                for cast_id in frame_cast_ids:
                    looking_at[cast_id] = "camera"

            for entry in _manifest_entries(frame, "Cast_Active_Age", "Active_Age"):
                tags = [str(tag).strip() for tag in entry.get("tags") or []]
                if not tags:
                    continue
                cast_id = _manifest_resolve_entity(tags[0], "cast", name_map)
                age_id = tags[1] if len(tags) > 1 else str(entry.get("value") or "")
                age_id = _manifest_norm_key(age_id)
                if cast_id and age_id:
                    active_ages_by_cast[cast_id] = age_id

            frame_location_id = location_id
            location_tag = ""
            for entry in _manifest_entries(frame, "Location"):
                tokens = _manifest_tags_or_value(entry)
                if tokens:
                    frame_location_id = _manifest_resolve_entity(tokens[-1], "loc", name_map)
                    if len(tokens) > 1:
                        location_tag = tokens[-1]
                    break
            frame_location_id = frame_location_id or location_id

            prop_entries = _manifest_entries(frame, "Props", "Prop")
            frame_prop_ids: list[str] = []
            prop_contracts: list[tuple[str, str, str, str]] = []
            for entry in prop_entries:
                tags = [str(tag).strip() for tag in entry.get("tags") or []]
                if not tags:
                    continue
                prop_id = _manifest_resolve_entity(tags[0], "prop", name_map)
                holder_token = str(tags[1]).strip() if len(tags) > 1 else ""
                holder = (
                    ""
                    if holder_token.lower() in {"", "none", "no_holder", "unheld"}
                    else _manifest_resolve_entity(holder_token, "cast", name_map)
                )
                state_tag = "base"
                condition_or_action = str(entry.get("value") or "").strip()
                if len(tags) > 2:
                    candidate = _manifest_norm_key(tags[2])
                    declared_states = prop_meta.get(prop_id, {}).get("state_tags") or set()
                    if candidate in declared_states:
                        state_tag = candidate
                    else:
                        condition_or_action = condition_or_action or candidate
                        if candidate in declared_states:
                            state_tag = candidate
                if len(tags) > 3:
                    condition_or_action = condition_or_action or _manifest_humanize_text(tags[3])
                condition_or_action = condition_or_action or state_tag or "visible"
                if prop_id:
                    frame_prop_ids.append(prop_id)
                    prop_contracts.append((prop_id, holder, state_tag, condition_or_action))
                    if holder in frame_cast_ids:
                        looking_at.setdefault(holder, prop_id)

            dialogue_entries = _manifest_entries(frame, "Dialogue", "Dialog")
            dialogue_blocks: list[tuple[str, str, str]] = []
            dialogue_lines: list[str] = []
            for entry in dialogue_entries:
                tags = [str(tag).strip() for tag in entry.get("tags") or []]
                if not tags:
                    continue
                cast_id = _manifest_resolve_entity(tags[0], "cast", name_map)
                tone = _manifest_humanize_text(tags[1]) if len(tags) > 1 else ""
                line = str(entry.get("value") or "").strip()
                if cast_id and line:
                    speaker = cast_meta.get(cast_id, {}).get("name") or _display_name_from_cast_id(cast_id)
                    dialogue_blocks.append((speaker, tone, line))
                    dialogue_lines.append(line)
                    frame_cast_ids.append(cast_id)
                    if cast_id not in actions:
                        spoken_action = f"speaking with {tone or 'clear'} delivery"
                        actions[cast_id] = spoken_action
                        movements[cast_id] = spoken_action
                        acting_cues[cast_id] = spoken_action
                        postures[cast_id] = _manifest_infer_posture(spoken_action)
                        screen_positions[cast_id] = _manifest_screen_position("", len(frame_cast_ids) - 1)
                        facing[cast_id] = "toward_camera"
                        eyes[cast_id] = "toward_listener"
                        state_tags_by_cast[cast_id] = state_tags_by_cast.get(cast_id, "base")
                        active_ages_by_cast[cast_id] = active_ages_by_cast.get(cast_id, "")
                        action_phrases.append(f"{cast_id} {spoken_action}")
                    voice_quality[cast_id] = tone or "speaking clearly"
                    frame_roles[cast_id] = "subject"
                    emotions[cast_id] = tone or emotions.get(cast_id) or "focused"

            frame_cast_ids = list(dict.fromkeys(frame_cast_ids))
            for cast_id in frame_cast_ids:
                if authored_cast_frame_state["frame_role"].get(cast_id):
                    frame_roles[cast_id] = authored_cast_frame_state["frame_role"][cast_id]
                if authored_cast_frame_state["posture"].get(cast_id):
                    postures[cast_id] = authored_cast_frame_state["posture"][cast_id]
                if authored_cast_frame_state["eye_direction"].get(cast_id):
                    eyes[cast_id] = authored_cast_frame_state["eye_direction"][cast_id]
                if authored_cast_frame_state["looking_at"].get(cast_id):
                    looking_at[cast_id] = authored_cast_frame_state["looking_at"][cast_id]
                if authored_cast_frame_state["emotion"].get(cast_id):
                    emotions[cast_id] = authored_cast_frame_state["emotion"][cast_id]
                if authored_cast_frame_state["emotion_intensity"].get(cast_id):
                    intensities[cast_id] = authored_cast_frame_state["emotion_intensity"][cast_id]
                if authored_cast_frame_state["action"].get(cast_id):
                    actions[cast_id] = authored_cast_frame_state["action"][cast_id]
                if authored_cast_frame_state["movement"].get(cast_id):
                    movements[cast_id] = authored_cast_frame_state["movement"][cast_id]
                if authored_cast_frame_state["acting_cue"].get(cast_id):
                    acting_cues[cast_id] = authored_cast_frame_state["acting_cue"][cast_id]
            action_phrases = [
                f"{cast_id} {actions.get(cast_id, '').strip()}".strip()
                for cast_id in frame_cast_ids
                if actions.get(cast_id, "").strip()
            ]
            background_entry = (_manifest_entries(frame, "Background_Visual_Description", "Background") or [{}])[0]
            background_tags = [str(tag).strip() for tag in background_entry.get("tags") or []]
            background_visual = str(background_entry.get("value") or "").strip()
            sfx_text = _manifest_first(frame, "sfx_description", "sfx")
            atmosphere_text = _manifest_first(frame, "atmospheric_sound_description", "atmosphere")
            background_sound = (
                sfx_text
                or (_manifest_humanize_text(background_tags[0]) if background_tags else "")
                or "natural room tone"
            )
            atmosphere_sound = (
                atmosphere_text
                or (_manifest_humanize_text(background_tags[1]) if len(background_tags) > 1 else "")
                or background_sound
            )
            shot_description = _manifest_first(frame, "Shot_Description", "Shot") or "; ".join(action_phrases)
            lighting_entry = (_manifest_entries(frame, "Lighting") or [{}])[0]
            lighting_tags = [str(tag).strip() for tag in lighting_entry.get("tags") or []]
            lighting_text = str(lighting_entry.get("value") or "").strip()
            frame_emotion = _manifest_first(frame, "emotion")
            lighting_emotion = _manifest_emotion_tag(lighting_tags)
            if lighting_emotion:
                for cast_id in frame_cast_ids:
                    if emotions.get(cast_id) in {"attentive", "watchful", "focused"}:
                        emotions[cast_id] = lighting_emotion

            lighting_contract = _manifest_lighting_contract(
                lighting_tags,
                lighting_text,
                time_of_day,
                background_visual,
                shot_description,
            )
            composition_contract = _manifest_composition_contract(
                shot_description,
                background_visual,
                action_phrases,
                frame_cast_ids,
                frame_prop_ids,
                frame_location_id,
            )

            marker_parts = [
                "///",
                f"cast:{','.join(frame_cast_ids)}" if frame_cast_ids else "cam:north",
            ]
            marker_fields = [
                "cam:north",
                f"loc:{frame_location_id}" if frame_location_id else "",
                "dlg" if dialogue_blocks else "",
                "cast_states:" + ",".join(f"{cid}={state_tags_by_cast.get(cid, 'base')}" for cid in frame_cast_ids),
                (
                    "active_age:" + ",".join(
                        f"{cid}={active_ages_by_cast.get(cid, '')}"
                        for cid in frame_cast_ids
                        if active_ages_by_cast.get(cid)
                    )
                    if active_ages_by_cast
                    else ""
                ),
                "screen_position:" + ",".join(f"{cid}={screen_positions.get(cid, _manifest_screen_position('', idx))}" for idx, cid in enumerate(frame_cast_ids)),
                "looking_at:" + ",".join(f"{cid}={looking_at.get(cid, 'camera')}" for cid in frame_cast_ids),
                "facing_towards:" + ",".join(f"{cid}={facing.get(cid, 'toward_camera')}" for cid in frame_cast_ids),
                "eye_direction:" + ",".join(f"{cid}={eyes.get(cid, 'forward')}" for cid in frame_cast_ids),
                "frame_role:" + ",".join(f"{cid}={frame_roles.get(cid, 'background')}" for cid in frame_cast_ids),
                "posture:" + ",".join(f"{cid}={postures.get(cid, 'standing')}" for cid in frame_cast_ids),
                "emotion:" + ",".join(f"{cid}={_manifest_marker_assignment_value(emotions.get(cid, 'watchful'))}" for cid in frame_cast_ids),
                "emotion_intensity:" + ",".join(f"{cid}={intensities.get(cid, '0.6')}" for cid in frame_cast_ids),
                "action:" + ",".join(f"{cid}={_manifest_marker_assignment_value(actions.get(cid, 'keeps the frame continuity active'))}" for cid in frame_cast_ids),
                "movement:" + ",".join(f"{cid}={_manifest_marker_assignment_value(movements.get(cid, 'subtle motion'))}" for cid in frame_cast_ids),
                "acting_cue:" + ",".join(f"{cid}={_manifest_marker_assignment_value(acting_cues.get(cid, 'play the beat truthfully'))}" for cid in frame_cast_ids),
                "voice_quality:" + ",".join(f"{cid}={_manifest_marker_assignment_value(voice_quality.get(cid, 'quiet reacting'))}" for cid in frame_cast_ids),
                f"background_sound:{background_sound}",
                f"background_action:{background_visual or shot_description}",
                f"ambient_motion:{atmosphere_sound}",
                f"suggested_duration:{_manifest_contract_duration(dialogue_lines)}",
            ]
            creative_lines.append(" | ".join([marker_parts[0] + " " + marker_parts[1], *[part for part in marker_fields if part]]))

            prose_parts = [shot_description]
            if background_visual:
                prose_parts.append(f"Background: {background_visual}")
            if action_phrases:
                prose_parts.append("Blocking: " + "; ".join(action_phrases))
            creative_lines.append(" ".join(part for part in prose_parts if part).strip() or f"Frame {global_frame_index}.")
            for speaker, tone, line in dialogue_blocks:
                creative_lines.append(speaker.upper())
                if tone:
                    creative_lines.append(f"({tone})")
                creative_lines.append(f"    {line}")

            creative_lines.append(f"///FRAME_CONTRACT: beat_id={scene_id} | local_frame={local_frame_index}")
            duration = _manifest_contract_duration(dialogue_lines)
            visual_flow = "dialogue" if dialogue_blocks else ("action" if action_phrases else "establishment")
            directing_contract = _manifest_directing_contract(
                frame_cast_ids=frame_cast_ids,
                frame_prop_ids=frame_prop_ids,
                dialogue_blocks=dialogue_blocks,
                actions=actions,
                emotions=emotions,
                shot_description=shot_description,
                background_visual=background_visual,
                background_sound=background_sound,
                atmosphere_sound=atmosphere_sound,
                composition=composition_contract,
                lighting=lighting_contract,
                visual_flow=visual_flow,
            )
            contract_lines = {
                "action_summary": "; ".join(action_phrases) or shot_description,
                "video_optimized_prompt_block": " ".join(part for part in [shot_description, background_visual, lighting_text] if part),
                "suggested_duration": str(duration),
                "visual_flow_element": visual_flow,
                "emotion": frame_emotion or lighting_emotion,
                "shot_description": _join_prompt_parts(
                    shot_description or "medium shot",
                    composition_contract["angle"],
                    composition_contract["movement"],
                    composition_contract["focus"],
                    composition_contract["grouping"],
                    composition_contract["blocking"],
                    *directing_contract.values(),
                ),
                "lighting": _join_prompt_parts(
                    lighting_text,
                    lighting_contract["direction"],
                    lighting_contract["quality"],
                    lighting_contract["color_temp"],
                    lighting_contract["motivated_source"],
                    lighting_contract["shadow_behavior"],
                ),
                "background_visual_description": _join_prompt_parts(
                    background_visual or shot_description,
                    atmosphere_sound,
                    # Three-plane depth line from REAL content (the May-era
                    # camera-distance treatment): cast + action own the
                    # foreground plane and the location owns the midground —
                    # the old "foreground subjects" token line shipped raw
                    # location ids and taught the model nothing about depth.
                    "foreground "
                    + (
                        "; ".join(
                            part
                            for part in (
                                f"{cid.removeprefix('cast_')} {str(actions.get(cid) or '').strip()}".strip()
                                for cid in frame_cast_ids[:2]
                            )
                            if part
                        )
                        or "subjects"
                    )
                    + f"; midground {location_tag or frame_location_id}; background environment",
                ),
                "sfx_description": background_sound,
                "atmospheric_sound_description": atmosphere_sound,
                "dialogue.coverage": "primary" if dialogue_blocks else "none",
            }
            for key, value in contract_lines.items():
                creative_lines.append(f"| {key}: {value}")
            for cid in frame_cast_ids:
                creative_lines.extend([
                    f"| cast.{cid}.active_state_tag: {state_tags_by_cast.get(cid, 'base')}",
                    f"| cast.{cid}.active_age: {active_ages_by_cast.get(cid, '')}",
                    f"| cast.{cid}.frame_role: {frame_roles.get(cid, 'background')}",
                    f"| cast.{cid}.posture: {postures.get(cid, 'standing')}",
                    f"| cast.{cid}.screen_position: {screen_positions.get(cid, 'frame_center')}",
                    f"| cast.{cid}.looking_at: {looking_at.get(cid, 'camera')}",
                    f"| cast.{cid}.facing_direction: {facing.get(cid, 'toward_camera')}",
                    f"| cast.{cid}.eye_direction: {eyes.get(cid, 'forward')}",
                    f"| cast.{cid}.emotion: {emotions.get(cid, 'attentive')}",
                    f"| cast.{cid}.emotion_intensity: {intensities.get(cid, '0.6')}",
                    f"| cast.{cid}.action: {actions.get(cid, 'holds position')}",
                    f"| cast.{cid}.movement: {movements.get(cid, 'subtle motion')}",
                    f"| cast.{cid}.acting_cue: {acting_cues.get(cid, 'play the beat truthfully')}",
                    f"| cast.{cid}.voice_quality: {voice_quality.get(cid, 'silent')}",
                ])
            for prop_id, holder, state_tag, condition_or_action in prop_contracts:
                creative_lines.extend([
                    f"| prop.{prop_id}.frame_role: active_held" if holder else f"| prop.{prop_id}.frame_role: passive_present",
                    f"| prop.{prop_id}.holder_cast_id: {holder}",
                    f"| prop.{prop_id}.active_state_tag: {state_tag or 'base'}",
                    f"| prop.{prop_id}.state: {state_tag or 'base'}",
                    f"| prop.{prop_id}.spatial_position: {condition_or_action or 'visible'}",
                    f"| prop.{prop_id}.screen_position: frame_center",
                    f"| prop.{prop_id}.condition: {condition_or_action or 'visible'}",
                    f"| prop.{prop_id}.condition_or_action: {condition_or_action or 'visible'}",
                ])
            if frame_location_id:
                creative_lines.extend([
                    f"| location.{frame_location_id}.atmosphere_override: {background_visual or atmosphere_sound}",
                    f"| location.{frame_location_id}.lighting_override: {lighting_text or 'ambient diffused light'}",
                ])

    return creative_lines


def _manifest_legacy_from_document(text: str, warnings: list[str]) -> tuple[str, str]:
    """Translate Manifest_Agent_Prompt language into legacy parser text in memory."""
    doc = _parse_manifest_document(text)
    name_map, cast_meta, loc_meta, prop_meta = _manifest_build_name_map(doc)
    skeleton_lines = _manifest_translate_entities(doc, name_map, cast_meta, loc_meta, prop_meta)
    creative_lines = _manifest_translate_beats(doc, name_map, cast_meta, loc_meta, prop_meta, warnings, skeleton_lines)
    if not doc.get("beats"):
        warnings.append("WARN: manifest.md has no ///Beats sections")
    return "\n".join(skeleton_lines).strip() + "\n", "\n".join(creative_lines).strip() + "\n"



def _merge_main_slash_fields(fields: dict[str, str], raw_tag: str, owned_block: str) -> dict[str, str]:
    # Remove embedded records first; their `/:` fields belong to the child
    # `//:` item, not the parent `///` tag.
    parent_text = raw_tag + "\n" + re.sub(r"\[\s*//:\s*[\w\-]+.*?\]", "", owned_block or "", flags=re.DOTALL)
    merged = dict(fields)
    for key, value in _parse_slash_field_pairs(parent_text).items():
        merged.setdefault(key, value)
    return merged


def _parse_hair(value: str) -> tuple[str, str, str]:
    """Parse hair field: 'length,style,color' → (hair_length, hair_style, hair_color)."""
    parts = [v.strip() for v in value.split(',')]
    return (
        parts[0] if len(parts) > 0 else "",
        parts[1] if len(parts) > 1 else "",
        parts[2] if len(parts) > 2 else "",
    )


def _resolve_cast_id(name: str, name_map: dict[str, str], warnings: list[str]) -> str:
    """Resolve a display name to a cast_id.

    Tries exact match → slug match → prefix match.
    Generates a fallback and warns if unresolvable.
    """
    raw = (name or "").strip()
    normalized = raw.lower()
    slug = _slugify(raw)
    compact = _compact_token(raw)
    cast_name_map = {
        key: val
        for key, val in name_map.items()
        if isinstance(val, str) and val.startswith("cast_")
    }
    cast_ids_seen = set(cast_name_map.values())

    # If the caller handed us a canonical cast_id, trust it and self-register
    # in name_map so downstream lookups hit the fast path. Previously the
    # fallback at the bottom of this function re-prefixed 'cast_ej' → 'cast_cast_ej'
    # (Dana audit Apr 23), which silently corrupted any graph write that
    # happened to carry an already-resolved id through this helper.
    if normalized.startswith("cast_") and re.fullmatch(r"cast_[a-z0-9_]+", normalized):
        if normalized in cast_ids_seen:
            return normalized
        # Unknown but canonical-looking — accept it, register so future lookups
        # by the same string don't fall through here again, and move on without
        # a WARN (the id itself is well-formed).
        name_map.setdefault(normalized, normalized)
        return normalized

    for token in (normalized, slug, compact):
        if token and token in cast_name_map:
            return cast_name_map[token]

    exact_compact_ids = sorted({
        val for key, val in cast_name_map.items() if _compact_token(key) == compact
    })
    if exact_compact_ids:
        if len(exact_compact_ids) > 1:
            warnings.append(
                f"WARN: name '{name}' matches multiple cast ids "
                f"{exact_compact_ids} — resolved to '{exact_compact_ids[0]}'"
            )
        return exact_compact_ids[0]

    # Fuzzy resolution (audit G3): collect ALL prefix/substring candidates and
    # rank prefix > substring, then closest-length (most specific) key. Ties
    # between distinct cast ids resolve deterministically (sorted) with a WARN
    # instead of silently taking dict order ("Sarah" → "Sarah's Mother").
    if compact:
        # cast_id -> best (rank, length_distance); rank 0 = prefix, 1 = substring
        candidate_scores: dict[str, tuple[int, int]] = {}
        for key, val in cast_name_map.items():
            key_compact = _compact_token(key)
            if not key_compact:
                continue
            score: tuple[int, int] | None = None
            if len(compact) >= 3 and (
                key_compact.startswith(compact) or compact.startswith(key_compact)
            ):
                score = (0, abs(len(key_compact) - len(compact)))
            elif min(len(compact), len(key_compact)) >= 5 and (
                compact in key_compact or key_compact in compact
            ):
                score = (1, abs(len(key_compact) - len(compact)))
            if score is None:
                continue
            best = candidate_scores.get(val)
            if best is None or score < best:
                candidate_scores[val] = score
        if candidate_scores:
            best_score = min(candidate_scores.values())
            best_ids = sorted(
                cid for cid, score in candidate_scores.items() if score == best_score
            )
            if len(best_ids) > 1:
                warnings.append(
                    f"WARN: name '{name}' ties between cast ids {best_ids} — "
                    f"resolved deterministically to '{best_ids[0]}'"
                )
            return best_ids[0]

    if normalized in name_map and str(name_map[normalized]).startswith("cast_"):
        return name_map[normalized]

    generated_slug = slug or compact or "unknown"
    # Final guard: never produce cast_cast_*. If the fallback slug itself
    # already starts with 'cast_' (which happens when the caller hands us a
    # mangled id like 'cast_unknown_name'), strip the redundant prefix.
    if generated_slug.startswith("cast_"):
        generated_slug = generated_slug[len("cast_"):] or "unknown"
    generated = f"cast_{generated_slug}"
    warnings.append(f"WARN: name '{name}' not in name_map — generated id '{generated}'")
    return generated


def _resolve_attention_target(
    target: str,
    name_map: dict[str, str],
    warnings: list[str],
) -> str:
    """Resolve a looking_at target to a stable graph token when possible."""
    normalized = target.strip()
    if not normalized:
        return normalized
    lowered = normalized.lower()
    if lowered in {"camera", "distance"}:
        return lowered
    if normalized.startswith(("cast_", "prop_", "loc_")):
        return normalized
    if lowered in name_map and str(name_map[lowered]).startswith(("cast_", "prop_", "loc_")):
        return str(name_map[lowered])

    slug = _slugify(normalized)
    if slug in name_map and str(name_map[slug]).startswith(("cast_", "prop_", "loc_")):
        return str(name_map[slug])

    compact = _compact_token(normalized)
    if compact in name_map and str(name_map[compact]).startswith(("cast_", "prop_", "loc_")):
        return str(name_map[compact])

    candidate = _resolve_cast_id(normalized, name_map, [])
    if candidate.startswith("cast_") and candidate in set(name_map.values()):
        return candidate
    return normalized


def _parse_named_assignments(
    raw: str,
    name_map: dict[str, str],
    warnings: list[str],
    *,
    value_resolver=None,
) -> dict[str, str]:
    """Parse `Display Name=value` CSV assignments into cast_id keyed maps."""
    parsed: dict[str, str] = {}
    if not raw:
        return parsed
    for pair in raw.split(','):
        pair = pair.strip()
        if not pair or '=' not in pair:
            continue
        raw_name, _, raw_value = pair.partition('=')
        cast_id = _resolve_cast_id(raw_name.strip(), name_map, warnings)
        value = raw_value.strip()
        if value_resolver:
            value = value_resolver(value, name_map, warnings)
        parsed[cast_id] = value
    return parsed


def _display_name_from_cast_id(cast_id: str) -> str:
    raw = cast_id.removeprefix("cast_")
    if not raw:
        return cast_id
    return " ".join(part.capitalize() for part in raw.split("_"))


def _normalize_dialogue_speaker(raw_speaker: str) -> str:
    speaker = re.sub(r'\s*\([^)]*\)\s*$', '', raw_speaker.strip())
    speaker = re.sub(r'\s+', ' ', speaker)
    if not speaker:
        return speaker
    return " ".join(part.capitalize() for part in speaker.lower().split())


def _extract_inline_dialogue_blocks(
    source_text: str,
    name_map: dict[str, str],
    warnings: list[str],
) -> list[dict[str, str]]:
    """Extract screenplay-style dialogue blocks embedded inside a frame's prose.

    Expected shape inside a `dlg` frame:
        ACTION LINE(S)
                        SPEAKER
              (optional parenthetical)
            Spoken line continues here.

    Returns zero or more dicts with speaker/cast_id/raw_line/perf.
    """
    blocks: list[dict[str, str]] = []
    for match in RE_DIALOGUE_BLOCK.finditer(source_text):
        raw_speaker = match.group(1).strip()
        perf = (match.group(2) or "").strip()
        spoken_block = match.group(3)
        raw_line = " ".join(
            line.strip()
            for line in spoken_block.splitlines()
            if line.strip()
        ).strip()
        if not raw_line:
            continue

        speaker = _normalize_dialogue_speaker(raw_speaker)
        cast_id = _resolve_cast_id(speaker, name_map, warnings)
        blocks.append({
            "speaker": speaker,
            "cast_id": cast_id,
            "raw_line": raw_line,
            "perf": perf,
        })
    return blocks


# Tokens that must never become standalone remote-reference name candidates
# (audit G15: "The Stranger" used to contribute the candidate "the").
_REFERENCE_NAME_STOPWORDS = frozenset({
    "the", "a", "an", "and", "of", "old", "young", "big", "little",
    "mr", "mrs", "ms", "miss", "dr", "sir", "lady", "lord", "aunt", "uncle",
})


def _remote_reference_candidates(raw_name: str) -> set[str]:
    """Name tokens eligible for the phone/voice remote-reference heuristic.

    The full cleaned name and its compact form always qualify; the bare first
    word only qualifies when it is a real name token — at least 4 chars and
    not a stopword/article/honorific (audit G15).
    """
    cleaned = re.sub(r'\s+', ' ', (raw_name or "").strip()).lower()
    if not cleaned:
        return set()
    candidates = {cleaned}
    compact = _compact_token(raw_name)
    if compact:
        candidates.add(compact)
    first = cleaned.split()[0]
    if len(first) >= 4 and first not in _REFERENCE_NAME_STOPWORDS:
        candidates.add(first)
    return candidates


def _is_remote_referenced(lower_text: str, token: str) -> bool:
    """True when `token` appears in an actual remote-audio construction.

    Requires the name token at a word boundary AND the call cue in the same
    clause ("a call from Sarah", "Sarah on speaker") rather than matching
    "from <token>" anywhere in a paragraph that mentions a call elsewhere.
    """
    if not token:
        return False
    escaped = re.escape(token)
    return bool(
        re.search(rf"\bcall from {escaped}\b", lower_text)
        or re.search(rf"\b(?:call|calls|calling|voicemail)\b[^.!?\n]{{0,60}}\bfrom {escaped}\b", lower_text)
        or re.search(rf"\b{escaped} on speaker\b", lower_text)
    )


def _infer_referenced_cast_ids(
    source_text: str,
    cast_name_pairs: list[tuple[str, str]],
) -> set[str]:
    """Detect explicitly non-visible cast mentioned in phone/voice contexts."""
    lower = source_text.lower()
    remote_audio_tokens = ("phone", "call", "speakerphone", "voicemail", "on speaker")
    if not lower or not any(token in lower for token in remote_audio_tokens):
        return set()

    referenced: set[str] = set()
    for raw_name, cast_id in cast_name_pairs:
        if any(
            _is_remote_referenced(lower, token)
            for token in _remote_reference_candidates(raw_name)
        ):
            referenced.add(cast_id)
    return referenced


def _resolve_narrative_role(role_str: str) -> NarrativeRole:
    mapping: dict[str, NarrativeRole] = {
        "protagonist": NarrativeRole.PROTAGONIST,
        "antagonist":  NarrativeRole.ANTAGONIST,
        "mentor":      NarrativeRole.MENTOR,
        "ally":        NarrativeRole.ALLY,
        "catalyst":    NarrativeRole.CATALYST,
        "supporting":  NarrativeRole.SUPPORTING,
        "background":  NarrativeRole.BACKGROUND,
    }
    return mapping.get(role_str.lower().strip(), NarrativeRole.SUPPORTING)


def _resolve_time_of_day(tod_str: str) -> Optional[TimeOfDay]:
    mapping: dict[str, TimeOfDay] = {
        "dawn":      TimeOfDay.DAWN,
        "morning":   TimeOfDay.MORNING,
        "midday":    TimeOfDay.MIDDAY,
        "afternoon": TimeOfDay.AFTERNOON,
        "evening":   TimeOfDay.DUSK,
        "dusk":      TimeOfDay.DUSK,
        "night":     TimeOfDay.NIGHT,
    }
    return mapping.get(tod_str.lower().strip())


# ═══════════════════════════════════════════════════════════════════════════════
# STEP 1 — SKELETON PARSING
# ═══════════════════════════════════════════════════════════════════════════════

def extract_cast_tags(skeleton_text: str, warnings: list[str]) -> list[CastNode]:
    """Extract CastNode list from ///CAST tags in the skeleton."""
    nodes: list[CastNode] = []
    seen_name_tokens: dict[str, str] = {}

    for m in RE_CAST_TAG.finditer(skeleton_text):
        raw = m.group(1)
        embedded_block = _block_after_tag(skeleton_text, m.end())
        fields = _merge_main_slash_fields(_parse_tag_fields(raw), raw, embedded_block)

        cast_id = fields.get('id', '').strip()
        source_name = fields.get('name', '').strip()
        name = _clean_cast_display_name(source_name, cast_id, warnings)
        if not cast_id or not name:
            warnings.append(f"WARN: CAST tag missing id or name: {raw[:100]}")
            continue

        hair_length, hair_style, hair_color = _parse_hair(fields.get('hair', ''))
        age    = fields.get('age', '')
        gender = fields.get('gender', '')
        build  = fields.get('build', '')
        skin   = fields.get('skin', '')

        identity = CastIdentity(
            age_descriptor=age or None,
            gender=gender or None,
            ethnicity=fields.get("ethnicity") or None,
            head=_field_alias(fields, "head"),
            eyes=_field_alias(fields, "eyes", "eye"),
            hair=hair_color or hair_style or hair_length or _field_alias(fields, "hair_text"),
            face=_field_alias(fields, "face"),
            build=build or None,
            stature=_field_alias(fields, "stature"),
            upperbody=_field_alias(fields, "upperbody", "upper_body"),
            lowerbody=_field_alias(fields, "lowerbody", "lower_body"),
            skin=skin or None,
            hair_length=hair_length or None,
            hair_style=hair_style or None,
            hair_color=hair_color or None,
            footwear=fields.get('footwear') or None,
        )

        # state_tags: "base" always implied; each listed tag gets a CastStateVariant
        state_variants: dict[str, CastStateVariant] = {
            "base": CastStateVariant(parent_node_id=cast_id, state_tag="base", derived_from="base"),
        }
        for tag in _parse_csv(fields.get('state_tags', '')):
            if tag and tag != 'base':
                state_variants[tag] = CastStateVariant(parent_node_id=cast_id, state_tag=tag, derived_from="base")
        for variant_fields in _parse_embedded_slash_fields(embedded_block, ("variants", "variant")):
            parent_age = _manifest_norm_key(
                _field_alias(variant_fields, "parent_age_id", "parent_age", "age_id", "age_tag")
            )
            if parent_age and parent_age != "default":
                continue
            raw_tag = (
                variant_fields.get("state_tag")
                or variant_fields.get("tag")
                or variant_fields.get("name")
                or ""
            )
            tag = _slugify(raw_tag)
            if not tag:
                continue
            details = [
                variant_fields.get("description") or "",
                variant_fields.get("appearance") or "",
                variant_fields.get("clothing") or "",
                variant_fields.get("hair") or "",
                variant_fields.get("eye") or variant_fields.get("eyes") or "",
                variant_fields.get("build") or "",
                variant_fields.get("age") or "",
            ]
            description = "; ".join(part for part in (d.strip() for d in details) if part)
            state_variants[tag] = CastStateVariant(
                parent_node_id=cast_id,
                state_tag=tag,
                summary=(variant_fields.get("summary") or "").strip(),
                description=description,
                clothing=_field_alias(variant_fields, "clothing", "wardrobe"),
                top=_field_alias(variant_fields, "top"),
                bottom=_field_alias(variant_fields, "bottom"),
                headwear=_field_alias(variant_fields, "headwear", "head_ware", "head-ware"),
                footwear=_field_alias(variant_fields, "footwear", "foot_ware", "foot-ware"),
                accessory=_field_alias(variant_fields, "accessory", "accessories"),
                condition=_field_alias(variant_fields, "condition"),
                derived_from="base",
            )

        # PR-86 schema additions: lift `/:species_<tag>` and `/:age_<value>`
        # into the new top-level CastNode fields. Falls back cleanly when
        # the manifest agent didn't emit them — `species` defaults to
        # "human", `age` defaults to "" and the legacy
        # `identity.age_descriptor` still carries the same value for
        # back-compat readers.
        cast_species = (fields.get("species") or "").strip() or "human"
        cast_age = (age or "").strip()
        # Age variants — bracketed `[//:age ...]` blocks emitted by
        # `_manifest_translate_entities` per child node. Each becomes a
        # `CastAgeVariant` entry on `CastNode.age_variants`. The
        # `owner` field stays empty in the common case (the variant
        # belongs to its containing cast); only populated when the
        # manifest agent declares cross-cast ownership.
        from pipeline.graph.schema_support import CastAgeVariant
        age_variants: dict[str, CastAgeVariant] = {}
        for age_fields in _parse_embedded_slash_fields(embedded_block, ("age", "ages")):
            tag = (age_fields.get("tag") or age_fields.get("id") or "").strip()
            if not tag:
                continue
            age_variants[tag] = CastAgeVariant(
                tag=tag,
                owner=(age_fields.get("owner") or "").strip(),
                summary=(age_fields.get("summary") or age_fields.get("description") or "").strip(),
                height=(age_fields.get("height") or "").strip(),
                build=(age_fields.get("build") or "").strip(),
                hair_length=(age_fields.get("hair_length") or "").strip(),
                hair_color=(age_fields.get("hair_color") or "").strip(),
            )
        for age_state_fields in _parse_embedded_slash_fields(embedded_block, ("age_state", "age_states")):
            parent_age = _manifest_norm_key(
                _field_alias(age_state_fields, "parent_age_id", "parent_age", "age_id", "age_tag")
            )
            if not parent_age:
                parent_age = "default"
            raw_tag = (
                age_state_fields.get("state_tag")
                or age_state_fields.get("tag")
                or age_state_fields.get("id")
                or age_state_fields.get("name")
                or ""
            )
            tag = _slugify(raw_tag)
            if not tag:
                continue
            if parent_age not in age_variants:
                age_variants[parent_age] = CastAgeVariant(tag=parent_age)
            details = [
                age_state_fields.get("description") or "",
                age_state_fields.get("appearance") or "",
                age_state_fields.get("clothing") or "",
                age_state_fields.get("hair") or "",
                age_state_fields.get("eye") or age_state_fields.get("eyes") or "",
                age_state_fields.get("build") or "",
            ]
            description = "; ".join(part for part in (d.strip() for d in details) if part)
            age_variants[parent_age].states[tag] = CastStateVariant(
                parent_node_id=cast_id,
                state_tag=tag,
                summary=(age_state_fields.get("summary") or "").strip(),
                description=description,
                clothing=_field_alias(age_state_fields, "clothing", "wardrobe"),
                top=_field_alias(age_state_fields, "top"),
                bottom=_field_alias(age_state_fields, "bottom"),
                headwear=_field_alias(age_state_fields, "headwear", "head_ware", "head-ware"),
                footwear=_field_alias(age_state_fields, "footwear", "foot_ware", "foot-ware"),
                accessory=_field_alias(age_state_fields, "accessory", "accessories"),
                condition=_field_alias(age_state_fields, "condition"),
                derived_from="base",
            )
        node = CastNode(
            cast_id=cast_id,
            name=name,
            display_name=name,
            source_name=source_name or name,
            species=cast_species,
            age=cast_age,
            summary=(fields.get("summary") or "").strip(),
            identity=identity,
            personality=", ".join(_parse_csv(fields.get('personality', ''))),
            role=_resolve_narrative_role(fields.get('role', 'supporting')),
            arc_summary=fields.get('arc', ''),
            story_summary=fields.get('summary') or fields.get('description', ''),
            state_variants=state_variants,
            age_variants=age_variants,
            provenance=_make_provenance(raw),
        )
        _stamp_initial_fields(node, raw, fields)
        nodes.append(node)

        compact_name = _compact_token(name)
        for seen_compact, seen_cast_id in seen_name_tokens.items():
            if compact_name == seen_compact or _edit_distance_le_one(compact_name, seen_compact):
                warnings.append(
                    f"WARN: cast names for {cast_id} ({name}) and {seen_cast_id} look like near-duplicates"
                )
                break
        if compact_name:
            seen_name_tokens.setdefault(compact_name, cast_id)

    return nodes


def extract_location_tags(
    skeleton_text: str,
    warnings: list[str],
) -> tuple[list[LocationNode], list[SubLocationNode]]:
    """Extract root LocationNodes and child SubLocationNodes from location tags."""
    root_locations: dict[str, LocationNode] = {}
    sublocations: dict[str, SubLocationNode] = {}
    loc_lookup: dict[str, LocationNode | SubLocationNode] = {}

    def location_kwargs(fields: dict[str, str]) -> dict[str, str]:
        return {
            "summary": fields.get("summary", ""),
            "description": fields.get("description", ""),
            "size": _field_alias(fields, "size"),
            "structures": _field_alias(fields, "structures", "structure"),
            "appearance": _field_alias(fields, "appearance", "description"),
            **_direction_fields_from_tag_fields(fields),
        }

    def add_root(loc_id: str, name: str, fields: dict[str, str], raw: str) -> None:
        node = LocationNode(
            location_id=loc_id,
            name=name,
            **location_kwargs(fields),
            provenance=_make_provenance(raw),
        )
        _stamp_initial_fields(node, raw, fields)
        root_locations[loc_id] = node
        loc_lookup[loc_id] = node

    def add_sub(
        sub_id: str,
        name: str,
        parent_id: str,
        fields: dict[str, str],
        raw: str,
    ) -> None:
        node = SubLocationNode(
            location_id=sub_id,
            name=name,
            parent_location_id=parent_id,
            **location_kwargs(fields),
            provenance=_make_provenance(raw),
        )
        _stamp_initial_fields(node, raw, fields)
        sublocations[sub_id] = node
        loc_lookup[sub_id] = node

    # First pass: root locations and explicit child sublocations.
    for m in RE_LOCATION_TAG.finditer(skeleton_text):
        raw = m.group(1)
        embedded_block = _block_after_tag(skeleton_text, m.end())
        fields = _merge_main_slash_fields(_parse_tag_fields(raw), raw, embedded_block)

        loc_id = fields.get("id", "").strip()
        name = fields.get("name", "").strip()
        if not loc_id or not name:
            warnings.append(f"WARN: LOCATION tag missing id or name: {raw[:100]}")
            continue

        parent_raw = (fields.get("parent") or "").strip()
        if parent_raw and parent_raw == loc_id:
            warnings.append(
                f"WARN: LOCATION '{loc_id}' declares itself as its own parent; ignoring parent field."
            )
            parent_raw = ""
        if parent_raw:
            add_sub(loc_id, name, parent_raw, fields, raw)
        else:
            add_root(loc_id, name, fields, raw)

        for index, sub_fields in enumerate(
            _parse_embedded_slash_fields(
                embedded_block,
                ("sublocations", "sublocation", "variants", "variant"),
            ),
            start=1,
        ):
            sub_name = (sub_fields.get("name") or sub_fields.get("title") or "").strip()
            if not sub_name:
                warnings.append(f"WARN: LOCATION '{loc_id}' has embedded sublocation without /:name")
                continue
            sub_id = (
                sub_fields.get("id")
                or sub_fields.get("location_id")
                or f"{loc_id}_{_slugify(sub_name) or index}"
            ).strip()
            if sub_id in loc_lookup:
                continue
            parent_location_id = (
                sub_fields.get("parent_location_id")
                or sub_fields.get("parent_location")
                or loc_id
            ).strip()
            add_sub(sub_id, sub_name, parent_location_id or loc_id, sub_fields, str(sub_fields))

        # PR-86 landmarks. The doc translator emits one
        # `[//:landmark /:parent_sublocation=<sub_id> /:tag=... ]` per
        # landmark on a sub-location. Lift each into a `LandmarkRecord`
        # on the right `SubLocationNode.landmarks` list.
        from pipeline.graph.schema_support import LandmarkRecord
        for lm_fields in _parse_embedded_slash_fields(
            embedded_block, ("landmark", "landmarks")
        ):
            parent_sub = (
                lm_fields.get("parent_sublocation_id")
                or lm_fields.get("parent_sublocation")
                or ""
            ).strip()
            lm_tag = (lm_fields.get("tag") or lm_fields.get("id") or "").strip()
            if not parent_sub or not lm_tag:
                continue
            target = sublocations.get(parent_sub)
            if target is None:
                # parent_sublocation didn't resolve to a known sub —
                # surface as a warning rather than dropping silently.
                warnings.append(
                    f"WARN: landmark '{lm_tag}' references unknown sublocation '{parent_sub}'"
                )
                continue
            target.landmarks.append(LandmarkRecord(
                tag=lm_tag,
                visual_description=(lm_fields.get("visual_description") or lm_fields.get("description") or "").strip(),
                wall_or_floor=(lm_fields.get("wall_or_floor") or lm_fields.get("placement") or "").strip(),
                fixed_or_movable=(lm_fields.get("fixed_or_movable") or lm_fields.get("mobility") or "").strip(),
            ))

    # Second pass: attach flat direction strings from ///LOCATION_DIR tags.
    for m in RE_LOCATION_DIR.finditer(skeleton_text):
        raw = m.group(1)
        fields = _merge_main_slash_fields(
            _parse_tag_fields(raw),
            raw,
            _block_after_tag(skeleton_text, m.end()),
        )

        loc_id = fields.get("id", "").strip()
        direction = _manifest_norm_key(fields.get("direction", ""))
        attr = _LOCATION_DIRECTION_ATTRS.get(direction)

        if loc_id not in loc_lookup:
            warnings.append(f"WARN: LOCATION_DIR references unknown location '{loc_id}'")
            continue
        if not attr:
            warnings.append(
                f"WARN: LOCATION_DIR has unknown direction '{fields.get('direction', '')}' for '{loc_id}'"
            )
            continue

        blob = _location_direction_blob(fields)
        if blob:
            setattr(loc_lookup[loc_id], attr, blob)

    # Third pass: validate sublocation parent references. An unresolvable
    # parent degrades the child to a root location so Phase 4 still renders.
    for sub_id, sublocation in list(sublocations.items()):
        if sublocation.parent_location_id in root_locations:
            continue
        warnings.append(
            f"WARN: LOCATION '{sublocation.location_id}' references unknown parent "
            f"'{sublocation.parent_location_id}'; treating as a root location."
        )
        root = LocationNode(
            location_id=sublocation.location_id,
            name=sublocation.name,
            description=sublocation.description,
            summary=sublocation.summary,
            size=sublocation.size,
            structures=sublocation.structures,
            appearance=sublocation.appearance,
            northfacing=sublocation.northfacing,
            southfacing=sublocation.southfacing,
            eastfacing=sublocation.eastfacing,
            westfacing=sublocation.westfacing,
            exterior_view=sublocation.exterior_view,
            provenance=sublocation.provenance,
            field_provenance=dict(sublocation.field_provenance or {}),
        )
        root_locations[sub_id] = root
        loc_lookup[sub_id] = root
        del sublocations[sub_id]

    for node in list(root_locations.values()) + list(sublocations.values()):
        _backfill_location_direction_fields(node)

    return list(root_locations.values()), list(sublocations.values())


def extract_prop_tags(skeleton_text: str, warnings: list[str]) -> list[PropNode]:
    """Extract PropNode list from ///PROP tags."""
    nodes: list[PropNode] = []

    for m in RE_PROP_TAG.finditer(skeleton_text):
        raw = m.group(1)
        embedded_block = _block_after_tag(skeleton_text, m.end())
        fields = _merge_main_slash_fields(_parse_tag_fields(raw), raw, embedded_block)

        prop_id = fields.get('id', '').strip()
        name    = fields.get('name', '').strip()
        if not prop_id or not name:
            warnings.append(f"WARN: PROP tag missing id or name: {raw[:100]}")
            continue

        embedded_variants = _parse_embedded_slash_fields(embedded_block, ("variants", "variant"))
        prop_state_variants: dict[str, PropStateVariant] = {}
        for variant in embedded_variants:
            raw_tag = variant.get("state_tag") or variant.get("tag") or variant.get("name") or ""
            tag = _slugify(raw_tag)
            if not tag:
                continue
            prop_state_variants[tag] = PropStateVariant(
                parent_node_id=prop_id,
                state_tag=tag,
                name=variant.get("name") or tag,
                summary=variant.get("summary") or "",
                description=variant.get("description") or "",
                appearance=variant.get("appearance") or variant.get("description") or "",
                operation=variant.get("operation") or "",
                use=_field_alias(variant, "use", "operation"),
                derived_from="base",
            )
        variant_summary = "; ".join(
            " / ".join(
                part for part in (
                    variant.get("name") or "",
                    variant.get("appearance") or variant.get("description") or "",
                    variant.get("operation") or "",
                )
                if part
            )
            for variant in embedded_variants
        )
        prop_summary = "; ".join(
            part
            for part in [
                fields.get('story_summary') or fields.get('summary') or fields.get('description', ''),
                variant_summary,
            ]
            if part
        )

        node = PropNode(
            prop_id=prop_id,
            name=name,
            description=fields.get('description', ''),
            summary=fields.get('summary', ''),
            appearance=_field_alias(fields, "appearance", "description"),
            use=_field_alias(fields, "use", "operation"),
            states=_parse_csv(_field_alias(fields, "states")),
            story_summary=prop_summary,
            state_variants=prop_state_variants,
            provenance=_make_provenance(raw),
        )
        _stamp_initial_fields(node, raw, fields)
        nodes.append(node)

    return nodes


def _first_setting_field(fields: dict[str, str], *names: str) -> str:
    for name in names:
        value = str(fields.get(name) or "").strip()
        if value:
            return value
    return ""


def extract_setting_tag(skeleton_text: str, warnings: list[str]) -> WorldContext:
    """Extract project-level world context from a slash-outline ///SETTING tag."""
    match = next(RE_SETTING_TAG.finditer(skeleton_text), None)
    if match is None:
        return WorldContext()

    raw = match.group(1)
    embedded_block = _block_after_tag(skeleton_text, match.end())
    fields = _merge_main_slash_fields(_parse_tag_fields(raw), raw, embedded_block)

    principles: list[str] = []
    for item in _parse_embedded_slash_fields(embedded_block, ("principles", "principle")):
        label = item.get("name") or item.get("description") or item.get("visuals") or "principle"
        parts = [
            item.get("description") or "",
            f"visuals: {item.get('visuals')}" if item.get("visuals") else "",
            f"capabilities: {item.get('capabilities') or item.get('capabilites')}"
            if (item.get("capabilities") or item.get("capabilites")) else "",
        ]
        summary = "; ".join(part for part in (p.strip() for p in parts) if part)
        principles.append(f"{label}: {summary}" if summary and label != summary else summary or label)

    world_description = _first_setting_field(
        fields,
        "world_description",
        "world_descriptions",
        "description",
        "world",
    )
    year_or_period = _first_setting_field(fields, "year", "current_period", "period", "era")
    # PR-86 schema addition: lift `//:Species` blocks into structured
    # `species_records`. The manifest agent emits these only when a cast
    # declares `/:species=<tag>` with a non-`human` value.
    from pipeline.graph.schema_support import SpeciesRecord
    species_records: list[SpeciesRecord] = []
    for item in _parse_embedded_slash_fields(embedded_block, ("species",)):
        tag = (item.get("id") or item.get("tag") or item.get("name") or "").strip()
        anatomy = (item.get("anatomy") or item.get("description") or "").strip()
        if not tag:
            continue
        species_records.append(SpeciesRecord(tag=tag, anatomy=anatomy))

    world = WorldContext(
        world_description=world_description or None,
        visuals=_first_setting_field(fields, "visuals", "visual_style", "visual_aesthetic") or None,
        era=_first_setting_field(fields, "era", "year", "period") or None,
        current_period=year_or_period or None,
        culture=_first_setting_field(fields, "culture") or None,
        technology_level=_first_setting_field(fields, "technology_level", "tech_level") or None,
        technology_items=_first_setting_field(fields, "technology_items", "technology") or None,
        social_norms=_first_setting_field(fields, "social_norms", "society") or None,
        social_structure=_first_setting_field(fields, "social_structure", "class_structure") or None,
        genre=_first_setting_field(fields, "genre") or None,
        mood=_first_setting_field(fields, "mood", "tone") or None,
        themes=_first_setting_field(fields, "themes") or None,
        architecture_style=_first_setting_field(fields, "architecture_style", "architecture") or None,
        color_palette=_first_setting_field(fields, "color_palette", "palette") or None,
        lighting_style=_first_setting_field(fields, "lighting_style", "lighting") or None,
        flora_desc=_first_setting_field(fields, "flora", "flora_desc") or None,
        principles=" | ".join(principles) or _first_setting_field(fields, "principles") or None,
        species_records=species_records,
        provenance=_make_provenance((raw + "\n" + embedded_block).strip()),
    )
    _stamp_initial_fields(world, raw, fields)
    return world


def build_name_to_id_map(
    cast_nodes: list[CastNode],
    location_nodes: list[LocationNode | SubLocationNode],
    prop_nodes: list[PropNode],
    warnings: list[str] | None = None,
) -> dict[str, str]:
    """Build display-name → entity-id lookup for name resolution.

    First-writer-wins with cast registered first (audit G3): a prop or
    location sharing a display name with a cast member must not clobber the
    cast keys — dialogue speakers and staging resolve through this map.
    Collisions are surfaced as warnings when a ``warnings`` list is given.
    """
    name_map: dict[str, str] = {}

    def _register(keys: list[str], entity_id: str) -> None:
        for key in keys:
            if not key:
                continue
            existing = name_map.get(key)
            if existing is None:
                name_map[key] = entity_id
            elif existing != entity_id and warnings is not None:
                warnings.append(
                    f"WARN: display-name key '{key}' already maps to '{existing}' — "
                    f"not overwriting with '{entity_id}'"
                )

    for n in cast_nodes:
        _register([n.name.lower().strip(), _slugify(n.name), _compact_token(n.name)], n.cast_id)
    for n in location_nodes:
        _register([n.name.lower().strip(), _slugify(n.name), _compact_token(n.name)], n.location_id)
    for n in prop_nodes:
        _register([n.name.lower().strip(), _slugify(n.name), _compact_token(n.name)], n.prop_id)
    return name_map


def parse_skeleton(skeleton_text: str, warnings: list[str]) -> dict:
    """Step 1: Parse skeleton text → entities dict.

    Returns dict with keys: cast, locations, props, name_map.
    """
    cast_nodes     = extract_cast_tags(skeleton_text, warnings)
    location_nodes, sublocation_nodes = extract_location_tags(skeleton_text, warnings)
    prop_nodes     = extract_prop_tags(skeleton_text, warnings)
    world          = extract_setting_tag(skeleton_text, warnings)
    name_map       = build_name_to_id_map(cast_nodes, [*location_nodes, *sublocation_nodes], prop_nodes, warnings)

    return {
        'cast':         cast_nodes,
        'locations':    location_nodes,
        'sublocations': sublocation_nodes,
        'props':        prop_nodes,
        'world':        world,
        'name_map':     name_map,
    }


# ═══════════════════════════════════════════════════════════════════════════════
# STEP 2 — CREATIVE OUTPUT PARSING
# ═══════════════════════════════════════════════════════════════════════════════

# ── Scene extraction ─────────────────────────────────────────────────────────

def _extract_scene_map(
    text: str,
    warnings: list[str],
    name_map: dict[str, str] | None = None,
) -> tuple[dict[str, BeatNode], list[str]]:
    """Extract the compatibility scene map from ///BEAT or ///SCENE tags.

    When ``name_map`` is provided, scene-level ``cast=`` tokens are resolved
    through the same display-name map the frame markers use (audit G10) —
    otherwise display names like "Sarah" stay raw and every downstream
    cast_present lookup misses.
    """
    scenes: dict[str, BeatNode] = {}
    scene_order: list[str] = []

    def _resolve_scene_cast(tokens: list[str]) -> list[str]:
        if name_map is None:
            return tokens
        resolved: list[str] = []
        for token in tokens:
            cast_id = _resolve_cast_id(token, name_map, warnings)
            if cast_id not in resolved:
                resolved.append(cast_id)
        return resolved

    for m in RE_SCENE_TAG.finditer(text):
        raw = m.group(1)
        fields = _parse_tag_fields(raw)

        scene_id = fields.get('id', '').strip()
        if not scene_id:
            warnings.append(f"WARN: BEAT/SCENE tag missing id: {raw[:100]}")
            continue

        if scene_id in scenes:
            continue  # deduplicate; first occurrence wins

        location_id = fields.get('location', '').strip()
        tod_str = (fields.get('time_of_day') or fields.get('time') or '').strip()
        title = (fields.get('title') or '').strip()
        beat_intent = (
            fields.get('beat_intent')
            or fields.get('scene_intent')
            or ''
        ).strip()
        entry_state = (
            fields.get('entry_state')
            or fields.get('entry_conditions')
            or ''
        ).strip()
        exit_state = (
            fields.get('exit_state')
            or fields.get('exit_conditions')
            or ''
        ).strip()
        arc_position = (fields.get('arc_position') or '').strip()
        kind_hint = (fields.get('kind_hint') or fields.get('visual_flow_element') or '').strip()
        line_text = (fields.get('line') or '').strip()
        what_happens = (fields.get('what_happens') or line_text or '').strip()
        if not line_text:
            line_text = what_happens
        dialogue_gist = (fields.get('dialogue_gist') or '').strip()
        visual_requirements: dict[str, Any] = {}
        pacing = (fields.get('pacing') or '').strip()
        if pacing:
            visual_requirements['pacing'] = pacing
        env_kw = (fields.get('environment_keywords') or fields.get('mood') or '').strip()
        if env_kw:
            visual_requirements['environment_keywords'] = _parse_csv(env_kw)

        # cast_states field → initial per-cast state defaults for the scene
        # Stored temporarily in provenance metadata; applied during frame extraction.
        node = BeatNode(
            beat_id=scene_id,
            title=title,
            time_of_day=tod_str.lower(),
            primary_location=location_id,
            cast_present=_resolve_scene_cast(_parse_csv(fields.get('cast', ''))),
            props_present=_parse_csv(fields.get('props', '')),
            beat_intent=beat_intent,
            scene_intent=beat_intent,
            entry_state=entry_state,
            exit_state=exit_state,
            arc_position=arc_position,
            kind_hint=kind_hint,
            line=line_text,
            what_happens=what_happens,
            dialogue_gist=dialogue_gist,
            has_dialogue=bool(dialogue_gist) or str(fields.get('has_dialogue', '')).lower() in {
                '1', 'true', 'yes', 'y',
            },
            visual_requirements=visual_requirements,
            visual_flow_element=kind_hint or None,
            provenance=_make_provenance(raw),
        )
        # Stash cast_states for frame extraction (not a schema field)
        node.__dict__['_cast_states_raw'] = fields.get('cast_states', '')

        scenes[scene_id] = node
        scene_order.append(scene_id)

    return scenes, scene_order


# ── Staging extraction ────────────────────────────────────────────────────────

def _extract_staging_blocks(text: str) -> list[str]:
    """Collect full ///BEAT_STAGING/SCENE_STAGING blocks including continuations.

    The CC may format staging on one long line or across several lines
    where each beat starts with '| beat: ...'. Both forms are collapsed
    into a single string per block.
    """
    blocks: list[str] = []
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if stripped.startswith(('///BEAT_STAGING:', '///SCENE_STAGING:')):
            first_content = stripped.split(':', 1)[1].strip()
            parts = [first_content]
            i += 1
            while i < len(lines):
                nxt = lines[i].strip()
                if not nxt:
                    i += 1
                    continue
                if nxt.startswith('|') and not nxt.startswith('///'):
                    # Strip the leading '|' from continuation lines
                    parts.append(nxt[1:].strip())
                    i += 1
                else:
                    break
            blocks.append(' | '.join(parts))
        else:
            i += 1
    return blocks


def _parse_staging_block(
    block_content: str,
    warnings: list[str],
) -> tuple[str, dict[str, dict[str, Any]]]:
    """Parse a collapsed BEAT_STAGING/SCENE_STAGING block."""
    id_match = re.search(r'\bid=((?:scene|beat)_\w+)', block_content)
    if not id_match:
        warnings.append(f"WARN: BEAT_STAGING missing id: {block_content[:100]}")
        return '', {}

    scene_id = id_match.group(1)
    staging_plan: dict[str, dict[str, Any]] = {}

    for beat_name in ('start', 'mid', 'end'):
        pattern = re.compile(
            rf'\b{beat_name}:\s*(.+?)(?=\b(?:start|mid|end):|$)',
            re.DOTALL | re.IGNORECASE,
        )
        bm = pattern.search(block_content)
        if not bm:
            continue

        beat_raw = bm.group(1).strip().strip('|').strip()
        beat = {
            "cast_positions": {},
            "cast_looking_at": {},
            "cast_facing": {},
            "cast_eye_direction": {},
            "prop_positions": {},
            "prop_cast_relations": {},
        }

        # Each cast entry: cast_id=position,looking_at,facing,eye_direction
        for entry_m in re.finditer(r'(cast_\w+)=([^|]+)', beat_raw):
            c_id   = entry_m.group(1).strip()
            values = [v.strip() for v in entry_m.group(2).strip().split(',')]
            if len(values) >= 1:
                beat["cast_positions"][c_id]  = values[0]
            if len(values) >= 2:
                beat["cast_looking_at"][c_id] = values[1]
            if len(values) >= 3:
                beat["cast_facing"][c_id]     = values[2]
            if len(values) >= 4:
                beat["cast_eye_direction"][c_id] = values[3]

        # Prop entries support either:
        #   prop_id=position
        #   prop_id=position,cast_id,relation
        #   prop_id=position,relation,cast_id
        # The latter two populate prop_cast_relations for the visual map and
        # downstream frame-state seeding.
        for entry_m in re.finditer(r'(prop_\w+)=([^|]+)', beat_raw):
            p_id = entry_m.group(1).strip()
            values = [v.strip() for v in entry_m.group(2).strip().split(',') if v.strip()]
            if not values:
                continue
            beat["prop_positions"][p_id] = values[0]
            if len(values) >= 3:
                first, second = values[1], values[2]
                if first.startswith("cast_"):
                    cast_id, relation = first, second
                elif second.startswith("cast_"):
                    cast_id, relation = second, first
                else:
                    cast_id, relation = "", ""
                if cast_id and relation:
                    beat["prop_cast_relations"].setdefault(p_id, {})[cast_id] = relation

        staging_plan[beat_name] = beat

    return scene_id, staging_plan


def _attach_staging_plans(
    skeleton_text: str,
    scenes: dict[str, BeatNode],
    warnings: list[str],
) -> None:
    """Parse all staging blocks and attach them to compatibility BeatNodes."""
    manifest_frame_language = bool(
        re.search(r"^(?:--Beat\b|///\s*Beats?\b)", skeleton_text, flags=re.MULTILINE)
        and re.search(r"^(?:---Frame\b|//:\s*Frames?\b)", skeleton_text, flags=re.MULTILINE)
    )
    for block_content in _extract_staging_blocks(skeleton_text):
        scene_id, staging_plan = _parse_staging_block(block_content, warnings)
        if scene_id and scene_id in scenes:
            scenes[scene_id].staging_plan = staging_plan
        elif scene_id:
            warnings.append(f"WARN: BEAT_STAGING references unknown beat '{scene_id}'")

    if manifest_frame_language:
        return

    for scene_id, scene in scenes.items():
        if not scene.staging_plan and scene.cast_present:
            warnings.append(
                f"WARN: scene {scene_id} has {len(scene.cast_present)} cast but no "
                "///BEAT_STAGING — enricher will have no positional guidance for this beat"
            )


# ── Frame marker parsing ──────────────────────────────────────────────────────

def _parse_marker_fields(marker_content: str) -> dict[str, str]:
    """Parse frame marker content into a structured fields dict.

    Handles: cast:{names} | cam:{dir} | dlg | cast_states:{...} |
    screen_position:{...} | looking_at:{...} | facing_towards:{...} |
    eye_direction:{...} plus Stage 1 cast frame-state maps such as
    posture:{cast_id=standing} and voice_quality:{cast_id=silent}
    """
    fields: dict[str, str] = {}
    segments = [s.strip() for s in marker_content.split('|')]
    for seg in segments:
        if seg == 'dlg':
            fields['dlg'] = 'true'
        elif seg.startswith('cast:'):
            fields['cast'] = seg[5:].strip()
        elif seg.startswith('cam:'):
            fields['cam'] = seg[4:].strip()
        elif seg.startswith('cast_states:'):
            fields['cast_states'] = seg[12:].strip()
        elif ':' in seg:
            k, _, v = seg.partition(':')
            fields[k.strip()] = v.strip()
    return fields


def extract_frame_markers(
    creative_text: str,
    scenes: dict[str, BeatNode],
    name_map: dict[str, str],
    warnings: list[str],
) -> tuple[list[FrameNode], list[FrameCastVisible]]:
    """Walk creative_output.md line by line, extracting /// frame markers.

    Tracks current beat context (updated on ///BEAT or ///SCENE lines).
    For each frame marker:
      1. Parse marker fields (cast, cam, dlg, cast_states).
      2. Capture paragraph text until next /// or EOF.
      3. Build FrameNode with incremented sequence_index.
      4. Build base FrameCastVisible per cast member.
      5. Link previous_frame_id / next_frame_id.

    Returns (list[FrameNode], list[FrameCastVisible]).
    """
    lines = creative_text.splitlines()
    frames: list[FrameNode]           = []
    all_cast_states: list[FrameCastVisible] = []

    frame_counter   = 0
    current_scene_id   = ''
    current_location_id = ''
    current_time_of_day: Optional[TimeOfDay] = None
    # cast_id → active_state_tag default for current scene
    scene_cast_defaults: dict[str, str] = {}

    re_scene_inline = re.compile(r'^///(?:SCENE|BEAT):\s*(.+)$')
    re_staging_inline = re.compile(r'^///(?:SCENE_STAGING|BEAT_STAGING):')
    re_frame_inline = re.compile(
        r'^///\s+(?!CAST:|LOCATION:|LOCATION_DIR:|PROP:|SCENE:|SCENE_STAGING:|BEAT:|BEAT_STAGING:|FRAME_CONTRACT:|DIALOGUE:|DIALGOUE:|DLG:|ADDITION_JUSTIFICATION:)(.+)$',
    )

    i = 0
    while i < len(lines):
        line = lines[i]

        # ── Scene header ────────────────────────────────────────────────────
        sm = re_scene_inline.match(line)
        if sm:
            raw = sm.group(1)
            fields = _parse_tag_fields(raw)
            current_scene_id    = fields.get('id', current_scene_id)
            current_location_id = fields.get('location', current_location_id)
            tod_str = fields.get('time_of_day', '')
            if tod_str:
                current_time_of_day = _resolve_time_of_day(tod_str)

            # Reset scene cast defaults
            scene_cast_defaults = {}
            if current_scene_id in scenes:
                for cid in scenes[current_scene_id].cast_present:
                    scene_cast_defaults[cid] = 'base'

            # Apply cast_states overrides from this scene header. Scene
            # grammar uses `Name:state` (vs `Name=state` on frame markers) —
            # keep the `:` syntax but resolve the name through the same map
            # the frame-level tokens use (audit G10), so display names like
            # "Sarah:wet" land on the resolved cast_id instead of silently
            # reverting the whole scene to `base`.
            cast_states_raw = fields.get('cast_states', '')
            if cast_states_raw:
                for pair in cast_states_raw.split(','):
                    pair = pair.strip()
                    if ':' in pair:
                        c_id, _, s_tag = pair.partition(':')
                        resolved_c_id = _resolve_cast_id(c_id.strip(), name_map, warnings)
                        scene_cast_defaults[resolved_c_id] = s_tag.strip()

            i += 1
            continue

        # Skip BEAT_STAGING/SCENE_STAGING lines (handled separately via _attach_staging_plans)
        if re_staging_inline.match(line.strip()):
            # Consume continuation lines
            i += 1
            while i < len(lines):
                nxt = lines[i].strip()
                if nxt.startswith('|') and not nxt.startswith('///'):
                    i += 1
                elif nxt == '':
                    i += 1
                else:
                    break
            continue

        # ── Frame marker ────────────────────────────────────────────────────
        fm = re_frame_inline.match(line)
        if fm:
            marker_content = fm.group(1).strip()
            marker_fields  = _parse_marker_fields(marker_content)

            # Capture paragraph text until next /// line or EOF
            i += 1
            para_lines: list[str] = []
            while i < len(lines):
                nxt = lines[i]
                if nxt.startswith('///'):
                    break
                para_lines.append(nxt)
                i += 1

            source_text = '\n'.join(para_lines).strip()

            # Frame identity
            frame_counter += 1
            frame_id = f"f_{frame_counter:03d}"

            cam         = marker_fields.get('cam', '').strip() or None
            is_dialogue = 'dlg' in marker_fields
            suggested_duration_marker = marker_fields.get('suggested_duration', '').strip()

            # Optional per-frame location override. Scenes default to a single
            # `location=` in their header, but individual frames inside the
            # scene can pin their own location via `loc=<loc_id>` on the frame
            # marker (e.g. montage, transit, or cross-cut beats). When absent,
            # the frame inherits `current_location_id` from the scene header.
            frame_loc_override = marker_fields.get('loc', '').strip()
            frame_location_id = frame_loc_override or current_location_id

            # Resolve cast members in this frame
            cast_names_raw = marker_fields.get('cast', '')
            cast_names = _parse_csv(cast_names_raw) if cast_names_raw else []
            cast_name_pairs: list[tuple[str, str]] = []
            for raw_name in cast_names:
                compact_name = _compact_token(raw_name)
                if compact_name in {"all", "everyone", "group"}:
                    if current_scene_id in scenes:
                        for scene_cast_id in scenes[current_scene_id].cast_present:
                            cast_name_pairs.append((_display_name_from_cast_id(scene_cast_id), scene_cast_id))
                    else:
                        warnings.append(
                            f"WARN: frame marker uses cast:{raw_name} outside a known scene context"
                        )
                    continue
                cast_name_pairs.append((raw_name, _resolve_cast_id(raw_name, name_map, warnings)))

            deduped_cast_pairs: list[tuple[str, str]] = []
            seen_cast_ids: set[str] = set()
            for raw_name, cast_id in cast_name_pairs:
                if cast_id in seen_cast_ids:
                    continue
                deduped_cast_pairs.append((raw_name, cast_id))
                seen_cast_ids.add(cast_id)
            cast_name_pairs = deduped_cast_pairs
            cast_ids = [cast_id for _, cast_id in cast_name_pairs]

            # Per-frame cast_states overrides
            frame_state_overrides = _parse_named_assignments(
                marker_fields.get('cast_states', ''),
                name_map,
                warnings,
            )
            frame_screen_position = _parse_named_assignments(
                marker_fields.get('screen_position', ''),
                name_map,
                warnings,
            )
            frame_looking_at = _parse_named_assignments(
                marker_fields.get('looking_at', ''),
                name_map,
                warnings,
                value_resolver=_resolve_attention_target,
            )
            frame_facing = _parse_named_assignments(
                marker_fields.get('facing_towards', marker_fields.get('facing_direction', '')),
                name_map,
                warnings,
            )
            frame_eye_direction = _parse_named_assignments(
                marker_fields.get('eye_direction', ''),
                name_map,
                warnings,
            )
            frame_roles = _parse_named_assignments(marker_fields.get('frame_role', ''), name_map, warnings)
            frame_postures = _parse_named_assignments(marker_fields.get('posture', ''), name_map, warnings)
            frame_emotions = _parse_named_assignments(marker_fields.get('emotion', ''), name_map, warnings)
            frame_emotion_intensity = _parse_named_assignments(marker_fields.get('emotion_intensity', ''), name_map, warnings)
            frame_actions = _parse_named_assignments(marker_fields.get('action', ''), name_map, warnings)
            frame_movements = _parse_named_assignments(marker_fields.get('movement', ''), name_map, warnings)
            frame_acting_cues = _parse_named_assignments(marker_fields.get('acting_cue', ''), name_map, warnings)
            frame_voice_quality = _parse_named_assignments(marker_fields.get('voice_quality', ''), name_map, warnings)
            frame_active_age = _parse_named_assignments(marker_fields.get('active_age', ''), name_map, warnings)

            referenced_cast_ids = _infer_referenced_cast_ids(source_text, cast_name_pairs)
            visible_cast_ids = [cast_id for cast_id in cast_ids if cast_id not in referenced_cast_ids]
            if visible_cast_ids:
                missing_looking = [c_id for c_id in visible_cast_ids if c_id not in frame_looking_at]
                missing_facing = [c_id for c_id in visible_cast_ids if c_id not in frame_facing]
                missing_eyes = [c_id for c_id in visible_cast_ids if c_id not in frame_eye_direction]
                if missing_looking:
                    warnings.append(
                        f"WARN: frame {frame_id} has visible cast without looking_at data "
                        f"({', '.join(missing_looking)}) — Phase 2 should provide eyeline guidance"
                    )
                if missing_facing:
                    warnings.append(
                        f"WARN: frame {frame_id} has visible cast without facing_towards data "
                        f"({', '.join(missing_facing)}) — Phase 2 should provide facing guidance"
                    )
                if missing_eyes:
                    warnings.append(
                        f"WARN: frame {frame_id} has visible cast without eye_direction data "
                        f"({', '.join(missing_eyes)}) — Phase 2 should provide rendered gaze guidance"
                    )

            # Build base FrameCastVisible per cast member
            frame_cast_states: list[FrameCastVisible] = []
            prov_text = (marker_content + " " + source_text[:150]).strip() or "(cc_parser)"
            for c_id in cast_ids:
                active_tag = (
                    frame_state_overrides.get(c_id)
                    or scene_cast_defaults.get(c_id)
                    or 'base'
                )
                if c_id in referenced_cast_ids:
                    frame_role = CastFrameRole.REFERENCED
                elif len(visible_cast_ids) == 1:
                    frame_role = CastFrameRole.SUBJECT
                else:
                    frame_role = CastFrameRole.BACKGROUND
                authored_role = frame_roles.get(c_id)
                if authored_role:
                    try:
                        frame_role = CastFrameRole(authored_role)
                    except ValueError:
                        warnings.append(f"WARN: frame {frame_id}: invalid frame_role '{authored_role}' for {c_id}")
                authored_posture = frame_postures.get(c_id)
                posture_value = None
                if authored_posture:
                    try:
                        posture_value = Posture(authored_posture)
                    except ValueError:
                        warnings.append(f"WARN: frame {frame_id}: invalid posture '{authored_posture}' for {c_id}")
                intensity_value = None
                if frame_emotion_intensity.get(c_id):
                    try:
                        intensity_value = float(frame_emotion_intensity[c_id])
                    except ValueError:
                        warnings.append(
                            f"WARN: frame {frame_id}: invalid emotion_intensity '{frame_emotion_intensity[c_id]}' for {c_id}"
                        )
                cs = FrameCastVisible(
                    cast_id=c_id,
                    frame_id=frame_id,
                    frame_role=frame_role,
                    state=active_tag,
                    active_state_tag=active_tag,
                    action=frame_actions.get(c_id) or "",
                    movement=frame_movements.get(c_id) or "",
                    acting_cue=frame_acting_cues.get(c_id) or "",
                    voice_quality=frame_voice_quality.get(c_id) or "",
                    posture=posture_value,
                    position=frame_screen_position.get(c_id) or "",
                    # depth carries the foreground/midground/background
                    # vocabulary; the CC marker has no depth source, so leave
                    # it empty rather than stuffing the horizontal screen
                    # position into it (audit G9).
                    depth="",
                    screen_position=frame_screen_position.get(c_id) or "",
                    looking_at=frame_looking_at.get(c_id) or "",
                    body_facing=frame_facing.get(c_id) or "",
                    facing_direction=frame_facing.get(c_id) or "",
                    head_facing=frame_eye_direction.get(c_id) or "",
                    eye_direction=frame_eye_direction.get(c_id) or "",
                    emotion=frame_emotions.get(c_id) or "",
                    emotion_intensity=intensity_value,
                    active_age=frame_active_age.get(c_id) or "",
                )
                frame_cast_states.append(cs)
                all_cast_states.append(cs)

            # FrameNode
            frame_node = FrameNode(
                frame_id=frame_id,
                beat_id=current_scene_id,
                sequence_index=frame_counter - 1,
                source_text=source_text,
                narrative_beat=source_text,
                is_dialogue=is_dialogue,
                location_id=frame_location_id or None,
                time_of_day=current_time_of_day,
                cast_visible=frame_cast_states,
                cast_ids=list(cast_ids),
                # Deterministic floor: never leave camera_facing empty (an empty
                # facing drops the frame to the root grid composite instead of a
                # targeted direction cell). resolve_camera_facing falls back to a
                # stable cardinal by sequence index when nothing is authored; the
                # directional engine still overrides this when scene_intent solves.
                camera_facing=resolve_camera_facing(cam, frame_counter - 1),
                background_visual_description=marker_fields.get('background_action', '').strip(),
                sfx_description=marker_fields.get('background_sound', '').strip(),
                provenance=_make_provenance(
                    source_text[:200] if source_text else marker_content or "(cc_parser)"
                ),
            )
            try:
                from observability.continuity_report import record_contact
                # source="llm" when the marker authored a recognizable facing;
                # "deterministic_fallback" when resolve_camera_facing supplied the
                # cardinal floor — so backfilled (would-have-dropped) frames stay
                # visible in the contact ledger instead of looking authored.
                _authored = bool(normalize_camera_facing(cam))
                record_contact("camera_facing", frame_id=str(frame_id),
                               source=("llm" if _authored else "deterministic_fallback"),
                               cam_direction_hint=str(cam or ""),
                               resolved=str(frame_node.camera_facing or ""))
            except Exception:  # noqa: BLE001 - observability never breaks the run
                pass
            if suggested_duration_marker:
                try:
                    frame_node.suggested_duration = int(float(suggested_duration_marker))
                except ValueError:
                    warnings.append(f"WARN: frame {frame_id}: invalid suggested_duration '{suggested_duration_marker}'")
            ambient_motion = marker_fields.get('ambient_motion', '').strip()
            if ambient_motion:
                frame_node.background_visual_description = _join_prompt_parts(
                    frame_node.background_visual_description,
                    ambient_motion,
                )
                frame_node.atmospheric_sound_description = _join_prompt_parts(
                    frame_node.atmospheric_sound_description,
                    ambient_motion,
                )
            frames.append(frame_node)

            # Register frame with its scene
            if current_scene_id and current_scene_id in scenes:
                scene = scenes[current_scene_id]
                if frame_id not in scene.frame_ids:
                    scene.frame_ids.append(frame_id)
                scene.frame_count = len(scene.frame_ids)

            continue

        i += 1  # non-matching line

    # ── Wire previous_frame_id / next_frame_id + continuity_chain ────────────
    for idx, frame in enumerate(frames):
        if idx > 0:
            frame.previous_frame_id = frames[idx - 1].frame_id
        if idx < len(frames) - 1:
            frame.next_frame_id = frames[idx + 1].frame_id

        if idx > 0:
            prev = frames[idx - 1]
            frame.continuity_chain = (
                frame.beat_id == prev.beat_id
                and frame.location_id is not None
                and frame.location_id == prev.location_id
            )

    return frames, all_cast_states


def _parse_contract_value_list(value: str) -> list[str]:
    return [part.strip() for part in re.split(r"[,;]", value or "") if part.strip()]


def _derive_post_parse_fields(graph: "NarrativeGraph", warnings: list[str]) -> None:
    """Fill schema fields that are deterministic projections of data
    already in the graph but were left empty by the parse passes above.

    Closes deterministic compatibility gaps:

    F1 — Cross-reference relations (FrameNode.cast_visible[*].prop_relations
         and FrameNode.prop_visible[*].interacting_cast and the legacy
         convenience lists props_held / props_interacted). The prose's
         FRAME_CONTRACT bundle gives us cast.<id>.looking_at: prop_<id>
         and prop.<id>.holder_cast_id: cast_<id>; we materialize the
         reciprocal relations so prompt builders that read either side
         get the same truth.

    F2 — Index fields:
         - CastNode.first_appearance, CastNode.scenes_present
         - frame_completeness {frame_id: bool} — has all required
           bundles populated

         All pure walks of frame_order × frame-owned cast/prop/location data.
         No LLM ask, no Replicate cost.
    """
    frame_order = list(graph.frame_order or [])
    frames = graph.frames or {}
    cast_records = [
        record
        for frame in frames.values()
        for record in (getattr(frame, "cast_visible", []) or [])
    ]
    prop_records = [
        record
        for frame in frames.values()
        for record in (getattr(frame, "prop_visible", []) or [])
    ]
    cast_by_key = {f"{record.cast_id}@{record.frame_id}": record for record in cast_records}
    prop_by_key = {f"{record.prop_id}@{record.frame_id}": record for record in prop_records}

    # ── F1 — derive cross-reference relations ────────────────────────────
    # Walk every FrameCastVisible; if `looking_at` points at a prop_id (i.e.
    # value starts with "prop_") add a "looking_at" entry to prop_relations
    # AND mark the legacy props_interacted list. If the matching
    # FramePropVisible's holder_cast_id is the cast_id, also tag the
    # relation as "holding" (more specific) and add to props_held.
    for cast_state in cast_records:
        if not isinstance(cast_state.prop_relations, dict):
            cast_state.prop_relations = {}
        looking = (cast_state.looking_at or "").strip()
        if looking.startswith("prop_"):
            prop_state = prop_by_key.get(f"{looking}@{cast_state.frame_id}")
            holder = (prop_state.holder_cast_id if prop_state else None) or ""
            relation = "holding" if holder == cast_state.cast_id else "looking_at"
            cast_state.prop_relations.setdefault(looking, relation)
        # If the cast bundle declared its own holder via prop.holder_cast_id,
        # the prop_state would already know. Materialize the reciprocal:
    for prop_state in prop_records:
        holder = (prop_state.holder_cast_id or "").strip()
        if holder:
            # Update the matching cast_state to record "holding".
            cast_state = cast_by_key.get(f"{holder}@{prop_state.frame_id}")
            if cast_state is not None:
                if not isinstance(cast_state.prop_relations, dict):
                    cast_state.prop_relations = {}
                cast_state.prop_relations[prop_state.prop_id] = "holding"
            # And the prop's interacting_cast mirror.
            if not isinstance(prop_state.interacting_cast, dict):
                prop_state.interacting_cast = {}
            prop_state.interacting_cast.setdefault(holder, "holding")

    # Convenience lists (props_held / props_interacted) are derived from
    # the now-canonical prop_relations. Schema doc says prop_relations is
    # authoritative; we still maintain the lists so older prompt builders
    # that haven't migrated keep working.
    for cast_state in cast_records:
        relations = cast_state.prop_relations or {}
        if not relations:
            continue
        held = sorted({pid for pid, rel in relations.items() if rel in {"holding", "carrying", "wielding"}})
        interacted = sorted({pid for pid, rel in relations.items() if rel not in {"none", "absent"}})
        if not cast_state.props_held:
            cast_state.props_held = held
        if not cast_state.props_interacted:
            cast_state.props_interacted = interacted

    cast_nodes = graph.cast or {}
    # ── F2 — index field derivation ──────────────────────────────────────
    cast_first: dict[str, str] = {}
    cast_scenes: dict[str, list[str]] = {}
    for fid in frame_order:
        frame = frames.get(fid)
        if frame is None:
            continue
        scene_id = frame.beat_id
        for record in getattr(frame, "cast_visible", []) or []:
            cid = record.cast_id
            cast_first.setdefault(cid, fid)
            seen = cast_scenes.setdefault(cid, [])
            if scene_id and scene_id not in seen:
                seen.append(scene_id)
    for cid, node in cast_nodes.items():
        if not getattr(node, "first_appearance", None) and cid in cast_first:
            node.first_appearance = cast_first[cid]
        if not getattr(node, "scenes_present", None) and cid in cast_scenes:
            node.scenes_present = cast_scenes[cid]

    # frame_completeness map: per-frame six-flag dict aligned with
    # NarrativeGraph.frame_completeness schema. Each flag answers a
    # narrow question about whether the frame collected enough data
    # for downstream prompt builders. Prior implementation wrote a
    # single bool per frame, which mismatched the schema's
    # dict[str, dict[str, bool]] shape and triggered Pydantic
    # serialization warnings on every graph dump.
    completeness: dict[str, dict[str, bool]] = {}
    for fid in frame_order:
        frame = frames.get(fid)
        if frame is None:
            continue
        frame_cast_records = list(getattr(frame, "cast_visible", []) or [])
        frame_prop_records = list(getattr(frame, "prop_visible", []) or [])
        cast_wired = bool(frame_cast_records)
        prop_required = any(
            (cs.looking_at or "").startswith("prop_")
            for cs in frame_cast_records
        )
        props_tracked = (not prop_required) or bool(frame_prop_records)
        location_resolved = bool(getattr(frame, "location_id", None))
        env = getattr(frame, "environment", None)
        environment = bool(env and env.model_dump(exclude_defaults=True))
        comp = getattr(frame, "composition", None)
        composition = bool(comp and comp.model_dump(exclude_defaults=True))
        dialogue_spans = bool(
            getattr(frame, "is_dialogue", False)
            or getattr(frame, "dialogue_ids", None)
        )
        completeness[fid] = {
            "cast_wired": cast_wired,
            "location_resolved": location_resolved,
            "props_tracked": props_tracked,
            "environment": environment,
            "composition": composition,
            "dialogue_spans": dialogue_spans,
        }
    if hasattr(graph, "frame_completeness"):
        graph.frame_completeness = completeness


def _scalar_text(value: Any) -> str:
    if value is None:
        return ""
    return str(getattr(value, "value", value)).strip()


def _join_prompt_parts(*parts: Any) -> str:
    values: list[str] = []
    for part in parts:
        if part is None:
            continue
        if isinstance(part, (list, tuple, set)):
            for item in part:
                text = _scalar_text(item)
                if text:
                    values.append(text)
            continue
        text = _scalar_text(part)
        if text:
            values.append(text)
    return "; ".join(dict.fromkeys(values))


_WORLD_INHERITED_FIELD_NAMES = (
    "era",
    "culture",
    "technology_level",
    "world_description",
    "visuals",
    "architecture_style",
    "principles",
)


def _world_inherited_fields(world: WorldContext | None) -> dict[str, str]:
    if world is None:
        return {field: "" for field in _WORLD_INHERITED_FIELD_NAMES}
    return {
        field: _scalar_text(getattr(world, field, ""))
        for field in _WORLD_INHERITED_FIELD_NAMES
    }


def _prompt_style_fields(graph: "NarrativeGraph") -> dict[str, str]:
    project = getattr(graph, "project", None)
    visual = getattr(graph, "visual", None)
    return {
        "media_style": _scalar_text(
            getattr(project, "media_style", "") or getattr(visual, "media_style", "")
        ),
        # Only the onboarding-supplied ProjectNode.media_style_prefix is
        # authoritative. VisualDirection.style_prefix is LLM-authored and the
        # renderer's _resolve_style_prefix deliberately never reads it (it has
        # historically produced wrong prefixes), so we must not fall through to
        # it here either — doing so let the two consumers disagree. When the
        # onboarding prefix is empty the renderer derives it from the
        # media_style slug table.
        "style_prefix": _scalar_text(getattr(project, "media_style_prefix", "")),
    }


def _prompt_node_fields(
    graph: "NarrativeGraph",
    world_fields: dict[str, str],
    *,
    world_keys: tuple[str, ...],
) -> dict[str, str]:
    fields = {key: _scalar_text(world_fields.get(key, "")) for key in world_keys}
    fields.update(_prompt_style_fields(graph))
    return fields


def _prompt_node_world_prompt(fields: dict[str, str], *, world_keys: tuple[str, ...]) -> str:
    return _join_prompt_parts(*(fields.get(key, "") for key in world_keys))


def _apply_world_inheritance(target: Any, world_fields: dict[str, str]) -> None:
    for field, value in world_fields.items():
        if hasattr(target, field) and value and not _scalar_text(getattr(target, field, "")):
            setattr(target, field, value)


def _direction_text(location: LocationNode | SubLocationNode, key: str) -> str:
    direct_attr = {
        "north": "northfacing",
        "south": "southfacing",
        "east": "eastfacing",
        "west": "westfacing",
        "exterior": "exterior_view",
    }.get(key, key)
    return _scalar_text(getattr(location, direct_attr, ""))


def _location_views_text(location: LocationNode) -> str:
    return _join_prompt_parts(
        f"north: {_direction_text(location, 'north')}" if _direction_text(location, "north") else "",
        f"south: {_direction_text(location, 'south')}" if _direction_text(location, "south") else "",
        f"east: {_direction_text(location, 'east')}" if _direction_text(location, "east") else "",
        f"west: {_direction_text(location, 'west')}" if _direction_text(location, "west") else "",
        f"exterior: {_direction_text(location, 'exterior')}" if _direction_text(location, "exterior") else "",
    )


def _cast_media_path(cast_node: CastNode | None, state_tag: str = "", age_tag: str = "") -> str:
    if cast_node is None:
        return ""
    state = (state_tag or "base").strip()
    age_key = _manifest_norm_key(age_tag) or "default"
    age_variant = (cast_node.age_variants or {}).get(age_key)
    variant = (getattr(age_variant, "states", None) or {}).get(state) if age_variant else None
    for value in (
        getattr(variant, "media_path", None) if variant else None,
        getattr(variant, "image_path", None) if variant else None,
    ):
        text = _scalar_text(value)
        if text:
            return text
    variant = (cast_node.state_variants or {}).get(state)
    for value in (
        getattr(variant, "media_path", None) if variant else None,
        getattr(variant, "image_path", None) if variant else None,
        getattr(cast_node, "composite_path", None),
        getattr(cast_node, "storage_object_path", None),
    ):
        text = _scalar_text(value)
        if text:
            return text
    return ""


def _prop_media_path(prop_node: PropNode | None, state_tag: str = "") -> str:
    if prop_node is None:
        return ""
    state = (state_tag or "base").strip()
    variant = (prop_node.state_variants or {}).get(state)
    for value in (
        getattr(variant, "media_path", None) if variant else None,
        getattr(variant, "image_path", None) if variant else None,
        getattr(prop_node, "image_path", None),
        getattr(prop_node, "storage_object_path", None),
    ):
        text = _scalar_text(value)
        if text:
            return text
    return ""


def _prop_frame_state_tag(prop_node: PropNode | None, state: FramePropVisible) -> str:
    explicit = _manifest_norm_key(
        getattr(state, "active_state_tag", "")
        or getattr(state, "state", "")
        or ""
    )
    if explicit and explicit != "base":
        return explicit
    variants = (getattr(prop_node, "state_variants", {}) or {}) if prop_node is not None else {}
    for value in (
        getattr(state, "condition", ""),
        getattr(state, "condition_or_action", ""),
        getattr(state, "condition_detail", ""),
    ):
        candidate = _manifest_norm_key(value)
        if candidate and candidate in variants:
            return candidate
    return explicit or "base"


def _location_media_path(location: LocationNode | SubLocationNode | None) -> str:
    if location is None:
        return ""
    for value in (
        getattr(location, "media_path", None),
        getattr(location, "primary_image_path", None),
        getattr(location, "storage_object_path", None),
    ):
        text = _scalar_text(value)
        if text:
            return text
    return ""


def _populate_simplified_graph_contract(graph: "NarrativeGraph", warnings: list[str]) -> None:
    """Project the manifest-language schema onto the graph directly.

    The legacy scene/frame/state models are still present for older consumers,
    but this pass fills the simplified Stage 1 contract the UI and prompt
    assemblers can read without reinterpreting nested compatibility fields.
    """
    world_fields = _world_inherited_fields(getattr(graph, "world", None))

    # Entity details.
    for cast_id, cast_node in (graph.cast or {}).items():
        identity = getattr(cast_node, "identity", None)
        if identity is not None:
            if not getattr(identity, "hair", ""):
                identity.hair = _join_prompt_parts(
                    getattr(identity, "hair_color", ""),
                    getattr(identity, "hair_length", ""),
                    getattr(identity, "hair_style", ""),
                )
            if not getattr(identity, "head", ""):
                identity.head = _join_prompt_parts(
                    f"eyes: {identity.eyes}" if getattr(identity, "eyes", "") else "",
                    f"hair: {identity.hair}" if getattr(identity, "hair", "") else "",
                    f"face: {identity.face}" if getattr(identity, "face", "") else "",
                )
        for state_tag, variant in (cast_node.state_variants or {}).items():
            variant.parent_node_id = variant.parent_node_id or cast_id
            variant.media_path = variant.media_path or variant.image_path
            if not variant.clothing:
                variant.clothing = _join_prompt_parts(
                    variant.top,
                    variant.bottom,
                    variant.headwear,
                    variant.footwear,
                    variant.accessory,
                    variant.condition,
                )
        for age_tag, age_variant in (cast_node.age_variants or {}).items():
            age_variant.tag = age_variant.tag or age_tag or "default"
            for state_tag, variant in (age_variant.states or {}).items():
                variant.parent_node_id = variant.parent_node_id or cast_id
                variant.state_tag = variant.state_tag or state_tag
                variant.media_path = variant.media_path or variant.image_path
                if not variant.clothing:
                    variant.clothing = _join_prompt_parts(
                        variant.top,
                        variant.bottom,
                        variant.headwear,
                        variant.footwear,
                        variant.accessory,
                        variant.condition,
                    )

    for loc_id, location in (graph.locations or {}).items():
        _apply_world_inheritance(location, world_fields)
        location.structures = location.structures or _join_prompt_parts(location.description, location.name)
        location.appearance = location.appearance or location.description
        location.northfacing = location.northfacing or _direction_text(location, "north")
        location.southfacing = location.southfacing or _direction_text(location, "south")
        location.eastfacing = location.eastfacing or _direction_text(location, "east")
        location.westfacing = location.westfacing or _direction_text(location, "west")
        location.exterior_view = location.exterior_view or _direction_text(location, "exterior")
    for sublocation in (graph.sublocations or {}).values():
        _apply_world_inheritance(sublocation, world_fields)
        sublocation.structures = sublocation.structures or _join_prompt_parts(
            sublocation.description,
            sublocation.name,
        )
        sublocation.appearance = sublocation.appearance or sublocation.description
        sublocation.northfacing = sublocation.northfacing or _direction_text(sublocation, "north")
        sublocation.southfacing = sublocation.southfacing or _direction_text(sublocation, "south")
        sublocation.eastfacing = sublocation.eastfacing or _direction_text(sublocation, "east")
        sublocation.westfacing = sublocation.westfacing or _direction_text(sublocation, "west")
        sublocation.exterior_view = sublocation.exterior_view or _direction_text(sublocation, "exterior")

    for prop_id, prop_node in (graph.props or {}).items():
        _apply_world_inheritance(prop_node, world_fields)
        prop_node.appearance = prop_node.appearance or prop_node.description
        prop_node.use = prop_node.use or prop_node.description
        variant_tags = list((prop_node.state_variants or {}).keys())
        if not prop_node.states:
            prop_node.states = variant_tags
        for state_tag, variant in (prop_node.state_variants or {}).items():
            variant.parent_node_id = variant.parent_node_id or prop_id
            variant.use = variant.use or variant.operation
            variant.media_path = variant.media_path or variant.image_path

    # Beats are the canonical story structure. Preserve parser order and
    # normalize list fields without rebuilding from the legacy scene alias.
    if not graph.beat_order:
        graph.beat_order = list((graph.beats or {}).keys())
    for beat_id in list(graph.beat_order):
        beat = (graph.beats or {}).get(beat_id)
        if beat is None:
            continue
        beat.cast_present = list(dict.fromkeys(beat.cast_present or []))
        beat.props_present = list(dict.fromkeys(beat.props_present or []))
        beat.frame_ids = list(dict.fromkeys(beat.frame_ids or []))

    dialogue_by_frame: dict[str, list[Any]] = {}
    for node in (graph.dialogue or {}).values():
        for frame_id in dict.fromkeys(
            [
                getattr(node, "primary_visual_frame", ""),
                getattr(node, "start_frame", ""),
                *list(getattr(node, "reaction_frame_ids", []) or []),
            ]
        ):
            if frame_id:
                dialogue_by_frame.setdefault(frame_id, []).append(node)

    for frame_id in graph.frame_order or list((graph.frames or {}).keys()):
        frame = (graph.frames or {}).get(frame_id)
        if frame is None:
            continue
        frame.parent_beat_id = frame.beat_id
        cast_visible: list[FrameCastVisible] = []
        for state in getattr(frame, "cast_visible", []) or []:
            cast_node = (graph.cast or {}).get(state.cast_id)
            position = _scalar_text(state.position or state.screen_position or state.spatial_position)
            depth = _scalar_text(state.depth or state.spatial_position or position)
            interaction = state.interaction_document or _join_prompt_parts(state.action, state.movement, state.acting_cue)
            cast_visible.append(
                FrameCastVisible(
                    cast_id=state.cast_id,
                    frame_id=frame_id,
                    position=position,
                    depth=_manifest_depth(depth),
                    head_facing=_scalar_text(state.head_facing or state.eye_direction),
                    body_facing=_scalar_text(state.body_facing or state.facing_direction),
                    state=state.active_state_tag or "base",
                    interaction_document=interaction,
                    media_path=_cast_media_path(cast_node, state.active_state_tag, state.active_age),
                    frame_role=state.frame_role,
                    action=state.action,
                    movement=state.movement,
                    acting_cue=state.acting_cue,
                    voice_quality=state.voice_quality,
                    posture=state.posture,
                    facing_direction=state.facing_direction,
                    spatial_position=state.spatial_position,
                    eye_direction=state.eye_direction,
                    screen_position=state.screen_position,
                    looking_at=state.looking_at,
                    emotion=state.emotion,
                    emotion_intensity=state.emotion_intensity,
                    clothing_state=state.clothing_state,
                    clothing_current=list(state.clothing_current or []),
                    injury=state.injury,
                    hair_state=state.hair_state,
                    active_state_tag=state.active_state_tag,
                    active_age=state.active_age,
                    props_held=list(state.props_held or []),
                    props_interacted=list(state.props_interacted or []),
                    prop_relations=dict(state.prop_relations or {}),
                )
            )
        frame.cast_visible = cast_visible
        frame.cast_ids = list(dict.fromkeys([item.cast_id for item in cast_visible] or getattr(frame, "cast_ids", []) or []))

        prop_visible: list[FramePropVisible] = []
        for state in getattr(frame, "prop_visible", []) or []:
            prop_node = (graph.props or {}).get(state.prop_id)
            state_tag = _prop_frame_state_tag(prop_node, state)
            prop_visible.append(
                FramePropVisible(
                    prop_id=state.prop_id,
                    frame_id=frame_id,
                    holder_cast_id=state.holder_cast_id,
                    condition_or_action=_join_prompt_parts(state.condition_detail, state.condition, state.spatial_position),
                    state=state_tag,
                    active_state_tag=state_tag,
                    media_path=_prop_media_path(prop_node, state_tag),
                    condition=state.condition,
                    condition_detail=state.condition_detail,
                    spatial_position=state.spatial_position,
                    screen_position=state.screen_position,
                    visibility=state.visibility,
                    size_hint=state.size_hint,
                    frame_role=state.frame_role,
                    interacting_cast=dict(state.interacting_cast or {}),
                )
            )
        frame.prop_visible = prop_visible
        frame.prop_ids = list(dict.fromkeys([item.prop_id for item in prop_visible] or getattr(frame, "prop_ids", []) or []))

        dialogue_turns: list[FrameDialogueTurn] = list(getattr(frame, "dialogue", []) or [])
        dialogue_sources: list[Any] = []
        seen_dialogue: set[str] = {
            str(getattr(turn, "text_coordinate", "") or "").strip()
            for turn in dialogue_turns
            if str(getattr(turn, "text_coordinate", "") or "").strip()
        }
        for dialogue_id in list(getattr(frame, "dialogue_ids", []) or []):
            node = (graph.dialogue or {}).get(dialogue_id)
            if node is not None and dialogue_id not in seen_dialogue:
                seen_dialogue.add(dialogue_id)
                dialogue_sources.append(node)
                dialogue_turns.append(
                    FrameDialogueTurn(
                        speaker_tag=node.speaker,
                        cast_id=node.cast_id,
                        tone_delivery=node.performance_direction,
                        text=node.raw_line or node.line,
                        text_coordinate=node.dialogue_id,
                    )
                )
        for node in dialogue_by_frame.get(frame_id, []):
            if node.dialogue_id in seen_dialogue:
                continue
            seen_dialogue.add(node.dialogue_id)
            dialogue_sources.append(node)
            dialogue_turns.append(
                FrameDialogueTurn(
                    speaker_tag=node.speaker,
                    cast_id=node.cast_id,
                    tone_delivery=node.performance_direction,
                    text=node.raw_line or node.line,
                    text_coordinate=node.dialogue_id,
                )
            )
        frame.dialogue = dialogue_turns
        if dialogue_turns:
            first_turn = dialogue_turns[0]
            frame.text_coordinate = frame.text_coordinate or first_turn.text_coordinate
            frame.speaker_tag = frame.speaker_tag or first_turn.speaker_tag
            frame.tone_delivery = frame.tone_delivery or first_turn.tone_delivery
            first_source = dialogue_sources[0] if dialogue_sources else None
            if first_source is not None:
                if not getattr(frame.dialogue_environment, "medium", None):
                    frame.dialogue_environment.medium = first_source.env_medium
                if not getattr(frame.dialogue_environment, "intensity", None):
                    frame.dialogue_environment.intensity = first_source.env_intensity
                if not getattr(frame.dialogue_environment, "atmosphere", None):
                    frame.dialogue_environment.atmosphere = list(first_source.env_atmosphere or [])
                if frame.estimated_dialogue_duration_sec is None:
                    frame.estimated_dialogue_duration_sec = first_source.estimated_duration_sec
                if frame.primary_clip_duration_sec is None:
                    frame.primary_clip_duration_sec = first_source.primary_clip_duration_sec
                frame.video_extension_required = frame.video_extension_required or first_source.video_extension_required
                frame.video_extension_count = max(frame.video_extension_count, first_source.video_extension_count)
                frame.video_extension_total_duration_sec = max(
                    frame.video_extension_total_duration_sec,
                    first_source.video_extension_total_duration_sec,
                )
                frame.video_extension_paths = list(dict.fromkeys(
                    list(frame.video_extension_paths or [])
                    + list(first_source.video_extension_paths or [])
                ))
                if first_source.video_extension_prompt:
                    frame.video_extension_prompts = list(dict.fromkeys(
                        list(frame.video_extension_prompts or [])
                        + [first_source.video_extension_prompt]
                    ))

        frame.shot_description = frame.shot_description or _join_prompt_parts(frame.action_summary)
        frame.lighting = frame.lighting or _join_prompt_parts(frame.location_lighting_override)
        if not frame.emotion:
            for state in getattr(frame, "cast_visible", []) or []:
                if state.emotion:
                    frame.emotion = state.emotion
                    break

    graph.cast_prompt_nodes = {}
    cast_world_fields = _prompt_node_fields(graph, world_fields, world_keys=("era",))
    cast_world_prompt = _prompt_node_world_prompt(cast_world_fields, world_keys=("era",))
    location_world_fields = _prompt_node_fields(
        graph,
        world_fields,
        world_keys=("era", "technology_level", "architecture_style"),
    )
    location_world_prompt = _prompt_node_world_prompt(
        location_world_fields,
        world_keys=("era", "technology_level", "architecture_style"),
    )
    prop_world_fields = _prompt_node_fields(
        graph,
        world_fields,
        world_keys=("era", "technology_level"),
    )
    prop_world_prompt = _prompt_node_world_prompt(
        prop_world_fields,
        world_keys=("era", "technology_level"),
    )
    beat_world_fields = _prompt_node_fields(graph, world_fields, world_keys=_WORLD_INHERITED_FIELD_NAMES)
    beat_world_prompt = _prompt_node_world_prompt(
        beat_world_fields,
        world_keys=_WORLD_INHERITED_FIELD_NAMES,
    )
    frame_world_fields = _prompt_node_fields(
        graph,
        world_fields,
        world_keys=("visuals", "technology_level", "architecture_style"),
    )
    frame_world_prompt = _prompt_node_world_prompt(
        frame_world_fields,
        world_keys=("visuals", "technology_level", "architecture_style"),
    )
    for cast_id, cast_node in (graph.cast or {}).items():
        identity = cast_node.identity
        identity_prompt = _join_prompt_parts(
            cast_node.name,
            identity.age_descriptor,
            identity.gender,
            identity.ethnicity,
            identity.head,
            identity.eyes,
            identity.hair,
            identity.face,
            identity.skin,
            identity.build,
            identity.stature,
            identity.upperbody,
            identity.lowerbody,
        )
        state_prompts = {}
        state_media_paths = {}
        for age_tag, age_variant in sorted((cast_node.age_variants or {}).items()):
            age = age_variant.tag or age_tag or "default"
            is_default_age = age in {"", "default"}
            for tag, variant in sorted((age_variant.states or {}).items()):
                key = tag if is_default_age else f"{age}:{tag}"
                state_prompts[key] = _join_prompt_parts(
                    variant.summary,
                    variant.description,
                    variant.clothing,
                    variant.top,
                    variant.bottom,
                    variant.headwear,
                    variant.footwear,
                    variant.accessory,
                    variant.condition,
                )
                media_path = _cast_media_path(cast_node, tag, age)
                if media_path:
                    state_media_paths[key] = media_path
        for tag, variant in sorted((cast_node.state_variants or {}).items()):
            if tag in state_prompts:
                continue
            state_prompts[tag] = _join_prompt_parts(
                variant.summary,
                variant.description,
                variant.clothing,
                variant.top,
                variant.bottom,
                variant.headwear,
                variant.footwear,
                variant.accessory,
                variant.condition,
            )
            media_path = _cast_media_path(cast_node, tag)
            if media_path:
                state_media_paths[tag] = media_path
        graph.cast_prompt_nodes[cast_id] = CastPromptNode(
            cast_id=cast_id,
            world_prompt=cast_world_prompt,
            world_fields=cast_world_fields,
            identity_prompt=identity_prompt,
            base_state_prompt=state_prompts.get("base", ""),
            prompt_text=identity_prompt,
            media_paths=[path for path in dict.fromkeys([_cast_media_path(cast_node, "base"), cast_node.composite_path or ""]) if path],
            state_prompts=state_prompts,
            state_media_paths=state_media_paths,
        )

    graph.location_prompt_nodes = {}
    for loc_id, location in (graph.locations or {}).items():
        sub_prompts: dict[str, str] = {}
        sub_media: dict[str, str] = {}
        for sub_id, sublocation in (graph.sublocations or {}).items():
            if sublocation.parent_location_id != loc_id:
                continue
            sub_prompts[sub_id] = _join_prompt_parts(
                sublocation.name,
                sublocation.description,
                sublocation.size,
                sublocation.structures,
                sublocation.appearance,
                sublocation.northfacing,
                sublocation.southfacing,
                sublocation.eastfacing,
                sublocation.westfacing,
                sublocation.exterior_view,
            )
            media = _location_media_path(sublocation)
            if media:
                sub_media[sub_id] = media
        graph.location_prompt_nodes[loc_id] = LocationPromptNode(
            location_id=loc_id,
            world_prompt=location_world_prompt,
            world_fields=location_world_fields,
            prompt_text=_join_prompt_parts(
                location.name,
                location.description,
                location.size,
                location.structures,
                location.appearance,
                location.northfacing,
                location.southfacing,
                location.eastfacing,
                location.westfacing,
                location.exterior_view,
            ),
            media_paths=[path for path in [_location_media_path(location)] if path],
            sublocation_prompts=sub_prompts,
            sublocation_media_paths=sub_media,
        )

    graph.prop_prompt_nodes = {}
    for prop_id, prop_node in (graph.props or {}).items():
        graph.prop_prompt_nodes[prop_id] = PropPromptNode(
            prop_id=prop_id,
            world_prompt=prop_world_prompt,
            world_fields=prop_world_fields,
            prompt_text=_join_prompt_parts(prop_node.name, prop_node.description, prop_node.appearance, prop_node.use),
            media_paths=[path for path in [_prop_media_path(prop_node)] if path],
            state_prompts={
                tag: _join_prompt_parts(variant.name, variant.description, variant.appearance, variant.use, variant.operation)
                for tag, variant in (prop_node.state_variants or {}).items()
            },
            state_media_paths={
                tag: path
                for tag, variant in (prop_node.state_variants or {}).items()
                for path in [_prop_media_path(prop_node, tag)]
                if path
            },
        )

    graph.frame_prompt_nodes = {}
    for frame_id in graph.frame_order or list((graph.frames or {}).keys()):
        frame = (graph.frames or {}).get(frame_id)
        if frame is None:
            continue
        graph.frame_prompt_nodes[frame_id] = FramePromptNode(
            frame_id=frame.frame_id,
            parent_beat_id=frame.parent_beat_id,
            world_prompt=frame_world_prompt,
            world_fields=frame_world_fields,
            prompt_text=_join_prompt_parts(
                frame.shot_description,
                frame.background_visual_description,
                frame.sfx_description,
                frame.atmospheric_sound_description,
                frame.lighting,
                frame.emotion,
                [turn.text for turn in frame.dialogue],
            ),
            visible_cast_ids=list(frame.cast_ids or []),
            visible_prop_ids=list(frame.prop_ids or []),
            location_id=frame.location_id or "",
            cast_media_paths={item.cast_id: item.media_path for item in frame.cast_visible if item.media_path},
            prop_media_paths={item.prop_id: item.media_path for item in frame.prop_visible if item.media_path},
            location_media_paths={
                frame.location_id: _location_media_path((graph.sublocations or {}).get(frame.location_id or ""))
            } if (
                frame.location_id
                and frame.location_id in (graph.sublocations or {})
                and _location_media_path((graph.sublocations or {}).get(frame.location_id or ""))
            ) else {},
            cast_state_prompts={
                item.cast_id: _join_prompt_parts(
                    (
                        graph.cast_prompt_nodes.get(item.cast_id).state_prompts.get(item.state)
                        if graph.cast_prompt_nodes.get(item.cast_id) and item.state
                        else ""
                    ),
                    item.position,
                    item.depth,
                    item.head_facing,
                    item.body_facing,
                    item.interaction_document,
                )
                for item in frame.cast_visible
            },
            prop_state_prompts={
                item.prop_id: _join_prompt_parts(
                    (
                        graph.prop_prompt_nodes.get(item.prop_id).state_prompts.get(item.state)
                        if graph.prop_prompt_nodes.get(item.prop_id) and item.state
                        else ""
                    ),
                    item.holder_cast_id,
                    item.state,
                    item.condition_or_action,
                )
                for item in frame.prop_visible
            },
            location_prompt_text=_join_prompt_parts(
                frame.location_id,
                frame.background_visual_description,
                frame.sfx_description,
                frame.atmospheric_sound_description,
                frame.lighting,
            ),
            frame=frame,
        )

    graph.beat_prompt_nodes = {}
    for beat_id in graph.beat_order or list((graph.beats or {}).keys()):
        beat = (graph.beats or {}).get(beat_id)
        if beat is None:
            continue
        graph.beat_prompt_nodes[beat_id] = BeatPromptNode(
            beat_id=beat.beat_id,
            world_prompt=beat_world_prompt,
            world_fields=beat_world_fields,
            prompt_text=_join_prompt_parts(
                beat.time_of_day,
                beat.primary_location,
                beat.cast_present,
                beat.props_present,
            ),
            frame_prompt_ids=[fid for fid in beat.frame_ids if fid in graph.frame_prompt_nodes],
            beat=beat,
        )

    graph.seeded_domains["beats"] = bool(graph.beats)
    graph.seeded_domains["sublocations"] = bool(graph.sublocations)
    graph.seeded_domains["prompt_nodes"] = bool(
        graph.cast_prompt_nodes or graph.location_prompt_nodes or graph.prop_prompt_nodes or graph.frame_prompt_nodes
    )


def _apply_frame_contracts(
    creative_text: str,
    frames: list[FrameNode],
    cast_states: list[FrameCastVisible],
    name_map: dict[str, str],
    warnings: list[str],
) -> tuple[list[FramePropVisible], list[dict[str, Any]]]:
    """Apply Phase 2 authored ///FRAME_CONTRACT blocks to parsed frames.

    This is the no-LLM replacement for Phase 3 frame enrichment. Writers emit
    graph-ready frame metadata before graph construction; the parser only
    normalizes it into schema fields.
    """
    frame_by_id = {frame.frame_id: frame for frame in frames}
    scene_local_lookup: dict[tuple[str, int], str] = {}
    scene_counts: dict[str, int] = {}
    for frame in frames:
        scene_counts[frame.beat_id] = scene_counts.get(frame.beat_id, 0) + 1
        scene_local_lookup[(frame.beat_id, scene_counts[frame.beat_id])] = frame.frame_id

    cast_state_by_key = {f"{state.cast_id}@{state.frame_id}": state for state in cast_states}
    prop_states: dict[str, FramePropVisible] = {}
    location_states: dict[str, dict[str, Any]] = {}

    lines = creative_text.splitlines()
    idx = 0
    while idx < len(lines):
        line = lines[idx].strip()
        if not line.startswith("///FRAME_CONTRACT:"):
            idx += 1
            continue

        raw_header = line[len("///FRAME_CONTRACT:"):].strip()
        header_fields = _parse_tag_fields(raw_header)
        block_lines: list[str] = []
        idx += 1
        while idx < len(lines):
            stripped = lines[idx].strip()
            if stripped.startswith("///"):
                break
            if stripped.startswith("|"):
                block_lines.append(stripped[1:].strip())
            elif stripped:
                # Allow plain continuation text, but do not let it become a key.
                pass
            idx += 1

        frame_id = header_fields.get("frame_id", "").strip()
        if not frame_id:
            scene_id = (
                header_fields.get("beat_id")
                or header_fields.get("scene_id")
                or ""
            ).strip()
            local_raw = (
                header_fields.get("local_frame")
                or header_fields.get("frame")
                or header_fields.get("frame_number")
                or ""
            )
            try:
                local_frame = int(str(local_raw).strip())
            except ValueError:
                local_frame = 0
            if scene_id and local_frame:
                frame_id = scene_local_lookup.get((scene_id, local_frame), "")

        frame = frame_by_id.get(frame_id)
        if frame is None:
            warnings.append(f"WARN: FRAME_CONTRACT references unknown frame ({raw_header})")
            continue

        provenance_text = "\n".join([line, *block_lines]).strip()

        def _set_frame_text(attr: str, value: str) -> None:
            cleaned = value.strip()
            if not cleaned:
                return
            # Audit A1: the FRAME_CONTRACT apply path previously wrote frame
            # fields with a bare setattr and no provenance (the only frame node
            # type that _stamp_initial_fields never covered). Stamp the authored
            # field so a forensic reader can attribute it to the frame contract
            # writer. record_field_write sets the value and stamps; fall back to
            # setattr if the node lacks a field_provenance slot.
            try:
                from pipeline.graph.field_provenance import record_field_write
                ok = record_field_write(
                    frame, attr, cleaned,
                    writer="phase2_node_rep:frame_contract_writer",
                    source_chunk=f"{attr}: {cleaned}",
                    source_path=f"{_CURRENT_CC_SOURCE_PATH}:///FRAME_CONTRACT frame_id={frame.frame_id}",
                )
            except Exception:  # noqa: bare-except-ok
                ok = False
            if not ok:
                if hasattr(frame, attr):
                    setattr(frame, attr, cleaned)
                else:
                    # LOUD-NOT-SILENT: the model authored content for a field
                    # that no longer exists on the node — surface the loss as a
                    # measurable desync warning instead of dropping it silently.
                    warnings.append(
                        f"WARN: frame {frame.frame_id}: dropped authored value for "
                        f"unknown/removed field '{attr}' (FRAME_CONTRACT, {len(cleaned)} chars)"
                    )

        def _append_frame_text(attr: str, label: str, value: str) -> None:
            cleaned = value.strip()
            if not cleaned:
                return
            # Skip fields the model no longer declares (e.g. a removed field
            # name arriving from stale data) instead of raising on setattr.
            if not hasattr(frame, attr):
                # LOUD-NOT-SILENT: surface the dropped authored content so the
                # prompt<->schema desync is visible and driveable to zero.
                warnings.append(
                    f"WARN: frame {frame.frame_id}: dropped authored '{label or attr}' — "
                    f"target field '{attr}' removed/unknown ({len(cleaned)} chars)"
                )
                return
            line = f"{label}: {cleaned}" if label else cleaned
            existing = getattr(frame, attr, "")
            setattr(frame, attr, _join_prompt_parts(existing, line))

        def _set_enum(obj: object, attr: str, enum_cls: object, value: str) -> None:
            cleaned = value.strip()
            if not cleaned:
                return
            try:
                setattr(obj, attr, enum_cls(cleaned))
            except Exception:  # noqa: bare-except-ok
                warnings.append(
                    f"WARN: frame {frame.frame_id}: invalid {attr} value '{cleaned}' in FRAME_CONTRACT"
                )

        def _resolve_contract_cast_id(token: str) -> str:
            token = token.strip()
            if token.startswith("cast_"):
                return token
            return _resolve_cast_id(token, name_map, warnings)

        shot_variation_fields: dict[str, str] = {}
        for entry in block_lines:
            if ":" not in entry:
                continue
            key, _, value = entry.partition(":")
            key = key.strip()
            value = value.strip()
            if not key:
                continue

            if key in {
                "action_summary",
                "video_optimized_prompt_block",
                "visual_flow_element",
                "frame_state",
                "transition_action",
                "anchor_role",
                "rationale",
                "emotion",
                "shot_description",
                "camera_setup",
                "lighting",
                "background_visual_description",
                "sfx_description",
                "atmospheric_sound_description",
            }:
                _set_frame_text(key, value)
                continue
            if key == "suggested_duration":
                try:
                    frame.suggested_duration = int(value)
                except ValueError:
                    warnings.append(f"WARN: frame {frame.frame_id}: invalid suggested_duration '{value}'")
                continue
            if key == "tension_delta":
                try:
                    frame.tension_delta = float(value)
                except ValueError:
                    warnings.append(f"WARN: frame {frame.frame_id}: invalid tension_delta '{value}'")
                continue
            if key == "emotional_arc":
                _set_enum(frame, "emotional_arc", EmotionalArc, value)
                continue

            if key.startswith("composition."):
                field = key.split(".", 1)[1]
                if field == "movement":
                    # Typed capture: the movement token drives the video
                    # prompt's CAMERA motion line (was hardcoded "as described").
                    frame.camera_movement = value
                _append_frame_text("shot_description", field.replace("_", " "), value)
                continue

            if key.startswith("shot_variation."):
                field = key.split(".", 1)[1]
                shot_variation_fields[field] = value
                _append_frame_text("shot_description", field.replace("_", " "), value)
                continue

            if key.startswith("environment.lighting."):
                field = key.split(".", 2)[2]
                _append_frame_text("lighting", field.replace("_", " "), value)
                continue

            if key.startswith("environment.atmosphere."):
                field = key.split(".", 2)[2]
                _append_frame_text("background_visual_description", field.replace("_", " "), value)
                if field in {"ambient_motion", "weather", "particles"}:
                    _append_frame_text("atmospheric_sound_description", field.replace("_", " "), value)
                continue

            if key in {"environment.materials_present", "environment.foreground_objects"}:
                _append_frame_text(
                    "background_visual_description",
                    key.split(".", 1)[1].replace("_", " "),
                    ", ".join(_parse_contract_value_list(value)),
                )
                continue
            if key in {"environment.midground_detail", "environment.background_depth"}:
                _append_frame_text("background_visual_description", key.split(".", 1)[1].replace("_", " "), value)
                continue

            if key.startswith("background."):
                field = key.split(".", 1)[1]
                if field == "background_sound":
                    _append_frame_text("sfx_description", "", value)
                elif field == "background_music":
                    _append_frame_text("atmospheric_sound_description", "", value)
                elif field == "depth_layers":
                    _append_frame_text("background_visual_description", "depth layers", ", ".join(_parse_contract_value_list(value)))
                else:
                    _append_frame_text("background_visual_description", field.replace("_", " "), value)
                continue

            if key.startswith("directing."):
                field = key.split(".", 1)[1]
                _append_frame_text("shot_description", field.replace("_", " "), value)
                continue

            if key.startswith("cast."):
                parts = key.split(".")
                if len(parts) < 3:
                    continue
                cast_id = _resolve_contract_cast_id(parts[1])
                field = ".".join(parts[2:])
                state_key = f"{cast_id}@{frame.frame_id}"
                state = cast_state_by_key.get(state_key)
                if state is None:
                    state = FrameCastVisible(cast_id=cast_id, frame_id=frame.frame_id)
                    cast_state_by_key[state_key] = state
                    cast_states.append(state)
                    frame.cast_visible.append(state)
                if field == "posture":
                    _set_enum(state, "posture", Posture, value)
                elif field == "frame_role":
                    _set_enum(state, "frame_role", CastFrameRole, value)
                elif field == "emotion_intensity":
                    try:
                        state.emotion_intensity = float(value)
                    except ValueError:
                        warnings.append(f"WARN: frame {frame.frame_id}: invalid emotion_intensity '{value}'")
                elif field in {"props_held", "props_interacted", "clothing_current", "relational_position"}:
                    setattr(state, field, _parse_contract_value_list(value))
                elif field == "prop_relations":
                    relations: dict[str, str] = {}
                    for item in _parse_contract_value_list(value):
                        if "=" in item:
                            prop_id, _, relation = item.partition("=")
                            relations[prop_id.strip()] = relation.strip()
                    state.prop_relations = relations
                elif field in {"active_state_tag", "state"}:
                    # The contract carries the visual state only as
                    # active_state_tag; mirror to both so the two carriers
                    # never diverge (a bare setattr skips the model validator).
                    state.active_state_tag = value
                    state.state = value
                elif hasattr(state, field):
                    setattr(state, field, value)
                continue

            if key.startswith("prop."):
                parts = key.split(".")
                if len(parts) < 3:
                    continue
                prop_id = parts[1].strip()
                field = ".".join(parts[2:])
                state_key = f"{prop_id}@{frame.frame_id}"
                state = prop_states.get(state_key)
                if state is None:
                    state = FramePropVisible(prop_id=prop_id, frame_id=frame.frame_id)
                    prop_states[state_key] = state
                    frame.prop_visible.append(state)
                if field == "frame_role":
                    _set_enum(state, "frame_role", PropFrameRole, value)
                elif field == "interacting_cast":
                    relations: dict[str, str] = {}
                    for item in _parse_contract_value_list(value):
                        if "=" in item:
                            cast_id, _, relation = item.partition("=")
                            relations[_resolve_contract_cast_id(cast_id)] = relation.strip()
                    state.interacting_cast = relations
                elif hasattr(state, field):
                    setattr(state, field, value)
                continue

            if key.startswith("location."):
                parts = key.split(".")
                if len(parts) < 3:
                    continue
                location_id = parts[1].strip()
                field = ".".join(parts[2:])
                state_key = f"{location_id}@{frame.frame_id}"
                state = location_states.get(state_key)
                if state is None:
                    state = {"location_id": location_id, "frame_id": frame.frame_id}
                    location_states[state_key] = state
                if field == "condition_modifiers":
                    values = _parse_contract_value_list(value)
                    state[field] = values
                    frame.location_condition_modifiers = values
                elif field == "atmosphere_override":
                    state[field] = value
                    frame.location_atmosphere_override = value
                elif field == "lighting_override":
                    state[field] = value
                    frame.location_lighting_override = value
                elif field == "damage_level":
                    state[field] = value or "none"
                    frame.location_damage_level = value or "none"
                continue

        if shot_variation_fields:
            # Typed coverage capture: keep shot_type/target_focus/relation as
            # structure on the frame node alongside the prose flattening above.
            frame.shot_type = (shot_variation_fields.get("shot_type") or "").strip()
            frame.target_focus = (shot_variation_fields.get("target_focus") or "").strip()
            relation = (shot_variation_fields.get("prior_frame_relation") or "").strip()
            frame.prior_frame_relation = relation
            hint_kind_map = {
                "angle_change": "angle_change",
                "distance_change": "distance_change",
                "focus_shift": "focus_shift",
                "coverage_break": "coverage_break",
                "movement_break": "movement_break",
                "match_cut": "cut",
            }
            suggest_kind = hint_kind_map.get(relation, "none")
            try:
                frame.sensitivity_hints = FrameSensitivityHints(
                    delta_summary=_join_prompt_parts(
                        shot_variation_fields.get("shot_type", ""),
                        shot_variation_fields.get("variation_reason", ""),
                    ),
                    suggest_to_next_frame=shot_variation_fields.get("variation_reason", ""),
                    suggest_to_next_kind=suggest_kind,
                    suggest_to_prev_frame="",
                    suggest_to_prev_kind="none",
                )
            except Exception:
                warnings.append(
                    f"WARN: frame {frame.frame_id}: invalid shot_variation sensitivity hint"
                )

    return list(prop_states.values()), list(location_states.values())


def _apply_dialogue_coverage_contracts(
    creative_text: str,
    frames: list[FrameNode],
    dialogue_records: list[dict[str, Any]],
    warnings: list[str],
) -> None:
    """Apply Phase 2-authored dialogue reaction coverage after dialogue exists."""
    if not frames or not dialogue_records:
        return

    scene_local_lookup: dict[tuple[str, int], str] = {}
    scene_counts: dict[str, int] = {}
    for frame in frames:
        scene_counts[frame.beat_id] = scene_counts.get(frame.beat_id, 0) + 1
        scene_local_lookup[(frame.beat_id, scene_counts[frame.beat_id])] = frame.frame_id

    frame_by_id = {frame.frame_id: frame for frame in frames}
    dialogue_by_id = {
        str(record.get("dialogue_id") or ""): record
        for record in dialogue_records
        if str(record.get("dialogue_id") or "")
    }
    dialogue_by_scene: dict[str, list[dict[str, Any]]] = {}
    frame_index = {frame.frame_id: index for index, frame in enumerate(frames)}
    for record in dialogue_records:
        beat_id = str(record.get("beat_id") or record.get("scene_id") or "").strip()
        if beat_id:
            dialogue_by_scene.setdefault(beat_id, []).append(record)

    def _resolve_frame_id(raw_header: str) -> str:
        header_fields = _parse_tag_fields(raw_header)
        frame_id = header_fields.get("frame_id", "").strip()
        if frame_id:
            return frame_id
        scene_id = (
            header_fields.get("beat_id")
            or header_fields.get("scene_id")
            or ""
        ).strip()
        local_raw = (
            header_fields.get("local_frame")
            or header_fields.get("frame")
            or header_fields.get("frame_number")
            or ""
        )
        try:
            local_frame = int(str(local_raw).strip())
        except ValueError:
            local_frame = 0
        if scene_id and local_frame:
            return scene_local_lookup.get((scene_id, local_frame), "")
        return ""

    def _nearest_dialogue(frame: FrameNode, anchor: str) -> dict[str, Any] | None:
        scene_dialogue = dialogue_by_scene.get(frame.beat_id, [])
        if not scene_dialogue:
            return None
        normalized = (anchor or "nearest").strip().lower()
        if normalized in dialogue_by_id:
            return dialogue_by_id[normalized]
        current_index = frame_index.get(frame.frame_id, -1)
        candidates = [
            record
            for record in scene_dialogue
            if str(record.get("primary_visual_frame") or "") in frame_index
        ]
        if not candidates:
            return None
        if normalized == "previous":
            previous = [
                record for record in candidates
                if frame_index.get(str(record.get("primary_visual_frame") or ""), -1) < current_index
            ]
            return previous[-1] if previous else min(
                candidates,
                key=lambda record: abs(frame_index[str(record.get("primary_visual_frame") or "")] - current_index),
            )
        if normalized == "next":
            following = [
                record for record in candidates
                if frame_index.get(str(record.get("primary_visual_frame") or ""), -1) > current_index
            ]
            return following[0] if following else min(
                candidates,
                key=lambda record: abs(frame_index[str(record.get("primary_visual_frame") or "")] - current_index),
            )
        return min(
            candidates,
            key=lambda record: abs(frame_index[str(record.get("primary_visual_frame") or "")] - current_index),
        )

    lines = creative_text.splitlines()
    idx = 0
    while idx < len(lines):
        line = lines[idx].strip()
        if not line.startswith("///FRAME_CONTRACT:"):
            idx += 1
            continue
        raw_header = line[len("///FRAME_CONTRACT:"):].strip()
        key_values: dict[str, str] = {}
        idx += 1
        while idx < len(lines):
            stripped = lines[idx].strip()
            if stripped.startswith("///"):
                break
            if stripped.startswith("|") and ":" in stripped:
                key, _, value = stripped[1:].strip().partition(":")
                key_values[key.strip()] = value.strip()
            idx += 1

        coverage = (key_values.get("dialogue.coverage") or "").strip().lower()
        if coverage not in {"reaction", "listener", "under_dialogue"}:
            continue
        frame_id = _resolve_frame_id(raw_header)
        frame = frame_by_id.get(frame_id)
        if frame is None:
            continue
        anchor = key_values.get("dialogue.coverage_anchor", "nearest")
        record = _nearest_dialogue(frame, anchor)
        if record is None:
            warnings.append(
                f"WARN: frame {frame_id}: dialogue.coverage={coverage} but no same-scene dialogue anchor was found"
            )
            continue
        dialogue_id = str(record.get("dialogue_id") or "").strip()
        if dialogue_id and dialogue_id not in frame.dialogue_ids:
            frame.dialogue_ids.append(dialogue_id)
            frame.is_dialogue = True
        reaction_frame_ids = list(record.get("reaction_frame_ids") or [])
        if frame.frame_id not in reaction_frame_ids:
            reaction_frame_ids.append(frame.frame_id)
            record["reaction_frame_ids"] = reaction_frame_ids


# ── Dialogue extraction ───────────────────────────────────────────────────────

def _extract_by_src_lines(creative_lines: list[str], start_line: int, end_line: int) -> str:
    """Extract text from line range (1-indexed input → 0-indexed slice)."""
    s = max(0, start_line - 1)
    e = min(len(creative_lines), end_line)
    return '\n'.join(creative_lines[s:e])


def _validate_fuzzy_anchors(
    src_start: str,
    src_end: str,
    start_line: int,
    end_line: int,
    creative_lines: list[str],
) -> bool:
    """Fuzzy-match src_start and src_end within ±5 lines of the src_lines window."""
    search_start = max(0, start_line - 6)
    search_end   = min(len(creative_lines), end_line + 5)
    search_text  = '\n'.join(creative_lines[search_start:search_end])
    start_ok = (not src_start) or (src_start in search_text)
    end_ok   = (not src_end)   or (src_end   in search_text)
    return start_ok and end_ok


# Natural conversational speaking pace in English. 150 words/min ≈ 2.5
# words/sec; used to estimate how many seconds a dialogue line takes to
# speak so we can decide whether the primary clip needs video extension.
_DIALOGUE_WORDS_PER_SECOND = 2.5

# Fallback frame duration in seconds when a FrameNode doesn't yet have a
# suggested_duration. Matches the pipeline's default clip length.
_DEFAULT_FRAME_DURATION_SEC = 4.0

# Replicate's xai/grok-imagine-video-extension currently extends by short
# segments. Keep planning aligned with the Phase 6 Whisper loop defaults.
_DIALOGUE_EXTENSION_SEGMENT_SEC = 7
_DIALOGUE_PRIMARY_CLIP_MAX_SEC = 10
_DIALOGUE_EXTENSION_HEADROOM_SEC = 0.75
_DIALOGUE_SINGLE_TURN_MAX_SEC = 31.0


def _dialogue_primary_clip_duration(estimated_duration: float, authored_duration: float) -> float:
    """Plan the initial clip length for a single-frame dialogue turn."""
    if estimated_duration > _DIALOGUE_PRIMARY_CLIP_MAX_SEC:
        return float(_DIALOGUE_PRIMARY_CLIP_MAX_SEC)
    return float(min(_DIALOGUE_PRIMARY_CLIP_MAX_SEC, max(authored_duration, math.ceil(estimated_duration), 2)))


def _dialogue_extension_fields(
    *,
    speaker: str,
    raw_line: str,
    estimated_duration: float,
    primary_duration: float,
) -> dict[str, object]:
    """Return frame video-extension fields for a single-frame spoken turn."""
    overflow = max(float(estimated_duration) - float(primary_duration), 0.0)
    if overflow <= _DIALOGUE_EXTENSION_HEADROOM_SEC:
        return {
            "estimated_duration_sec": round(float(estimated_duration), 2),
            "primary_clip_duration_sec": round(float(primary_duration), 2),
            "video_extension_required": False,
            "video_extension_count": 0,
            "video_extension_total_duration_sec": 0.0,
            "video_extension_segment_duration_sec": 0,
            "video_extension_prompt": "",
        }

    max_extension_count = max(
        0,
        int(max(_DIALOGUE_SINGLE_TURN_MAX_SEC - float(primary_duration), 0.0) // _DIALOGUE_EXTENSION_SEGMENT_SEC),
    )
    extension_count = min(
        max(1, math.ceil(overflow / _DIALOGUE_EXTENSION_SEGMENT_SEC)),
        max_extension_count,
    )
    extension_total = float(extension_count * _DIALOGUE_EXTENSION_SEGMENT_SEC)
    return {
        "estimated_duration_sec": round(float(estimated_duration), 2),
        "primary_clip_duration_sec": round(float(primary_duration), 2),
        "video_extension_required": extension_count > 0,
        "video_extension_count": extension_count,
        "video_extension_total_duration_sec": extension_total,
        "video_extension_segment_duration_sec": (
            _DIALOGUE_EXTENSION_SEGMENT_SEC if extension_count > 0 else 0
        ),
        "video_extension_prompt": "",
    }


def _dialogue_record(
    *,
    dialogue_id: str,
    beat_id: str,
    order: int,
    speaker: str,
    cast_id: str,
    frame_id: str,
    raw_line: str,
    performance_direction: str = "",
    env_tags: str = "",
    env_location: Optional[str] = None,
    env_distance: Optional[str] = None,
    env_intensity: Optional[str] = None,
    env_medium: Optional[str] = None,
    env_atmosphere: Optional[list[str]] = None,
    reaction_frame_ids: Optional[list[str]] = None,
    extension_fields: Optional[dict[str, object]] = None,
) -> dict[str, Any]:
    record: dict[str, Any] = {
        "dialogue_id": dialogue_id,
        "beat_id": beat_id,
        "scene_id": beat_id,
        "order": order,
        "speaker": speaker,
        "cast_id": cast_id,
        "start_frame": frame_id,
        "end_frame": frame_id,
        "primary_visual_frame": frame_id,
        "reaction_frame_ids": list(reaction_frame_ids or []),
        "frame_segments": [],
        "frame_id": frame_id,
        "line": raw_line,
        "raw_line": raw_line,
        "performance_direction": performance_direction,
        "env_tags": env_tags,
        "env_location": env_location,
        "env_distance": env_distance,
        "env_intensity": env_intensity,
        "env_medium": env_medium,
        "env_atmosphere": list(env_atmosphere or []),
    }
    record.update(extension_fields or {})
    return record


def _next_frame_dialogue_id(frame_id: str, counts_by_frame: dict[str, int]) -> str:
    cleaned_frame_id = str(frame_id or "").strip()
    if not cleaned_frame_id:
        next_index = sum(counts_by_frame.values()) + 1
        return f"dlg_{next_index:03d}"
    next_index = counts_by_frame.get(cleaned_frame_id, 0) + 1
    counts_by_frame[cleaned_frame_id] = next_index
    return f"dlg_{cleaned_frame_id}_{next_index:02d}"


def _apply_dialogue_record_to_frame(frame: FrameNode, record: dict[str, Any]) -> None:
    dialogue_id = str(record.get("dialogue_id") or "").strip()
    if not dialogue_id:
        return

    turn = FrameDialogueTurn(
        speaker_tag=str(record.get("speaker") or ""),
        cast_id=str(record.get("cast_id") or ""),
        tone_delivery=str(record.get("performance_direction") or ""),
        text=str(record.get("raw_line") or record.get("line") or ""),
        text_coordinate=dialogue_id,
    )
    turns = [
        existing
        for existing in list(getattr(frame, "dialogue", []) or [])
        if str(getattr(existing, "text_coordinate", "") or "").strip() != dialogue_id
    ]
    turns.append(turn)
    frame.dialogue = turns

    if dialogue_id not in frame.dialogue_ids:
        frame.dialogue_ids.append(dialogue_id)
    frame.is_dialogue = True
    frame.text_coordinate = frame.text_coordinate or dialogue_id
    frame.speaker_tag = frame.speaker_tag or turn.speaker_tag
    frame.tone_delivery = frame.tone_delivery or turn.tone_delivery

    if record.get("env_medium") and not frame.dialogue_environment.medium:
        frame.dialogue_environment.medium = str(record.get("env_medium") or "")
    if record.get("env_intensity") and not frame.dialogue_environment.intensity:
        frame.dialogue_environment.intensity = str(record.get("env_intensity") or "")
    if record.get("env_atmosphere") and not frame.dialogue_environment.atmosphere:
        frame.dialogue_environment.atmosphere = list(record.get("env_atmosphere") or [])

    estimated = record.get("estimated_duration_sec")
    if estimated is not None:
        value = float(estimated or 0.0)
        frame.estimated_dialogue_duration_sec = max(
            float(frame.estimated_dialogue_duration_sec or 0.0),
            value,
        )
    primary_duration = record.get("primary_clip_duration_sec")
    if primary_duration is not None and frame.primary_clip_duration_sec is None:
        frame.primary_clip_duration_sec = float(primary_duration or 0.0)
    frame.video_extension_required = (
        frame.video_extension_required
        or bool(record.get("video_extension_required", False))
    )
    frame.video_extension_count = max(
        int(frame.video_extension_count or 0),
        int(record.get("video_extension_count") or 0),
    )
    frame.video_extension_total_duration_sec = max(
        float(frame.video_extension_total_duration_sec or 0.0),
        float(record.get("video_extension_total_duration_sec") or 0.0),
    )
    paths = list(frame.video_extension_paths or [])
    paths.extend(str(path) for path in list(record.get("video_extension_paths") or []) if str(path).strip())
    frame.video_extension_paths = list(dict.fromkeys(paths))
    prompts = list(frame.video_extension_prompts or [])
    if record.get("video_extension_prompt"):
        prompts.append(str(record.get("video_extension_prompt") or ""))
    prompts.extend(str(prompt) for prompt in list(record.get("video_extension_prompts") or []) if str(prompt).strip())
    frame.video_extension_prompts = list(dict.fromkeys(prompts))


def _estimate_dialogue_duration_sec(raw_line: str) -> float:
    """Rough speaking time for ``raw_line``, in seconds.

    Uses a conversational English pace (``_DIALOGUE_WORDS_PER_SECOND``).
    The parser uses this to decide whether a line's block needs to
    spill across more than one frame: if the estimated duration is
    less than the primary frame's clip length, the dialogue fits on
    that single frame and nothing spills (no reaction-frame echo).
    """
    words = (raw_line or "").split()
    if not words:
        return 0.0
    return len(words) / _DIALOGUE_WORDS_PER_SECOND


def adjust_dialogue_segments_from_real_durations(
    project_dir: Path,
    graph: NarrativeGraph,
) -> int:
    """Compatibility no-op for the retired multi-frame caption flow."""
    return 0


def extract_dialogue(
    skeleton_text: str,
    creative_text: str,
    frames: list[FrameNode],
    name_map: dict[str, str],
    warnings: list[str],
) -> list[dict[str, Any]]:
    """Extract frame-owned dialogue records from ///DLG tags in skeleton.

    For each tag:
      1. Parse fields: speaker, cast_id, src_lines, src_start, src_end, perf, env.
      2. Extract verbatim text from creative_output.md at src_lines (primary anchor).
      3. Fuzzy-validate with src_start / src_end anchors (±5 lines).
      4. Assign temporal span = enclosing dlg frame (sequentially matched).
      5. Parse ENV tag fields.

    Assignment contract (updated):
      - One ///DLG tag -> one FrameNode.dialogue turn on a primary frame.
      - DLG tags map linearly: DLG #k → k-th `is_dialogue=True` frame in
        graph order (start of text → start of scene).
      - When the skeleton authored fewer dialogue frames than DLG tags,
        we PROMOTE adjacent non-dialogue frames in the same scene to
        is_dialogue=True until we've made room for every DLG. Dialogue
        retention is prioritised over the outliner's original frame budget.
      - Long lines do not extend across adjacent frames. The FrameNode
        records video-extension metadata so Phase 5 can continue the primary
        clip without increasing frame count.
    """
    creative_lines = creative_text.splitlines()
    dialogue_tag_matches = list(RE_DIALOGUE_TAG.finditer(skeleton_text))

    # ── Frame promotion: ensure >= one is_dialogue=True frame per DLG tag ───
    # Count DLG tags grouped by scene (by proximity in the skeleton, since
    # DLG tags don't self-declare a scene_id). We assume DLG tags appear
    # AFTER the scene's ///SCENE block and BEFORE the next one. For the
    # global promotion pass we just need the total count; per-scene promo
    # is handled by the iterator below which only promotes frames whose
    # scene_id matches the last-used dialogue frame's scene.
    promoted_frame_ids: list[str] = []
    tag_count = len(dialogue_tag_matches)
    dlg_frames = [f for f in frames if f.is_dialogue]
    if tag_count > len(dlg_frames):
        # Walk `frames` in order. Every time we see an is_dialogue=True
        # frame, remember its scene. After the last dialogue frame in a
        # scene, promote the very next non-dialogue frame in the SAME
        # scene. Stop when we have enough dialogue frames for all tags.
        deficit = tag_count - len(dlg_frames)
        last_dlg_scene: Optional[str] = None
        last_dlg_idx: int = -1
        for idx, frame in enumerate(frames):
            if frame.is_dialogue:
                last_dlg_scene = frame.beat_id
                last_dlg_idx = idx
            elif (
                deficit > 0
                and last_dlg_scene is not None
                and frame.beat_id == last_dlg_scene
                and idx == last_dlg_idx + 1
            ):
                # Adjacent frame in same scene — promote.
                frame.is_dialogue = True
                promoted_frame_ids.append(frame.frame_id)
                last_dlg_idx = idx
                deficit -= 1
        # Second pass: if we still have deficit, promote ANY same-scene
        # non-dialogue frame (not just adjacent ones). Last-resort before
        # piling onto existing frames.
        if deficit > 0:
            for idx, frame in enumerate(frames):
                if deficit <= 0:
                    break
                if frame.is_dialogue:
                    continue
                # Does this scene already contain dialogue frames? If so,
                # this frame is a reasonable promotion target.
                scene_has_dlg = any(
                    fr.beat_id == frame.beat_id and fr.is_dialogue
                    for fr in frames
                )
                if scene_has_dlg:
                    frame.is_dialogue = True
                    promoted_frame_ids.append(frame.frame_id)
                    deficit -= 1
        if promoted_frame_ids:
            warnings.append(
                f"INFO: promoted {len(promoted_frame_ids)} non-dialogue frame(s) "
                f"to is_dialogue=True to host all {tag_count} ///DLG tags "
                f"({', '.join(promoted_frame_ids[:5])}"
                f"{'...' if len(promoted_frame_ids) > 5 else ''})"
            )
        if deficit > 0:
            warnings.append(
                f"WARN: {deficit} ///DLG tag(s) will share a dialogue frame with "
                f"another — skeleton under-budgets dialogue frames for this story. "
                f"Dialogue retention preserved but captions will stack."
            )
        # Refresh the dlg_frames list after promotion.
        dlg_frames = [f for f in frames if f.is_dialogue]

    # Sequential dlg frame iterator — DLG tags map to dlg frames in order
    dlg_iter   = iter(dlg_frames)
    current_dlg_frame: Optional[FrameNode] = next(dlg_iter, None)
    last_used_dlg_frame: Optional[FrameNode] = current_dlg_frame

    # frame_id → scene_id lookup
    frame_to_scene: dict[str, str] = {f.frame_id: f.beat_id for f in frames}

    dialogue_records: list[dict[str, Any]] = []
    dlg_counter = 0
    dialogue_counts_by_frame: dict[str, int] = {}

    if not dialogue_tag_matches:
        for assoc_frame in dlg_frames:
            inline_blocks = _extract_inline_dialogue_blocks(
                assoc_frame.source_text or "",
                name_map,
                warnings,
            )
            if not inline_blocks:
                warnings.append(
                    f"WARN: dlg frame {assoc_frame.frame_id} has no inline screenplay dialogue block; "
                    "clearing dlg flag"
                )
                assoc_frame.is_dialogue = False
                continue

            for block in inline_blocks:
                dlg_counter += 1
                dialogue_id = _next_frame_dialogue_id(assoc_frame.frame_id, dialogue_counts_by_frame)
                estimated_duration = _estimate_dialogue_duration_sec(block["raw_line"])
                authored_duration = float(
                    getattr(assoc_frame, "suggested_duration", None)
                    or _DEFAULT_FRAME_DURATION_SEC
                )
                primary_duration = _dialogue_primary_clip_duration(estimated_duration, authored_duration)
                record = _dialogue_record(
                    dialogue_id=dialogue_id,
                    beat_id=assoc_frame.beat_id,
                    order=dlg_counter - 1,
                    speaker=block["speaker"],
                    cast_id=block["cast_id"],
                    frame_id=assoc_frame.frame_id,
                    raw_line=block["raw_line"],
                    performance_direction=block["perf"],
                    extension_fields=_dialogue_extension_fields(
                        speaker=block["speaker"],
                        raw_line=block["raw_line"],
                        estimated_duration=estimated_duration,
                        primary_duration=primary_duration,
                    ),
                )
                dialogue_records.append(record)
                _apply_dialogue_record_to_frame(assoc_frame, record)
    else:
        for m in dialogue_tag_matches:
            raw    = m.group(1)
            fields = _parse_tag_fields(raw)

            speaker     = fields.get('speaker', '').strip()
            cast_id_raw = fields.get('cast_id', '').strip()
            src_lines   = fields.get('src_lines', '').strip()
            src_start   = fields.get('src_start', '').strip().strip('"').strip("'")
            src_end     = fields.get('src_end',   '').strip().strip('"').strip("'")
            perf        = (fields.get('perf') or fields.get('performance_note') or '').strip()
            env_raw     = fields.get('env', '').strip()

            cast_id = cast_id_raw or _resolve_cast_id(speaker, name_map, warnings)

            # ── Extract raw_line from creative_output at src_lines ──────────────
            raw_line   = ''
            start_line = 0
            end_line   = 0

            if src_lines:
                try:
                    if '-' in src_lines:
                        sl_parts   = src_lines.split('-')
                        start_line = int(sl_parts[0].strip())
                        end_line   = int(sl_parts[1].strip())
                    else:
                        start_line = int(src_lines.strip())
                        end_line   = start_line
                    raw_line   = _extract_by_src_lines(creative_lines, start_line, end_line)

                    # Fuzzy anchor validation (warn but don't halt)
                    if (src_start or src_end) and not _validate_fuzzy_anchors(
                        src_start, src_end, start_line, end_line, creative_lines
                    ):
                        warnings.append(
                            f"WARN: DLG anchor mismatch for speaker='{speaker}' "
                            f"src_lines={src_lines} src_start='{src_start[:30]}'"
                        )
                except (ValueError, IndexError) as exc:
                    warnings.append(f"WARN: cannot parse src_lines '{src_lines}' for '{speaker}': {exc}")

            if not raw_line.strip():
                raw_line = fields.get("line", "").strip()

            if not raw_line.strip():
                warnings.append(
                    f"WARN: DLG tag for '{speaker}' has no resolved raw_line (src_lines={src_lines})"
                )
                raw_line = f"[dialogue: {speaker}]"

            # ── ENV parsing ─────────────────────────────────────────────────────
            env_location: Optional[str] = None
            env_distance: Optional[str] = None
            env_intensity: Optional[str] = None
            env_medium: Optional[str]   = None
            env_atmosphere: list[str]   = []

            if env_raw:
                env_parts = _parse_csv(env_raw)
                if len(env_parts) > 0: env_location  = env_parts[0]
                if len(env_parts) > 1: env_distance  = env_parts[1]
                if len(env_parts) > 2: env_intensity  = env_parts[2]
                if len(env_parts) > 3: env_medium     = env_parts[3]
                if len(env_parts) > 4: env_atmosphere = env_parts[4:]

            # ── Temporal span assignment ─────────────────────────────────────────
            if current_dlg_frame is not None:
                assoc_frame = current_dlg_frame
            elif last_used_dlg_frame is not None:
                assoc_frame = last_used_dlg_frame
            elif frames:
                assoc_frame = frames[-1]
            else:
                assoc_frame = None

            if assoc_frame is None:
                warnings.append(
                    f"WARN: DLG tag for '{speaker}' has no frame to own frame-based dialogue"
                )
                continue

            assoc_frame_id = assoc_frame.frame_id if assoc_frame else 'f_001'
            assoc_scene_id = frame_to_scene.get(assoc_frame_id, '')

            # ── Dialogue as a single-frame speaker turn ────────────────────
            # Each ///DLG tag owns exactly one primary speaker frame. Long
            # lines are handled by extending that frame's video clip, not by
            # stealing adjacent reaction/listener frames from the frame budget.
            estimated_duration = _estimate_dialogue_duration_sec(raw_line)
            authored_duration = float(
                getattr(assoc_frame, "suggested_duration", None)
                or _DEFAULT_FRAME_DURATION_SEC
            )
            primary_duration = _dialogue_primary_clip_duration(estimated_duration, authored_duration)
            reaction_frame_ids: list[str] = []
            end_frame_id = assoc_frame_id

            dlg_counter += 1
            dialogue_id = _next_frame_dialogue_id(assoc_frame_id, dialogue_counts_by_frame)

            record = _dialogue_record(
                dialogue_id=dialogue_id,
                beat_id=assoc_scene_id,
                order=dlg_counter - 1,
                speaker=speaker,
                cast_id=cast_id,
                frame_id=assoc_frame_id,
                reaction_frame_ids=reaction_frame_ids,
                raw_line=raw_line.strip(),
                performance_direction=perf,
                env_tags=env_raw,
                env_location=env_location,
                env_distance=env_distance,
                env_intensity=env_intensity,
                env_medium=env_medium,
                env_atmosphere=env_atmosphere,
                extension_fields=_dialogue_extension_fields(
                    speaker=speaker,
                    raw_line=raw_line.strip(),
                    estimated_duration=estimated_duration,
                    primary_duration=primary_duration,
                ),
            )
            record["end_frame"] = end_frame_id
            dialogue_records.append(record)

            # Register dialogue_id on the primary frame only. Long dialogue
            # remains on this frame and continues through video extension.
            if assoc_frame is not None:
                _apply_dialogue_record_to_frame(assoc_frame, record)
                last_used_dlg_frame = assoc_frame
                # Advance only once per DLG tag so multiple tags can share a frame
                # if there's only one dlg frame left. This advance moves us to
                # the next PRIMARY frame for the next DLG.
                next_frame = next(dlg_iter, None)
                if next_frame is not None:
                    current_dlg_frame = next_frame
                # else: current_dlg_frame stays as-is (remaining tags pile onto last frame)

    # Recover inline dialogue blocks that were left untagged even when the
    # creative output contains some ///DLG tags elsewhere. This keeps spoken
    # lines from disappearing simply because a frame was not marked dlg.
    for frame in frames:
        inline_blocks = _extract_inline_dialogue_blocks(
            frame.source_text or "",
            name_map,
            warnings,
        )
        if not inline_blocks:
            continue

        existing_signatures = {
            (
                str(record.get("cast_id") or "").strip().lower(),
                re.sub(
                    r"\s+",
                    " ",
                    str(record.get("raw_line") or record.get("line") or "").strip(),
                ).lower(),
            )
            for record in dialogue_records
            if record.get("primary_visual_frame") == frame.frame_id
        }
        recovered = 0
        for block in inline_blocks:
            signature = (
                (block["cast_id"] or "").strip().lower(),
                re.sub(r"\s+", " ", block["raw_line"].strip()).lower(),
            )
            if signature in existing_signatures:
                continue

            dlg_counter += 1
            dialogue_id = _next_frame_dialogue_id(frame.frame_id, dialogue_counts_by_frame)
            estimated_duration = _estimate_dialogue_duration_sec(block["raw_line"])
            authored_duration = float(
                getattr(frame, "suggested_duration", None)
                or _DEFAULT_FRAME_DURATION_SEC
            )
            primary_duration = _dialogue_primary_clip_duration(estimated_duration, authored_duration)
            record = _dialogue_record(
                dialogue_id=dialogue_id,
                beat_id=frame.beat_id,
                order=dlg_counter - 1,
                speaker=block["speaker"],
                cast_id=block["cast_id"],
                frame_id=frame.frame_id,
                raw_line=block["raw_line"],
                performance_direction=block["perf"],
                extension_fields=_dialogue_extension_fields(
                    speaker=block["speaker"],
                    raw_line=block["raw_line"],
                    estimated_duration=estimated_duration,
                    primary_duration=primary_duration,
                ),
            )
            dialogue_records.append(record)
            _apply_dialogue_record_to_frame(frame, record)
            existing_signatures.add(signature)
            recovered += 1

        if recovered:
            warnings.append(
                f"WARN: recovered {recovered} inline dialogue block(s) on frame {frame.frame_id} "
                "that were not linked by ///DLG tags"
            )

    return dialogue_records


# ── Step 2 main entry ────────────────────────────────────────────────────────

def parse_creative_output(
    creative_text: str,
    skeleton_text: str,
    name_map: dict[str, str],
    warnings: list[str],
) -> dict:
    """Step 2: Parse creative output + skeleton → scenes, frames, dialogue, cast_states.

    Scene definitions live in the skeleton; the creative output drives frame
    extraction (scene headers there are for context tracking only).
    """
    # Scene definitions: skeleton is authoritative
    scenes, scene_order = _extract_scene_map(skeleton_text, warnings, name_map)

    # Merge any scene headers present only in creative output (edge case)
    co_scenes, co_order = _extract_scene_map(creative_text, warnings, name_map)
    for sid, snode in co_scenes.items():
        if sid not in scenes:
            scenes[sid] = snode
    for sid in co_order:
        if sid not in scene_order:
            scene_order.append(sid)

    # Staging plans (skeleton only)
    _attach_staging_plans(skeleton_text, scenes, warnings)

    # Frame extraction (creative output)
    frames, cast_states = extract_frame_markers(creative_text, scenes, name_map, warnings)

    # Phase 2 authored frame enrichment contracts (creative output)
    prop_states, location_states = _apply_frame_contracts(
        creative_text,
        frames,
        cast_states,
        name_map,
        warnings,
    )

    # Dialogue extraction (DLG tags in skeleton, text in creative output)
    dialogue_records = extract_dialogue(skeleton_text, creative_text, frames, name_map, warnings)
    _apply_dialogue_coverage_contracts(creative_text, frames, dialogue_records, warnings)

    return {
        'scenes':       scenes,
        'scene_order':  scene_order,
        'frames':       frames,
        'cast_states':  cast_states,
        'prop_states':  prop_states,
        'location_states': location_states,
        'dialogue':     dialogue_records,
    }


def _reconcile_cast_entities_and_scene_presence(
    cast_nodes: list[CastNode],
    scenes: dict[str, BeatNode],
    frames: list[FrameNode],
    cast_states: list[FrameCastVisible],
    dialogue_records: list[dict[str, Any]],
    warnings: list[str],
) -> None:
    """Normalize parser output against frame-level evidence from creative prose."""
    known_cast_ids = {node.cast_id for node in cast_nodes}
    discovered_cast_ids = {
        cast_id
        for cast_id in (
            [state.cast_id for state in cast_states]
            + [str(record.get("cast_id") or "") for record in dialogue_records]
        )
        if cast_id.startswith("cast_")
    }

    for cast_id in sorted(discovered_cast_ids - known_cast_ids):
        display_name = _display_name_from_cast_id(cast_id)
        cast_nodes.append(
            CastNode(
                cast_id=cast_id,
                name=display_name,
                display_name=display_name,
                source_name=display_name,
                role=NarrativeRole.SUPPORTING,
                provenance=_make_provenance(
                    f"Auto-created from creative_output usage for {cast_id}"
                ),
            )
        )
        known_cast_ids.add(cast_id)
        warnings.append(f"WARN: auto-created cast node '{cast_id}' from creative output")

    states_by_frame: dict[str, list[FrameCastVisible]] = {}
    for state in cast_states:
        states_by_frame.setdefault(state.frame_id, []).append(state)

    frame_lookup = {frame.frame_id: frame for frame in frames}
    dialogue_by_id = {
        str(record.get("dialogue_id") or ""): record
        for record in dialogue_records
        if str(record.get("dialogue_id") or "")
    }
    cast_name_by_id = {node.cast_id: node.name for node in cast_nodes}

    for frame in frames:
        if frame.dialogue_ids:
            speaker_ids = {
                str(dialogue_by_id[did].get("cast_id") or "")
                for did in frame.dialogue_ids
                if did in dialogue_by_id
                and str(dialogue_by_id[did].get("primary_visual_frame") or "") == frame.frame_id
            }
            if speaker_ids:
                context_parts = [frame.source_text or ""]
                prev_frame = frame_lookup.get(frame.previous_frame_id or "")
                if prev_frame and prev_frame.beat_id == frame.beat_id:
                    context_parts.append(prev_frame.source_text or "")
                call_context = " ".join(context_parts).lower()
                if any(token in call_context for token in ("phone", "call", "speakerphone", "voicemail", "on speaker")):
                    for state in states_by_frame.get(frame.frame_id, []):
                        if state.cast_id in speaker_ids or state.frame_role == CastFrameRole.REFERENCED:
                            continue
                        raw_name = cast_name_by_id.get(state.cast_id, _display_name_from_cast_id(state.cast_id))
                        if any(
                            _is_remote_referenced(call_context, token)
                            for token in _remote_reference_candidates(raw_name)
                        ):
                            state.frame_role = CastFrameRole.REFERENCED

        scene = scenes.get(frame.beat_id)
        if not scene:
            continue
        for state in states_by_frame.get(frame.frame_id, []):
            if state.frame_role == CastFrameRole.REFERENCED:
                continue
            if not state.cast_id.startswith("cast_"):
                continue
            if state.cast_id not in scene.cast_present:
                scene.cast_present.append(state.cast_id)

    for scene in scenes.values():
        scene.cast_present = list(dict.fromkeys(scene.cast_present))


# ═══════════════════════════════════════════════════════════════════════════════
# STEP 3 — EDGE WIRING
# ═══════════════════════════════════════════════════════════════════════════════

def _make_edge(
    source_id: str,
    edge_type: EdgeType,
    target_id: str,
    evidence: Optional[list[str]] = None,
    metadata: Optional[dict] = None,
) -> GraphEdge:
    """Build a GraphEdge with a canonical edge_id and parser provenance."""
    eid = canonical_edge_id(source_id, edge_type, target_id)
    return GraphEdge(
        edge_id=eid,
        source_id=source_id,
        target_id=target_id,
        edge_type=edge_type,
        evidence=evidence or [],
        metadata=metadata or {},
        provenance=_make_provenance(f"{source_id} {edge_type.value} {target_id}"),
    )


def wire_edges(graph: NarrativeGraph, warnings: list[str]) -> list[GraphEdge]:
    """Step 3: Wire all edge types and return the full edge list.

    Edge types:
      FOLLOWS          — frame[N] → frame[N+1] (global sequence)
      BELONGS_TO_SCENE — frame → scene
      APPEARS_IN       — cast_id → frame_id (per FrameCastVisible + dialogue derivation)
      AT_LOCATION      — frame_id → location_id
      DIALOGUE_SPANS   — dialogue_id → frame_id (temporal span)
      SPOKEN_BY        — dialogue_id → cast_id
      USES_PROP        — frame_id → prop_id (scene-level props)
      CONTINUITY_CHAIN — frame[N] → frame[N+1] (same scene+location)

    APPEARS_IN derivation runs on two signals so the validator's
    MISSING_APPEARS_IN check doesn't drown projects in re-enrichment debt
    whenever Haiku skips emitting a FrameCastVisible for a speaker:
      1. FrameCastVisible entries (authoritative for blocking/staging).
      2. dialogue.spoken_by × dialogue.primary_visual_frame — a speaker
         is on-camera in their primary_visual_frame by definition, so
         APPEARS_IN is derivable without an LLM round-trip. Dana's Apr-23
         audit showed 84% of cast×frame pairs on Inter_Knotted were
         missing APPEARS_IN purely because enrichment hadn't emitted the
         FrameCastVisible yet; deterministic dialogue-derivation closes
         that gap for the speaking cast at zero cost.
    """
    edges: list[GraphEdge] = []
    seen_edge_ids: set[str] = set()

    def add_edge(e: GraphEdge) -> None:
        if e.edge_id not in seen_edge_ids:
            edges.append(e)
            seen_edge_ids.add(e.edge_id)

    frames_ordered = [graph.frames[fid] for fid in graph.frame_order if fid in graph.frames]

    # FOLLOWS: frame[N] → frame[N+1]
    for idx in range(len(frames_ordered) - 1):
        add_edge(_make_edge(
            frames_ordered[idx].frame_id,
            EdgeType.FOLLOWS,
            frames_ordered[idx + 1].frame_id,
            evidence=["sequential_frame_order"],
        ))

    for frame in frames_ordered:
        fid = frame.frame_id

        # BELONGS_TO_SCENE
        if frame.beat_id:
            add_edge(_make_edge(fid, EdgeType.BELONGS_TO_SCENE, frame.beat_id))

        # AT_LOCATION
        if frame.location_id:
            add_edge(_make_edge(fid, EdgeType.AT_LOCATION, frame.location_id))

        # APPEARS_IN (cast_id → frame_id)
        for cs in get_frame_cast_records(graph, fid):
            add_edge(_make_edge(cs.cast_id, EdgeType.APPEARS_IN, fid))

        # USES_PROP (scene-level — all props in the scene appear in every frame of that scene)
        if frame.beat_id and frame.beat_id in graph.beats:
            for prop_id in graph.beats[frame.beat_id].props_present:
                add_edge(_make_edge(fid, EdgeType.USES_PROP, prop_id))

        # CONTINUITY_CHAIN (same scene + same location as previous frame)
        if frame.next_frame_id and frame.continuity_chain:
            add_edge(_make_edge(fid, EdgeType.CONTINUITY_CHAIN, frame.next_frame_id))

    # DIALOGUE_SPANS + SPOKEN_BY + dialogue-derived APPEARS_IN.
    # New parser output stores dialogue on frames. Legacy graph.dialogue
    # remains readable through dialogue_records_by_id for old saved graphs.
    dialogue_records = dialogue_records_by_id(graph)
    for dialogue_id, record in dialogue_records.items():
        cast_id = str(record.get("cast_id") or "").strip()
        if cast_id:
            add_edge(_make_edge(dialogue_id, EdgeType.SPOKEN_BY, cast_id))

        primary_frame = str(
            record.get("primary_visual_frame")
            or record.get("start_frame")
            or record.get("frame_id")
            or ""
        ).strip()
        evidence = ["dialogue_spoken_by"]
        if not record.get("primary_visual_frame"):
            evidence.append("legacy_start_frame_fallback")
        if cast_id and primary_frame and primary_frame in graph.frames:
            add_edge(_make_edge(
                cast_id,
                EdgeType.APPEARS_IN,
                primary_frame,
                evidence=evidence,
            ))

        start_frame = str(record.get("start_frame") or primary_frame or "").strip()
        end_frame = str(record.get("end_frame") or start_frame or "").strip()
        if start_frame and end_frame and start_frame != end_frame:
            in_range = False
            for fid in graph.frame_order:
                if fid == start_frame:
                    in_range = True
                if in_range:
                    add_edge(_make_edge(dialogue_id, EdgeType.DIALOGUE_SPANS, fid))
                if fid == end_frame:
                    break
        elif start_frame:
            add_edge(_make_edge(dialogue_id, EdgeType.DIALOGUE_SPANS, start_frame))

        for reaction_frame_id in list(record.get("reaction_frame_ids") or []):
            if reaction_frame_id in graph.frames:
                add_edge(_make_edge(
                    dialogue_id,
                    EdgeType.DIALOGUE_SPANS,
                    reaction_frame_id,
                    evidence=["phase2_dialogue_reaction_coverage"],
                ))

    linked_dialogue_ids = set(dialogue_records)
    for frame in frames_ordered:
        for dialogue_id in list(getattr(frame, "dialogue_ids", []) or []):
            if dialogue_id in linked_dialogue_ids:
                add_edge(_make_edge(dialogue_id, EdgeType.DIALOGUE_SPANS, frame.frame_id))

    return edges


# ═══════════════════════════════════════════════════════════════════════════════
# STEP 4 — VALIDATION
# ═══════════════════════════════════════════════════════════════════════════════

def validate(graph: NarrativeGraph, warnings: list[str]) -> list[str]:
    """Step 4: Validate graph integrity per Section 2.8.

    Appends all findings to warnings and returns just the new issues.
    """
    issues: list[str] = []

    cast_ids     = set(graph.cast.keys())
    location_lookup = {**(graph.locations or {}), **(graph.sublocations or {})}
    location_ids = set(location_lookup.keys())
    prop_ids     = set(graph.props.keys())
    frame_ids    = set(graph.frames.keys())

    # Sequential frame order — contiguous with no duplicates
    if len(graph.frame_order) != len(set(graph.frame_order)):
        issues.append("ERROR: duplicate frame_ids in frame_order")

    for idx, fid in enumerate(graph.frame_order):
        expected = f"f_{idx + 1:03d}"
        if fid != expected:
            issues.append(
                f"ERROR: frame_order[{idx}] = '{fid}', expected '{expected}'"
            )

    for frame in graph.frames.values():
        fid = frame.frame_id

        # Empty source_text
        if not frame.source_text or not frame.source_text.strip():
            issues.append(f"ERROR: frame {fid} has empty source_text")

        # Orphan cast
        for cs in get_frame_cast_records(graph, fid):
            if cs.cast_id not in cast_ids:
                issues.append(f"ERROR: frame {fid}: cast_id '{cs.cast_id}' not in graph.cast")

        # Orphan location
        if frame.location_id and frame.location_id not in location_ids:
            issues.append(
                f"ERROR: frame {fid}: location_id '{frame.location_id}' not in graph location registries"
            )

        # dlg frame without any dialogue_ids
        if frame.is_dialogue and not frame.dialogue_ids:
            issues.append(f"WARN: frame {fid} is_dialogue=True but has no dialogue_ids")

    # Orphan props in scenes
    for scene in graph.beats.values():
        for prop_id in scene.props_present:
            if prop_id not in prop_ids:
                issues.append(
                    f"WARN: beat {scene.beat_id}: prop_id '{prop_id}' not in graph.props"
                )

    # Dialogue integrity
    dlg_referenced_frames: set[str] = set()
    for dialogue_id, dialogue in dialogue_records_by_id(graph).items():
        start_frame = str(dialogue.get("start_frame") or dialogue.get("frame_id") or "").strip()
        primary_frame = str(dialogue.get("primary_visual_frame") or start_frame).strip()
        cast_id = str(dialogue.get("cast_id") or "").strip()
        if start_frame:
            dlg_referenced_frames.add(start_frame)

        if primary_frame not in frame_ids:
            issues.append(
                f"WARN: dialogue {dialogue_id}: primary_visual_frame "
                f"'{primary_frame}' not in graph.frames"
            )
        if cast_id not in cast_ids:
            issues.append(
                f"WARN: dialogue {dialogue_id}: cast_id '{cast_id}' not in graph.cast"
            )

    # Dialogue without dlg flag
    for fid in dlg_referenced_frames:
        if fid in graph.frames and not graph.frames[fid].is_dialogue:
            issues.append(
                f"WARN: frame {fid} referenced by dialogue but is_dialogue=False"
            )

    warnings.extend(issues)
    return issues


def _attach_location_floorplans(
    project_dir: Path,
    location_nodes: "list[LocationNode | SubLocationNode]",
    warnings: list[str],
) -> None:
    """Attach the room-intent floorplan sidecar onto (sub)location.floorplan.

    The structured floorplan (top-down walls/openings/objects) is carried out of
    the text manifest DSL as a JSON sidecar (creative_output/room_intent.json,
    keyed by location_id). Here it is hydrated into Floorplan and stamped onto the
    matching ROOT location AND SUB-location node (the Phase-2 set-designer authors
    a floorplan per scene-(sub)location, so a sub that is a distinct room gets its
    OWN geometry — and thus its own distinct directional grid). Additive +
    fail-safe: a missing/unreadable sidecar or a malformed entry leaves `floorplan`
    as None and the legacy LLM screen-space path applies unchanged.

    In scene-construction BYPASS mode nothing attaches: floorplans (from a
    stale sidecar or a Phase-1 authoring run) must not re-arm the engine solve
    or the location-image conditioning while the 3D layer lives in the
    external microservice.
    """
    try:
        from pipeline.graph.directional import scene_construction_bypassed

        if scene_construction_bypassed():
            return
    except Exception:  # noqa: BLE001 — mode probe must never break parsing
        pass
    try:
        from pipeline import manifest_language as _ml

        sidecar = _ml.load_floorplan_sidecar(project_dir)
    except Exception as exc:  # noqa: bare-except-ok — sidecar read must never break parsing
        warnings.append(
            f"WARN: room-intent floorplan sidecar unreadable: {type(exc).__name__}: {exc}"
        )
        return
    if not sidecar:
        return

    from pipeline.graph.schema_support import Floorplan

    for node in location_nodes:
        payload = sidecar.get(getattr(node, "location_id", None))
        if not isinstance(payload, dict) or not payload:
            continue
        try:
            node.floorplan = Floorplan(**payload)
        except Exception as exc:  # noqa: bare-except-ok — one bad floorplan must not block others
            warnings.append(
                f"WARN: room-intent floorplan for '{node.location_id}' skipped: "
                f"{type(exc).__name__}: {exc}"
            )


def _attach_frame_scene_intents(
    project_dir: Path,
    frames: list[FrameNode],
    warnings: list[str],
) -> None:
    """Attach the frame-intent sidecar onto FrameNode.scene_intent.

    The per-frame cast/camera placement (the room-intent the LLM authors as
    structured coords) is carried out of the text manifest DSL as a JSON sidecar
    (creative_output/frame_intent.json, keyed by frame_id). Here it is hydrated
    into FrameSceneIntent and stamped onto the matching FrameNode. The directional
    engine then solves camera_facing + per-cast blocking from this + the location
    floorplan. Additive + fail-safe: a missing/unreadable sidecar or a malformed
    entry leaves `scene_intent` as None and the legacy LLM screen-space path
    applies unchanged. Mirrors _attach_location_floorplans.
    """
    try:
        from pipeline import manifest_language as _ml

        sidecar = _ml.load_frame_intent_sidecar(project_dir)
    except Exception as exc:  # noqa: bare-except-ok — sidecar read must never break parsing
        warnings.append(
            f"WARN: frame-intent sidecar unreadable: {type(exc).__name__}: {exc}"
        )
        return
    if not sidecar:
        return

    from pipeline.graph.schema_support import FrameSceneIntent

    def _set(node, payload):
        if not isinstance(payload, dict) or not payload:
            return
        try:
            node.scene_intent = FrameSceneIntent(**payload)
        except Exception as exc:  # noqa: bare-except-ok — one bad intent must not block others
            warnings.append(
                f"WARN: frame-intent for '{getattr(node, 'frame_id', '?')}' skipped: "
                f"{type(exc).__name__}: {exc}"
            )

    # Path 1 — direct frame_id match (when the producer keys by the final id,
    # e.g. the Phase-1 G1 sidecar). Attached FIRST so scene-local entries below
    # (the Tier-2 AUTHORED geometry, persisted later) override them per frame.
    direct_hit = False
    for node in frames:
        payload = sidecar.get(getattr(node, "frame_id", None))
        if isinstance(payload, dict) and payload:
            _set(node, payload)
            direct_hit = True

    # Path 2 — SCENE-LOCAL keys (`<scene_id>__fNNN`, NNN 1-based within the
    # scene): the Phase-2 producers (`_frame_id_for` — Tier-0 cold placement and
    # the Tier-2 authored-intent persist) key by (scene_id, local_frame) because
    # the graph's global f_NNN ids don't exist yet at Phase 2. The key itself
    # carries the mapping, so attach positionally per scene: the frame ranked
    # i-th (1-based, by sequence_index) within scene S gets `S__f{i:03d}`.
    # Per-scene and per-frame partial coverage is fine — a beat whose intents
    # were dropped upstream no longer discards every other scene's intents
    # (the old all-or-nothing global order-align did exactly that: one dropped
    # beat -> count mismatch -> 0 of N intents attached).
    scene_local = re.compile(r"^(?P<scene>.+)__f(?P<local>\d+)$")
    keyed_scenes = {
        m.group("scene") for m in (scene_local.match(k) for k in sidecar) if m
    }
    attached = 0
    if keyed_scenes:
        by_scene: dict[str, list[Any]] = {}
        for node in sorted(frames, key=lambda n: int(getattr(n, "sequence_index", 0) or 0)):
            by_scene.setdefault(str(getattr(node, "scene_id", "") or ""), []).append(node)
        for scene_id, scene_frames in by_scene.items():
            for local, node in enumerate(scene_frames, start=1):
                payload = sidecar.get(f"{scene_id}__f{local:03d}")
                if isinstance(payload, dict) and payload:
                    _set(node, payload)
                    attached += 1
        unmatched_scenes = keyed_scenes - set(by_scene)
        if unmatched_scenes:
            warnings.append(
                "WARN: frame-intent sidecar names scene(s) absent from the graph: "
                + ", ".join(sorted(unmatched_scenes)[:8])
            )
    if direct_hit or attached:
        return
    # Neither key shape resolved (e.g. every scene renamed) — fall through
    # to the order-align fail-safe below rather than silently dropping all.

    # Path 3 — ORDER-BASED alignment fail-safe for unknown key shapes: both
    # sides are emitted in scene-then-frame order, so the i-th sidecar entry
    # (sorted by its zero-padded key) maps to the i-th frame (by sequence_index).
    # Only align when the counts match — otherwise alignment is unsafe and we
    # leave scene_intent None (legacy path), loudly.
    ordered_keys = sorted(sidecar.keys())
    ordered_frames = sorted(frames, key=lambda n: (int(getattr(n, "sequence_index", 0) or 0)))
    if len(ordered_keys) != len(ordered_frames):
        warnings.append(
            f"WARN: frame-intent count {len(ordered_keys)} != {len(ordered_frames)} frames; "
            "scene_intent not attached (order-align unsafe, legacy path applies)"
        )
        return
    for key, node in zip(ordered_keys, ordered_frames):
        _set(node, sidecar.get(key))


# ═══════════════════════════════════════════════════════════════════════════════
# PUBLIC INTERFACE
# ═══════════════════════════════════════════════════════════════════════════════

def parse_cc_output(
    project_dir: Path,
    project_node: ProjectNode,
    *,
    use_stage2_prose: bool = True,
) -> NarrativeGraph:
    """Parse CC output files and build the complete NarrativeGraph.

    Reads:
      - {project_dir}/creative_output/outline_skeleton.md
      - {project_dir}/creative_output/creative_output.md

    Returns a fully populated NarrativeGraph with all entities, frames,
    dialogue, states, and edges. Ready for Haiku enrichment.

    ``use_stage2_prose`` (manifest projects only): by default a
    creative_output.md carrying Stage-2 node-REP frame contracts overrides the
    manifest frame projection. Callers that detect the prose is STALE relative
    to a re-authored manifest.md (its frame census contradicts the manifest's
    //:Frames blocks — G2 in docs/PROMPT_PIPELINE_REFINEMENT_2026-07-01.md)
    pass False so the manifest projection stays the frame authority. Legacy
    skeleton-only projects (no manifest.md) are unaffected: their prose is the
    primary source, not an override.

    No LLM calls. Expected wall time: <5 seconds.
    """
    warnings: list[str] = []

    project_dir = Path(project_dir)
    co_dir      = project_dir / "creative_output"
    manifest_path = co_dir / "manifest.md"
    skel_path   = co_dir / "outline_skeleton.md"
    prose_path  = co_dir / "creative_output.md"

    global _CURRENT_CC_SOURCE_PATH
    previous_source_path = _CURRENT_CC_SOURCE_PATH
    visual_direction = VisualDirection(
        media_style=project_node.media_style,
        style_prefix=project_node.media_style_prefix,
    )
    try:
        if manifest_path.exists():
            _CURRENT_CC_SOURCE_PATH = "creative_output/manifest.md"
            manifest_text = manifest_path.read_text(encoding='utf-8')
            # Fast pre-validation gate (<10ms) — catches structural issues before translation
            if _parse_manifest_v3 is not None:
                try:
                    doc_v3 = _parse_manifest_v3(manifest_text)
                    if doc_v3.errors:
                        warnings.extend(f"MANIFEST_SYNTAX: {e}" for e in doc_v3.errors)
                    if doc_v3.warnings:
                        warnings.extend(f"MANIFEST_WARNING: {w}" for w in doc_v3.warnings)
                except Exception:  # noqa: bare-except-ok
                    pass  # validation is best-effort; never block parsing
            project_node = _manifest_apply_project_fields(project_node, manifest_text)
            visual_direction = _manifest_visual_direction_from_document(manifest_text, project_node)
            skeleton_text, creative_text = _manifest_legacy_from_document(manifest_text, warnings)
            if prose_path.exists():
                node_rep_text = prose_path.read_text(encoding='utf-8')
                if any(marker in node_rep_text for marker in STAGE2_PROSE_OVERRIDE_MARKERS):
                    if use_stage2_prose:
                        creative_text = node_rep_text
                        warnings.append(
                            "INFO: using creative_output.md Stage 2 node-REP frame contracts over manifest frame projection"
                        )
                    else:
                        warnings.append(
                            "INFO: ignoring stage-2 creative_output.md flagged stale against manifest.md; "
                            "using manifest frame projection"
                        )
        else:
            _CURRENT_CC_SOURCE_PATH = "creative_output/outline_skeleton.md"
            if not skel_path.exists():
                raise FileNotFoundError(f"Skeleton not found: {skel_path}")
            if not prose_path.exists():
                raise FileNotFoundError(f"Creative output not found: {prose_path}")

            skeleton_text = skel_path.read_text(encoding='utf-8')
            creative_text = prose_path.read_text(encoding='utf-8')

        # ── Step 1: Parse entities from skeleton ─────────────────────────────────
        skel_data      = parse_skeleton(skeleton_text, warnings)
    finally:
        _CURRENT_CC_SOURCE_PATH = previous_source_path
    cast_nodes:     list[CastNode]     = skel_data['cast']
    location_nodes: list[LocationNode] = skel_data['locations']
    sublocation_nodes: list[SubLocationNode] = skel_data.get('sublocations', [])
    prop_nodes:     list[PropNode]     = skel_data['props']
    world:          WorldContext       = skel_data.get('world') or WorldContext()
    name_map:       dict[str, str]     = skel_data['name_map']

    # Attach the room-intent floorplan sidecar onto root LocationNodes AND
    # SUB-location nodes (a sub that is a distinct room authors its own floorplan,
    # keyed by its own id in the sidecar — hydrating it here gives the sub its own
    # directional grid). The structured top-down geometry is carried as JSON (not
    # the text DSL) — see _attach_location_floorplans. Fail-safe: no sidecar ->
    # floorplan stays None.
    _attach_location_floorplans(project_dir, [*location_nodes, *sublocation_nodes], warnings)

    # ── Step 2: Parse creative output ────────────────────────────────────────
    co_data = parse_creative_output(creative_text, skeleton_text, name_map, warnings)
    scenes:         dict[str, BeatNode]      = co_data['scenes']
    scene_order:    list[str]                = co_data['scene_order']
    frames:         list[FrameNode]          = co_data['frames']
    cast_states:    list[FrameCastVisible]     = co_data['cast_states']
    prop_states:    list[FramePropVisible]     = co_data.get('prop_states', [])
    location_states: list[dict[str, Any]]      = co_data.get('location_states', [])
    dialogue_records: list[dict[str, Any]] = co_data['dialogue']

    # Attach the per-frame scene-intent sidecar onto FrameNodes. The structured
    # cast/camera placement is carried as JSON (not the text DSL) — see
    # _attach_frame_scene_intents. Fail-safe: no sidecar -> scene_intent stays None
    # and the legacy LLM screen-space path applies unchanged. Mirrors the
    # _attach_location_floorplans call above.
    _attach_frame_scene_intents(project_dir, frames, warnings)

    _reconcile_cast_entities_and_scene_presence(
        cast_nodes=cast_nodes,
        scenes=scenes,
        frames=frames,
        cast_states=cast_states,
        dialogue_records=dialogue_records,
        warnings=warnings,
    )

    known_cast_ids = {node.cast_id for node in cast_nodes}
    cast_states = [state for state in cast_states if state.cast_id in known_cast_ids]
    scene_cast_usage: dict[str, set[str]] = {
        scene_id: {cast_id for cast_id in scene.cast_present if cast_id in known_cast_ids}
        for scene_id, scene in scenes.items()
    }
    frame_scene_ids = {frame.frame_id: frame.beat_id for frame in frames}
    for state in cast_states:
        scene_id = frame_scene_ids.get(state.frame_id)
        if not scene_id:
            continue
        frame_role = getattr(getattr(state, "frame_role", None), "value", getattr(state, "frame_role", None))
        if frame_role == CastFrameRole.REFERENCED.value:
            continue
        scene_cast_usage.setdefault(scene_id, set()).add(state.cast_id)
    for dialogue_record in dialogue_records:
        cast_id = str(dialogue_record.get("cast_id") or "")
        if cast_id not in known_cast_ids:
            continue
        scene_id = frame_scene_ids.get(
            str(
                dialogue_record.get("primary_visual_frame")
                or dialogue_record.get("start_frame")
                or ""
            )
        )
        if scene_id:
            scene_cast_usage.setdefault(scene_id, set()).add(cast_id)
    for scene_id, scene in scenes.items():
        scene.cast_present = sorted(scene_cast_usage.get(scene_id, set()))
    for frame in frames:
        cast_ids = getattr(frame, "cast_ids", None)
        if cast_ids:
            frame.cast_ids = [cast_id for cast_id in cast_ids if cast_id in known_cast_ids]
        frame.cast_visible = [
            record for record in (getattr(frame, "cast_visible", []) or [])
            if record.cast_id in known_cast_ids
        ]

    # ── Update location usage from beat/frame references ─────────────────────
    loc_by_id = {n.location_id: n for n in [*location_nodes, *sublocation_nodes]}
    scene_location_refs: dict[str, set[str]] = {}
    for frame in frames:
        if frame.beat_id and frame.location_id:
            scene_location_refs.setdefault(frame.beat_id, set()).add(frame.location_id)
    for scene in scenes.values():
        # Update location.scenes_used for every location referenced by any
        # frame in this beat — beat headers carry a single primary location,
        # but frames can pin their own via the `loc=` marker override so a
        # beat can legitimately touch multiple locations.
        referenced_locs = set(scene_location_refs.get(scene.beat_id, set()))
        if scene.location_id:
            referenced_locs.add(scene.location_id)
        for loc_id in referenced_locs:
            loc = loc_by_id.get(loc_id)
            if loc and scene.beat_id not in loc.scenes_used:
                loc.scenes_used.append(scene.beat_id)

    # ── Ordered sequences ─────────────────────────────────────────────────────
    frame_order    = [f.frame_id for f in frames]
    dialogue_order = [
        str(record.get("dialogue_id") or "")
        for record in dialogue_records
        if str(record.get("dialogue_id") or "")
    ]

    # ── Assemble graph ────────────────────────────────────────────────────────
    from pipeline.graph.schema import StorySpine
    from pipeline.manifest_language import _manifest_extract_story_spine

    story_spine = StorySpine()
    try:
        # Prefer raw manifest.md (///StorySpine), then skeleton/creative text.
        spine_candidates: list[str] = []
        if manifest_path.exists():
            try:
                spine_candidates.append(manifest_path.read_text(encoding="utf-8"))
            except OSError:
                pass
        spine_candidates.extend([skeleton_text or "", creative_text or ""])
        for spine_source in spine_candidates:
            if not spine_source or not re.search(
                r"^///\s*StorySpine\b", spine_source, re.MULTILINE | re.IGNORECASE
            ):
                continue
            spine_data = _manifest_extract_story_spine(spine_source)
            story_spine = StorySpine(
                logline=str(spine_data.get("logline") or ""),
                arc=[str(a) for a in (spine_data.get("arc") or []) if str(a).strip()],
                throughline=str(spine_data.get("throughline") or ""),
            )
            break
    except Exception as exc:  # noqa: bare-except-ok
        warnings.append(f"WARN: story_spine extract skipped: {type(exc).__name__}: {exc}")

    graph = NarrativeGraph(
        project=project_node,
        story_spine=story_spine,
        cast={n.cast_id: n for n in cast_nodes},
        locations={n.location_id: n for n in location_nodes},
        sublocations={n.location_id: n for n in sublocation_nodes},
        props={n.prop_id: n for n in prop_nodes},
        beats=scenes,
        frames={f.frame_id: f for f in frames},
        dialogue={},
        world=world,
        visual=visual_direction,
        frame_order=frame_order,
        beat_order=scene_order,
        dialogue_order=dialogue_order,
        build_log=list(warnings),
    )

    # Mark seeded domains
    graph.seeded_domains.update({
        'cast_identity':    bool(cast_nodes),
        'locations':        bool(location_nodes),
        'props':            bool(prop_nodes),
        'world_context':    any(
            bool(getattr(world, field, None))
            for field in (
                "world_description",
                "era",
                "current_period",
                "culture",
                "technology_level",
                "architecture_style",
                "principles",
            )
        ),
        'visual_direction': bool(visual_direction.media_style or visual_direction.style_prefix),
        'story_spine': bool(
            story_spine.logline or story_spine.throughline or story_spine.arc
        ),
        'beats':            bool(scenes),
        'scenes':           bool(scenes),
        'frames':           bool(frames),
        'dialogue':         bool(dialogue_records),
    })


    # ── F1+F2+F5 Derivation Pass — close the schema-population gaps that
    # were measured 100% null in the audit but are deterministic projections
    # of data already in the graph. No LLM ask, no Replicate cost.
    try:
        _derive_post_parse_fields(graph, warnings)
    except Exception as exc:  # noqa: bare-except-ok
        warnings.append(
            f"WARN: post-parse derivation skipped: {type(exc).__name__}: {exc}"
        )

    try:
        _populate_simplified_graph_contract(graph, warnings)
    except Exception as exc:  # noqa: bare-except-ok
        warnings.append(
            f"WARN: simplified graph contract projection skipped: {type(exc).__name__}: {exc}"
        )

    # ── Step 3: Wire edges ────────────────────────────────────────────────────
    graph.edges = wire_edges(graph, warnings)
    graph.seeded_domains['edges_relationships'] = True
    graph.seeded_domains['edges_continuity']    = True

    # ── Step 4: Validate ──────────────────────────────────────────────────────
    issues = validate(graph, warnings)

    # Final build_log with all warnings + issues
    graph.build_log = list(warnings)

    error_count = sum(1 for w in issues if w.startswith('ERROR'))
    warn_count  = sum(1 for w in issues if w.startswith('WARN'))

    log.info(
        "cc_parser: %d cast | %d locations | %d props | %d scenes | "
        "%d frames | %d dialogue | %d edges | %d errors | %d warnings",
        len(cast_nodes), len(location_nodes), len(prop_nodes),
        len(scenes), len(frames), len(dialogue_records),
        len(graph.edges), error_count, warn_count,
    )

    return graph
