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
    SchemaKeeperSensitivity(
        agent_id="schema_keeper.frame_prop",
        schema_path="prop.<id>.*",
        rule=(
            "When you reference any prop in a frame, emit the COMPLETE "
            "REQUIRED_PROP_CONTRACT_KEYS bundle for it: "
            "`prop.<prop_id>.condition` (one of: intact, selected, "
            "damaged, open), `prop.<prop_id>.screen_position` (frame_left, "
            "frame_center, frame_right, foreground, or background), and "
            "`prop.<prop_id>.frame_role` (one of: active_held, "
            "active_focal, passive_present, transferred, introduced). "
            "A partial prop bundle (e.g. emitting only `holder_cast_id` "
            "without `condition`) is the most common Phase 2 hard fail "
            "pattern in REP rounds — the rule-layer auto-snaps missing "
            "keys to neutral defaults, but every snap costs a round."
        ),
        invariant_kind="required",
        on_violation=(
            "prose_schema_counterwave: missing_prop_contract_keys hard signal"
        ),
    ),
    SchemaKeeperSensitivity(
        agent_id="schema_keeper.multi_cast_power_dynamic",
        schema_path="directing.power_dynamic",
        rule=(
            "When the frame has TWO OR MORE visible cast members in its "
            "`cast.*` groups, you MUST include `directing.power_dynamic` "
            "describing who holds attention and how it shifts in this "
            "frame. Phase 3 uses this to weight cast attention; without "
            "it the schema gate hard-fails. For solo-cast frames the "
            "field is optional and may be omitted. Examples: "
            "`directing.power_dynamic: Petey leads with measuring authority; "
            "Lyra observes still and curious`, "
            "`directing.power_dynamic: shared focus, balanced screen weight`."
        ),
        invariant_kind="conditional",
        on_violation=(
            "prose_schema_counterwave: missing_multi_cast_power_dynamic hard signal"
        ),
    ),
    SchemaKeeperSensitivity(
        agent_id="schema_keeper.dialogue_frame_split",
        schema_path="| dlg / dialogue.coverage / screenplay_dialogue",
        rule=(
            "Dialogue handling rules at the frame level (each rule is a hard "
            "fail when violated):\n"
            "  (a) ONE primary dialogue turn PER frame. If a beat contains "
            "two speakers exchanging lines, split it into adjacent `| dlg` "
            "frames — one frame per speaker turn — each with its own "
            "`///FRAME_CONTRACT` block.\n"
            "  (b) Each dialogue line on a primary frame must fit the video "
            "model's per-frame max (cap is enforced by the validator); long "
            "monologues must be broken across multiple `| dlg` frames so no "
            "single frame's screenplay_dialogue exceeds the cap.\n"
            "  (c) A frame whose parser marker includes `| dlg` MUST set "
            "`dialogue.coverage` to `primary` or `under_dialogue`.\n"
            "  (d) Conversely, a frame whose `dialogue.coverage` is "
            "`primary` MUST include `| dlg` in its parser marker AND emit "
            "the screenplay dialogue in the prose. If you decide the frame "
            "is reaction/listener instead, drop the `| dlg` marker and set "
            "coverage accordingly. These two states must agree."
        ),
        invariant_kind="conditional",
        on_violation=(
            "prose_schema_counterwave: primary_dialogue_missing_marker / "
            "dialogue_marker_coverage_mismatch / "
            "multiple_primary_dialogue_turns_in_frame / "
            "dialogue_line_exceeds_video_model_max hard signals"
        ),
    ),
    SchemaKeeperSensitivity(
        agent_id="schema_keeper.wardrobe_continuity",
        schema_path="cast.<id>.clothing_current / cast_states / state_tag",
        rule=(
            "Wardrobe is sticky and source-bound. Two invariants:\n"
            "  (a) Within a scene, every frame's `clothing_current` for a "
            "given cast member MUST be identical UNLESS the scene's prose "
            "explicitly narrates that character changing clothes. Do not "
            "improvise per-frame garments (e.g. swapping a coat in and out, "
            "adding/removing accessories) for visual variety — Phase 5 "
            "treats `clothing_current` as authoritative and any drift "
            "becomes a continuity break in the rendered film.\n"
            "  (b) `clothing_current` MUST be drawn EXACTLY from the cast "
            "member's `state_tag` wardrobe: when `active_state_tag=base` "
            "use the base wardrobe from the skeleton's ///CAST identity "
            "verbatim; when `active_state_tag=<variant>` use only that "
            "variant's documented garments. Never name a garment that is "
            "not in the cast's declared wardrobe (base + listed variants). "
            "If the source narrates a wardrobe change without a matching "
            "state_tag, that is a skeleton bug — flag it via the prose "
            "instead of silently inventing the new garment.\n"
            "  Reciprocal: if the source narrates a meaningful wardrobe "
            "or workwear shift (closing shop, end of shift, returning home, "
            "putting on a coat to go out, drying off after rain) and no "
            "state_tag covers it, the prose worker must NOT smuggle that "
            "shift into clothing_current — it must instead emit a "
            "`wardrobe_shift_unanchored` note in the scene draft so the "
            "skeleton can mint the missing state_tag in the next round."
        ),
        invariant_kind="conditional",
        on_violation=(
            "prose_schema_counterwave: wardrobe_drift_in_scene / "
            "clothing_current_outside_declared_wardrobe / "
            "wardrobe_shift_unanchored hard signals"
        ),
    ),
    SchemaKeeperSensitivity(
        agent_id="schema_keeper.background_action",
        schema_path="directing.background_life",
        rule=(
            "Every frame must include some narration of background "
            "motion or environmental life so Phase 3 doesn't invent it. "
            "For an essentially static frame, write something like "
            "`directing.background_life: still environment, faint "
            "ambient drift only`. For a frame with active background, "
            "narrate what the camera sees moving behind the subject."
        ),
        invariant_kind="required",
        on_violation=(
            "prose_schema_counterwave: missing_background_action hard signal"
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
