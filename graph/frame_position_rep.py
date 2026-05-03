"""
Frame-Position-REP — Stage 2 per-frame staging fulfillment.

Sister module to `graph.entity_rep`. Where Entity-REP fills the
must-fill VISUAL fields of each cast / location / prop entity,
Frame-Position-REP fills the must-fill POSITIONING fields of each
frame: `cast_frame_states[cast@frame].{screen_position,
facing_direction, eye_direction, looking_at, posture, action,
emotion, emotion_intensity}` plus the corresponding
`prop_frame_states` and `location_frame_states`.

Phase A scope: single-pass writer ("filler") per frame. One LLM call
per frame, given the scene's staging beats + the frame's directing
fields + each cast-in-frame's identity + state_tag + the previous
frame's position block (for continuity). Returns structured JSON
with one position record per cast-in-frame; the patcher writes back
into the per-frame state dicts and stamps `field_provenance` with
`writer="frame_position_rep:filler:r1"`.

Phase B (deferred):
  - Multi-round REP with cross-frame neighbor injection (previous +
    next frame), eye-line / match-cut / parallel-action sensitivities.
  - `position_continuity_score` per adjacent-frame pair as the drift
    signal; converge when scores at threshold or intentional break is
    flagged via `composition.intentional_break_reason`.
  - Position writer runs BEFORE the prose REP, prose then describes a
    frame whose blocking is already a hard contract.

Phase C (deferred):
  - Background-cohort positioning ("envelope position" per frame for
    cohort entities — bg_arc_filling_stands_180_around_<focal>).
  - Retire `FrameNode.position_block_token` (zombie schema field per
    Pipeline_Quality_Finding L3) — composed deterministically here.

Always on — part of the canonical Phase 2 contract. Skips
silently only when no XAI key is configured (no operator toggle;
the studio UI exposes no surface to flip a flag).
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


logger = logging.getLogger("graph.frame_position_rep")

FRAME_POSITION_REP_MODEL = "grok-4-1-fast-reasoning"
FRAME_POSITION_REP_TEMPERATURE = 0.3
FRAME_POSITION_REP_MAX_TOKENS = 1800
FRAME_POSITION_REP_MAX_CONCURRENT = 8

FRAME_POSITION_REP_WRITER = "frame_position_rep:filler:r1"


# ─── must-fill positioning fields ───────────────────────────────────────────


CAST_FRAME_STATE_MUST_FILL: list[str] = [
    "screen_position",
    "facing_direction",
    "eye_direction",
    "looking_at",
    "posture",
    "action",
    "emotion",
]

PROP_FRAME_STATE_MUST_FILL: list[str] = [
    "frame_role",
    "screen_position",
]

LOCATION_FRAME_STATE_MUST_FILL: list[str] = [
    # location_frame_states is sparser — these are the override
    # fields that matter when the frame's lighting / atmosphere
    # diverges from the location's base.
    "atmosphere_override",
]


# ─── controlled vocabularies ────────────────────────────────────────────────
# Mirrored from the existing graph schema (graph/schema.py and
# graph/cc_parser.py controlled-vocab passes). The Phase A writer
# is constrained to these; the JSON schema enforces them too.

SCREEN_POSITION_VOCAB = [
    "frame_left_third", "frame_left_quarter", "frame_center",
    "frame_right_quarter", "frame_right_third",
    "background", "midground", "foreground", "off_screen",
]

FACING_DIRECTION_VOCAB = [
    "forward", "backward",
    "profile_left", "profile_right",
    "three_quarter_left", "three_quarter_right",
    "down", "up",
]

EYE_DIRECTION_VOCAB = [
    "forward", "at_camera", "closed",
    "glancing_left", "glancing_right",
    "glancing_up", "glancing_down",
    "at_target",  # use when `looking_at` is a cast/prop id
]

POSTURE_VOCAB = [
    "standing", "seated", "kneeling", "crouching", "prone", "supine",
    "leaning", "walking", "running", "striking", "lunging", "falling",
    "embracing", "gesturing",
]

PROP_FRAME_ROLE_VOCAB = [
    "held", "interacting", "focal_object", "midground", "background",
    "off_screen", "absent",
]


# ─── LLM client protocol ────────────────────────────────────────────────────


class FramePositionRepLLM(Protocol):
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


# ─── coverage gate ─────────────────────────────────────────────────────────


def _is_default_value(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, str) and not value.strip():
        return True
    if isinstance(value, (list, dict, tuple, set)) and len(value) == 0:
        return True
    return False


def coverage_report(
    cast_frame_states: dict[str, Any],
    prop_frame_states: dict[str, Any],
    location_frame_states: dict[str, Any],
) -> dict[str, Any]:
    """Per-frame, per-cast positioning coverage. Pure / read-only.

    Returns counts of (state_key, missing_fields) so the operator can
    see "f_028.cast_rita_repulsa is missing screen_position +
    facing_direction" rather than just a binary gate.
    """
    def _score(states: dict[str, Any], must_fill: list[str], kind: str) -> dict[str, Any]:
        missing: dict[str, list[str]] = {}
        for key, state in (states or {}).items():
            gaps: list[str] = []
            for path in must_fill:
                v = state.get(path) if isinstance(state, dict) else getattr(state, path, None)
                if _is_default_value(v):
                    gaps.append(path)
            if gaps:
                missing[key] = gaps
        return {
            "kind": kind,
            "total": len(states or {}),
            "complete": len(states or {}) - len(missing),
            "missing": missing,
        }

    return {
        "cast": _score(cast_frame_states, CAST_FRAME_STATE_MUST_FILL, "cast_frame_state"),
        "prop": _score(prop_frame_states, PROP_FRAME_STATE_MUST_FILL, "prop_frame_state"),
        "location": _score(location_frame_states, LOCATION_FRAME_STATE_MUST_FILL, "location_frame_state"),
    }


# ─── prompt assembly ────────────────────────────────────────────────────────


SYSTEM_PROMPT = """You are the Frame-Position-REP filler-writer for the Morpheus Wire pipeline. \
For a single frame, you place every cast and prop in 2D screen space \
+ pick controlled-vocab values for posture / facing / eye-line / \
emotion / action so the downstream prose writer and image renderer \
have a hard staging contract to follow.

You are GIVEN:
  - the scene's staging beats (start / mid / end spatial intent)
  - this frame's local position within the scene + arc context
  - this frame's directing fields (dramatic_purpose, beat_turn, \
    power_dynamic, tension_source) — drives shot/blocking grammar
  - per-cast: identity (build, era, current state_tag), action verb hints
  - per-prop: id, narrative_role hint
  - the PREVIOUS frame's full position block (for eye-line match, \
    match-cut, parallel-action continuity decisions)

You MUST:
  - return a position record for EVERY cast and prop listed in \
    `cast_in_frame` / `props_in_frame`
  - pick values ONLY from the controlled vocabularies enumerated in \
    the schema (no freeform strings for screen_position, facing, \
    eye_direction, posture, frame_role)
  - obey eye-line geometry: when `looking_at` is a cast_id, that \
    target's screen_position should be on the half of the frame \
    consistent with the looker's `facing_direction` + `eye_direction`
  - keep continuity with the previous frame UNLESS the directing \
    field signals an intentional break (smash-cut, reveal, reverse)
  - emotion is a single word; emotion_intensity is 0.0–1.0

Output is structured JSON matching the schema."""


def _build_frame_prompt(
    frame_id: str,
    scene_id: str,
    scene_staging: dict[str, Any],
    directing: dict[str, Any],
    cast_in_frame: list[dict[str, Any]],
    props_in_frame: list[dict[str, Any]],
    location_id: str,
    previous_frame_block: Optional[dict[str, Any]],
) -> str:
    cast_lines = []
    for c in cast_in_frame:
        cast_lines.append(
            f"  - {c['cast_id']}: name={c.get('name','?')} | build={c.get('build','?')} | "
            f"state_tag={c.get('state_tag','base')} | era={c.get('era','?')[:80]}"
        )
    prop_lines = []
    for p in props_in_frame:
        prop_lines.append(f"  - {p['prop_id']}: name={p.get('name','?')}")

    prev_block = ""
    if previous_frame_block:
        prev_block = (
            "\n## Previous frame position block (for continuity)\n"
            + json.dumps(previous_frame_block, indent=2)[:2000]
        )

    return (
        f"## Frame to position\nframe_id: {frame_id}\nscene_id: {scene_id}\nlocation_id: {location_id}\n\n"
        + "## Scene staging beats\n"
        + json.dumps(scene_staging, indent=2)[:1500]
        + "\n\n## Directing intent\n"
        + json.dumps(directing, indent=2)[:800]
        + "\n\n## Cast in this frame\n"
        + ("\n".join(cast_lines) or "  (none)")
        + "\n\n## Props in this frame\n"
        + ("\n".join(prop_lines) or "  (none)")
        + prev_block
        + "\n\nReturn JSON matching the schema. One position record per cast_in_frame and props_in_frame. Use only vocabulary values from the schema enums."
    )


def _frame_response_schema(
    cast_ids: list[str],
    prop_ids: list[str],
) -> dict[str, Any]:
    """JSON schema for one frame's positioning output."""
    cast_position_props = {
        "cast_id": {"type": "string", "enum": cast_ids} if cast_ids else {"type": "string"},
        "screen_position": {"type": "string", "enum": SCREEN_POSITION_VOCAB},
        "facing_direction": {"type": "string", "enum": FACING_DIRECTION_VOCAB},
        "eye_direction": {"type": "string", "enum": EYE_DIRECTION_VOCAB},
        "looking_at": {"type": "string", "minLength": 1},
        "posture": {"type": "string", "enum": POSTURE_VOCAB},
        "action": {"type": "string", "minLength": 1, "maxLength": 200},
        "emotion": {"type": "string", "minLength": 1, "maxLength": 40},
        "emotion_intensity": {"type": "number", "minimum": 0.0, "maximum": 1.0},
    }
    prop_position_props = {
        "prop_id": {"type": "string", "enum": prop_ids} if prop_ids else {"type": "string"},
        "frame_role": {"type": "string", "enum": PROP_FRAME_ROLE_VOCAB},
        "screen_position": {"type": "string", "enum": SCREEN_POSITION_VOCAB},
        "holder_cast_id": {"type": "string"},
    }
    return {
        "type": "object",
        "additionalProperties": False,
        "required": ["frame_id", "cast_positions", "prop_positions"],
        "properties": {
            "frame_id": {"type": "string"},
            "cast_positions": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": list(cast_position_props.keys()),
                    "properties": cast_position_props,
                },
                "minItems": 0,
            },
            "prop_positions": {
                "type": "array",
                "items": {
                    "type": "object",
                    "additionalProperties": False,
                    "required": ["prop_id", "frame_role", "screen_position", "holder_cast_id"],
                    "properties": prop_position_props,
                },
                "minItems": 0,
            },
        },
    }


# ─── runner ─────────────────────────────────────────────────────────────────


async def run_frame_position_rep(
    project_dir: Path,
    *,
    llm: FramePositionRepLLM,
    graph_dict: dict[str, Any],
    max_concurrent: int = FRAME_POSITION_REP_MAX_CONCURRENT,
    apply_to_graph: bool = True,
) -> dict[str, Any]:
    """Run the Phase A Frame-Position-REP pass.

    Operates on a graph dict (the same shape `graph/narrative_graph.json`
    serializes to). Produces position records and writes them back
    into the per-frame state collections via field_provenance-stamping
    so the rest of the pipeline reads positions with full forensic
    attribution.

    Returns:
      {
        "applied": int,                # field-writes that landed
        "frames_filled": int,
        "coverage_before": {...},
        "coverage_after": {...},
        "errors": [{frame_id, error}, ...],
        "writer": "frame_position_rep:filler:r1",
      }
    """
    frames = graph_dict.get("frames") or {}
    scenes = graph_dict.get("scenes") or {}
    cast = graph_dict.get("cast") or {}
    props = graph_dict.get("props") or {}
    cast_frame_states = graph_dict.setdefault("cast_frame_states", {})
    prop_frame_states = graph_dict.setdefault("prop_frame_states", {})
    loc_frame_states = graph_dict.setdefault("location_frame_states", {})
    frame_order = graph_dict.get("frame_order") or sorted(frames.keys())

    cov_before = coverage_report(cast_frame_states, prop_frame_states, loc_frame_states)
    logger.info(
        "frame_position_rep_preflight cast=%s/%s prop=%s/%s loc=%s/%s",
        cov_before["cast"]["complete"], cov_before["cast"]["total"],
        cov_before["prop"]["complete"], cov_before["prop"]["total"],
        cov_before["location"]["complete"], cov_before["location"]["total"],
    )

    semaphore = asyncio.Semaphore(max(1, max_concurrent))
    errors: list[dict[str, Any]] = []
    write_count = 0

    # Lazy-import the provenance helper so this module loads even
    # if graph.field_provenance is missing in some isolated path.
    try:
        from graph.field_provenance import record_field_write
    except Exception:
        record_field_write = None  # type: ignore[assignment]

    prev_block_by_frame: dict[str, dict[str, Any]] = {}

    async def _fill_frame(frame_id: str, prev_id: Optional[str]) -> None:
        nonlocal write_count
        frame = frames.get(frame_id) or {}
        scene_id = frame.get("scene_id") or ""
        scene = scenes.get(scene_id) or {}
        location_id = frame.get("location_id") or scene.get("location_id") or ""

        # Find cast and prop ids relevant to this frame.
        cast_ids = sorted({
            st.get("cast_id") for key, st in cast_frame_states.items()
            if (st.get("frame_id") if isinstance(st, dict) else None) == frame_id
        } - {None})
        if not cast_ids:
            # Fall back to scene's declared cast list.
            scene_cast = scene.get("cast") or scene.get("cast_states") or []
            if isinstance(scene_cast, list):
                cast_ids = sorted({str(x).split(":", 1)[0] for x in scene_cast if x})
            elif isinstance(scene_cast, dict):
                cast_ids = sorted(scene_cast.keys())
        prop_ids = sorted({
            st.get("prop_id") for key, st in prop_frame_states.items()
            if (st.get("frame_id") if isinstance(st, dict) else None) == frame_id
        } - {None})

        if not cast_ids and not prop_ids:
            return

        # Skip frames that already have full coverage.
        gaps = []
        for cid in cast_ids:
            key = f"{cid}@{frame_id}"
            st = cast_frame_states.get(key) or {}
            if any(_is_default_value(st.get(p)) for p in CAST_FRAME_STATE_MUST_FILL):
                gaps.append(key)
        for pid in prop_ids:
            key = f"{pid}@{frame_id}"
            st = prop_frame_states.get(key) or {}
            if any(_is_default_value(st.get(p)) for p in PROP_FRAME_STATE_MUST_FILL):
                gaps.append(key)
        if not gaps:
            return

        cast_in_frame = []
        for cid in cast_ids:
            cnode = cast.get(cid) or {}
            ident = (cnode.get("identity") or {}) if isinstance(cnode, dict) else {}
            existing_state = cast_frame_states.get(f"{cid}@{frame_id}") or {}
            cast_in_frame.append({
                "cast_id": cid,
                "name": cnode.get("name") if isinstance(cnode, dict) else None,
                "build": ident.get("build"),
                "era": ident.get("era") or "",
                "state_tag": existing_state.get("active_state_tag") or existing_state.get("clothing_state") or "base",
            })
        props_in_frame = []
        for pid in prop_ids:
            pnode = props.get(pid) or {}
            props_in_frame.append({
                "prop_id": pid,
                "name": pnode.get("name") if isinstance(pnode, dict) else None,
            })

        scene_staging = (scene.get("staging_plan") or {}) if isinstance(scene, dict) else {}
        directing = (frame.get("directing") or {}) if isinstance(frame, dict) else {}
        previous_block = prev_block_by_frame.get(prev_id) if prev_id else None

        async with semaphore:
            try:
                schema = _frame_response_schema(cast_ids, prop_ids)
                prompt = _build_frame_prompt(
                    frame_id, scene_id, scene_staging, directing,
                    cast_in_frame, props_in_frame, location_id, previous_block,
                )
                result = await llm.generate_json(
                    schema=schema,
                    prompt=prompt,
                    system_prompt=SYSTEM_PROMPT,
                    model=FRAME_POSITION_REP_MODEL,
                    temperature=FRAME_POSITION_REP_TEMPERATURE,
                    max_tokens=FRAME_POSITION_REP_MAX_TOKENS,
                    cache_key=f"frame_position_rep:{frame_id}",
                )
            except Exception as exc:
                errors.append({"frame_id": frame_id, "error": f"{type(exc).__name__}: {exc}"})
                return

        # Apply cast positions
        cast_positions = (result or {}).get("cast_positions") or []
        for pos in cast_positions:
            cid = pos.get("cast_id")
            if not cid:
                continue
            key = f"{cid}@{frame_id}"
            st = cast_frame_states.setdefault(key, {
                "cast_id": cid, "frame_id": frame_id,
            })
            for path in CAST_FRAME_STATE_MUST_FILL:
                if path in pos and not _is_default_value(pos[path]):
                    if record_field_write is not None and apply_to_graph:
                        record_field_write(
                            st, path, pos[path],
                            writer=FRAME_POSITION_REP_WRITER,
                            source_path=f"frame_position_rep:{frame_id}",
                        )
                    else:
                        st[path] = pos[path]
                    write_count += 1
            if "emotion_intensity" in pos and isinstance(pos["emotion_intensity"], (int, float)):
                if record_field_write is not None and apply_to_graph:
                    record_field_write(
                        st, "emotion_intensity", float(pos["emotion_intensity"]),
                        writer=FRAME_POSITION_REP_WRITER,
                        source_path=f"frame_position_rep:{frame_id}",
                    )
                else:
                    st["emotion_intensity"] = float(pos["emotion_intensity"])
                write_count += 1
            # Deterministic position_block_token — last step.
            st["position_block_token"] = _compose_position_block_token(cid, st)
            if record_field_write is not None and apply_to_graph:
                record_field_write(
                    st, "position_block_token", st["position_block_token"],
                    writer=FRAME_POSITION_REP_WRITER,
                    source_path=f"frame_position_rep:{frame_id}:composer",
                )

        # Apply prop positions
        prop_positions = (result or {}).get("prop_positions") or []
        for pos in prop_positions:
            pid = pos.get("prop_id")
            if not pid:
                continue
            key = f"{pid}@{frame_id}"
            st = prop_frame_states.setdefault(key, {
                "prop_id": pid, "frame_id": frame_id,
            })
            for path in PROP_FRAME_STATE_MUST_FILL:
                if path in pos and not _is_default_value(pos[path]):
                    if record_field_write is not None and apply_to_graph:
                        record_field_write(
                            st, path, pos[path],
                            writer=FRAME_POSITION_REP_WRITER,
                            source_path=f"frame_position_rep:{frame_id}",
                        )
                    else:
                        st[path] = pos[path]
                    write_count += 1
            if pos.get("holder_cast_id"):
                if record_field_write is not None and apply_to_graph:
                    record_field_write(
                        st, "holder_cast_id", pos["holder_cast_id"],
                        writer=FRAME_POSITION_REP_WRITER,
                        source_path=f"frame_position_rep:{frame_id}",
                    )
                else:
                    st["holder_cast_id"] = pos["holder_cast_id"]
                write_count += 1

        # Cache the position block for the next frame's continuity input.
        prev_block_by_frame[frame_id] = {
            "cast": [
                {
                    "cast_id": p.get("cast_id"),
                    "screen_position": p.get("screen_position"),
                    "facing_direction": p.get("facing_direction"),
                    "looking_at": p.get("looking_at"),
                }
                for p in cast_positions
            ],
            "prop": [
                {
                    "prop_id": p.get("prop_id"),
                    "screen_position": p.get("screen_position"),
                }
                for p in prop_positions
            ],
        }

    # Sequential walk so each frame's `previous_frame_block` is the
    # *just-written* state of the immediately-prior frame. The
    # semaphore inside _fill_frame still bounds concurrency for any
    # parallel sub-work the LLM client itself does.
    prev_id: Optional[str] = None
    for fid in frame_order:
        await _fill_frame(fid, prev_id)
        prev_id = fid

    cov_after = coverage_report(cast_frame_states, prop_frame_states, loc_frame_states)
    frames_filled = sum(
        1 for k in cov_before["cast"]["missing"] if k not in cov_after["cast"]["missing"]
    )

    return {
        "applied": write_count,
        "frames_filled": frames_filled,
        "coverage_before": cov_before,
        "coverage_after": cov_after,
        "errors": errors,
        "writer": FRAME_POSITION_REP_WRITER,
    }


def _compose_position_block_token(cast_id: str, st: dict[str, Any]) -> str:
    """Deterministic concat — single source of truth for the
    position_block_token. Closes Pipeline_Quality_Finding L3 (the
    null-on-every-FrameNode field). Phase B will also write this
    value into the FrameNode directly as a composite of all cast
    tokens in the frame.
    """
    bits = [
        f"///cast{cast_id.replace('cast_', '')}",
        f"variant-{(st.get('active_state_tag') or st.get('clothing_state') or 'base').replace('_','-')}",
        f"frame-{(st.get('screen_position') or 'frame-center').replace('_','-')}",
        f"face-{(st.get('facing_direction') or 'forward').replace('_','-')}",
        f"head-{(st.get('eye_direction') or 'forward').replace('_','-')}",
    ]
    if st.get("looking_at"):
        bits.append(f"looking-at-{str(st['looking_at']).replace('_','-')}")
    return "_".join(bits)


__all__ = [
    "FRAME_POSITION_REP_WRITER",
    "CAST_FRAME_STATE_MUST_FILL",
    "PROP_FRAME_STATE_MUST_FILL",
    "LOCATION_FRAME_STATE_MUST_FILL",
    "SCREEN_POSITION_VOCAB",
    "FACING_DIRECTION_VOCAB",
    "EYE_DIRECTION_VOCAB",
    "POSTURE_VOCAB",
    "PROP_FRAME_ROLE_VOCAB",
    "FramePositionRepLLM",
    "coverage_report",
    "run_frame_position_rep",
]
