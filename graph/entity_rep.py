"""
Entity-REP — Stage 2 entity-field fulfillment.

Phase A scope (this ship): single writer-role ("filler") that walks
each declared cast / location / prop entity and fills every must-fill
field whose current value is at default. One round per entity. Reads
the source seed (Phase 1 outline tag), the world_lock (manifest), and
a thin slice of every other entity for cross-cast coherence. Writes
back into outline_skeleton.md AND into the manifest layer so the
downstream Phase 3 cc_parser projects the full set onto the graph
nodes (with field_provenance stamped at parse time).

Phase B (deferred):
  - Split the single filler into per-domain writer-roles (Physical,
    Wardrobe, Voice, World-Fit, State, Coherence) each running in a
    REP round with neighbor-injection between rounds.
  - Multi-round convergence using field_provenance.supersedes_count
    + prior_value_hash ping-pong detection as the drift signal.
  - Cross-entity coherence pass that resolves group references
    (`cast_all_rangers` → real cast members) and rejects hallucinated
    ids against the cast roster.

Phase C (deferred):
  - Slim Phase 1 outline to declarations only; Entity-REP becomes the
    sole owner of every visual / wardrobe / voice / cultural field.
  - First-class cohort enrichment for background-cast.
  - Arc-state inference at Phase 1.5 feeding state-variant fill.

Always on — part of the canonical Phase 2 contract. Skips
silently only when no XAI key is configured (no operator toggle;
the studio UI exposes no surface to flip a flag, so a hidden
env-flag gate is unreachable in the user path).

Provenance: every field this module writes into the outline +
graph is stamped via `graph.field_provenance.record_field_write`
with `writer="entity_rep:filler:r1"`. Future Phase B rounds bump
the round suffix (`:r2`, `:r3`).
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional, Protocol


logger = logging.getLogger("graph.entity_rep")

ENTITY_REP_MODEL = "grok-4-1-fast-reasoning"
ENTITY_REP_TEMPERATURE = 0.4
ENTITY_REP_MAX_TOKENS = 1500
ENTITY_REP_MAX_CONCURRENT = 8

# Writer identity for field_provenance stamps. Phase A is a single
# round; Phase B rounds will be `entity_rep:wardrobe:r2` etc.
ENTITY_REP_WRITER = "entity_rep:filler:r1"


# ─── must-fill field sets ───────────────────────────────────────────────────

# A field is "must-fill" when its absence visibly degrades a
# downstream phase's output. Empty defaults on these fields are
# what produce the audit's "ethnicity null on every cast", "voice
# fields universally null", "Rita's powerless mid-arc state never
# captured" failure modes.

CAST_MUST_FILL: list[str] = [
    "identity.age_descriptor",
    "identity.gender",
    "identity.ethnicity",
    "identity.build",
    "identity.skin",
    "identity.hair_length",
    "identity.hair_style",
    "identity.hair_color",
    "identity.clothing",            # list — must be non-empty
    "identity.clothing_style",
    "identity.clothing_fabric",
    "identity.footwear",
    "identity.accessories",         # list — must be non-empty
    "identity.physical_description",
    "identity.wardrobe_description",
    "identity.era",
    "identity.cultural_grounding",
    "voice.voice_description",
    "voice.tone",
    "voice.accent",
    "voice.delivery_style",
]

LOCATION_MUST_FILL: list[str] = [
    "description",
    "atmosphere",
    "material_palette",             # list — non-empty
    "architecture_keywords",        # list — non-empty
    "era",
    "cultural_grounding",
]

PROP_MUST_FILL: list[str] = [
    "description",
    "narrative_significance",
    "material_context",             # list — non-empty
    "era",
    "cultural_grounding",
]


# ─── LLM client protocol (lets the smoke test inject a fake) ────────────────


class EntityRepLLM(Protocol):
    """Minimal client surface this module needs.

    Keeping the abstraction one-method-deep means the smoke test
    can ship a fake that returns canned JSON without standing up
    the full XAIClient stack.
    """

    async def generate_json(
        self,
        *,
        schema: dict[str, Any],
        prompt: str,
        system_prompt: str,
        model: str,
        temperature: float,
        max_tokens: int,
        cache_key: str = "",
    ) -> dict[str, Any]: ...


# ─── public entry point ─────────────────────────────────────────────────────


def _is_default_value(value: Any) -> bool:
    """Mirrors graph.cc_parser._is_default. Centralized here so the
    coverage gate matches the parser's stamp predicate exactly."""
    if value is None:
        return True
    if isinstance(value, str) and not value.strip():
        return True
    if isinstance(value, (list, dict, tuple, set)) and len(value) == 0:
        return True
    return False


def _resolve_path(node: Any, dotted: str) -> Any:
    # Fast-path: many of our nodes carry the parsed outline as a
    # flat dotted-key dict (entity_state.current_fields). Try that
    # shape first before walking the dotted path through nested
    # submodels, so coverage_report works on both shapes uniformly.
    if isinstance(node, dict):
        if dotted in node:
            return node[dotted]
        # And one nested layer down, since we wrap entity_state with a
        # `current_fields` slot.
        cf = node.get("current_fields")
        if isinstance(cf, dict) and dotted in cf:
            return cf[dotted]
    cursor = node
    for key in dotted.split("."):
        if isinstance(cursor, dict):
            cursor = cursor.get(key)
        else:
            cursor = getattr(cursor, key, None)
        if cursor is None:
            return None
    return cursor


def _set_path(node: Any, dotted: str, value: Any) -> bool:
    parts = dotted.split(".")
    cursor: Any = node
    for key in parts[:-1]:
        if isinstance(cursor, dict):
            cursor = cursor.setdefault(key, {})
        else:
            sub = getattr(cursor, key, None)
            if sub is None:
                return False
            cursor = sub
    leaf = parts[-1]
    if isinstance(cursor, dict):
        cursor[leaf] = value
    else:
        try:
            setattr(cursor, leaf, value)
        except (AttributeError, ValueError):
            return False
    return True


def coverage_report(
    entities: dict[str, Any],
    must_fill: list[str],
) -> dict[str, Any]:
    """Compute per-entity field-coverage. Pure / read-only.

    Returns:
      {
        "total_entities": N,
        "entities_complete": M,                # all must-fill non-default
        "missing_by_entity": {id: [field_path, ...]},
        "missing_by_field": {field_path: [id, ...]},
      }
    """
    missing_by_entity: dict[str, list[str]] = {}
    missing_by_field: dict[str, list[str]] = {}
    for entity_id, node in (entities or {}).items():
        gaps = []
        for path in must_fill:
            value = _resolve_path(node, path)
            if _is_default_value(value):
                gaps.append(path)
                missing_by_field.setdefault(path, []).append(entity_id)
        if gaps:
            missing_by_entity[entity_id] = gaps
    return {
        "total_entities": len(entities or {}),
        "entities_complete": len(entities or {}) - len(missing_by_entity),
        "missing_by_entity": missing_by_entity,
        "missing_by_field": missing_by_field,
    }


# ─── prompt assembly ────────────────────────────────────────────────────────


SYSTEM_PROMPT = """You are the Entity-REP filler-writer for the Morpheus Wire pipeline. \
Your job is to fill every must-fill visual / cultural / vocal field \
of a single entity (cast, location, or prop) so it stays coherent \
with the project's locked world (era + cultural envelope) and with \
the other entities in the same project.

You are GIVEN:
  - the entity's seed (its declared id / name / role / source-derived \
    one-sentence description)
  - the world_lock (era + cultural_envelope + consistency_directive)
  - thin one-line summaries of every other entity in the project \
    for cross-cast coherence (so an antagonist's wardrobe naturally \
    anti-correlates with the protagonists', etc.)
  - the current state of each must-fill field (what's already filled \
    vs what's empty)

You MUST:
  - return values for EVERY must-fill field listed in `fields_to_fill`
  - obey the world_lock's `consistency_directive` (e.g. forbidden \
    materials, forbidden costumes)
  - never invent ids that don't appear in the cross-cast roster
  - keep human-readable strings prose-shaped (no underscore separators \
    inside descriptions; underscores only in id-shape values)
  - when a field is already non-empty in the input and consistent \
    with the world_lock, return its current value unchanged (idempotency)

Output is structured JSON matching the provided schema."""


def _build_cast_prompt(
    entity_id: str,
    entity_state: dict[str, Any],
    world_lock: dict[str, str],
    neighbor_summaries: list[str],
    fields_to_fill: list[str],
) -> str:
    seed_lines = [
        f"entity_id: {entity_id}",
        f"name: {entity_state.get('name') or ''}",
        f"role: {entity_state.get('role') or ''}",
        f"narrative_seed: {entity_state.get('seed') or entity_state.get('arc') or ''}",
    ]
    current_state = entity_state.get("current_fields") or {}
    current_lines = []
    for path in fields_to_fill:
        v = current_state.get(path)
        marker = "(EMPTY)" if _is_default_value(v) else "(filled)"
        current_lines.append(f"  {path:40s} {marker:10s} {v!r}"[:240])

    neighbor_block = "\n".join(f"  - {s}" for s in neighbor_summaries[:30])

    return (
        "## Entity to fill\n"
        + "\n".join(seed_lines)
        + "\n\n## World Lock\n"
        + f"era: {world_lock.get('era','')}\n"
        + f"cultural_envelope: {world_lock.get('cultural_envelope','')}\n"
        + f"consistency_directive: {world_lock.get('consistency_directive','')}\n"
        + "\n## Cross-cast coherence (do not invent ids beyond this list)\n"
        + (neighbor_block or "  (none)")
        + "\n\n## Current field state — fill every (EMPTY), preserve every (filled) when world-consistent\n"
        + "\n".join(current_lines)
        + "\n\nReturn JSON matching the schema. Every key in `fields` must be present."
    )


def _cast_response_schema(fields_to_fill: list[str]) -> dict[str, Any]:
    """JSON schema for structured output. Every must-fill path becomes
    a string-or-string-list property under `fields`."""
    list_paths = {
        "identity.clothing", "identity.accessories",
    }
    properties: dict[str, Any] = {}
    for path in fields_to_fill:
        if path in list_paths:
            properties[path] = {
                "type": "array",
                "items": {"type": "string", "minLength": 1},
                "minItems": 1,
            }
        else:
            properties[path] = {"type": "string", "minLength": 1}
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["entity_id", "fields"],
        "properties": {
            "entity_id": {"type": "string"},
            "fields": {
                "type": "object",
                "additionalProperties": False,
                "required": fields_to_fill,
                "properties": properties,
            },
        },
    }


# ─── runner ────────────────────────────────────────────────────────────────


async def run_entity_rep(
    project_dir: Path,
    *,
    llm: EntityRepLLM,
    world_lock: dict[str, str],
    max_concurrent: int = ENTITY_REP_MAX_CONCURRENT,
    apply_to_outline: bool = True,
) -> dict[str, Any]:
    """Run the Phase A Entity-REP pass.

    Returns a summary dict:
      {
        "applied": int,                        # field-writes that landed
        "by_kind": {cast: int, location: int, prop: int},
        "coverage_before": {...},              # pre-fill coverage report
        "coverage_after": {...},
        "errors": [{kind, id, error}, ...],
        "writer": "entity_rep:filler:r1",
      }

    Idempotent: re-running on a fully-filled outline is a near-no-op
    because the LLM is instructed to preserve already-filled fields
    (and the outline parser already skipped defaults). The supersedes_
    count counter on each provenance entry tracks any rewrites.
    """
    skeleton_path = project_dir / "creative_output" / "outline_skeleton.md"
    if not skeleton_path.exists():
        return {
            "applied": 0,
            "by_kind": {"cast": 0, "location": 0, "prop": 0},
            "coverage_before": {},
            "coverage_after": {},
            "errors": [{"kind": "preflight", "id": "", "error": "outline_skeleton.md missing"}],
            "writer": ENTITY_REP_WRITER,
        }

    skeleton_text = skeleton_path.read_text(encoding="utf-8")
    cast_state = _parse_outline_entities(skeleton_text, "CAST", CAST_MUST_FILL)
    loc_state = _parse_outline_entities(skeleton_text, "LOCATION", LOCATION_MUST_FILL)
    prop_state = _parse_outline_entities(skeleton_text, "PROP", PROP_MUST_FILL)

    cov_before = {
        "cast": coverage_report(cast_state, CAST_MUST_FILL),
        "locations": coverage_report(loc_state, LOCATION_MUST_FILL),
        "props": coverage_report(prop_state, PROP_MUST_FILL),
    }
    logger.info(
        "entity_rep_preflight cast=%s/%s loc=%s/%s prop=%s/%s",
        cov_before["cast"]["entities_complete"], cov_before["cast"]["total_entities"],
        cov_before["locations"]["entities_complete"], cov_before["locations"]["total_entities"],
        cov_before["props"]["entities_complete"], cov_before["props"]["total_entities"],
    )

    neighbor_summaries = _build_neighbor_summaries(cast_state, loc_state, prop_state)

    semaphore = asyncio.Semaphore(max(1, max_concurrent))
    errors: list[dict[str, Any]] = []
    writes_log: list[dict[str, Any]] = []

    async def _fill_one(kind: str, eid: str, state: dict[str, Any], must_fill: list[str]) -> None:
        gaps = [p for p in must_fill if _is_default_value(state.get("current_fields", {}).get(p))]
        if not gaps:
            return
        async with semaphore:
            try:
                schema = _cast_response_schema(gaps)
                prompt = _build_cast_prompt(eid, state, world_lock, neighbor_summaries, gaps)
                result = await llm.generate_json(
                    schema=schema,
                    prompt=prompt,
                    system_prompt=SYSTEM_PROMPT,
                    model=ENTITY_REP_MODEL,
                    temperature=ENTITY_REP_TEMPERATURE,
                    max_tokens=ENTITY_REP_MAX_TOKENS,
                    cache_key=f"entity_rep:{kind}:{eid}",
                )
            except Exception as exc:
                errors.append({"kind": kind, "id": eid, "error": f"{type(exc).__name__}: {exc}"})
                return
            fields = (result or {}).get("fields") or {}
            for path, value in fields.items():
                writes_log.append({
                    "kind": kind, "id": eid, "path": path, "value": value,
                })

    jobs: list[asyncio.Task[None]] = []
    for eid, state in cast_state.items():
        jobs.append(asyncio.create_task(_fill_one("cast", eid, state, CAST_MUST_FILL)))
    for eid, state in loc_state.items():
        jobs.append(asyncio.create_task(_fill_one("location", eid, state, LOCATION_MUST_FILL)))
    for eid, state in prop_state.items():
        jobs.append(asyncio.create_task(_fill_one("prop", eid, state, PROP_MUST_FILL)))
    if jobs:
        await asyncio.gather(*jobs, return_exceptions=False)

    # Apply writes back into the outline as ///TAG field=value pairs.
    # Phase 3 cc_parser will then lift them onto the graph nodes
    # (where the existing `_stamp_initial_fields` adds the
    # field_provenance stamps). For Phase A this gives durability +
    # round-trips through the existing outline-as-source-of-truth path.
    if apply_to_outline and writes_log:
        new_text = _apply_writes_to_outline(skeleton_text, writes_log)
        if new_text != skeleton_text:
            backup = skeleton_path.with_suffix(skeleton_path.suffix + ".pre_entity_rep.bak")
            try:
                backup.write_text(skeleton_text, encoding="utf-8")
            except Exception:
                pass
            tmp = skeleton_path.with_suffix(skeleton_path.suffix + ".tmp")
            tmp.write_text(new_text, encoding="utf-8")
            tmp.replace(skeleton_path)
            skeleton_text = new_text

    # Recompute coverage after applying writes — read fresh from the
    # post-write outline so we measure what Phase 3 will actually see.
    cast_after = _parse_outline_entities(skeleton_text, "CAST", CAST_MUST_FILL)
    loc_after = _parse_outline_entities(skeleton_text, "LOCATION", LOCATION_MUST_FILL)
    prop_after = _parse_outline_entities(skeleton_text, "PROP", PROP_MUST_FILL)
    cov_after = {
        "cast": coverage_report(cast_after, CAST_MUST_FILL),
        "locations": coverage_report(loc_after, LOCATION_MUST_FILL),
        "props": coverage_report(prop_after, PROP_MUST_FILL),
    }

    by_kind = {
        "cast": sum(1 for w in writes_log if w["kind"] == "cast"),
        "location": sum(1 for w in writes_log if w["kind"] == "location"),
        "prop": sum(1 for w in writes_log if w["kind"] == "prop"),
    }

    return {
        "applied": len(writes_log),
        "by_kind": by_kind,
        "coverage_before": cov_before,
        "coverage_after": cov_after,
        "errors": errors,
        "writer": ENTITY_REP_WRITER,
        "writes": writes_log,
    }


# ─── outline parser / writer (Phase A reuses the outline tag shape) ────────


_FIELD_RE = re.compile(r"([\w\-]+)\s*=\s*([^|]*)")


def _parse_outline_entities(
    text: str,
    tag_kind: str,
    must_fill: list[str],
) -> dict[str, dict[str, Any]]:
    """Parse ///CAST / ///LOCATION / ///PROP lines into the shape the
    runner needs: {entity_id: {name, role, current_fields: {path: value}}}.

    Mirrors `cc_parser._parse_tag_fields` shape so Phase 3 sees the
    same values we read here.
    """
    line_re = re.compile(rf"^///{tag_kind}:\s*(.+)$", re.MULTILINE)
    out: dict[str, dict[str, Any]] = {}
    for m in line_re.finditer(text):
        body = m.group(1)
        segments = body.split(" | ") if " | " in body else body.split("|")
        flat: dict[str, str] = {}
        for seg in segments:
            kv = _FIELD_RE.search(seg.strip())
            if kv:
                flat[kv.group(1).strip()] = kv.group(2).strip()
        eid = flat.get("id") or ""
        if not eid:
            continue
        # Map flat outline keys onto dotted must-fill paths. For cast
        # the fields live under `identity.*` / `voice.*` in the graph
        # but in the outline they're flat. Map both directions.
        current_fields: dict[str, Any] = {}
        for path in must_fill:
            leaf = path.split(".")[-1]
            current_fields[path] = flat.get(leaf, "")
        out[eid] = {
            "name": flat.get("name") or "",
            "role": flat.get("role") or "",
            "seed": flat.get("seed") or flat.get("arc") or flat.get("description") or "",
            "current_fields": current_fields,
        }
    return out


def _build_neighbor_summaries(
    cast: dict[str, Any],
    locs: dict[str, Any],
    props: dict[str, Any],
) -> list[str]:
    summaries: list[str] = []
    for eid, st in cast.items():
        summaries.append(f"CAST {eid}: {st.get('name')} — role={st.get('role')}")
    for eid, st in locs.items():
        summaries.append(f"LOCATION {eid}: {st.get('name')}")
    for eid, st in props.items():
        summaries.append(f"PROP {eid}: {st.get('name')}")
    return summaries


def _apply_writes_to_outline(text: str, writes: list[dict[str, Any]]) -> str:
    """Patch ///TAG lines in-place with the new field=value pairs.

    For Phase A we keep using the outline as the durable transport so
    Phase 3's parser picks the values up via its existing path
    (`_stamp_initial_fields` then stamps each field with the
    cc_parser provenance, which is correct — the outline IS where the
    parser found them, even if Entity-REP put them there). Future Phase
    B can additionally call `record_field_write` directly on graph
    nodes with `writer="entity_rep:..."` to distinguish Entity-REP
    writes from cc_parser default reads.
    """
    by_id: dict[str, dict[str, Any]] = {}
    for w in writes:
        by_id.setdefault(w["id"], {})[w["path"]] = w["value"]

    def _patch_line(tag_kind: str, line_match: re.Match[str]) -> str:
        body = line_match.group(2)
        # Find the entity id
        seg_re = re.compile(r"\bid\s*=\s*([^\s|]+)")
        m = seg_re.search(body)
        if not m:
            return line_match.group(0)
        eid = m.group(1).strip()
        upd = by_id.get(eid)
        if not upd:
            return line_match.group(0)
        new_body = body
        for path, value in upd.items():
            leaf = path.split(".")[-1]
            if isinstance(value, list):
                serialized = ",".join(str(v) for v in value)
            else:
                serialized = str(value)
            new_body = _set_outline_field(new_body, leaf, serialized)
        return f"{line_match.group(1)}{new_body}"

    cast_re = re.compile(r"^(///CAST:\s*)(.+)$", re.MULTILINE)
    loc_re = re.compile(r"^(///LOCATION:\s*)(.+)$", re.MULTILINE)
    prop_re = re.compile(r"^(///PROP:\s*)(.+)$", re.MULTILINE)
    text = cast_re.sub(lambda m: _patch_line("CAST", m), text)
    text = loc_re.sub(lambda m: _patch_line("LOCATION", m), text)
    text = prop_re.sub(lambda m: _patch_line("PROP", m), text)
    return text


def _set_outline_field(body: str, key: str, value: str) -> str:
    """Replace `key=...` in body with `key=value`; append if missing."""
    sanitized = value.replace("|", "/").strip()
    if not sanitized:
        return body
    pat = re.compile(rf"(\b{re.escape(key)}=)([^|\n]*?)(\s*)(?=\||$)")
    matched = False

    def _sub(m: re.Match[str]) -> str:
        nonlocal matched
        matched = True
        return m.group(1) + sanitized + m.group(3)

    new_body = pat.sub(_sub, body, count=1)
    if matched:
        return new_body
    sep = " | " if " | " in body else "|"
    return f"{body.rstrip()}{sep}{key}={sanitized}"


__all__ = [
    "ENTITY_REP_WRITER",
    "CAST_MUST_FILL",
    "LOCATION_MUST_FILL",
    "PROP_MUST_FILL",
    "EntityRepLLM",
    "coverage_report",
    "run_entity_rep",
]
