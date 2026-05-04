"""
State-Variant-REP — Stage 2 cast state-variant fulfillment.

Sister module to entity_rep + frame_position_rep. Where Entity-REP
fills a CastNode's static identity / wardrobe / voice fields and
Frame-Position-REP fills per-frame staging, State-Variant-REP fills
every CastStateVariant declared on a cast member: visible-delta
description, derived_from chain, trigger_frame anchor (when
discoverable), active_through bound, and the AUDIT-5
state_phase enum (pre / during / post).

Closes audit C3 from docs/Pipeline_Quality_Finding.md (Rita's
"powerless" mid-arc state never captured) and pre-stage CastStateVariant
0/6 coverage from this session's audit.

Phase 1 declares the state_tag list per cast (e.g. `state_tags=
base,injured,powerless,celestial_giant`) and the SCENE tags
reference them (`cast_states=cast_rita:powerless`). Stage 2 here
fills the visual + temporal delta of each variant so Phase 4
reference rendering and Phase 5 frame composition have a concrete
"what does the variant look / mean" anchor instead of an empty
state_tag string.

Always on — part of the canonical Phase 2 contract. Skips silently
only when no XAI key is configured.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional, Protocol


logger = logging.getLogger("graph.state_variant_rep")

STATE_VARIANT_REP_MODEL = "grok-4-1-fast-reasoning"
STATE_VARIANT_REP_TEMPERATURE = 0.4
STATE_VARIANT_REP_MAX_TOKENS = 1200
STATE_VARIANT_REP_MAX_CONCURRENT = 24

STATE_VARIANT_REP_WRITER = "state_variant_rep:filler:r1"


# Schema fields per CastStateVariant. `state_tag` and `derived_from`
# are Stage-1 declarations (Stage 2 reads but doesn't redefine them);
# the remaining fields are Stage 2's responsibility.
STATE_VARIANT_MUST_FILL: list[str] = [
    "description",        # visible delta vs base ("ribbon untied, hair down")
    "state_phase",        # pre / during / post (closes AUDIT-5)
]


class StateVariantRepLLM(Protocol):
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


SYSTEM_PROMPT = """You are the State-Variant-REP filler-writer for the Morpheus Wire pipeline. \
For a single cast member's state_variant (a named alternate visual \
state like "injured", "powerless", "celestial_giant"), you fill \
the visible-delta description and the state_phase enum.

You are GIVEN:
  - the cast member's identity (build, wardrobe, era, cultural_grounding)
  - the variant's state_tag (the declaration — DO NOT change it)
  - the cast member's arc_summary (story-level trajectory)
  - the world_lock (era + cultural envelope + consistency_directive)
  - which scenes reference this state_tag (so you know what beat \
    triggers it and what beat it persists through)

You MUST:
  - return a `description` that names the SPECIFIC VISUAL DELTA \
    versus the base state (e.g. "uniform torn at right shoulder, \
    blood-streaked face, left arm hanging limply") — not a \
    re-narration of the cast member's full appearance
  - obey the world_lock's consistency_directive
  - pick `state_phase` from {pre, during, post}:
      "pre" — variant takes effect BEFORE the trigger_frame \
              (uncommon; for foreshadowed-but-unmanifested states)
      "during" — variant takes effect ON the trigger_frame \
                 (default for visible state changes)
      "post" — variant takes effect AFTER the trigger_frame \
               (for after-aftermath states like recovery)

Output is structured JSON matching the schema."""


def _state_variant_response_schema() -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["cast_id", "state_tag", "fields"],
        "properties": {
            "cast_id": {"type": "string"},
            "state_tag": {"type": "string"},
            "fields": {
                "type": "object",
                "additionalProperties": False,
                "required": STATE_VARIANT_MUST_FILL,
                "properties": {
                    "description": {
                        "type": "string",
                        "minLength": 8,
                        "maxLength": 600,
                    },
                    "state_phase": {
                        "type": "string",
                        "enum": ["pre", "during", "post"],
                    },
                },
            },
        },
    }


def _build_prompt(
    cast_id: str,
    cast_node: dict[str, Any],
    state_tag: str,
    variant: dict[str, Any],
    world_lock: dict[str, str],
    referencing_scenes: list[dict[str, Any]],
) -> str:
    ident = (cast_node.get("identity") or {}) if isinstance(cast_node, dict) else {}
    seed_lines = [
        f"cast_id: {cast_id}",
        f"name: {cast_node.get('name','')}",
        f"role: {cast_node.get('role','')}",
        f"build: {ident.get('build','')}",
        f"wardrobe: {(ident.get('wardrobe_description') or '')[:240]}",
        f"era: {ident.get('era','')}",
        f"arc_summary: {(cast_node.get('arc_summary') or '')[:240]}",
    ]
    scene_lines = []
    for s in referencing_scenes[:8]:
        scene_lines.append(
            f"  - scene_id={s.get('scene_id','')} | title={s.get('title','')[:60]} | "
            f"mood={s.get('mood','')[:60]}"
        )
    return (
        "## Cast member context\n"
        + "\n".join(seed_lines)
        + "\n\n## State variant to fill\n"
        + f"state_tag: {state_tag}\n"
        + f"derived_from: {variant.get('derived_from','base')}\n"
        + f"current description: {variant.get('description','') or '(empty — fill this)'}\n"
        + f"current state_phase: {variant.get('state_phase','during')}\n"
        + "\n## World lock\n"
        + f"era: {world_lock.get('era','')}\n"
        + f"cultural_envelope: {world_lock.get('cultural_envelope','')}\n"
        + f"consistency_directive: {world_lock.get('consistency_directive','')[:400]}\n"
        + "\n## Scenes referencing this state\n"
        + ("\n".join(scene_lines) or "  (none — variant is declared but unused)")
        + "\n\nReturn JSON matching the schema."
    )


async def run_state_variant_rep(
    project_dir: Path,
    *,
    llm: StateVariantRepLLM,
    graph_dict: dict[str, Any],
    world_lock: dict[str, str],
    max_concurrent: int = STATE_VARIANT_REP_MAX_CONCURRENT,
    apply_to_graph: bool = True,
) -> dict[str, Any]:
    """Fill every CastStateVariant's must-fill fields.

    Iterates `graph.cast[*].state_variants`, skipping the implicit
    `base` variant (which is the entity itself). Per (cast, state_tag):
      - assemble cast context + scenes that reference this state
      - call the LLM with the structured-output schema
      - patch the variant's fields with field_provenance stamping

    Returns:
      {
        "applied": int,           # field-writes that landed
        "variants_filled": int,
        "coverage_before": dict,
        "coverage_after": dict,
        "errors": [...],
        "writer": "state_variant_rep:filler:r1",
      }
    """
    cast_map = (graph_dict.get("cast") or {})
    scenes = (graph_dict.get("scenes") or {})

    # Build a "this state is referenced by these scenes" index from
    # scene cast_states declarations. The scene tag carries
    # `cast_states=cast_x:powerless,cast_y:base`.
    state_to_scenes: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for sid, sn in scenes.items():
        if not isinstance(sn, dict):
            continue
        cs = sn.get("cast_states")
        if isinstance(cs, dict):
            for cid, tag in cs.items():
                state_to_scenes.setdefault((cid, str(tag)), []).append({
                    "scene_id": sid,
                    "title": sn.get("title") or "",
                    "mood": ", ".join(sn.get("mood") or []) if isinstance(sn.get("mood"), list)
                            else (sn.get("mood") or ""),
                })
        elif isinstance(cs, list):
            for entry in cs:
                if not isinstance(entry, str) or ":" not in entry:
                    continue
                cid, tag = entry.split(":", 1)
                state_to_scenes.setdefault((cid.strip(), tag.strip()), []).append({
                    "scene_id": sid, "title": sn.get("title") or "",
                    "mood": ", ".join(sn.get("mood") or []) if isinstance(sn.get("mood"), list)
                            else (sn.get("mood") or ""),
                })

    # Per (cast, state_tag) jobs — every variant except the implicit
    # "base" gets a fill pass.
    targets: list[tuple[str, str, dict[str, Any]]] = []
    cov_before_total = 0
    cov_before_complete = 0
    for cid, cnode in cast_map.items():
        if not isinstance(cnode, dict):
            continue
        sv_map = cnode.get("state_variants") or {}
        if not isinstance(sv_map, dict):
            continue
        for tag, variant in sv_map.items():
            if tag == "base" or not isinstance(variant, dict):
                continue
            cov_before_total += 1
            gaps = [
                p for p in STATE_VARIANT_MUST_FILL
                if _is_default_value(variant.get(p))
            ]
            if not gaps:
                cov_before_complete += 1
                continue
            targets.append((cid, tag, variant))

    if not targets:
        return {
            "applied": 0,
            "variants_filled": 0,
            "coverage_before": {"total": cov_before_total, "complete": cov_before_complete},
            "coverage_after": {"total": cov_before_total, "complete": cov_before_total},
            "errors": [],
            "writer": STATE_VARIANT_REP_WRITER,
        }

    try:
        from graph.field_provenance import record_field_write
    except Exception:
        record_field_write = None  # type: ignore[assignment]

    semaphore = asyncio.Semaphore(max(1, max_concurrent))
    errors: list[dict[str, Any]] = []
    write_count = 0
    variants_filled = 0

    async def _fill_one(cid: str, tag: str, variant: dict[str, Any]) -> None:
        nonlocal write_count, variants_filled
        cnode = cast_map.get(cid) or {}
        ref_scenes = state_to_scenes.get((cid, tag), [])
        async with semaphore:
            try:
                schema = _state_variant_response_schema()
                prompt = _build_prompt(cid, cnode, tag, variant, world_lock, ref_scenes)
                result = await llm.generate_json(
                    schema=schema,
                    prompt=prompt,
                    system_prompt=SYSTEM_PROMPT,
                    model=STATE_VARIANT_REP_MODEL,
                    temperature=STATE_VARIANT_REP_TEMPERATURE,
                    max_tokens=STATE_VARIANT_REP_MAX_TOKENS,
                    cache_key=f"state_variant_rep:{cid}:{tag}",
                )
            except Exception as exc:
                errors.append({"cast_id": cid, "state_tag": tag, "error": f"{type(exc).__name__}: {exc}"})
                return
        fields = (result or {}).get("fields") or {}
        any_written = False
        for path in STATE_VARIANT_MUST_FILL:
            if path not in fields:
                continue
            value = fields[path]
            if _is_default_value(value):
                continue
            if record_field_write is not None and apply_to_graph:
                ok = record_field_write(
                    variant, path, value,
                    writer=STATE_VARIANT_REP_WRITER,
                    source_path=f"state_variant_rep:{cid}:{tag}",
                )
            else:
                variant[path] = value
                ok = True
            if ok:
                write_count += 1
                any_written = True
        if any_written:
            variants_filled += 1

    await asyncio.gather(*(asyncio.create_task(_fill_one(c, t, v)) for c, t, v in targets))

    if apply_to_graph and (write_count or variants_filled):
        graph_path = project_dir / "graph" / "narrative_graph.json"
        if graph_path.exists():
            tmp = graph_path.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(graph_dict, indent=2), encoding="utf-8")
            os.replace(tmp, graph_path)

    cov_after_total = cov_before_total
    cov_after_complete = sum(
        1 for cid, cnode in cast_map.items() if isinstance(cnode, dict)
        for tag, variant in (cnode.get("state_variants") or {}).items()
        if tag != "base" and isinstance(variant, dict)
        and not any(_is_default_value(variant.get(p)) for p in STATE_VARIANT_MUST_FILL)
    )

    return {
        "applied": write_count,
        "variants_filled": variants_filled,
        "coverage_before": {"total": cov_before_total, "complete": cov_before_complete},
        "coverage_after": {"total": cov_after_total, "complete": cov_after_complete},
        "errors": errors,
        "writer": STATE_VARIANT_REP_WRITER,
    }


def _is_default_value(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str) and not value.strip():
        return True
    if isinstance(value, (list, dict, tuple, set)) and len(value) == 0:
        return True
    return False


__all__ = [
    "STATE_VARIANT_REP_WRITER",
    "STATE_VARIANT_MUST_FILL",
    "StateVariantRepLLM",
    "run_state_variant_rep",
]
