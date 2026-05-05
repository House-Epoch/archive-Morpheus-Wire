"""
CC-First Deterministic Parser — graph/cc_parser.py
====================================================

Deterministic, no-LLM parser that reads CC output files and builds the
complete NarrativeGraph. Replaces Morpheus Agents 1–3.

Reads:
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

from media_paths import frame_video_path
from media.ffmpeg_runner import run_ffprobe
from .api import get_frame_cast_state_models
from .schema import (
    NarrativeGraph,
    ProjectNode,
    Provenance,
    WorldContext,
    CastNode,
    CastIdentity,
    CastStateVariant,
    CastFrameState,
    CastFrameRole,
    PropStateVariant,
    PropFrameState,
    PropFrameRole,
    LocationFrameState,
    LocationNode,
    LocationDirections,
    LocationDirectionView,
    PropNode,
    SceneNode,
    StagingBeat,
    FrameNode,
    FrameBackground,
    LightingDirection,
    LightingQuality,
    EmotionalArc,
    Posture,
    DialogueNode,
    DialogueFrameSegment,
    GraphEdge,
    EdgeType,
    NarrativeRole,
    TimeOfDay,
    canonical_edge_id,
)

log = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════════════════════
# REGEX PATTERNS — Section 2.3 of the spec
# ═══════════════════════════════════════════════════════════════════════════════

RE_CAST_TAG      = re.compile(r'^///CAST:\s*(.*)$', re.MULTILINE)
RE_LOCATION_TAG  = re.compile(r'^///LOCATION:\s*(.*)$', re.MULTILINE)
RE_LOCATION_DIR  = re.compile(r'^///LOCATION_DIR:\s*(.*)$', re.MULTILINE)
RE_PROP_TAG      = re.compile(r'^///PROP:\s*(.*)$', re.MULTILINE)
RE_SETTING_TAG   = re.compile(r'^///SETTING:\s*(.*)$', re.MULTILINE)
RE_SCENE_TAG     = re.compile(r'^///SCENE:\s*(.*)$', re.MULTILINE)
RE_DIALOGUE_TAG  = re.compile(r'^///DLG:\s*(.*)$', re.MULTILINE)

# Frame marker — lines starting with /// but NOT entity/meta tag keywords
RE_FRAME_MARKER  = re.compile(
    r'^///\s+(?!CAST:|LOCATION:|LOCATION_DIR:|PROP:|SETTING:|SCENE:|SCENE_STAGING:|DIALOGUE:|DIALGOUE:|DLG:|ADDITION_JUSTIFICATION:)(.+)$',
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
    entity_enricher vs schema_refresh vs operator).

    Wraps the helper in try/except so a malformed node never crashes
    the parser; missing provenance is recoverable, missing nodes is
    not.
    """
    try:
        from .field_provenance import stamp_field_provenance
    except Exception:  # pragma: no cover - import path safety
        return
    tag_id = (fields_map or {}).get("id") or ""
    tag_kind = type(node).__name__.replace("Node", "").upper()
    source_path = f"creative_output/outline_skeleton.md:///{tag_kind} id={tag_id}" if tag_id else None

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
    # 2026-05-03). Writers whose value DOESN'T live in a tag (mid-
    # prose REP rewrites, operator chat edits) should still pass
    # source_chunk — that's where it earns its keep.

    # Walk the model_fields and stamp every non-default scalar/list/dict.
    # `field_provenance` itself is excluded via the helper's path check.
    if not hasattr(node, "model_fields"):
        return
    for fname in node.model_fields:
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
        except Exception:
            continue
    # Stamp interesting nested-submodel fields too — these are the
    # ones the audit identified as drift-prone (era, cultural_grounding,
    # voice fields). We keep the path explicit so we get one entry per
    # drift-prone leaf, not one entry for the whole submodel.
    nested_paths: list[str] = []
    if isinstance(getattr(node, "identity", None), object) and hasattr(node, "identity"):
        nested_paths.extend([
            "identity.age_descriptor", "identity.gender", "identity.ethnicity",
            "identity.build", "identity.skin",
            "identity.hair_length", "identity.hair_style", "identity.hair_color",
            "identity.clothing", "identity.clothing_style", "identity.clothing_fabric",
            "identity.footwear", "identity.accessories",
            "identity.physical_description", "identity.wardrobe_description",
            "identity.era", "identity.cultural_grounding",
        ])
    if isinstance(getattr(node, "voice", None), object) and hasattr(node, "voice"):
        nested_paths.extend([
            "voice.voice_description", "voice.tone", "voice.pitch",
            "voice.accent", "voice.delivery_style", "voice.tempo",
            "voice.emotional_range", "voice.vocal_style",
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
        except Exception:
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
        r"^///(?:CAST|LOCATION|LOCATION_DIR|PROP|SETTING|SCENE|SCENE_STAGING|FRAME|FRAME_CONTRACT|DIALOGUE|DIALGOUE|DLG|ADDITION_JUSTIFICATION):",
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


def _parse_directional_views(value: str) -> LocationDirections:
    """Parse slash-outline `/:directional_views` into LocationDirections.

    Accepted compact form:
      north: display wall; south: main floor; east: racks; west: stairs
    """
    directions = LocationDirections()
    if not value:
        return directions
    valid_directions = {"north", "south", "east", "west", "exterior"}
    for segment in re.split(r"\s*;\s*", value):
        if not segment.strip() or ":" not in segment:
            continue
        direction, _, description = segment.partition(":")
        direction = direction.strip().lower()
        description = re.sub(r"\s+", " ", description).strip()
        if direction in valid_directions and description:
            setattr(directions, direction, LocationDirectionView(description=description))
    return directions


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

    for key, val in cast_name_map.items():
        if _compact_token(key) == compact:
            return val

    if compact:
        for key, val in cast_name_map.items():
            key_compact = _compact_token(key)
            if not key_compact:
                continue
            if len(compact) >= 3 and (
                key_compact.startswith(compact) or compact.startswith(key_compact)
            ):
                return val
            if min(len(compact), len(key_compact)) >= 5 and (
                compact in key_compact or key_compact in compact
            ):
                return val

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
        cleaned = re.sub(r'\s+', ' ', raw_name.strip()).lower()
        if not cleaned:
            continue
        candidates = {cleaned}
        compact = _compact_token(raw_name)
        if compact:
            candidates.add(compact)
        first = cleaned.split()[0]
        candidates.add(first)
        for token in candidates:
            if (
                f"call from {token}" in lower
                or f"from {token}" in lower and "call" in lower
                or f"{token} on speaker" in lower
            ):
                referenced.add(cast_id)
                break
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

        # Section 2.4: build physical_description string
        physical_description = (
            f"{age} {gender}, {build} build, {skin} skin, "
            f"{hair_color} {hair_length} {hair_style} hair"
        ).strip()

        identity = CastIdentity(
            age_descriptor=age or None,
            gender=gender or None,
            build=build or None,
            skin=skin or None,
            hair_length=hair_length or None,
            hair_style=hair_style or None,
            hair_color=hair_color or None,
            clothing=_parse_csv(fields.get('clothing', '')),
            clothing_style=fields.get('clothing_style') or None,
            clothing_fabric=fields.get('clothing_fabric') or None,
            footwear=fields.get('footwear') or None,
            accessories=_parse_csv(fields.get('accessories', '')),
            physical_description=physical_description,
            wardrobe_description=fields.get('wardrobe', ''),
            # AUDIT-2 from 2026-05-02 audit — Phase 2 entity_enrichment
            # writes era + cultural_grounding into the ///CAST tag; lift
            # them onto the structured node so downstream consumers don't
            # need to re-parse the skeleton text.
            era=fields.get('era', '').strip(),
            cultural_grounding=fields.get('cultural_grounding', '').strip(),
        )

        # state_tags: "base" always implied; each listed tag gets a CastStateVariant
        state_variants: dict[str, CastStateVariant] = {
            "base": CastStateVariant(state_tag="base", derived_from="base"),
        }
        for tag in _parse_csv(fields.get('state_tags', '')):
            if tag and tag != 'base':
                state_variants[tag] = CastStateVariant(state_tag=tag, derived_from="base")
        for variant_fields in _parse_embedded_slash_fields(embedded_block, ("variants", "variant")):
            raw_tag = (
                variant_fields.get("state_tag")
                or variant_fields.get("tag")
                or variant_fields.get("name")
                or ""
            )
            tag = _slugify(raw_tag)
            if not tag or tag == "base":
                continue
            details = [
                variant_fields.get("description") or "",
                variant_fields.get("appearance") or "",
                variant_fields.get("wardrobe") or "",
                variant_fields.get("hair") or "",
                variant_fields.get("eye") or variant_fields.get("eyes") or "",
                variant_fields.get("build") or "",
                variant_fields.get("age") or "",
            ]
            description = "; ".join(part for part in (d.strip() for d in details) if part)
            state_variants[tag] = CastStateVariant(
                state_tag=tag,
                description=description,
                derived_from="base",
            )

        node = CastNode(
            cast_id=cast_id,
            name=name,
            display_name=name,
            source_name=source_name or name,
            identity=identity,
            personality=", ".join(_parse_csv(fields.get('personality', ''))),
            role=_resolve_narrative_role(fields.get('role', 'supporting')),
            arc_summary=fields.get('arc', ''),
            story_summary=fields.get('description', ''),
            state_variants=state_variants,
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


def extract_location_tags(skeleton_text: str, warnings: list[str]) -> list[LocationNode]:
    """Extract LocationNode list from ///LOCATION + ///LOCATION_DIR tags."""
    loc_map: dict[str, LocationNode] = {}

    # First pass: base LocationNodes
    for m in RE_LOCATION_TAG.finditer(skeleton_text):
        raw = m.group(1)
        embedded_block = _block_after_tag(skeleton_text, m.end())
        fields = _merge_main_slash_fields(_parse_tag_fields(raw), raw, embedded_block)

        loc_id = fields.get('id', '').strip()
        name   = fields.get('name', '').strip()
        if not loc_id or not name:
            warnings.append(f"WARN: LOCATION tag missing id or name: {raw[:100]}")
            continue

        # `parent` is optional on ///LOCATION and identifies a sub-area
        # variant inside another location (LocationNode.parent_location_id
        # in the schema; see graph/schema.py:760 docstring "May have
        # child variants (INT/EXT, sub-areas)"). Phase 1's prompt asks
        # the LLM to emit a separate ///LOCATION tag per sub-area with
        # parent=loc_<root>; the parser persists the link so Phase 4's
        # reference collector can render the variant against the parent's
        # locked atmosphere/architecture envelope.
        parent_raw = (fields.get('parent') or '').strip() or None
        if parent_raw and parent_raw == loc_id:
            warnings.append(
                f"WARN: LOCATION '{loc_id}' declares itself as its own parent; ignoring parent field."
            )
            parent_raw = None
        node = LocationNode(
            location_id=loc_id,
            name=name,
            location_type=fields.get('type', 'exterior') or 'exterior',
            atmosphere=fields.get('atmosphere', ''),
            material_palette=_parse_csv(fields.get('material_palette', '')),
            architecture_keywords=_parse_csv(fields.get('architecture', '')),
            flora=fields.get('flora') or None,
            description=fields.get('description', ''),
            # AUDIT-2 — lift Phase 2 enrichment world-lock fields.
            era=fields.get('era', '').strip(),
            cultural_grounding=fields.get('cultural_grounding', '').strip(),
            parent_location_id=parent_raw,
            directions=_parse_directional_views(fields.get("directional_views", "")),
            provenance=_make_provenance(raw),
        )
        _stamp_initial_fields(node, raw, fields)
        loc_map[loc_id] = node

        for index, sub_fields in enumerate(_parse_embedded_slash_fields(embedded_block, ("sublocations", "sublocation", "variants", "variant")), start=1):
            sub_name = (sub_fields.get("name") or sub_fields.get("title") or "").strip()
            if not sub_name:
                warnings.append(f"WARN: LOCATION '{loc_id}' has embedded sublocation without /:name")
                continue
            sub_id = (
                sub_fields.get("id")
                or sub_fields.get("location_id")
                or f"{loc_id}_{_slugify(sub_name) or index}"
            ).strip()
            if sub_id in loc_map:
                continue
            sub_node = LocationNode(
                location_id=sub_id,
                name=sub_name,
                location_type=sub_fields.get("type") or fields.get("type", "exterior") or "exterior",
                atmosphere=sub_fields.get("atmosphere") or fields.get("atmosphere", ""),
                material_palette=_parse_csv(sub_fields.get("material_palette") or sub_fields.get("materials") or ""),
                architecture_keywords=_parse_csv(sub_fields.get("architecture") or ""),
                flora=sub_fields.get("flora") or None,
                description=sub_fields.get("description") or sub_fields.get("appearance") or "",
                era=sub_fields.get("era", fields.get("era", "")).strip(),
                cultural_grounding=sub_fields.get("cultural_grounding", fields.get("cultural_grounding", "")).strip(),
                parent_location_id=loc_id,
                directions=_parse_directional_views(sub_fields.get("directional_views", "")),
                provenance=_make_provenance(str(sub_fields)),
            )
            _stamp_initial_fields(sub_node, str(sub_fields), sub_fields)
            loc_map[sub_id] = sub_node

    # Second pass: attach direction views from ///LOCATION_DIR tags
    for m in RE_LOCATION_DIR.finditer(skeleton_text):
        raw = m.group(1)
        fields = _merge_main_slash_fields(_parse_tag_fields(raw), raw, _block_after_tag(skeleton_text, m.end()))

        loc_id    = fields.get('id', '').strip()
        direction = fields.get('direction', '').lower().strip()

        if loc_id not in loc_map:
            warnings.append(f"WARN: LOCATION_DIR references unknown location '{loc_id}'")
            continue

        valid_directions = ('north', 'south', 'east', 'west', 'exterior')
        if direction not in valid_directions:
            warnings.append(
                f"WARN: LOCATION_DIR has unknown direction '{direction}' for '{loc_id}'"
            )
            continue

        view = LocationDirectionView(
            description=fields.get('description', ''),
            key_features=_parse_csv(fields.get('features', '')),
            depth_description=fields.get('depth', ''),
        )
        setattr(loc_map[loc_id].directions, direction, view)

    # Third pass: validate parent_location_id references resolve. An
    # unresolvable parent silently degrades the variant to a root
    # location (so Phase 4 still renders something) but emits a WARN
    # so the operator can spot LLM typos in the parent slug.
    for node in loc_map.values():
        if node.parent_location_id and node.parent_location_id not in loc_map:
            warnings.append(
                f"WARN: LOCATION '{node.location_id}' references unknown parent "
                f"'{node.parent_location_id}'; treating as a root location."
            )
            node.parent_location_id = None

    return list(loc_map.values())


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
                state_tag=tag,
                name=variant.get("name") or tag,
                description=variant.get("description") or "",
                appearance=variant.get("appearance") or variant.get("description") or "",
                operation=variant.get("operation") or "",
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
            narrative_significance=fields.get('significance', ''),
            story_summary=prop_summary,
            state_variants=prop_state_variants,
            associated_cast=_parse_csv(fields.get('associated_cast', '')),
            material_context=_parse_csv(fields.get('materials', '')),
            # AUDIT-2 — lift Phase 2 enrichment world-lock fields.
            era=fields.get('era', '').strip(),
            cultural_grounding=fields.get('cultural_grounding', '').strip(),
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
    world = WorldContext(
        world_description=world_description or None,
        era=_first_setting_field(fields, "era", "year", "period") or None,
        current_period=year_or_period or None,
        culture=_first_setting_field(fields, "culture", "cultural_grounding") or None,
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
        provenance=_make_provenance((raw + "\n" + embedded_block).strip()),
    )
    _stamp_initial_fields(world, raw, fields)
    return world


def build_name_to_id_map(
    cast_nodes: list[CastNode],
    location_nodes: list[LocationNode],
    prop_nodes: list[PropNode],
) -> dict[str, str]:
    """Build display-name → entity-id lookup for name resolution."""
    name_map: dict[str, str] = {}
    for n in cast_nodes:
        name_map[n.name.lower().strip()] = n.cast_id
        name_map[_slugify(n.name)] = n.cast_id
        name_map[_compact_token(n.name)] = n.cast_id
    for n in location_nodes:
        name_map[n.name.lower().strip()] = n.location_id
        name_map[_slugify(n.name)] = n.location_id
        name_map[_compact_token(n.name)] = n.location_id
    for n in prop_nodes:
        name_map[n.name.lower().strip()] = n.prop_id
        name_map[_slugify(n.name)] = n.prop_id
        name_map[_compact_token(n.name)] = n.prop_id
    return name_map


def parse_skeleton(skeleton_text: str, warnings: list[str]) -> dict:
    """Step 1: Parse skeleton text → entities dict.

    Returns dict with keys: cast, locations, props, name_map.
    """
    cast_nodes     = extract_cast_tags(skeleton_text, warnings)
    location_nodes = extract_location_tags(skeleton_text, warnings)
    prop_nodes     = extract_prop_tags(skeleton_text, warnings)
    world          = extract_setting_tag(skeleton_text, warnings)
    name_map       = build_name_to_id_map(cast_nodes, location_nodes, prop_nodes)

    return {
        'cast':      cast_nodes,
        'locations': location_nodes,
        'props':     prop_nodes,
        'world':     world,
        'name_map':  name_map,
    }


# ═══════════════════════════════════════════════════════════════════════════════
# STEP 2 — CREATIVE OUTPUT PARSING
# ═══════════════════════════════════════════════════════════════════════════════

# ── Scene extraction ─────────────────────────────────────────────────────────

def _extract_scene_map(text: str, warnings: list[str]) -> tuple[dict[str, SceneNode], list[str]]:
    """Extract SceneNode dict + ordered scene_id list from ///SCENE tags."""
    scenes: dict[str, SceneNode] = {}
    scene_order: list[str] = []

    for m in RE_SCENE_TAG.finditer(text):
        raw = m.group(1)
        fields = _parse_tag_fields(raw)

        scene_id = fields.get('id', '').strip()
        if not scene_id:
            warnings.append(f"WARN: SCENE tag missing id: {raw[:100]}")
            continue

        if scene_id in scenes:
            continue  # deduplicate; first occurrence wins

        num_m = re.search(r'scene_0*(\d+)', scene_id)
        scene_number = int(num_m.group(1)) if num_m else 0

        location_id = fields.get('location', '').strip()
        tod_str     = fields.get('time_of_day', '').strip()
        tod         = _resolve_time_of_day(tod_str)
        int_ext     = fields.get('int_ext', 'INT').upper()

        # Placeholder heading — updated post-parse with real location name
        scene_heading = f"{int_ext}. {location_id} — {tod_str.upper()}"

        # cast_states field → initial per-cast state defaults for the scene
        # Stored temporarily in provenance metadata; applied during frame extraction.
        node = SceneNode(
            scene_id=scene_id,
            scene_number=scene_number,
            title=fields.get('title', ''),
            location_id=location_id or None,
            time_of_day=tod,
            int_ext=int_ext,
            scene_heading=scene_heading,
            cast_present=_parse_csv(fields.get('cast', '')),
            props_present=_parse_csv(fields.get('props', '')),
            mood_keywords=_parse_csv(fields.get('mood', '')),
            pacing=fields.get('pacing') or None,
            provenance=_make_provenance(raw),
        )
        # Stash cast_states for frame extraction (not a schema field)
        node.__dict__['_cast_states_raw'] = fields.get('cast_states', '')

        scenes[scene_id] = node
        scene_order.append(scene_id)

    return scenes, scene_order


# ── Staging extraction ────────────────────────────────────────────────────────

def _extract_staging_blocks(text: str) -> list[str]:
    """Collect full ///SCENE_STAGING blocks including multiline | continuations.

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
        if stripped.startswith('///SCENE_STAGING:'):
            first_content = stripped[len('///SCENE_STAGING:'):].strip()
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
) -> tuple[str, dict[str, StagingBeat]]:
    """Parse a collapsed SCENE_STAGING block into (scene_id, staging_plan dict)."""
    id_match = re.search(r'id=(scene_\w+)', block_content)
    if not id_match:
        warnings.append(f"WARN: SCENE_STAGING missing id: {block_content[:100]}")
        return '', {}

    scene_id = id_match.group(1)
    staging_plan: dict[str, StagingBeat] = {}

    for beat_name in ('start', 'mid', 'end'):
        pattern = re.compile(
            rf'\b{beat_name}:\s*(.+?)(?=\b(?:start|mid|end):|$)',
            re.DOTALL | re.IGNORECASE,
        )
        bm = pattern.search(block_content)
        if not bm:
            continue

        beat_raw = bm.group(1).strip().strip('|').strip()
        beat = StagingBeat()

        # Each cast entry: cast_id=position,looking_at,facing,eye_direction
        for entry_m in re.finditer(r'(cast_\w+)=([^|]+)', beat_raw):
            c_id   = entry_m.group(1).strip()
            values = [v.strip() for v in entry_m.group(2).strip().split(',')]
            if len(values) >= 1:
                beat.cast_positions[c_id]  = values[0]
            if len(values) >= 2:
                beat.cast_looking_at[c_id] = values[1]
            if len(values) >= 3:
                beat.cast_facing[c_id]     = values[2]
            if len(values) >= 4:
                beat.cast_eye_direction[c_id] = values[3]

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
            beat.prop_positions[p_id] = values[0]
            if len(values) >= 3:
                first, second = values[1], values[2]
                if first.startswith("cast_"):
                    cast_id, relation = first, second
                elif second.startswith("cast_"):
                    cast_id, relation = second, first
                else:
                    cast_id, relation = "", ""
                if cast_id and relation:
                    beat.prop_cast_relations.setdefault(p_id, {})[cast_id] = relation

        staging_plan[beat_name] = beat

    return scene_id, staging_plan


def _attach_staging_plans(
    skeleton_text: str,
    scenes: dict[str, SceneNode],
    warnings: list[str],
) -> None:
    """Parse all ///SCENE_STAGING blocks and attach them to their SceneNodes."""
    for block_content in _extract_staging_blocks(skeleton_text):
        scene_id, staging_plan = _parse_staging_block(block_content, warnings)
        if scene_id and scene_id in scenes:
            scenes[scene_id].staging_plan = staging_plan
        elif scene_id:
            warnings.append(f"WARN: SCENE_STAGING references unknown scene '{scene_id}'")

    for scene_id, scene in scenes.items():
        if not scene.staging_plan and scene.cast_present:
            warnings.append(
                f"WARN: scene {scene_id} has {len(scene.cast_present)} cast but no "
                "///SCENE_STAGING — enricher will have no positional guidance for this scene"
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
    scenes: dict[str, SceneNode],
    name_map: dict[str, str],
    warnings: list[str],
) -> tuple[list[FrameNode], list[CastFrameState]]:
    """Walk creative_output.md line by line, extracting /// frame markers.

    Tracks current scene context (updated on ///SCENE lines).
    For each frame marker:
      1. Parse marker fields (cast, cam, dlg, cast_states).
      2. Capture paragraph text until next /// or EOF.
      3. Build FrameNode with incremented sequence_index.
      4. Build base CastFrameState per cast member.
      5. Link previous_frame_id / next_frame_id.

    Returns (list[FrameNode], list[CastFrameState]).
    """
    lines = creative_text.splitlines()
    frames: list[FrameNode]           = []
    all_cast_states: list[CastFrameState] = []

    frame_counter   = 0
    current_scene_id   = ''
    current_location_id = ''
    current_time_of_day: Optional[TimeOfDay] = None
    # cast_id → active_state_tag default for current scene
    scene_cast_defaults: dict[str, str] = {}

    re_scene_inline = re.compile(r'^///SCENE:\s*(.+)$')
    re_staging_inline = re.compile(r'^///SCENE_STAGING:')
    re_frame_inline = re.compile(
        r'^///\s+(?!CAST:|LOCATION:|LOCATION_DIR:|PROP:|SCENE:|SCENE_STAGING:|DIALOGUE:|DIALGOUE:|DLG:|ADDITION_JUSTIFICATION:)(.+)$',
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

            # Apply cast_states overrides from this scene header
            cast_states_raw = fields.get('cast_states', '')
            if cast_states_raw:
                for pair in cast_states_raw.split(','):
                    pair = pair.strip()
                    if ':' in pair:
                        c_id, _, s_tag = pair.partition(':')
                        scene_cast_defaults[c_id.strip()] = s_tag.strip()

            i += 1
            continue

        # Skip SCENE_STAGING lines (handled separately via _attach_staging_plans)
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

            # Build base CastFrameState per cast member
            frame_cast_states: list[CastFrameState] = []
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
                cs = CastFrameState(
                    cast_id=c_id,
                    frame_id=frame_id,
                    frame_role=frame_role,
                    active_state_tag=active_tag,
                    action=frame_actions.get(c_id),
                    movement=frame_movements.get(c_id),
                    acting_cue=frame_acting_cues.get(c_id),
                    voice_quality=frame_voice_quality.get(c_id),
                    posture=posture_value,
                    screen_position=frame_screen_position.get(c_id),
                    looking_at=frame_looking_at.get(c_id),
                    facing_direction=frame_facing.get(c_id),
                    eye_direction=frame_eye_direction.get(c_id),
                    emotion=frame_emotions.get(c_id),
                    emotion_intensity=intensity_value,
                    provenance=_make_provenance(prov_text),
                )
                frame_cast_states.append(cs)
                all_cast_states.append(cs)

            # FrameNode
            frame_node = FrameNode(
                frame_id=frame_id,
                scene_id=current_scene_id,
                sequence_index=frame_counter - 1,
                source_text=source_text,
                narrative_beat=source_text,
                is_dialogue=is_dialogue,
                location_id=frame_location_id or None,
                time_of_day=current_time_of_day,
                cast_states=frame_cast_states,
                background=FrameBackground(
                    camera_facing=cam,
                    background_sound=marker_fields.get('background_sound', '').strip() or None,
                    background_action=marker_fields.get('background_action', '').strip() or None,
                ),
                provenance=_make_provenance(
                    source_text[:200] if source_text else marker_content or "(cc_parser)"
                ),
            )
            if suggested_duration_marker:
                try:
                    frame_node.suggested_duration = int(float(suggested_duration_marker))
                except ValueError:
                    warnings.append(f"WARN: frame {frame_id}: invalid suggested_duration '{suggested_duration_marker}'")
            ambient_motion = marker_fields.get('ambient_motion', '').strip()
            if ambient_motion:
                frame_node.environment.atmosphere.ambient_motion = ambient_motion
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
                frame.scene_id == prev.scene_id
                and frame.location_id is not None
                and frame.location_id == prev.location_id
            )

    return frames, all_cast_states


def _parse_contract_value_list(value: str) -> list[str]:
    return [part.strip() for part in re.split(r"[,;]", value or "") if part.strip()]


def _derive_post_parse_fields(graph: "NarrativeGraph", warnings: list[str]) -> None:
    """Fill schema fields that are deterministic projections of data
    already in the graph but were left empty by the parse passes above.

    Closes three audit-flagged gaps:

    F1 — Cross-reference relations (graph.cast_frame_states[*].prop_relations
         and graph.prop_frame_states[*].interacting_cast and the legacy
         convenience lists props_held / props_interacted). The prose's
         FRAME_CONTRACT bundle gives us cast.<id>.looking_at: prop_<id>
         and prop.<id>.holder_cast_id: cast_<id>; we materialize the
         reciprocal relations so prompt builders that read either side
         get the same truth.

    F2 — clothing_current. CastFrameState.clothing_current was 100% null
         across every project in the audit because the prose contract
         never explicitly emits a clothing list per frame. The data is
         already in CastNode.identity.clothing (the bible-defined
         wardrobe). For non-base state_tag entries we still default to
         the base wardrobe — variant deltas live in the variant's
         description, not in a separate clothing list — but at least
         clothing_current is populated so downstream prompt builders
         stop falling back to `[]`.

    F5 — Index fields:
         - CastNode.first_appearance, CastNode.scenes_present
         - PropNode.introduction_frame, PropNode.scenes_used
         - LocationNode.time_of_day_variants
         - frame_completeness {frame_id: bool} — has all required
           bundles populated

         All pure walks of frame_order × cast/prop/location_frame_states.
         No LLM ask, no Replicate cost.
    """
    cfs = graph.cast_frame_states or {}
    pfs = graph.prop_frame_states or {}
    frame_order = list(graph.frame_order or [])
    frames = graph.frames or {}

    # ── F1 — derive cross-reference relations ────────────────────────────
    # Walk every CastFrameState; if `looking_at` points at a prop_id (i.e.
    # value starts with "prop_") add a "looking_at" entry to prop_relations
    # AND mark the legacy props_interacted list. If the matching
    # PropFrameState's holder_cast_id is the cast_id, also tag the
    # relation as "holding" (more specific) and add to props_held.
    for cast_state in cfs.values():
        if not isinstance(cast_state.prop_relations, dict):
            cast_state.prop_relations = {}
        looking = (cast_state.looking_at or "").strip()
        if looking.startswith("prop_"):
            prop_state = pfs.get(f"{looking}@{cast_state.frame_id}")
            holder = (prop_state.holder_cast_id if prop_state else None) or ""
            relation = "holding" if holder == cast_state.cast_id else "looking_at"
            cast_state.prop_relations.setdefault(looking, relation)
        # If the cast bundle declared its own holder via prop.holder_cast_id,
        # the prop_state would already know. Materialize the reciprocal:
    for prop_state in pfs.values():
        holder = (prop_state.holder_cast_id or "").strip()
        if holder:
            # Update the matching cast_state to record "holding".
            cast_state = cfs.get(f"{holder}@{prop_state.frame_id}")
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
    for cast_state in cfs.values():
        relations = cast_state.prop_relations or {}
        if not relations:
            continue
        held = sorted({pid for pid, rel in relations.items() if rel in {"holding", "carrying", "wielding"}})
        interacted = sorted({pid for pid, rel in relations.items() if rel not in {"none", "absent"}})
        if not cast_state.props_held:
            cast_state.props_held = held
        if not cast_state.props_interacted:
            cast_state.props_interacted = interacted

    # ── F2 — clothing_current default from CastNode.identity ─────────────
    #
    # AUDIT-1 from 2026-05-02 audit. Previously this seeded every frame's
    # `clothing_current` with the legacy `identity.clothing` short list
    # (e.g. ["silk kimono", "ribbon"]) regardless of whether Phase 2
    # entity_enrichment had rewritten `wardrobe_description` into a richer
    # period-grounded paragraph (e.g. "Layered silk hanfu ruqun in soft
    # blues..."). Result: the legacy "silk kimono" tokens propagated into
    # 15/15 frames in flower-courtesan, masking the world-lock everywhere
    # downstream that read clothing_current.
    #
    # Fix: when an enriched wardrobe_description exists (>= 64 chars,
    # the entity_enricher's lower bound), LEAVE `clothing_current` empty
    # for that frame. The prompt assembler's `_build_cast_invariants` and
    # the prompt-sheet builder already prefer wardrobe_description in that
    # case (commit 2be9cd1) and emit the rich paragraph as the
    # `wearing` field. Falling back to the legacy clothing list is only
    # for entities that were never enriched.
    cast_nodes = graph.cast or {}
    for cast_state in cfs.values():
        if cast_state.clothing_current:
            continue
        cast_node = cast_nodes.get(cast_state.cast_id)
        if cast_node is None:
            continue
        identity = getattr(cast_node, "identity", None)
        wardrobe_desc = ""
        if identity is not None:
            wardrobe_desc = (getattr(identity, "wardrobe_description", "") or "").strip()
        # Skip seeding clothing_current when the enricher has produced a
        # rich wardrobe paragraph. Downstream consumers prefer
        # wardrobe_description directly via _build_cast_invariants.
        if wardrobe_desc and len(wardrobe_desc) >= 64:
            continue
        # Fallback path — entity not enriched, use legacy short list.
        clothing: list[str] = []
        if identity is not None:
            clothing = list(getattr(identity, "clothing", None) or [])
        if not clothing:
            clothing = list(getattr(cast_node, "clothing", None) or [])
        if clothing:
            cast_state.clothing_current = clothing

    # ── F5 — index field derivation ──────────────────────────────────────
    cast_first: dict[str, str] = {}
    cast_scenes: dict[str, list[str]] = {}
    for fid in frame_order:
        frame = frames.get(fid)
        if frame is None:
            continue
        scene_id = frame.scene_id
        for key in cfs:
            if not key.endswith(f"@{fid}"):
                continue
            cid = key.split("@", 1)[0]
            cast_first.setdefault(cid, fid)
            seen = cast_scenes.setdefault(cid, [])
            if scene_id and scene_id not in seen:
                seen.append(scene_id)
    for cid, node in cast_nodes.items():
        if not getattr(node, "first_appearance", None) and cid in cast_first:
            node.first_appearance = cast_first[cid]
        if not getattr(node, "scenes_present", None) and cid in cast_scenes:
            node.scenes_present = cast_scenes[cid]

    prop_first: dict[str, str] = {}
    prop_scenes: dict[str, list[str]] = {}
    for fid in frame_order:
        frame = frames.get(fid)
        if frame is None:
            continue
        scene_id = frame.scene_id
        for key in pfs:
            if not key.endswith(f"@{fid}"):
                continue
            pid = key.split("@", 1)[0]
            prop_first.setdefault(pid, fid)
            seen = prop_scenes.setdefault(pid, [])
            if scene_id and scene_id not in seen:
                seen.append(scene_id)
    prop_nodes = graph.props or {}
    for pid, node in prop_nodes.items():
        if not getattr(node, "introduction_frame", None) and pid in prop_first:
            node.introduction_frame = prop_first[pid]
        if not getattr(node, "scenes_used", None) and pid in prop_scenes:
            node.scenes_used = prop_scenes[pid]

    # location.time_of_day_variants — distinct time_of_day values across
    # every frame that uses this location.
    loc_tods: dict[str, list[str]] = {}
    for fid in frame_order:
        frame = frames.get(fid)
        if frame is None or not frame.location_id:
            continue
        tod = frame.time_of_day
        if tod is None:
            continue
        tod_str = tod.value if hasattr(tod, "value") else str(tod)
        seen = loc_tods.setdefault(frame.location_id, [])
        if tod_str and tod_str not in seen:
            seen.append(tod_str)
    location_nodes = graph.locations or {}
    for lid, node in location_nodes.items():
        if not getattr(node, "time_of_day_variants", None) and lid in loc_tods:
            node.time_of_day_variants = loc_tods[lid]

    # frame_completeness map: per-frame six-flag dict aligned with
    # NarrativeGraph.frame_completeness schema. Each flag answers a
    # narrow question about whether the frame collected enough data
    # for downstream prompt builders. Prior implementation wrote a
    # single bool per frame, which mismatched the schema's
    # dict[str, dict[str, bool]] shape and triggered Pydantic
    # serialization warnings on every graph dump.
    lfs = graph.location_frame_states or {}
    completeness: dict[str, dict[str, bool]] = {}
    for fid in frame_order:
        frame = frames.get(fid)
        if frame is None:
            continue
        cast_wired = any(k.endswith(f"@{fid}") for k in cfs)
        prop_required = any(
            (cs.looking_at or "").startswith("prop_")
            for cs in cfs.values()
            if cs.frame_id == fid
        )
        props_tracked = (not prop_required) or any(k.endswith(f"@{fid}") for k in pfs)
        location_resolved = bool(getattr(frame, "location_id", None)) and any(
            k.endswith(f"@{fid}") for k in lfs
        )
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


def _apply_frame_contracts(
    creative_text: str,
    frames: list[FrameNode],
    cast_states: list[CastFrameState],
    name_map: dict[str, str],
    warnings: list[str],
) -> tuple[list[PropFrameState], list[LocationFrameState]]:
    """Apply Phase 2 authored ///FRAME_CONTRACT blocks to parsed frames.

    This is the no-LLM replacement for Phase 3 frame enrichment. Writers emit
    graph-ready frame metadata before graph construction; the parser only
    normalizes it into schema fields.
    """
    frame_by_id = {frame.frame_id: frame for frame in frames}
    scene_local_lookup: dict[tuple[str, int], str] = {}
    scene_counts: dict[str, int] = {}
    for frame in frames:
        scene_counts[frame.scene_id] = scene_counts.get(frame.scene_id, 0) + 1
        scene_local_lookup[(frame.scene_id, scene_counts[frame.scene_id])] = frame.frame_id

    cast_state_by_key = {f"{state.cast_id}@{state.frame_id}": state for state in cast_states}
    prop_states: dict[str, PropFrameState] = {}
    location_states: dict[str, LocationFrameState] = {}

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
            scene_id = header_fields.get("scene_id", "").strip()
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
            if cleaned:
                setattr(frame, attr, cleaned)

        def _set_enum(obj: object, attr: str, enum_cls: object, value: str) -> None:
            cleaned = value.strip()
            if not cleaned:
                return
            try:
                setattr(obj, attr, enum_cls(cleaned))
            except Exception:
                warnings.append(
                    f"WARN: frame {frame.frame_id}: invalid {attr} value '{cleaned}' in FRAME_CONTRACT"
                )

        def _resolve_contract_cast_id(token: str) -> str:
            token = token.strip()
            if token.startswith("cast_"):
                return token
            return _resolve_cast_id(token, name_map, warnings)

        for entry in block_lines:
            if ":" not in entry:
                continue
            key, _, value = entry.partition(":")
            key = key.strip()
            value = value.strip()
            if not key:
                continue

            if key in {"action_summary", "video_optimized_prompt_block", "visual_flow_element"}:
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
                if hasattr(frame.composition, field):
                    setattr(frame.composition, field, value)
                continue

            if key.startswith("environment.lighting."):
                field = key.split(".", 2)[2]
                if field == "direction":
                    _set_enum(frame.environment.lighting, "direction", LightingDirection, value)
                elif field == "quality":
                    _set_enum(frame.environment.lighting, "quality", LightingQuality, value)
                elif hasattr(frame.environment.lighting, field):
                    setattr(frame.environment.lighting, field, value)
                continue

            if key.startswith("environment.atmosphere."):
                field = key.split(".", 2)[2]
                if hasattr(frame.environment.atmosphere, field):
                    setattr(frame.environment.atmosphere, field, value)
                continue

            if key in {"environment.materials_present", "environment.foreground_objects"}:
                setattr(frame.environment, key.split(".", 1)[1], _parse_contract_value_list(value))
                continue
            if key in {"environment.midground_detail", "environment.background_depth"}:
                setattr(frame.environment, key.split(".", 1)[1], value)
                continue

            if key.startswith("background."):
                field = key.split(".", 1)[1]
                if field == "depth_layers":
                    frame.background.depth_layers = _parse_contract_value_list(value)
                elif hasattr(frame.background, field):
                    setattr(frame.background, field, value)
                continue

            if key.startswith("directing."):
                field = key.split(".", 1)[1]
                if hasattr(frame.directing, field):
                    setattr(frame.directing, field, value)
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
                    state = CastFrameState(
                        cast_id=cast_id,
                        frame_id=frame.frame_id,
                        provenance=_make_provenance(provenance_text),
                    )
                    cast_state_by_key[state_key] = state
                    cast_states.append(state)
                if field == "posture":
                    _set_enum(state, "posture", Posture, value)
                elif field == "frame_role":
                    _set_enum(state, "frame_role", CastFrameRole, value)
                elif field == "emotion_intensity":
                    try:
                        state.emotion_intensity = float(value)
                    except ValueError:
                        warnings.append(f"WARN: frame {frame.frame_id}: invalid emotion_intensity '{value}'")
                elif field in {"props_held", "props_interacted", "clothing_current", "delta_fields"}:
                    setattr(state, field, _parse_contract_value_list(value))
                elif field == "prop_relations":
                    relations: dict[str, str] = {}
                    for item in _parse_contract_value_list(value):
                        if "=" in item:
                            prop_id, _, relation = item.partition("=")
                            relations[prop_id.strip()] = relation.strip()
                    state.prop_relations = relations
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
                    state = PropFrameState(
                        prop_id=prop_id,
                        frame_id=frame.frame_id,
                        provenance=_make_provenance(provenance_text),
                    )
                    prop_states[state_key] = state
                if field == "frame_role":
                    _set_enum(state, "frame_role", PropFrameRole, value)
                elif field == "interacting_cast":
                    relations: dict[str, str] = {}
                    for item in _parse_contract_value_list(value):
                        if "=" in item:
                            cast_id, _, relation = item.partition("=")
                            relations[_resolve_contract_cast_id(cast_id)] = relation.strip()
                    state.interacting_cast = relations
                elif field == "delta_fields":
                    state.delta_fields = _parse_contract_value_list(value)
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
                    state = LocationFrameState(
                        location_id=location_id,
                        frame_id=frame.frame_id,
                        provenance=_make_provenance(provenance_text),
                    )
                    location_states[state_key] = state
                if field in {"condition_modifiers", "delta_fields"}:
                    setattr(state, field, _parse_contract_value_list(value))
                elif hasattr(state, field):
                    setattr(state, field, value)
                continue

    return list(prop_states.values()), list(location_states.values())


def _apply_dialogue_coverage_contracts(
    creative_text: str,
    frames: list[FrameNode],
    dialogue_nodes: list[DialogueNode],
    warnings: list[str],
) -> None:
    """Apply Phase 2-authored dialogue reaction coverage after dialogue exists."""
    if not frames or not dialogue_nodes:
        return

    scene_local_lookup: dict[tuple[str, int], str] = {}
    scene_counts: dict[str, int] = {}
    for frame in frames:
        scene_counts[frame.scene_id] = scene_counts.get(frame.scene_id, 0) + 1
        scene_local_lookup[(frame.scene_id, scene_counts[frame.scene_id])] = frame.frame_id

    frame_by_id = {frame.frame_id: frame for frame in frames}
    dialogue_by_id = {node.dialogue_id: node for node in dialogue_nodes}
    dialogue_by_scene: dict[str, list[DialogueNode]] = {}
    frame_index = {frame.frame_id: index for index, frame in enumerate(frames)}
    for node in dialogue_nodes:
        dialogue_by_scene.setdefault(node.scene_id, []).append(node)

    def _resolve_frame_id(raw_header: str) -> str:
        header_fields = _parse_tag_fields(raw_header)
        frame_id = header_fields.get("frame_id", "").strip()
        if frame_id:
            return frame_id
        scene_id = header_fields.get("scene_id", "").strip()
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

    def _nearest_dialogue(frame: FrameNode, anchor: str) -> DialogueNode | None:
        scene_dialogue = dialogue_by_scene.get(frame.scene_id, [])
        if not scene_dialogue:
            return None
        normalized = (anchor or "nearest").strip().lower()
        if normalized in dialogue_by_id:
            return dialogue_by_id[normalized]
        current_index = frame_index.get(frame.frame_id, -1)
        candidates = [
            node
            for node in scene_dialogue
            if node.primary_visual_frame in frame_index
        ]
        if not candidates:
            return None
        if normalized == "previous":
            previous = [
                node for node in candidates
                if frame_index.get(node.primary_visual_frame, -1) < current_index
            ]
            return previous[-1] if previous else min(candidates, key=lambda node: abs(frame_index[node.primary_visual_frame] - current_index))
        if normalized == "next":
            following = [
                node for node in candidates
                if frame_index.get(node.primary_visual_frame, -1) > current_index
            ]
            return following[0] if following else min(candidates, key=lambda node: abs(frame_index[node.primary_visual_frame] - current_index))
        return min(candidates, key=lambda node: abs(frame_index[node.primary_visual_frame] - current_index))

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
        node = _nearest_dialogue(frame, anchor)
        if node is None:
            warnings.append(
                f"WARN: frame {frame_id}: dialogue.coverage={coverage} but no same-scene dialogue anchor was found"
            )
            continue
        if node.dialogue_id not in frame.dialogue_ids:
            frame.dialogue_ids.append(node.dialogue_id)
        if frame.frame_id not in node.reaction_frame_ids:
            node.reaction_frame_ids.append(frame.frame_id)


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

# Legacy name — retained for callers that haven't switched to the
# duration-based spill decision yet. Treated as an advisory target
# upper bound (~12 words per ~4s frame = ~3 words/sec) rather than a
# hard ceiling.
_DIALOGUE_WORDS_PER_FRAME = 12
_DIALOGUE_MAX_SPILL_FRAMES = 3
_DIALOGUE_MIN_WORDS_PER_CHUNK = 3

# Replicate's xai/grok-imagine-video-extension currently extends by short
# segments. Keep planning conservative; Phase 5 may cap to provider limits.
_DIALOGUE_EXTENSION_SEGMENT_SEC = 10
_DIALOGUE_PRIMARY_CLIP_MAX_SEC = 10
_DIALOGUE_EXTENSION_HEADROOM_SEC = 0.75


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
    """Return DialogueNode extension fields for a single-frame spoken turn."""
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

    total_extension = math.ceil(overflow)
    extension_count = max(1, math.ceil(total_extension / _DIALOGUE_EXTENSION_SEGMENT_SEC))
    segment_duration = min(_DIALOGUE_EXTENSION_SEGMENT_SEC, max(2, total_extension))
    clean_line = re.sub(r"\s+", " ", raw_line or "").strip()
    prompt = (
        f"Continue the same shot and performance for {speaker}. "
        f"Keep the same camera angle, blocking, lighting, and cast continuity. "
        f"Continue only this spoken turn: {clean_line}"
    ).strip()
    return {
        "estimated_duration_sec": round(float(estimated_duration), 2),
        "primary_clip_duration_sec": round(float(primary_duration), 2),
        "video_extension_required": True,
        "video_extension_count": extension_count,
        "video_extension_total_duration_sec": float(total_extension),
        "video_extension_segment_duration_sec": int(segment_duration),
        "video_extension_prompt": prompt,
    }


def _merge_dialogue_segments(
    segments: list[DialogueFrameSegment],
) -> list[DialogueFrameSegment]:
    merged = [
        {
            "frame_id": segment.frame_id,
            "text": str(segment.text or "").strip(),
        }
        for segment in segments
        if str(segment.text or "").strip()
    ]
    if len(merged) <= 1:
        return []

    while len(merged) > _DIALOGUE_MAX_SPILL_FRAMES:
        merge_index = max(0, len(merged) - 2)
        merged[merge_index + 1]["text"] = (
            f"{merged[merge_index]['text']} {merged[merge_index + 1]['text']}"
        ).strip()
        del merged[merge_index]

    changed = True
    while changed and len(merged) > 1:
        changed = False
        for index, segment in enumerate(list(merged)):
            if len(segment["text"].split()) >= _DIALOGUE_MIN_WORDS_PER_CHUNK:
                continue
            if index < len(merged) - 1:
                merged[index + 1]["text"] = (
                    f"{segment['text']} {merged[index + 1]['text']}"
                ).strip()
                del merged[index]
            else:
                merged[index - 1]["text"] = (
                    f"{merged[index - 1]['text']} {segment['text']}"
                ).strip()
                del merged[index]
            changed = True
            break

    if len(merged) <= 1:
        return []

    return [
        DialogueFrameSegment(frame_id=segment["frame_id"], text=segment["text"], order=index)
        for index, segment in enumerate(merged)
    ]


def _split_dialogue_line_across_frames(
    raw_line: str,
    span_frame_ids: list[str],
    frame_durations: list[float] | None = None,
) -> list[DialogueFrameSegment]:
    """Split ``raw_line`` across ``span_frame_ids`` **proportional to each
    frame's duration**.

    Mental model (from the user): a dialogue is a time-block that lays
    across the timeline. Each frame is a time-slot with its own
    duration; the amount of the dialogue that shows on a frame is the
    fraction of the dialogue's time-block that overlaps that frame.
    Equivalently: the frame with twice the duration of its neighbour
    carries roughly twice the words of that neighbour.

    Rules:
      - Single-frame span → return ``[]``. The UI renders the full line
        on that one primary frame. (Short phrases never get duplicated
        on reaction frames.)
      - Multi-frame span → each frame receives
        ``round(total_words * frame_duration / total_span_duration)``
        words, with a boundary-aware adjustment (±2 words) so a chunk
        doesn't land mid-phrase. Any rounding remainder lands on the
        final frame so no word is ever dropped.
      - If ``frame_durations`` is missing or zero-sum, falls back to an
        even split (same behaviour as before the time-weighted
        redesign).
    """
    clean = (raw_line or "").strip()
    if not clean or not span_frame_ids:
        return []
    words = clean.split()
    n = len(words)
    frame_count = len(span_frame_ids)
    if frame_count <= 1 or n == 0:
        return []  # single-frame span — UI renders whole line on primary

    # Build per-frame word targets either from frame durations
    # (preferred — matches the "block that lays across frames" mental
    # model) or from an even split (fallback for callers that don't
    # plumb durations through).
    total_duration = (
        sum(d for d in (frame_durations or []) if d and d > 0)
        if frame_durations
        else 0.0
    )
    if (
        frame_durations
        and len(frame_durations) == frame_count
        and total_duration > 0
    ):
        word_targets: list[int] = []
        allocated = 0
        for i, dur in enumerate(frame_durations):
            share = n * (dur / total_duration) if dur and dur > 0 else 0.0
            target = max(1, round(share))
            # Clamp so we never allocate more than remains.
            target = min(target, n - allocated - (frame_count - i - 1))
            target = max(target, 1) if (allocated + target) < n else target
            word_targets.append(target)
            allocated += target
        # Deposit any rounding remainder on the last frame.
        if allocated < n:
            word_targets[-1] += n - allocated
    else:
        base = n // frame_count
        extras = n - base * frame_count
        word_targets = [base + (1 if i < extras else 0) for i in range(frame_count)]

    boundary_chars = (".", "!", "?", ",")
    segments: list[DialogueFrameSegment] = []
    cursor = 0
    for i, frame_id in enumerate(span_frame_ids):
        is_last_frame = i == frame_count - 1
        target_len = word_targets[i]
        if is_last_frame:
            chunk_words = words[cursor:]
        else:
            ideal_end = min(cursor + target_len, n)
            # Prefer a punctuation boundary within ±2 words so we don't
            # cut a sentence mid-phrase.
            scan_lo = max(cursor + 1, ideal_end - 2)
            scan_hi = min(n, ideal_end + 2)
            chosen = ideal_end
            for j in range(scan_hi - 1, scan_lo - 1, -1):
                w = words[j]
                if w and w[-1] in boundary_chars:
                    chosen = j + 1  # include the boundary word
                    break
            chunk_words = words[cursor:chosen]
            if not chunk_words:
                # Guarantee forward progress — emit at least one word per
                # non-final frame so the tail isn't starved.
                chunk_words = [words[cursor]]
                chosen = cursor + 1
            cursor = chosen

        chunk_text = " ".join(chunk_words).strip()
        if chunk_text:
            segments.append(
                DialogueFrameSegment(frame_id=frame_id, text=chunk_text, order=i)
            )
        if is_last_frame or cursor >= n:
            break

    return _merge_dialogue_segments(segments)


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
    """Re-split multi-frame dialogue using actual rendered clip durations.

    Runs after clip generation on the worker so caption chunks align to the
    real exported clip lengths instead of the authored estimates.
    """
    from .runtime_state import save_graph_projection

    updated = 0
    project_path = Path(project_dir)
    for dialogue_id, dialogue_node in graph.dialogue.items():
        if not dialogue_node.frame_segments:
            continue

        segment_frame_ids = [
            str(segment.frame_id or "").strip()
            for segment in sorted(dialogue_node.frame_segments, key=lambda item: getattr(item, "order", 0))
            if str(segment.frame_id or "").strip()
        ]
        if len(segment_frame_ids) <= 1:
            continue

        real_durations: list[float] = []
        for frame_id in segment_frame_ids:
            frame_node = graph.frames.get(frame_id)
            if frame_node is None:
                real_durations = []
                break
            clip_rel = str(frame_node.video_path or frame_video_path(frame_id)).strip()
            clip_path = Path(clip_rel)
            if not clip_path.is_absolute():
                clip_path = project_path / clip_path
            if not clip_path.exists():
                real_durations = []
                break
            probe = run_ffprobe(
                [
                    "-v",
                    "error",
                    "-show_entries",
                    "format=duration",
                    "-of",
                    "default=noprint_wrappers=1:nokey=1",
                    str(clip_path),
                ],
                step_label="ffprobe duration",
                timeout=10,
            )
            try:
                real_duration = float((probe.stdout or "").strip())
            except ValueError:
                real_duration = 0.0
            if real_duration <= 0:
                real_durations = []
                break
            real_durations.append(real_duration)

        if len(real_durations) != len(segment_frame_ids):
            continue

        new_segments = _split_dialogue_line_across_frames(
            dialogue_node.raw_line,
            segment_frame_ids,
            real_durations,
        )
        existing_payload = [
            segment.model_dump() if hasattr(segment, "model_dump") else dict(segment)
            for segment in dialogue_node.frame_segments
        ]
        new_payload = [
            segment.model_dump() if hasattr(segment, "model_dump") else dict(segment)
            for segment in new_segments
        ]
        if new_payload and new_payload != existing_payload:
            dialogue_node.frame_segments = new_segments
            updated += 1
            log.info("Adjusted dialogue frame segments from real clip durations for %s", dialogue_id)

    if updated:
        save_graph_projection(graph, project_path)
    return updated


def extract_dialogue(
    skeleton_text: str,
    creative_text: str,
    frames: list[FrameNode],
    name_map: dict[str, str],
    warnings: list[str],
) -> list[DialogueNode]:
    """Extract DialogueNode list from ///DLG tags in skeleton.

    For each tag:
      1. Parse fields: speaker, cast_id, src_lines, src_start, src_end, perf, env.
      2. Extract verbatim text from creative_output.md at src_lines (primary anchor).
      3. Fuzzy-validate with src_start / src_end anchors (±5 lines).
      4. Assign temporal span = enclosing dlg frame (sequentially matched).
      5. Parse ENV tag fields.

    Assignment contract (updated):
      - One ///DLG tag → one DialogueNode → one dedicated primary_visual_frame.
      - DLG tags map linearly: DLG #k → k-th `is_dialogue=True` frame in
        graph order (start of text → start of scene).
      - When the skeleton authored fewer dialogue frames than DLG tags,
        we PROMOTE adjacent non-dialogue frames in the same scene to
        is_dialogue=True until we've made room for every DLG. Dialogue
        retention is prioritised over the outliner's original frame budget.
      - Long lines do not extend across adjacent frames. The DialogueNode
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
                last_dlg_scene = frame.scene_id
                last_dlg_idx = idx
            elif (
                deficit > 0
                and last_dlg_scene is not None
                and frame.scene_id == last_dlg_scene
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
                    fr.scene_id == frame.scene_id and fr.is_dialogue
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
    frame_to_scene: dict[str, str] = {f.frame_id: f.scene_id for f in frames}

    dialogue_nodes: list[DialogueNode] = []
    dlg_counter = 0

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
                dialogue_id = f"dlg_{dlg_counter:03d}"
                estimated_duration = _estimate_dialogue_duration_sec(block["raw_line"])
                authored_duration = float(
                    getattr(assoc_frame, "suggested_duration", None)
                    or _DEFAULT_FRAME_DURATION_SEC
                )
                primary_duration = _dialogue_primary_clip_duration(estimated_duration, authored_duration)
                node = DialogueNode(
                    dialogue_id=dialogue_id,
                    scene_id=assoc_frame.scene_id,
                    order=dlg_counter - 1,
                    speaker=block["speaker"],
                    cast_id=block["cast_id"],
                    start_frame=assoc_frame.frame_id,
                    end_frame=assoc_frame.frame_id,
                    primary_visual_frame=assoc_frame.frame_id,
                    raw_line=block["raw_line"],
                    line=block["raw_line"],
                    performance_direction=block["perf"],
                    **_dialogue_extension_fields(
                        speaker=block["speaker"],
                        raw_line=block["raw_line"],
                        estimated_duration=estimated_duration,
                        primary_duration=primary_duration,
                    ),
                    provenance=_make_provenance(assoc_frame.source_text or "(inline dialogue)"),
                )
                dialogue_nodes.append(node)
                if dialogue_id not in assoc_frame.dialogue_ids:
                    assoc_frame.dialogue_ids.append(dialogue_id)
    else:
        for m in dialogue_tag_matches:
            raw    = m.group(1)
            fields = _parse_tag_fields(raw)

            speaker     = fields.get('speaker', '').strip()
            cast_id_raw = fields.get('cast_id', '').strip()
            src_lines   = fields.get('src_lines', '').strip()
            src_start   = fields.get('src_start', '').strip().strip('"').strip("'")
            src_end     = fields.get('src_end',   '').strip().strip('"').strip("'")
            perf        = fields.get('perf', '').strip()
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
            frame_segments: list[DialogueFrameSegment] = []
            end_frame_id = assoc_frame_id

            dlg_counter += 1
            dialogue_id = f"dlg_{dlg_counter:03d}"

            node = DialogueNode(
                dialogue_id=dialogue_id,
                scene_id=assoc_scene_id,
                order=dlg_counter - 1,
                speaker=speaker,
                cast_id=cast_id,
                start_frame=assoc_frame_id,
                end_frame=end_frame_id,
                primary_visual_frame=assoc_frame_id,
                reaction_frame_ids=reaction_frame_ids,
                raw_line=raw_line.strip(),
                line=raw_line.strip(),
                performance_direction=perf,
                env_tags=env_raw,
                env_location=env_location,
                env_distance=env_distance,
                env_intensity=env_intensity,
                env_medium=env_medium,
                env_atmosphere=env_atmosphere,
                frame_segments=frame_segments,
                **_dialogue_extension_fields(
                    speaker=speaker,
                    raw_line=raw_line.strip(),
                    estimated_duration=estimated_duration,
                    primary_duration=primary_duration,
                ),
                provenance=_make_provenance(raw),
            )
            dialogue_nodes.append(node)

            # Register dialogue_id on the primary frame only. Long dialogue
            # remains on this frame and continues through video extension.
            if assoc_frame is not None:
                if dialogue_id not in assoc_frame.dialogue_ids:
                    assoc_frame.dialogue_ids.append(dialogue_id)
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
                (node.cast_id or "").strip().lower(),
                re.sub(r"\s+", " ", (node.raw_line or node.line or "").strip()).lower(),
            )
            for node in dialogue_nodes
            if node.primary_visual_frame == frame.frame_id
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
            dialogue_id = f"dlg_{dlg_counter:03d}"
            estimated_duration = _estimate_dialogue_duration_sec(block["raw_line"])
            authored_duration = float(
                getattr(frame, "suggested_duration", None)
                or _DEFAULT_FRAME_DURATION_SEC
            )
            primary_duration = _dialogue_primary_clip_duration(estimated_duration, authored_duration)
            node = DialogueNode(
                dialogue_id=dialogue_id,
                scene_id=frame.scene_id,
                order=dlg_counter - 1,
                speaker=block["speaker"],
                cast_id=block["cast_id"],
                start_frame=frame.frame_id,
                end_frame=frame.frame_id,
                primary_visual_frame=frame.frame_id,
                raw_line=block["raw_line"],
                line=block["raw_line"],
                performance_direction=block["perf"],
                **_dialogue_extension_fields(
                    speaker=block["speaker"],
                    raw_line=block["raw_line"],
                    estimated_duration=estimated_duration,
                    primary_duration=primary_duration,
                ),
                provenance=_make_provenance(frame.source_text or "(inline dialogue recovery)"),
            )
            dialogue_nodes.append(node)
            if dialogue_id not in frame.dialogue_ids:
                frame.dialogue_ids.append(dialogue_id)
            frame.is_dialogue = True
            existing_signatures.add(signature)
            recovered += 1

        if recovered:
            warnings.append(
                f"WARN: recovered {recovered} inline dialogue block(s) on frame {frame.frame_id} "
                "that were not linked by ///DLG tags"
            )

    return dialogue_nodes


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
    scenes, scene_order = _extract_scene_map(skeleton_text, warnings)

    # Merge any scene headers present only in creative output (edge case)
    co_scenes, co_order = _extract_scene_map(creative_text, warnings)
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
    dialogue_nodes = extract_dialogue(skeleton_text, creative_text, frames, name_map, warnings)
    _apply_dialogue_coverage_contracts(creative_text, frames, dialogue_nodes, warnings)

    return {
        'scenes':       scenes,
        'scene_order':  scene_order,
        'frames':       frames,
        'cast_states':  cast_states,
        'prop_states':  prop_states,
        'location_states': location_states,
        'dialogue':     dialogue_nodes,
    }


def _reconcile_cast_entities_and_scene_presence(
    cast_nodes: list[CastNode],
    scenes: dict[str, SceneNode],
    frames: list[FrameNode],
    cast_states: list[CastFrameState],
    dialogue_nodes: list[DialogueNode],
    warnings: list[str],
) -> None:
    """Normalize parser output against frame-level evidence from creative prose."""
    known_cast_ids = {node.cast_id for node in cast_nodes}
    discovered_cast_ids = {
        cast_id
        for cast_id in (
            [state.cast_id for state in cast_states]
            + [node.cast_id for node in dialogue_nodes]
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

    states_by_frame: dict[str, list[CastFrameState]] = {}
    for state in cast_states:
        states_by_frame.setdefault(state.frame_id, []).append(state)

    frame_lookup = {frame.frame_id: frame for frame in frames}
    dialogue_by_id = {node.dialogue_id: node for node in dialogue_nodes}
    cast_name_by_id = {node.cast_id: node.name for node in cast_nodes}

    for frame in frames:
        if frame.dialogue_ids:
            speaker_ids = {
                dialogue_by_id[did].cast_id
                for did in frame.dialogue_ids
                if did in dialogue_by_id and dialogue_by_id[did].primary_visual_frame == frame.frame_id
            }
            if speaker_ids:
                context_parts = [frame.source_text or ""]
                prev_frame = frame_lookup.get(frame.previous_frame_id or "")
                if prev_frame and prev_frame.scene_id == frame.scene_id:
                    context_parts.append(prev_frame.source_text or "")
                call_context = " ".join(context_parts).lower()
                if any(token in call_context for token in ("phone", "call", "speakerphone", "voicemail", "on speaker")):
                    for state in states_by_frame.get(frame.frame_id, []):
                        if state.cast_id in speaker_ids or state.frame_role == CastFrameRole.REFERENCED:
                            continue
                        raw_name = cast_name_by_id.get(state.cast_id, _display_name_from_cast_id(state.cast_id))
                        candidates = {
                            raw_name.lower(),
                            _compact_token(raw_name),
                            raw_name.lower().split()[0],
                        }
                        if any(
                            f"call from {token}" in call_context
                            or f"from {token}" in call_context and "call" in call_context
                            or f"{token} on speaker" in call_context
                            for token in candidates
                            if token
                        ):
                            state.frame_role = CastFrameRole.REFERENCED

        scene = scenes.get(frame.scene_id)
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
      APPEARS_IN       — cast_id → frame_id (per CastFrameState + dialogue derivation)
      AT_LOCATION      — frame_id → location_id
      DIALOGUE_SPANS   — dialogue_id → frame_id (temporal span)
      SPOKEN_BY        — dialogue_id → cast_id
      USES_PROP        — frame_id → prop_id (scene-level props)
      CONTINUITY_CHAIN — frame[N] → frame[N+1] (same scene+location)

    APPEARS_IN derivation runs on two signals so the validator's
    MISSING_APPEARS_IN check doesn't drown projects in re-enrichment debt
    whenever Haiku skips emitting a CastFrameState for a speaker:
      1. CastFrameState entries (authoritative for blocking/staging).
      2. dialogue.spoken_by × dialogue.primary_visual_frame — a speaker
         is on-camera in their primary_visual_frame by definition, so
         APPEARS_IN is derivable without an LLM round-trip. Dana's Apr-23
         audit showed 84% of cast×frame pairs on Inter_Knotted were
         missing APPEARS_IN purely because enrichment hadn't emitted the
         CastFrameState yet; deterministic dialogue-derivation closes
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
        if frame.scene_id:
            add_edge(_make_edge(fid, EdgeType.BELONGS_TO_SCENE, frame.scene_id))

        # AT_LOCATION
        if frame.location_id:
            add_edge(_make_edge(fid, EdgeType.AT_LOCATION, frame.location_id))

        # APPEARS_IN (cast_id → frame_id)
        for cs in get_frame_cast_state_models(graph, fid):
            add_edge(_make_edge(cs.cast_id, EdgeType.APPEARS_IN, fid))

        # USES_PROP (scene-level — all props in the scene appear in every frame of that scene)
        if frame.scene_id and frame.scene_id in graph.scenes:
            for prop_id in graph.scenes[frame.scene_id].props_present:
                add_edge(_make_edge(fid, EdgeType.USES_PROP, prop_id))

        # CONTINUITY_CHAIN (same scene + same location as previous frame)
        if frame.next_frame_id and frame.continuity_chain:
            add_edge(_make_edge(fid, EdgeType.CONTINUITY_CHAIN, frame.next_frame_id))

    # DIALOGUE_SPANS + SPOKEN_BY + dialogue-derived APPEARS_IN
    for dlg in graph.dialogue.values():
        # SPOKEN_BY
        add_edge(_make_edge(dlg.dialogue_id, EdgeType.SPOKEN_BY, dlg.cast_id))

        # Dialogue-derived APPEARS_IN: the speaker is on-camera during
        # primary_visual_frame by construction (CC parser sets this), so
        # they must appear_in that frame. Emitting here closes the gap
        # Dana's audit surfaced without waiting for a re-enrichment pass.
        # Only the primary_visual_frame is treated as conclusive; J/L-cut
        # frames in [start_frame..end_frame] might not show the speaker.
        # Fallback: legacy dialogue nodes may have primary_visual_frame=null;
        # use start_frame so APPEARS_IN is still derivable, but tag the
        # evidence differently so downstream consumers that assume visual
        # presence can distinguish a conclusive primary-frame derivation
        # from a pragmatic legacy fallback (start_frame can land on a J/L
        # cut where the speaker is audio-only, not visible).
        primary_frame = dlg.primary_visual_frame
        evidence = ["dialogue_spoken_by"]
        # primary_visual_frame is typed as str (graph/schema.py:1095), so
        # legacy/malformed data surfaces as "" rather than None — mirror the
        # `or`-style falsy check used elsewhere (cc_parser.py:2241) so the
        # fallback fires for both shapes.
        if not primary_frame:
            primary_frame = dlg.start_frame
            evidence.append("legacy_start_frame_fallback")
        if dlg.cast_id and primary_frame and primary_frame in graph.frames:
            add_edge(_make_edge(
                dlg.cast_id,
                EdgeType.APPEARS_IN,
                primary_frame,
                evidence=evidence,
            ))

        # DIALOGUE_SPANS — cover full start..end frame range
        if dlg.start_frame == dlg.end_frame:
            add_edge(_make_edge(dlg.dialogue_id, EdgeType.DIALOGUE_SPANS, dlg.start_frame))
        else:
            in_range = False
            for fid in graph.frame_order:
                if fid == dlg.start_frame:
                    in_range = True
                if in_range:
                    add_edge(_make_edge(dlg.dialogue_id, EdgeType.DIALOGUE_SPANS, fid))
                if fid == dlg.end_frame:
                    break
        for reaction_frame_id in getattr(dlg, "reaction_frame_ids", []) or []:
            if reaction_frame_id in graph.frames:
                add_edge(_make_edge(
                    dlg.dialogue_id,
                    EdgeType.DIALOGUE_SPANS,
                    reaction_frame_id,
                    evidence=["phase2_dialogue_reaction_coverage"],
                ))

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
    location_ids = set(graph.locations.keys())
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

        # Missing camera direction
        if not frame.background.camera_facing:
            issues.append(f"ERROR: frame {fid} missing background.camera_facing")

        # Orphan cast
        for cs in get_frame_cast_state_models(graph, fid):
            if cs.cast_id not in cast_ids:
                issues.append(f"ERROR: frame {fid}: cast_id '{cs.cast_id}' not in graph.cast")

        # Orphan location
        if frame.location_id and frame.location_id not in location_ids:
            issues.append(
                f"ERROR: frame {fid}: location_id '{frame.location_id}' not in graph.locations"
            )

        # dlg frame without any dialogue_ids
        if frame.is_dialogue and not frame.dialogue_ids:
            issues.append(f"WARN: frame {fid} is_dialogue=True but has no dialogue_ids")

        # camera_facing direction should exist on the location
        cam = frame.background.camera_facing
        if cam and frame.location_id and frame.location_id in graph.locations:
            loc = graph.locations[frame.location_id]
            if cam in ('north', 'south', 'east', 'west', 'exterior'):
                view = getattr(loc.directions, cam, None)
                if view is None:
                    issues.append(
                        f"WARN: frame {fid}: camera_facing='{cam}' but "
                        f"location '{frame.location_id}' has no '{cam}' direction view"
                    )

    # Orphan props in scenes
    for scene in graph.scenes.values():
        for prop_id in scene.props_present:
            if prop_id not in prop_ids:
                issues.append(
                    f"WARN: scene {scene.scene_id}: prop_id '{prop_id}' not in graph.props"
                )

    # Dialogue integrity
    dlg_referenced_frames: set[str] = set()
    for dlg in graph.dialogue.values():
        dlg_referenced_frames.add(dlg.start_frame)

        if dlg.primary_visual_frame not in frame_ids:
            issues.append(
                f"WARN: dialogue {dlg.dialogue_id}: primary_visual_frame "
                f"'{dlg.primary_visual_frame}' not in graph.frames"
            )
        if dlg.cast_id not in cast_ids:
            issues.append(
                f"WARN: dialogue {dlg.dialogue_id}: cast_id '{dlg.cast_id}' not in graph.cast"
            )

    # Dialogue without dlg flag
    for fid in dlg_referenced_frames:
        if fid in graph.frames and not graph.frames[fid].is_dialogue:
            issues.append(
                f"WARN: frame {fid} referenced by dialogue but is_dialogue=False"
            )

    warnings.extend(issues)
    return issues


# ═══════════════════════════════════════════════════════════════════════════════
# PUBLIC INTERFACE
# ═══════════════════════════════════════════════════════════════════════════════

def parse_cc_output(
    project_dir: Path,
    project_node: ProjectNode,
) -> NarrativeGraph:
    """Parse CC output files and build the complete NarrativeGraph.

    Reads:
      - {project_dir}/creative_output/outline_skeleton.md
      - {project_dir}/creative_output/creative_output.md

    Returns a fully populated NarrativeGraph with all entities, frames,
    dialogue, states, and edges. Ready for Haiku enrichment.

    No LLM calls. Expected wall time: <5 seconds.
    """
    warnings: list[str] = []

    project_dir = Path(project_dir)
    co_dir      = project_dir / "creative_output"
    skel_path   = co_dir / "outline_skeleton.md"
    prose_path  = co_dir / "creative_output.md"

    if not skel_path.exists():
        raise FileNotFoundError(f"Skeleton not found: {skel_path}")
    if not prose_path.exists():
        raise FileNotFoundError(f"Creative output not found: {prose_path}")

    skeleton_text = skel_path.read_text(encoding='utf-8')
    creative_text = prose_path.read_text(encoding='utf-8')

    # ── Step 1: Parse entities from skeleton ─────────────────────────────────
    skel_data      = parse_skeleton(skeleton_text, warnings)
    cast_nodes:     list[CastNode]     = skel_data['cast']
    location_nodes: list[LocationNode] = skel_data['locations']
    prop_nodes:     list[PropNode]     = skel_data['props']
    world:          WorldContext       = skel_data.get('world') or WorldContext()
    name_map:       dict[str, str]     = skel_data['name_map']

    # ── Step 2: Parse creative output ────────────────────────────────────────
    co_data = parse_creative_output(creative_text, skeleton_text, name_map, warnings)
    scenes:         dict[str, SceneNode]     = co_data['scenes']
    scene_order:    list[str]                = co_data['scene_order']
    frames:         list[FrameNode]          = co_data['frames']
    cast_states:    list[CastFrameState]     = co_data['cast_states']
    prop_states:    list[PropFrameState]     = co_data.get('prop_states', [])
    location_states: list[LocationFrameState] = co_data.get('location_states', [])
    dialogue_nodes: list[DialogueNode]       = co_data['dialogue']

    _reconcile_cast_entities_and_scene_presence(
        cast_nodes=cast_nodes,
        scenes=scenes,
        frames=frames,
        cast_states=cast_states,
        dialogue_nodes=dialogue_nodes,
        warnings=warnings,
    )

    known_cast_ids = {node.cast_id for node in cast_nodes}
    cast_states = [state for state in cast_states if state.cast_id in known_cast_ids]
    scene_cast_usage: dict[str, set[str]] = {
        scene_id: {cast_id for cast_id in scene.cast_present if cast_id in known_cast_ids}
        for scene_id, scene in scenes.items()
    }
    frame_scene_ids = {frame.frame_id: frame.scene_id for frame in frames}
    for state in cast_states:
        scene_id = frame_scene_ids.get(state.frame_id)
        if not scene_id:
            continue
        frame_role = getattr(getattr(state, "frame_role", None), "value", getattr(state, "frame_role", None))
        if frame_role == CastFrameRole.REFERENCED.value:
            continue
        scene_cast_usage.setdefault(scene_id, set()).add(state.cast_id)
    for dialogue_node in dialogue_nodes:
        if dialogue_node.cast_id not in known_cast_ids:
            continue
        scene_id = frame_scene_ids.get(dialogue_node.primary_visual_frame or dialogue_node.start_frame)
        if scene_id:
            scene_cast_usage.setdefault(scene_id, set()).add(dialogue_node.cast_id)
    for scene_id, scene in scenes.items():
        scene.cast_present = sorted(scene_cast_usage.get(scene_id, set()))
    for frame in frames:
        cast_ids = getattr(frame, "cast_ids", None)
        if cast_ids:
            frame.cast_ids = [cast_id for cast_id in cast_ids if cast_id in known_cast_ids]

    # ── Refine scene headings now that we have real location names ────────────
    loc_name_map = {n.location_id: n.name for n in location_nodes}
    loc_by_id = {n.location_id: n for n in location_nodes}
    scene_location_refs: dict[str, set[str]] = {}
    for frame in frames:
        if frame.scene_id and frame.location_id:
            scene_location_refs.setdefault(frame.scene_id, set()).add(frame.location_id)
    for scene in scenes.values():
        if scene.location_id and scene.location_id in loc_name_map:
            loc_name = loc_name_map[scene.location_id].upper()
            tod = scene.time_of_day.value.upper() if scene.time_of_day else ''
            scene.scene_heading = f"{scene.int_ext}. {loc_name} — {tod}"
        # Update location.scenes_used for every location referenced by any
        # frame in this scene — scene headers carry a single primary location,
        # but frames can pin their own via the `loc=` marker override so a
        # scene can legitimately touch multiple locations.
        referenced_locs = set(scene_location_refs.get(scene.scene_id, set()))
        if scene.location_id:
            referenced_locs.add(scene.location_id)
        for loc_id in referenced_locs:
            loc = loc_by_id.get(loc_id)
            if loc and scene.scene_id not in loc.scenes_used:
                loc.scenes_used.append(scene.scene_id)

    # ── Ordered sequences ─────────────────────────────────────────────────────
    frame_order    = [f.frame_id for f in frames]
    dialogue_order = [d.dialogue_id for d in dialogue_nodes]

    # ── Cast frame states dict (keyed by {cast_id}@{frame_id}) ───────────────
    cast_frame_states_dict: dict[str, CastFrameState] = {
        f"{cs.cast_id}@{cs.frame_id}": cs
        for cs in cast_states
    }
    prop_frame_states_dict: dict[str, PropFrameState] = {
        f"{ps.prop_id}@{ps.frame_id}": ps
        for ps in prop_states
    }
    location_frame_states_dict: dict[str, LocationFrameState] = {
        f"{ls.location_id}@{ls.frame_id}": ls
        for ls in location_states
    }

    # ── Assemble graph ────────────────────────────────────────────────────────
    graph = NarrativeGraph(
        project=project_node,
        cast={n.cast_id: n for n in cast_nodes},
        locations={n.location_id: n for n in location_nodes},
        props={n.prop_id: n for n in prop_nodes},
        scenes=scenes,
        frames={f.frame_id: f for f in frames},
        dialogue={d.dialogue_id: d for d in dialogue_nodes},
        cast_frame_states=cast_frame_states_dict,
        prop_frame_states=prop_frame_states_dict,
        location_frame_states=location_frame_states_dict,
        world=world,
        frame_order=frame_order,
        scene_order=scene_order,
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
        'scenes':           bool(scenes),
        'frames':           bool(frames),
        'dialogue':         bool(dialogue_nodes),
        'cast_frame_states': bool(cast_states),
        'prop_frame_states': bool(prop_states),
        'location_frame_states': bool(location_states),
    })

    # Position block tokens are deterministic projections of writer-authored
    # frame contracts. Generate them during parse so prompt assembly can consume
    # them without an LLM frame-enrichment pass.
    try:
        from .position_blocks import CastPositionBlock, LocationPositionBlock, PropPositionBlock

        for state in graph.cast_frame_states.values():
            cast_node = graph.cast.get(state.cast_id)
            if cast_node is not None:
                state.position_block_token = CastPositionBlock.build_token(cast_node, state)
        for state in graph.prop_frame_states.values():
            prop_node = graph.props.get(state.prop_id)
            if prop_node is not None:
                state.position_block_token = PropPositionBlock.build_token(prop_node, state)
        for frame in graph.frames.values():
            if not frame.location_id or frame.location_id not in graph.locations:
                continue
            key = f"{frame.location_id}@{frame.frame_id}"
            location_state = graph.location_frame_states.get(key)
            if location_state is None:
                location_state = LocationFrameState(location_id=frame.location_id, frame_id=frame.frame_id)
                graph.location_frame_states[key] = location_state
            location_state.position_block_token = LocationPositionBlock.build_token(
                graph.locations[frame.location_id],
                location_state,
                frame.background.camera_facing,
            )
        graph.seeded_domains["location_frame_states"] = bool(graph.location_frame_states)
        graph.seeded_domains["prop_frame_states"] = bool(graph.prop_frame_states)
    except Exception as exc:
        warnings.append(f"WARN: position block generation skipped during parse: {type(exc).__name__}: {exc}")

    # ── F1+F2+F5 Derivation Pass — close the schema-population gaps that
    # were measured 100% null in the audit but are deterministic projections
    # of data already in the graph. No LLM ask, no Replicate cost.
    try:
        _derive_post_parse_fields(graph, warnings)
    except Exception as exc:
        warnings.append(
            f"WARN: post-parse derivation skipped: {type(exc).__name__}: {exc}"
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
        len(scenes), len(frames), len(dialogue_nodes),
        len(graph.edges), error_count, warn_count,
    )

    return graph
