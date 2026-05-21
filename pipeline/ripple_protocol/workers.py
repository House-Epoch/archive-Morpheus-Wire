"""Worker invokers for the Ripple Protocol.

Eleven specialists fan out per-cast / per-scene / per-frame via chunked
dispatch. Each worker:

1. Loads its prompt from `agent_prompts/ripple_protocol/<name>.md`
   (resolving `#include` directives — both relative and the production
   `shared/` convention).
2. Builds a minimal input bundle from the graph snapshot + prior θ.
3. Either calls xAI/Grok (live) or returns a deterministic stub (dry-run).
4. Returns a `WorkerResult` with decisions + sensitivities.

The `runtime.run_ripple_protocol` driver passes results to
`graph_writer.apply_decisions` which writes them into the canonical
`narrative_graph.json` with `field_provenance` stamps.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Awaitable, Callable, Optional

from pipeline.ripple_protocol.coordination_state import CoordinationState
from pipeline.ripple_protocol.marker_parser import parse_marker_output
from pipeline.ripple_protocol.token_budget import (
    BudgetExceededError,
    TokenBudget,
    extract_usage,
)
from pipeline.ripple_protocol.trace import Tracer

# Workers that emit marker grammar instead of JSON. Their prompts include
# the marker-grammar contract; response_format=json_schema is NOT applied
# to these calls so the LLM is free to emit ///, //:, /: lines.
# Aggregator stays on JSON (only 4 calls per run, output maps to typed
# CoordinationState).
_MARKER_GRAMMAR_WORKERS: set[str] = {
    "entity_rep",
    "physical_detail_rep",
    "state_variant_rep",
    "shot_composition",
    "frame_atmosphere_rep",
    "frame_position_rep",
    "location_description_rep",
    "prop_description_rep",
    "cast_continuity",
    "rational_logic",
    "socratic_probe",
}

logger = logging.getLogger("ripple_protocol.workers")

# Production prompt root: agent_prompts/ripple_protocol/
# pipeline/ripple_protocol/workers.py → ../../agent_prompts/ripple_protocol
PROMPTS_DIR = Path(__file__).resolve().parent.parent.parent / "agent_prompts" / "ripple_protocol"
SHARED_DIR = Path(__file__).resolve().parent.parent.parent / "agent_prompts" / "shared"
PROD_AGENT_PROMPTS = Path(__file__).resolve().parent.parent.parent / "agent_prompts"


# ─── prompt loading with #include ───────────────────────────────────────────

_INCLUDE_RE = re.compile(r"^#include\s+(.+?)\s*$", re.MULTILINE)


def load_prompt(name: str) -> str:
    """Load an agent_prompts/ripple_protocol/<name>.md file, recursively
    resolving #include directives.

    Resolution order for each #include:
      1. Relative to the including file (e.g. `_shared_sensitivity_emission.md`)
      2. Under `agent_prompts/` (the production `shared/X.md` convention)
    Cycles raise RuntimeError.
    """
    return _load_with_includes(PROMPTS_DIR / f"{name}.md", set())


def _load_with_includes(path: Path, seen: set[Path]) -> str:
    abs_path = path.resolve()
    if abs_path in seen:
        raise RuntimeError(f"cycle in #include: {abs_path}")
    if not abs_path.exists():
        raise FileNotFoundError(f"prompt not found: {abs_path}")
    seen = seen | {abs_path}
    raw = abs_path.read_text(encoding="utf-8")

    def _resolve_include(rel: str) -> Path:
        # 1. literal relative to the including file
        candidate = (abs_path.parent / rel).resolve()
        if candidate.exists():
            return candidate
        # 2. production convention: paths like "shared/X.md" resolve under agent_prompts/
        if not rel.startswith(("/", "..")):
            prod_candidate = (PROD_AGENT_PROMPTS / rel).resolve()
            if prod_candidate.exists():
                return prod_candidate
        # 3. give up — keep original behavior (raises in nested call)
        return candidate

    def _replace(match: re.Match) -> str:
        rel = match.group(1).strip()
        included = _resolve_include(rel)
        return _load_with_includes(included, seen)

    return _INCLUDE_RE.sub(_replace, raw)


# ─── worker context and result ──────────────────────────────────────────────


@dataclass
class WorkerContext:
    name: str  # entity_rep | frame_position_rep | ...
    round_index: int
    graph: dict[str, Any]
    world_lock: dict[str, Any]
    theta: CoordinationState
    prior_sensitivities: dict[str, list[dict]] = field(default_factory=dict)
    dry_run: bool = False
    budget: Optional[TokenBudget] = None
    tracer: Optional[Tracer] = None
    fixture_dir: Optional[Path] = None
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class WorkerResult:
    name: str
    round_index: int
    decisions: list[dict[str, Any]] = field(default_factory=list)
    sensitivities: list[dict[str, Any]] = field(default_factory=list)
    findings: list[dict[str, Any]] = field(default_factory=list)  # rational_logic only
    physical_tensions: list[str] = field(default_factory=list)
    raw_response: Optional[dict[str, Any]] = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "round_index": self.round_index,
            "decisions": self.decisions,
            "sensitivities": self.sensitivities,
            "findings": self.findings,
            "physical_tensions": self.physical_tensions,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "notes": self.notes,
        }


# Worker callable signature: (ctx) -> WorkerResult (sync because xai async is
# handled by the coordinator via asyncio.run on the inner call when needed).
WorkerFn = Callable[[WorkerContext], Awaitable[WorkerResult]]


# ─── dry-run stubs ──────────────────────────────────────────────────────────


def _stub_sensitivity(field_path: str, axis: str, counterfactual: str) -> dict:
    return {
        "field_path": field_path,
        "counterfactual": counterfactual,
        "predicted_delta": "(dry-run stub) delta would shift per the cited axis",
        "physical_basis": axis,
        "confidence": 0.5,
    }


def _dry_run_entity_rep(ctx: WorkerContext) -> WorkerResult:
    decisions = []
    sensitivities = []
    for cast_id, cast in (ctx.graph.get("cast") or {}).items():
        decisions.append({
            "entity_id": cast_id,
            "entity_kind": "cast",
            "fields": {
                "identity.age_descriptor": "adult, mid-30s",
                "identity.gender": "neutral",
                "identity.build": "lean",
                "identity.clothing_style": "utilitarian layered",
                "identity.cultural_grounding": "diasporic urban",
                "voice.tone": "measured",
            },
        })
        sensitivities.append(_stub_sensitivity(
            f"cast.{cast_id}.identity.clothing",
            "physics §3 fabric mechanics",
            "if era shifted to industrial 1890s",
        ))
        sensitivities.append(_stub_sensitivity(
            f"cast.{cast_id}.identity.build",
            "physics §2 gravity & support",
            "if cast had heavy worn-weight (armor, pack)",
        ))
    for loc_id in (ctx.graph.get("locations") or {}):
        decisions.append({
            "entity_id": loc_id,
            "entity_kind": "location",
            "fields": {
                "atmosphere": "wind-cut, cold concrete",
                "material_palette": ["weathered concrete", "rusted rebar", "wet sheet metal"],
            },
        })
        sensitivities.append(_stub_sensitivity(
            f"locations.{loc_id}.atmosphere",
            "physics §1 light & shadow",
            "if time_of_day shifted from dusk to noon",
        ))
    for prop_id in (ctx.graph.get("props") or {}):
        decisions.append({
            "entity_id": prop_id,
            "entity_kind": "prop",
            "fields": {
                "description": "matte-black handheld signal pager, scuffed",
                "material_context": ["polymer", "rubberized grip"],
            },
        })
        sensitivities.append(_stub_sensitivity(
            f"props.{prop_id}.material_context",
            "physics §3 fabric mechanics (material analogue)",
            "if era shifted to pre-electronics",
        ))
    return WorkerResult(
        name=ctx.name,
        round_index=ctx.round_index,
        decisions=decisions,
        sensitivities=sensitivities,
        notes="dry-run stub",
    )


def _dry_run_frame_position(ctx: WorkerContext) -> WorkerResult:
    decisions = []
    sensitivities = []
    cast_ids = list((ctx.graph.get("cast") or {}).keys())
    primary_cast = cast_ids[0] if cast_ids else "cast_unknown"
    for fid, frame in (ctx.graph.get("frames") or {}).items():
        cv_entries = frame.get("cast_visible") or [primary_cast]
        for cv in cv_entries:
            # cast_visible may be list[str] or list[dict] depending on fixture
            cast_id = cv["cast_id"] if isinstance(cv, dict) else cv
            decisions.append({
                "frame_id": fid,
                "cast_id": cast_id,
                "fields": {
                    "screen_position": "center",
                    "facing_direction": "toward_camera",
                    "eye_direction": "forward",
                    "looking_at": "off_frame",
                    "posture": "upright_alert",
                    "action": "scanning",
                    "emotion": "wary",
                },
            })
            sensitivities.append(_stub_sensitivity(
                f"cast_frame_states.{cast_id}@{fid}.posture",
                "physics §2 gravity & §4 fatigue",
                "if cast just sprinted in prior frame",
            ))
    return WorkerResult(
        name=ctx.name,
        round_index=ctx.round_index,
        decisions=decisions,
        sensitivities=sensitivities,
        notes="dry-run stub",
    )


def _dry_run_state_variant(ctx: WorkerContext) -> WorkerResult:
    decisions = []
    sensitivities = []
    for cast_id, cast in (ctx.graph.get("cast") or {}).items():
        for tag in (cast.get("state_tags") or ["base"]):
            if tag == "base":
                continue
            decisions.append({
                "cast_id": cast_id,
                "state_tag": tag,
                "state_phase": "during",
                "frame_id": next(iter((ctx.graph.get("frames") or {}).keys()), ""),
                "description": f"(dry-run) visible {tag} delta: tightened posture, shallow breath",
            })
            sensitivities.append(_stub_sensitivity(
                f"state_variant.{cast_id}.{tag}",
                "physics §4 fatigue & exertion",
                f"if {tag} were post (recovery) rather than during",
            ))
    return WorkerResult(
        name=ctx.name,
        round_index=ctx.round_index,
        decisions=decisions,
        sensitivities=sensitivities,
        notes="dry-run stub",
    )


def _dry_run_shot_composition(ctx: WorkerContext) -> WorkerResult:
    decisions = []
    sensitivities = []
    for fid, frame in (ctx.graph.get("frames") or {}).items():
        cv = frame.get("cast_visible") or []
        cast_ids = [c["cast_id"] if isinstance(c, dict) else c for c in cv]
        cast_count = len(cast_ids)
        distance = "medium_close" if cast_count <= 1 else "medium"
        decisions.append({
            "frame_id": fid,
            "composition": {
                "lens": "normal",
                "distance": distance,
                "angle": "eye_level",
                "motion": "static",
                "framing_rule": "thirds",
                "depth": {
                    "foreground": "(empty)",
                    "midground": ", ".join(cast_ids) or "(none)",
                    "background": frame.get("location_id", "(location)"),
                },
                "headroom": "standard",
                "camera_motivation": "(dry-run) hold neutral observation; beat does not demand motion",
            },
            "shot_description": (
                f"(dry-run) {distance} on {', '.join(cast_ids) or 'subject'} "
                f"at {frame.get('time_of_day', 'unknown time')} in "
                f"{frame.get('location_id', 'unknown location')}; "
                f"thirds composition, eye-level static frame, "
                f"lighting reads {frame.get('lighting', 'natural')}."
            ),
        })
        sensitivities.append(_stub_sensitivity(
            f"frame.{fid}.shot_description.distance",
            "physics §1 light & shadow + dialogue density",
            "if dialogue density doubled in this beat",
        ))
    return WorkerResult(
        name=ctx.name,
        round_index=ctx.round_index,
        decisions=decisions,
        sensitivities=sensitivities,
        notes="dry-run stub",
    )


def _dry_run_cast_continuity(ctx: WorkerContext) -> WorkerResult:
    frame_ids = list((ctx.graph.get("frames") or {}).keys())
    if len(frame_ids) < 2:
        return WorkerResult(name=ctx.name, round_index=ctx.round_index, notes="dry-run stub (no adjacent frames)")
    corrections = []
    sensitivities = []
    for from_id, to_id in zip(frame_ids, frame_ids[1:]):
        sensitivities.append(_stub_sensitivity(
            f"continuity.{from_id}→{to_id}.prop_carry",
            "physics §5 burden & encumbrance",
            "if cast had dropped a held prop between frames",
        ))
    return WorkerResult(
        name=ctx.name,
        round_index=ctx.round_index,
        decisions=corrections,
        sensitivities=sensitivities,
        notes="dry-run stub",
    )


def _dry_run_rational_logic(ctx: WorkerContext) -> WorkerResult:
    findings = [
        {
            "field_path": "(dry-run) global",
            "severity": "info",
            "rationale": "dry-run smoke — no real audit performed",
            "physical_basis": "n/a",
            "suggested_re_writer": "",
            "suggested_action": "",
        }
    ]
    return WorkerResult(
        name=ctx.name,
        round_index=ctx.round_index,
        findings=findings,
        notes="dry-run stub",
    )


def _dry_run_socratic_probe(ctx: WorkerContext) -> WorkerResult:
    probes = [{
        "kind": "assumption",
        "scope": "global",
        "question": "(dry-run) Are any inherited world_lock values being treated as more authoritative than the source material warrants?",
        "what_provoked_it": "(dry-run stub)",
        "candidate_resolutions": ["(dry-run) yes", "(dry-run) no"],
        "confidence_this_matters": 0.5,
    }]
    return WorkerResult(
        name=ctx.name,
        round_index=ctx.round_index,
        # store probes inside findings field so they flow into the same artifact path
        findings=probes,
        notes="dry-run stub",
    )


def _dry_run_physical_detail(ctx: WorkerContext) -> WorkerResult:
    decisions = []
    sens = []
    for cid in (ctx.graph.get("cast") or {}).keys():
        decisions.append({
            "cast_id": cid,
            "fields": {
                "head": "(dry-run) round skull, medium neck, square jaw",
                "eyes": "(dry-run) brown, almond, medium-set",
                "hair": "(dry-run) short messy waves",
                "face": "(dry-run) broad cheekbones, rounded chin",
                "stature": "(dry-run) lean-muscular, default forward-shoulder",
                "upperbody": "(dry-run) moderate shoulder width, defined trapezius",
                "lowerbody": "(dry-run) athletic thighs, medium foot",
            },
        })
        sens.append(_stub_sensitivity(f"cast.{cid}.identity.stature",
                                       "physics §2 gravity & support", "if sedentary job"))
    return WorkerResult(name=ctx.name, round_index=ctx.round_index, decisions=decisions, sensitivities=sens, notes="dry-run stub")


def _dry_run_frame_atmosphere(ctx: WorkerContext) -> WorkerResult:
    decisions = []
    sens = []
    for fid in (ctx.graph.get("frames") or {}).keys():
        decisions.append({
            "frame_id": fid,
            "fields": {
                "background_visual_description": f"(dry-run) background of {fid}",
                "sfx_description": "(dry-run) scrape, clatter, hum",
                "atmospheric_sound_description": "(dry-run) sustained ambient bed",
            },
        })
        sens.append(_stub_sensitivity(f"frame.{fid}.atmospheric_sound_description",
                                       "physics §1 light & shadow", "if location changed prior frame"))
    return WorkerResult(name=ctx.name, round_index=ctx.round_index, decisions=decisions, sensitivities=sens, notes="dry-run stub")


def _dry_run_location_description(ctx: WorkerContext) -> WorkerResult:
    decisions = []
    for lid in (ctx.graph.get("locations") or {}).keys():
        decisions.append({
            "location_id": lid,
            "fields": {
                "description": f"(dry-run) location description for {lid}",
                "atmosphere": "(dry-run) atmosphere",
                "material_palette": ["(dry-run) material a", "(dry-run) material b"],
                "architecture_keywords": ["(dry-run) keyword"],
                "flora": "(dry-run) none indoors",
                "era": "contemporary 2020s",
                "cultural_grounding": "American suburban",
                "time_of_day_variants": ["midday_natural", "night_practical"],
            },
        })
    return WorkerResult(name=ctx.name, round_index=ctx.round_index, decisions=decisions, notes="dry-run stub")


def _dry_run_prop_description(ctx: WorkerContext) -> WorkerResult:
    decisions = []
    for pid in (ctx.graph.get("props") or {}).keys():
        decisions.append({
            "prop_id": pid,
            "fields": {
                "description": f"(dry-run) prop description for {pid}",
                "narrative_significance": "(dry-run) significance",
                "material_context": ["(dry-run) material"],
                "era": "contemporary 2020s",
                "cultural_grounding": "American",
                "story_summary": "(dry-run) summary",
            },
        })
    return WorkerResult(name=ctx.name, round_index=ctx.round_index, decisions=decisions, notes="dry-run stub")


_DRY_RUN_FNS: dict[str, Callable[[WorkerContext], WorkerResult]] = {
    "entity_rep": _dry_run_entity_rep,
    "physical_detail_rep": _dry_run_physical_detail,
    "frame_position_rep": _dry_run_frame_position,
    "state_variant_rep": _dry_run_state_variant,
    "shot_composition": _dry_run_shot_composition,
    "frame_atmosphere_rep": _dry_run_frame_atmosphere,
    "location_description_rep": _dry_run_location_description,
    "prop_description_rep": _dry_run_prop_description,
    "cast_continuity": _dry_run_cast_continuity,
    "rational_logic": _dry_run_rational_logic,
    "socratic_probe": _dry_run_socratic_probe,
}


# ─── live xAI invokers ──────────────────────────────────────────────────────


def _summarize_graph_for_worker(ctx: WorkerContext, frame_filter: Optional[set[str]] = None) -> dict:
    """Build a compact input payload for live workers. Strips render artifacts.

    If frame_filter is provided, only those frames (and related cast_frame_states)
    are included — used by per-scene chunked dispatch.
    """
    g = ctx.graph
    frames_all = g.get("frames", {})
    cast_frame_states_all = g.get("cast_frame_states", {})
    if frame_filter is not None:
        frames = {fid: f for fid, f in frames_all.items() if fid in frame_filter}
        cfs = {k: v for k, v in cast_frame_states_all.items() if any(fid in str(k) for fid in frame_filter)}
        frame_order = [fid for fid in g.get("frame_order", []) if fid in frame_filter]
    else:
        frames = frames_all
        cfs = cast_frame_states_all
        frame_order = g.get("frame_order", [])
    return {
        "world_lock": ctx.world_lock,
        "cast": g.get("cast", {}),
        "locations": g.get("locations", {}),
        "props": g.get("props", {}),
        "frame_order": frame_order,
        "frames": frames,
        "cast_frame_states": cfs,
        "round_index": ctx.round_index,
    }


_PROMPT_NAMES = {
    "entity_rep": "stage2_entity_rep_with_sensitivity",
    "physical_detail_rep": "stage2_physical_detail",
    "frame_position_rep": "stage2_frame_position_with_sensitivity",
    "state_variant_rep": "stage2_state_variant_with_sensitivity",
    "shot_composition": "stage2_shot_composition",
    "frame_atmosphere_rep": "stage2_frame_atmosphere",
    "location_description_rep": "stage2_location_description",
    "prop_description_rep": "stage2_prop_description",
    "cast_continuity": "stage2_cast_continuity",
    "rational_logic": "stage2_rational_logic",
    "socratic_probe": "stage2_socratic_probe",
}


_WORKER_OUTPUT_SCHEMA = {
    "type": "object",
    "additionalProperties": True,
    "properties": {
        "decisions": {"type": "array", "items": {"type": "object", "additionalProperties": True}},
        "sensitivities": {"type": "array", "items": {"type": "object", "additionalProperties": True}},
        "findings": {"type": "array", "items": {"type": "object", "additionalProperties": True}},
        "physical_tensions": {"type": "array", "items": {"type": "string"}},
    },
}


# Per-scene chunking lets workers dispatch one LLM call per scene (or per
# cast/state pair for state_variant) so a 39-frame fixture scales to 17
# parallel calls instead of one giant under-covering call.
_SCENE_CHUNKED_WORKERS = {"frame_position_rep", "shot_composition", "cast_continuity"}

# Per-frame chunking (frame_atmosphere with prev/next context per frame)
_FRAME_CHUNKED_WORKERS = {"frame_atmosphere_rep"}

# Per-cast chunking (entity_rep, physical_detail_rep)
_CAST_CHUNKED_WORKERS = {"entity_rep", "physical_detail_rep"}

# Per-location chunking
_LOCATION_CHUNKED_WORKERS = {"location_description_rep"}

# Per-prop chunking
_PROP_CHUNKED_WORKERS = {"prop_description_rep"}


async def _live_call(ctx: WorkerContext, system_prompt: str) -> WorkerResult:
    """Call xAI for a worker. Caller must have ensured ctx.dry_run is False.

    For scene-chunked workers, dispatches N parallel calls (one per scene)
    and merges the results. For other workers, a single call.
    """
    import asyncio
    import os
    import time
    from collections import defaultdict

    from pipeline.llm.xai_client import (  # noqa: SLF001
        DEFAULT_REASONING_MODEL,
        XAIClient,
        _extract_chat_text,
        _parse_json_response,
    )

    api_key = (
        os.environ.get("MORPHEUSWIRE_XAI_API_KEY")
        or os.environ.get("XAI_API_KEY")
    )
    if not api_key:
        raise RuntimeError("MORPHEUSWIRE_XAI_API_KEY (or XAI_API_KEY) is not set")

    model = os.environ.get("MORPHEUSWIRE_REP_OVERLAY_MODEL", DEFAULT_REASONING_MODEL)
    max_tokens = int(os.environ.get("MORPHEUSWIRE_REP_OVERLAY_MAX_TOKENS", "4000"))

    client = XAIClient(api_key=api_key)
    coord_block = ctx.theta.to_prompt_block()

    # Determine call plan: chunked-per-scene or single-shot
    # tuple shape: (label_suffix, frame_filter, focus_entity)
    call_plan: list[tuple[str, set[str] | None, dict | None]] = []
    if ctx.name in _SCENE_CHUNKED_WORKERS:
        frames = ctx.graph.get("frames") or {}
        by_scene: dict[str, set[str]] = defaultdict(set)
        for fid, f in frames.items():
            scene_id = (f or {}).get("scene_id") or (f or {}).get("parent_beat_id") or "no_scene"
            by_scene[scene_id].add(fid)
        for scene_id, fids in sorted(by_scene.items()):
            call_plan.append((scene_id, fids, None))
    elif ctx.name in _FRAME_CHUNKED_WORKERS:
        # one call per frame with prev/next frame included as context
        frame_order = list(ctx.graph.get("frame_order") or [])
        for i, fid in enumerate(frame_order):
            include = {fid}
            if i > 0:
                include.add(frame_order[i-1])
            if i + 1 < len(frame_order):
                include.add(frame_order[i+1])
            call_plan.append((fid, include, {"kind": "frame", "id": fid}))
    elif ctx.name in _CAST_CHUNKED_WORKERS:
        for cid in sorted((ctx.graph.get("cast") or {}).keys()):
            call_plan.append((cid, None, {"kind": "cast", "id": cid}))
    elif ctx.name in _LOCATION_CHUNKED_WORKERS:
        for lid in sorted((ctx.graph.get("locations") or {}).keys()):
            call_plan.append((lid, None, {"kind": "location", "id": lid}))
    elif ctx.name in _PROP_CHUNKED_WORKERS:
        for pid in sorted((ctx.graph.get("props") or {}).keys()):
            call_plan.append((pid, None, {"kind": "prop", "id": pid}))
    elif ctx.name == "state_variant_rep":
        pairs: set[tuple[str, str]] = set()
        for f in (ctx.graph.get("frames") or {}).values():
            for cv in f.get("cast_visible") or []:
                if isinstance(cv, dict):
                    pairs.add((cv.get("cast_id", ""), cv.get("state", "base")))
        for cid, tag in sorted(pairs):
            if cid:
                call_plan.append((f"{cid}_{tag}", None, {"kind": "state_variant", "cast_id": cid, "state_tag": tag}))
    else:
        call_plan.append(("global", None, None))

    # Optional cap to prevent runaway parallelism at huge scale
    max_parallel = int(os.environ.get("MORPHEUSWIRE_REP_OVERLAY_MAX_PARALLEL", "8"))
    sem = asyncio.Semaphore(max_parallel)

    async def _one_call(label_suffix: str, frame_filter: set[str] | None, focus: dict | None):
        async with sem:
            payload = _summarize_graph_for_worker(ctx, frame_filter=frame_filter)
            scope_hint = ""
            if focus is None and frame_filter:
                scope_hint = (
                    f"\n## Scope: this call is for SCENE `{label_suffix}` only. "
                    f"Process every frame in `frame_order` below ({len(frame_filter)} frame(s)). "
                    f"Return one decision entry per cast appearance per frame.\n"
                )
            elif focus and focus.get("kind") == "cast":
                scope_hint = (
                    f"\n## Scope: this call is for cast `{focus['id']}` ONLY. "
                    f"Return exactly one decision entry for this cast member with every required field filled.\n"
                )
            elif focus and focus.get("kind") == "location":
                scope_hint = (
                    f"\n## Scope: this call is for location `{focus['id']}` ONLY. "
                    f"Return exactly one decision entry filling every required location field.\n"
                )
            elif focus and focus.get("kind") == "prop":
                scope_hint = (
                    f"\n## Scope: this call is for prop `{focus['id']}` ONLY. "
                    f"Return exactly one decision entry filling every required prop field.\n"
                )
            elif focus and focus.get("kind") == "frame":
                # frame_atmosphere uses prev/next context already loaded via frame_filter
                scope_hint = (
                    f"\n## Scope: emit atmosphere for frame `{focus['id']}` ONLY. "
                    f"The adjacent frames in the payload are CONTEXT for continuity, not targets. "
                    f"Return exactly one decision entry for `{focus['id']}`.\n"
                )
            elif focus and focus.get("kind") == "state_variant":
                scope_hint = (
                    f"\n## Scope: this call is for cast `{focus['cast_id']}` state_tag `{focus['state_tag']}` only. "
                    f"Return exactly one decision entry filling the variant's description and phase.\n"
                )

            user_msg = (
                f"{coord_block}{scope_hint}\n\n"
                f"## Round inputs\n```json\n{json.dumps(payload, default=str)[:55000]}\n```\n"
            )

            uses_marker = ctx.name in _MARKER_GRAMMAR_WORKERS
            request = {
                "model": model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_msg},
                ],
                "temperature": 0.3,
                "max_tokens": max_tokens,
            }
            if not uses_marker:
                request["response_format"] = {
                    "type": "json_schema",
                    "json_schema": {
                        "name": "ripple_protocol_worker",
                        "schema": _WORKER_OUTPUT_SCHEMA,
                        "strict": False,
                    },
                }
            if ctx.budget is not None:
                ctx.budget.check_room(anticipated=max_tokens, label=ctx.name)

            t0 = time.monotonic()
            response = await client._chat_create(**request)  # noqa: SLF001
            latency_ms = int((time.monotonic() - t0) * 1000)
            pt, ct, cached = extract_usage(response)
            if ctx.budget is not None:
                ctx.budget.record(pt, ct, label=ctx.name, cached_tokens=cached)

            text = _extract_chat_text(response)

            if ctx.tracer is not None:
                ctx.tracer.record(
                    worker=ctx.name,
                    round_index=ctx.round_index,
                    model=model,
                    system_prompt=system_prompt,
                    user_message=user_msg,
                    response_text=text,
                    prompt_tokens=pt,
                    completion_tokens=ct,
                    latency_ms=latency_ms,
                    extra={"chunk_label": label_suffix, "cached_tokens": cached},
                )

            if uses_marker:
                # Marker grammar — regex parser tolerant of partial output;
                # cannot fail in the way JSON parse can.
                try:
                    parsed = parse_marker_output(text, worker_name=ctx.name)
                except Exception as exc:  # noqa: BLE001
                    logger.error("worker %s [%s]: marker parse failed: %s", ctx.name, label_suffix, exc)
                    parsed = {"decisions": [], "sensitivities": [], "physical_tensions": [f"marker_parse_error: {exc}"]}
            else:
                try:
                    parsed = _parse_json_response(text, context=f"ripple_protocol:{ctx.name}:{label_suffix}")
                except Exception as exc:  # noqa: BLE001
                    logger.error("worker %s [%s]: JSON parse failed: %s", ctx.name, label_suffix, exc)
                    parsed = {"decisions": [], "sensitivities": [], "physical_tensions": [f"json_parse_error: {exc}"]}
            return parsed, pt, ct

    # Dispatch all chunks in parallel (bounded by semaphore)
    chunk_results = await asyncio.gather(
        *(_one_call(label, ffilter, focus) for label, ffilter, focus in call_plan),
        return_exceptions=True,
    )

    decisions: list[dict] = []
    sensitivities: list[dict] = []
    findings: list[dict] = []
    physical_tensions: list[str] = []
    total_pt = 0
    total_ct = 0
    chunk_errors = 0
    for res in chunk_results:
        if isinstance(res, Exception):
            chunk_errors += 1
            logger.error("worker %s chunk raised: %s", ctx.name, res)
            continue
        parsed, pt, ct = res
        decisions.extend(parsed.get("decisions") or [])
        sensitivities.extend(parsed.get("sensitivities") or [])
        findings.extend(parsed.get("findings") or [])
        physical_tensions.extend(parsed.get("physical_tensions") or [])
        total_pt += pt
        total_ct += ct

    notes_parts: list[str] = [f"chunks={len(call_plan)}"]
    if chunk_errors:
        notes_parts.append(f"chunk_errors={chunk_errors}")

    # POST-VALIDATION: Frame-Position-REP — per (cast, scene) sensitivity coverage.
    #
    # The REP §7 contract is that the *scene-level consensus* should be backed by
    # at least one position_sensitivity from the cast's appearances in that scene.
    # Round 2 produces novel blocking + sensitivities; Round 4 typically accepts
    # consensus (no new sensitivities needed). Counting per-appearance penalises
    # the (correct) R4 consensus-acceptance behaviour.
    if ctx.name == "frame_position_rep":
        frames_meta = (ctx.graph or {}).get("frames") or {}
        # (cast_id, scene_id) -> bool (any appearance in that scene emitted a position_sensitivity)
        scene_has_sens: dict[tuple[str, str], bool] = {}

        def _record(cid: str, fid: str, sensitivities) -> None:
            scene_id = (frames_meta.get(fid) or {}).get("scene_id") or (frames_meta.get(fid) or {}).get("parent_beat_id") or "no_scene"
            key = (cid, scene_id)
            prev = scene_has_sens.get(key, False)
            scene_has_sens[key] = prev or bool(sensitivities)

        for d in decisions:
            fid = d.get("frame_id") or ""
            if "cast_frame_states" in d and isinstance(d["cast_frame_states"], dict):
                for cid, fields in d["cast_frame_states"].items():
                    bp = (fields or {}).get("blocking_preferences") or {}
                    if isinstance(bp, list):
                        bp = bp[0] if bp else {}
                    _record(cid, fid, bp.get("position_sensitivities") or [])
            elif "cast_id" in d:
                bp = d.get("blocking_preferences") or {}
                if isinstance(bp, list):
                    bp = bp[0] if bp else {}
                _record(d["cast_id"], fid, bp.get("position_sensitivities") or [])

        total_pairs = len(scene_has_sens)
        covered_pairs = sum(1 for v in scene_has_sens.values() if v)
        if total_pairs:
            coverage_ratio = covered_pairs / total_pairs
            uncovered = total_pairs - covered_pairs
            notes_parts.append(
                f"position_sensitivity_scene_coverage={covered_pairs}/{total_pairs} "
                f"({coverage_ratio:.0%} of cast-scene pairs have ≥1 sensitivity)"
            )
            if uncovered > 0:
                # Surface which (cast, scene) pairs are uncovered so the next
                # round can target them. Not a hard failure.
                logger.info(
                    "frame_position_rep R%d: %d/%d (cast,scene) pairs have no position_sensitivity in this round",
                    ctx.round_index, uncovered, total_pairs,
                )

    return WorkerResult(
        name=ctx.name,
        round_index=ctx.round_index,
        decisions=decisions,
        sensitivities=sensitivities,
        findings=findings,
        physical_tensions=physical_tensions,
        raw_response=None,
        prompt_tokens=total_pt,
        completion_tokens=total_ct,
        notes=" • ".join(notes_parts),
    )


# ─── public entry ──────────────────────────────────────────────────────────


async def run_worker(ctx: WorkerContext) -> WorkerResult:
    """Dispatch a single worker. Honors ctx.dry_run."""
    if ctx.name not in _PROMPT_NAMES:
        raise ValueError(f"unknown worker: {ctx.name}")

    if ctx.dry_run:
        fn = _DRY_RUN_FNS[ctx.name]
        return fn(ctx)

    system_prompt = load_prompt(_PROMPT_NAMES[ctx.name])
    return await _live_call(ctx, system_prompt)


__all__ = [
    "WorkerContext",
    "WorkerResult",
    "run_worker",
    "load_prompt",
]
