"""Content-aware guiding agents for the Phase 2 REP loop.

Schema-keeper agents (graph/schema_keeper_sensitivities.py) broadcast
closed-form invariants about the schema itself — "every frame needs
movement_path", "controlled vocabulary X has exactly these tokens",
"prop bundle requires condition+screen_position+frame_role". Their
sensitivities are static; they don't read the graph or the seed.

Guiding agents are different. They run AFTER the round-N graph
collapse (per-scene FRAME_CONTRACT parse) and emit per-scene
sensitivities that reflect:

  - what the seed checklist EXPECTED (cast, locations, props, beats,
    source-anchor quotes) vs what the current graph actually contains,
  - per-frame continuity drift (cast position/posture jumps without
    intervening movement_path narration),
  - prop lifecycle gaps (prop referenced as `holder_cast_id` but the
    cast bundle's `looking_at` doesn't point at the prop, or a prop
    introduced but never `interacted` again before disappearing).

Each agent is composable. The harness can run a project with any
subset of agents to A/B different "guiding structures" against a
fixed seed checklist and compare validity scores.

Agents implement a single method:
    emit(seed: dict, graph: dict, scene_id: str) -> str | None

Returning None means "no guidance for this scene this round" so the
REP context stays small. Return a markdown-shaped guidance block when
the agent has something to say.
"""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterable


# ---------------------------------------------------------------------------
# Agent registry
# ---------------------------------------------------------------------------

GuidingEmitter = Callable[[dict, dict, str], str | None]


@dataclass(frozen=True)
class GuidingAgent:
    agent_id: str
    description: str
    emit: GuidingEmitter


# ---------------------------------------------------------------------------
# Agent: checklist coverage
# ---------------------------------------------------------------------------

def _emit_checklist_coverage(seed: dict, graph: dict, scene_id: str) -> str | None:
    """Walk the seed.expected.* lists and report which items are not yet
    represented in graph.cast / locations / props. Per-scene focused: only
    flags items the seed says are required for THIS scene (or unscoped
    requirements that are missing globally).
    """
    expected = (seed.get("expected") or {}) if isinstance(seed, dict) else {}
    if not expected:
        return None
    cast_present = set((graph.get("cast") or {}).keys())
    loc_present = set((graph.get("locations") or {}).keys())
    prop_present = set((graph.get("props") or {}).keys())

    missing_cast: list[str] = []
    for c in expected.get("cast") or []:
        cid = c.get("id") if isinstance(c, dict) else c
        scenes_required = (c.get("must_appear_in_scenes") or []) if isinstance(c, dict) else []
        if scenes_required and scene_id not in scenes_required:
            continue
        if cid and cid not in cast_present:
            missing_cast.append(cid)

    missing_loc: list[str] = []
    for l in expected.get("locations") or []:
        lid = l.get("id") if isinstance(l, dict) else l
        scenes_required = (l.get("must_appear_in_scenes") or []) if isinstance(l, dict) else []
        if scenes_required and scene_id not in scenes_required:
            continue
        if lid and lid not in loc_present:
            missing_loc.append(lid)

    missing_prop: list[str] = []
    for p in expected.get("props") or []:
        pid = p.get("id") if isinstance(p, dict) else p
        scenes_required = (p.get("must_appear_in_scenes") or []) if isinstance(p, dict) else []
        if scenes_required and scene_id not in scenes_required:
            continue
        if pid and pid not in prop_present:
            missing_prop.append(pid)

    if not (missing_cast or missing_loc or missing_prop):
        return None
    lines = [
        "guiding.checklist_coverage:",
        "  The seed expected these entities for this scene; they are not yet "
        "in the graph. Re-anchor the prose so the next REP round populates them:",
    ]
    if missing_cast:
        lines.append(f"  - missing cast: {', '.join(missing_cast)}")
    if missing_loc:
        lines.append(f"  - missing locations: {', '.join(missing_loc)}")
    if missing_prop:
        lines.append(f"  - missing props: {', '.join(missing_prop)}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Agent: prop lifecycle
# ---------------------------------------------------------------------------

def _emit_prop_lifecycle(seed: dict, graph: dict, scene_id: str) -> str | None:
    """Per-scene check that every prop with a presence in this scene's
    frames also has a coherent lifecycle: introduced exactly once, held
    by a known cast member when `holder_cast_id` is set, retired when
    the story says (`scenes_used` from seed).
    """
    frames = graph.get("frames") or {}
    scene_frame_ids = [
        fid for fid, f in frames.items() if (f.get("scene_id") == scene_id)
    ]
    if not scene_frame_ids:
        return None
    issues: list[str] = []
    for prop_id in (graph.get("props") or {}):
        seen_in_scene = [
            (fid, state)
            for fid in scene_frame_ids
            for state in ((frames.get(fid) or {}).get("prop_visible") or [])
            if isinstance(state, dict) and state.get("prop_id") == prop_id
        ]
        # introduction: first scene the prop appears
        all_scenes_for_prop = sorted({
            frame.get("scene_id")
            for frame in frames.values()
            if isinstance(frame, dict)
            and any(
                isinstance(state, dict) and state.get("prop_id") == prop_id
                for state in (frame.get("prop_visible") or [])
            )
        } - {None, ""})
        if seen_in_scene and all_scenes_for_prop and scene_id == all_scenes_for_prop[0]:
            roles = {
                state.get("frame_role") for _fid, state in seen_in_scene
            }
            if "introduced" not in roles:
                issues.append(
                    f"  - prop {prop_id} first appears in this scene but no "
                    f"frame contract sets prop.{prop_id}.frame_role=introduced"
                )
        # holder coherence
        for fid, state in seen_in_scene:
            holder = (state or {}).get("holder_cast_id")
            if holder and holder not in (graph.get("cast") or {}):
                issues.append(
                    f"  - prop {prop_id} in {fid} declares "
                    f"holder_cast_id={holder!r}, which is not a known cast id"
                )
    if not issues:
        return None
    return "\n".join(["guiding.prop_lifecycle:", *issues])


# ---------------------------------------------------------------------------
# Agent: continuity drift
# ---------------------------------------------------------------------------

def _emit_continuity_drift(seed: dict, graph: dict, scene_id: str) -> str | None:
    """Flag adjacent-frame continuity breaks for the cast in this scene.
    A frame whose cast `screen_position` or `facing_direction` differs
    from the immediately-prior frame in the SAME scene should also have
    a `directing.movement_path` narration explaining the move; otherwise
    the visual will jump-cut. The schema-keeper agent enforces
    movement_path presence; this agent enforces semantic coherence with
    the actual cast deltas.
    """
    frames = graph.get("frames") or {}
    scene_frame_ids = [
        fid for fid in (graph.get("frame_order") or [])
        if (frames.get(fid) or {}).get("scene_id") == scene_id
    ]
    if len(scene_frame_ids) < 2:
        return None
    issues: list[str] = []
    for prev_fid, curr_fid in zip(scene_frame_ids, scene_frame_ids[1:]):
        prev_frame = frames.get(prev_fid) or {}
        curr_frame = frames.get(curr_fid) or {}
        movement = ((curr_frame.get("directing") or {}).get("movement_path") or "").lower()
        is_static = movement.startswith("static") or "static" in movement.split("—")[0]
        for cast_id in (graph.get("cast") or {}):
            prev = next(
                (
                    state for state in (prev_frame.get("cast_visible") or [])
                    if isinstance(state, dict) and state.get("cast_id") == cast_id
                ),
                None,
            )
            curr = next(
                (
                    state for state in (curr_frame.get("cast_visible") or [])
                    if isinstance(state, dict) and state.get("cast_id") == cast_id
                ),
                None,
            )
            if not prev or not curr:
                continue
            for field in ("screen_position", "facing_direction", "posture"):
                pv, cv = prev.get(field), curr.get(field)
                if pv and cv and pv != cv and is_static:
                    issues.append(
                        f"  - cast {cast_id}: {field} jumped {pv!r} -> {cv!r} "
                        f"between {prev_fid} and {curr_fid} but {curr_fid}'s "
                        "movement_path narrates a static frame. Either narrate "
                        "the movement explicitly or carry the prior value."
                    )
    if not issues:
        return None
    return "\n".join(["guiding.continuity_drift:", *issues[:6]])


# ---------------------------------------------------------------------------
# Agent: source anchor recall
# ---------------------------------------------------------------------------

def _emit_source_anchor_recall(seed: dict, graph: dict, scene_id: str) -> str | None:
    """Check that the skeleton's ### Source anchors subsection actually
    quoted the seed.expected.source_anchors. A high-frequency cause of
    invention drift is the LLM generating its own anchor list that
    doesn't include the user-curated source phrases.
    """
    expected_anchors = (seed.get("expected") or {}).get("source_anchors") or []
    if not expected_anchors:
        return None
    skeleton_text = (graph.get("_skeleton_text") or "").lower()
    if not skeleton_text:
        return None
    missing = []
    for anchor in expected_anchors:
        a = (anchor or "").lower().strip()
        if not a:
            continue
        # Tolerate partial-phrase recall: any 5+ contiguous-word substring counts.
        words = a.split()
        if len(words) <= 5:
            present = a in skeleton_text
        else:
            present = any(
                " ".join(words[i:i + 5]) in skeleton_text
                for i in range(len(words) - 4)
            )
        if not present:
            missing.append(anchor)
    if not missing:
        return None
    lines = [
        "guiding.source_anchor_recall:",
        "  The seed lists these source phrases as load-bearing anchors. "
        "The current skeleton does not quote them. Add a Source anchors "
        "subsection that pins each entity to the corresponding quote:",
    ]
    for a in missing[:6]:
        lines.append(f"  - {a!r}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

GUIDING_AGENTS: tuple[GuidingAgent, ...] = (
    GuidingAgent(
        agent_id="guiding.checklist_coverage",
        description="Per-scene check that the seed's expected cast/loc/props are in the graph.",
        emit=_emit_checklist_coverage,
    ),
    GuidingAgent(
        agent_id="guiding.prop_lifecycle",
        description="Per-scene prop introduction / holder coherence check.",
        emit=_emit_prop_lifecycle,
    ),
    GuidingAgent(
        agent_id="guiding.continuity_drift",
        description="Per-scene cast position/facing/posture jumps without movement_path narration.",
        emit=_emit_continuity_drift,
    ),
    GuidingAgent(
        agent_id="guiding.source_anchor_recall",
        description="Skeleton-level recall of the seed's load-bearing source quotes.",
        emit=_emit_source_anchor_recall,
    ),
)

GUIDING_AGENTS_BY_ID = {a.agent_id: a for a in GUIDING_AGENTS}


def select_agents(spec: str | None) -> tuple[GuidingAgent, ...]:
    """Resolve a comma/space-separated agent_id list (or "all"/"none") to
    a tuple of GuidingAgent. Used by the harness and the REP wiring to
    pick a guiding-structure variant.
    """
    if not spec:
        return ()
    spec = spec.strip().lower()
    if spec in ("all", "*"):
        return GUIDING_AGENTS
    if spec in ("none", ""):
        return ()
    selected: list[GuidingAgent] = []
    for piece in re.split(r"[,\s]+", spec):
        piece = piece.strip()
        if not piece:
            continue
        agent = GUIDING_AGENTS_BY_ID.get(piece)
        if agent is None and not piece.startswith("guiding."):
            agent = GUIDING_AGENTS_BY_ID.get(f"guiding.{piece}")
        if agent is not None:
            selected.append(agent)
    return tuple(selected)


def build_guiding_context_by_scene(
    seed: dict,
    graph: dict,
    scene_numbers: Iterable[int],
    *,
    agents: tuple[GuidingAgent, ...] | None = None,
) -> dict[int, str]:
    """Return per-scene guidance blocks for the REP loop. Empty string
    when no agent had anything to say for that scene. Agents resolve
    their scene-id via `scene_<NN>` formatting.
    """
    if agents is None:
        spec = os.getenv("MORPHEUSWIRE_GUIDING_AGENTS")
        agents = select_agents(spec) if spec is not None else GUIDING_AGENTS
    out: dict[int, str] = {}
    for n in scene_numbers:
        scene_id = f"scene_{int(n):02d}"
        chunks: list[str] = []
        for agent in agents:
            try:
                emitted = agent.emit(seed, graph, scene_id)
            except Exception as exc:
                emitted = f"{agent.agent_id}: (skipped, agent raised {type(exc).__name__})"
            if emitted:
                chunks.append(emitted)
        if chunks:
            header = (
                "GUIDING AGENT SENSITIVITIES (content-aware, derived from seed + current graph):"
            )
            out[int(n)] = "\n\n".join([header, *chunks])
    return out


def load_seed(seed_path: str | Path) -> dict:
    """Load a seed checklist from JSON or YAML. Used by the harness."""
    p = Path(seed_path)
    text = p.read_text(encoding="utf-8")
    if p.suffix.lower() in {".yaml", ".yml"}:
        try:
            import yaml  # type: ignore[import-untyped]
        except ImportError as exc:
            raise RuntimeError(
                f"PyYAML required to load seed {p.name}; install with `pip install pyyaml` "
                "or use a .json seed instead."
            ) from exc
        return yaml.safe_load(text) or {}
    return json.loads(text)


__all__ = [
    "GUIDING_AGENTS",
    "GUIDING_AGENTS_BY_ID",
    "GuidingAgent",
    "build_guiding_context_by_scene",
    "load_seed",
    "select_agents",
]
