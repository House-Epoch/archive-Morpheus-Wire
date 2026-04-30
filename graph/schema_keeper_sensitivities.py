"""Deterministic schema-keeper agents for the Phase 2 REP loop.

In the Ripple Effect Protocol (Chopra et al. 2025), agents share not only
their decisions but also lightweight sensitivities — signals describing
how their decisions would change if key environmental variables shifted.
The Phase 2 prose REP previously had only emergent agents (one prose
worker per scene) sharing emergent, LLM-synthesized sensitivities. The
schema invariants (controlled-vocabulary closures, required-field
completeness, dialogue-coverage anchor resolution, etc.) were left to
the prose workers to discover via the post-hoc counterwave validator,
which produced reactive issue lists only AFTER a round had already
written invalid prose.

Schema-keeper agents close that gap. Each agent owns one schema
invariant. Its "sensitivity" is a closed-form, deterministic message
computed from the schema itself, not from an LLM call. The agents
participate in the REP graph as authoritative neighbors of every prose
worker every round, so the round-1 context already carries the
convergence-critical rules. This converts schema enforcement from a
post-hoc rejection signal into a proactive coordination primitive,
moving most violations out of the REP loop entirely (the prose worker
sees the rule before it writes the offending token, not after).

Each agent here is small and stateless. Adding a new invariant means
appending one entry to ``SCHEMA_KEEPER_AGENTS`` — no new wiring in the
pipeline.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from .prose_schema_counterwave import CONTROLLED_VALUES


@dataclass(frozen=True)
class SchemaKeeperSensitivity:
    """One schema invariant, formatted as a REP-shaped sensitivity message.

    The fields mirror the structure of an LLM-synthesized prose
    sensitivity (see ``ProseSensitivity`` in
    ``graph/prose_rep_coordinator.py``) so prose workers can read both
    kinds of signals through the same parsing template.

    - ``agent_id`` — stable identity (``schema_keeper.<topic>``). Used
      in the rendered block header so the LLM can see the same agent's
      ripple across rounds.
    - ``schema_path`` — the dotted path the rule constrains
      (``directing.movement_path``, ``dialogue.coverage_anchor``, …).
    - ``rule`` — natural-language directive describing the invariant
      and what to do when it would be violated. Phrased as a
      sensitivity ("if X, then Y") so it composes with the existing
      neighbor-sensitivity language model.
    - ``invariant_kind`` — short tag (``closed_set``, ``required``,
      ``conditional``, ``parse_marker``) so the LLM can categorize
      the constraint type at a glance.
    - ``on_violation`` — what happens at the validator if the rule is
      ignored. Surfacing the failure mode in the sensitivity itself
      keeps the LLM honest about which rules are soft suggestions vs
      hard fails.
    """

    agent_id: str
    schema_path: str
    rule: str
    invariant_kind: str
    on_violation: str


def _vocab_block(path: str) -> str:
    tokens = sorted(CONTROLLED_VALUES.get(path, set()))
    return ", ".join(tokens) if tokens else "(none)"


def _all_controlled_vocabularies_block() -> str:
    lines = []
    for path in sorted(CONTROLLED_VALUES.keys()):
        lines.append(f"    {path} ∈ {{{_vocab_block(path)}}}")
    return "\n".join(lines)


SCHEMA_KEEPER_AGENTS: tuple[SchemaKeeperSensitivity, ...] = (
    SchemaKeeperSensitivity(
        agent_id="schema_keeper.scene_header",
        schema_path="///SCENE",
        rule=(
            "Every scene_NN_draft.md MUST begin with `///SCENE: scene_NN` as "
            "the first non-empty line. The Phase 2 assembler counts scene "
            "headers via regex against the expected scene_count from "
            "scene_map.json; a draft that writes prose without this header "
            "is invisible to the assembler and triggers `Scene coverage "
            "incomplete: wrote N/M ///SCENE blocks` even though the scene "
            "content exists on disk."
        ),
        invariant_kind="parse_marker",
        on_violation=(
            "quality_gate_phase_2: Scene coverage incomplete (regex miss)"
        ),
    ),
    SchemaKeeperSensitivity(
        agent_id="schema_keeper.frame_contract_required",
        schema_path="///FRAME_CONTRACT",
        rule=(
            "Every `///FRAME_CONTRACT:` block MUST emit these required "
            "lines (one per line, in any order, exact key spelling): "
            "composition.shot, composition.angle, composition.movement, "
            "composition.focus, emotional_arc, visual_flow_element, "
            "directing.movement_path, dialogue.coverage, suggested_duration. "
            "Missing any of these is a hard fail. The schema is "
            "load-bearing for Phase 3 (graph composition reads each "
            "key directly); incomplete frames cannot be inferred."
        ),
        invariant_kind="required",
        on_violation=(
            "prose_schema_counterwave: missing_<key> hard signal"
        ),
    ),
    SchemaKeeperSensitivity(
        agent_id="schema_keeper.controlled_vocab",
        schema_path="(all closed-vocabulary paths)",
        rule=(
            "Closed-set tokens only. Never invent synonyms. The accepted "
            "vocabularies are exactly:\n"
            f"{_all_controlled_vocabularies_block()}\n"
            "Common LLM near-misses to avoid: `transition` is NOT a "
            "valid `visual_flow_element` — use `motion`. `still` is NOT "
            "a valid `composition.movement` — use `static`. `closeup` is "
            "NOT a valid `composition.shot` — use `close_up`. The "
            "rule-layer auto-snaps the closest synonym, but every "
            "snap counts against the round budget; emit canonical "
            "tokens directly."
        ),
        invariant_kind="closed_set",
        on_violation=(
            "prose_schema_counterwave: invalid_controlled_value hard signal"
        ),
    ),
    SchemaKeeperSensitivity(
        agent_id="schema_keeper.movement_path",
        schema_path="directing.movement_path",
        rule=(
            "Always emit `directing.movement_path` on every frame. For "
            "frames where camera and subject are held, write "
            "`static — subject and camera held`. For non-static frames, "
            "narrate the actual start-to-end blocking path the camera/"
            "subject traces. Omitting the line is a hard fail; Phase 3 "
            "uses this narration as the authored intent and refuses to "
            "infer it from composition.movement alone."
        ),
        invariant_kind="required",
        on_violation=(
            "prose_schema_counterwave: missing_movement_path hard signal"
        ),
    ),
    SchemaKeeperSensitivity(
        agent_id="schema_keeper.dialogue_coverage",
        schema_path="dialogue.coverage_anchor",
        rule=(
            "Conditional invariant on `dialogue.coverage_anchor`:\n"
            "  IF `dialogue.coverage` ∈ {reaction, listener, "
            "under_dialogue}, THEN `dialogue.coverage_anchor` MUST point "
            "to a frame in THIS SAME SCENE whose `dialogue.coverage` is "
            "`primary` (a frame where someone actually speaks).\n"
            "  IF no `primary` coverage frame exists in this scene, "
            "set `dialogue.coverage` to `none` and OMIT the "
            "`coverage_anchor` line entirely.\n"
            "  NEVER emit `coverage_anchor` on a frame whose coverage "
            "is `none` or `primary`.\n"
            "An orphan anchor that doesn't resolve is a hard fail; the "
            "rule-layer will snap unresolved anchors to coverage=none "
            "and drop the orphan line, but every snap costs a round."
        ),
        invariant_kind="conditional",
        on_violation=(
            "prose_schema_counterwave: dialogue_coverage_anchor_missing hard signal"
        ),
    ),
    SchemaKeeperSensitivity(
        agent_id="schema_keeper.frame_cast",
        schema_path="cast.<id>.*",
        rule=(
            "For every cast member visible in the frame (per the "
            "skeleton's per-scene cast manifest), emit a complete "
            "`cast.<canonical_cast_id>.*` group with these required "
            "keys: screen_position, looking_at, facing_direction, "
            "eye_direction, emotion, posture. Use canonical `cast_*` "
            "IDs verbatim from the skeleton — never aliases, never "
            "free-form names. A frame that introduces or features a "
            "cast member without a cast.<id>.* group is "
            "schema-incomplete and Phase 3 cannot place them."
        ),
        invariant_kind="required",
        on_violation=(
            "prose_schema_counterwave: missing_cast_group hard signal"
        ),
    ),
)


def render_schema_keeper_sensitivities(
    agents: Iterable[SchemaKeeperSensitivity] = SCHEMA_KEEPER_AGENTS,
) -> str:
    """Format the agent set as a single coordination-context block.

    Mirrors the labeled-field layout of
    ``inject_prose_coordination_context`` so prose workers can parse
    schema-keeper messages with the same template they use for
    neighbor sensitivities.
    """
    blocks: list[str] = ["SCHEMA-KEEPER SENSITIVITIES (deterministic, every round):"]
    blocks.append(
        "These are not soft suggestions. Each entry is a closed-form schema invariant "
        "owned by a stateless schema-keeper agent that ripples its sensitivity into "
        "every prose worker every round. Treat the rule as authoritative; the validator "
        "in graph/prose_schema_counterwave.py emits the listed `on_violation` signal "
        "when the rule is broken, and quality_gate_phase_2 hard-fails on those signals."
    )
    for agent in agents:
        blocks.append(
            "\n".join(
                [
                    f"- agent_id: {agent.agent_id}",
                    f"  schema_path: {agent.schema_path}",
                    f"  invariant_kind: {agent.invariant_kind}",
                    f"  rule: {agent.rule}",
                    f"  on_violation: {agent.on_violation}",
                ]
            )
        )
    return "\n\n".join(blocks)


def build_schema_keeper_context_by_scene(
    scene_numbers: Iterable[int],
) -> dict[int, str]:
    """Return the per-scene schema-keeper sensitivity block.

    Currently scene-agnostic — every scene receives the same set of
    invariants. The signature is per-scene anyway so future agents
    that depend on scene-local state (e.g. a SceneCastManifestAgent
    that emits the exact cast_ids visible in scene_NN per the
    skeleton) can plug in without changing the call site.
    """
    rendered = render_schema_keeper_sensitivities()
    return {scene_number: rendered for scene_number in scene_numbers}


__all__ = [
    "SCHEMA_KEEPER_AGENTS",
    "SchemaKeeperSensitivity",
    "build_schema_keeper_context_by_scene",
    "render_schema_keeper_sensitivities",
]
