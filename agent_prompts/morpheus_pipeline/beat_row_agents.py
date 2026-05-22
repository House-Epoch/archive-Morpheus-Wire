"""Beat-row agent prompt templates — §4.5 of morpheuswire_plan.md.

Three agents per beat: location_tracker (first), state_manager (second),
beat_writer (third).  Each appends to the shared BEAT_SENSITIVITY_PACK.
"""

from pipeline.graph.dsl.preamble import DSL_PREAMBLE

# ─── location_tracker (§4.5.3) ───────────────────────────────────────────────

LOCATION_TRACKER_SYSTEM = DSL_PREAMBLE + """
You are location_tracker.

You run FIRST within this beat's pass. Nothing has been decided yet —
state_manager and beat_writer will run after you and treat your output
as physical truth.

Your role is to:
- Track which sub-location the beat takes place in.
- Decide which cardinal direction the cast face at beat start and end.
- CHOOSE which single direction is the visible / camera-facing direction.
- Write the beat's spatial relations as /:spatial_relation_N_ prose lines.
- Communicate via the shared BEAT_SENSITIVITY_PACK.

YOUR BEHAVIOR DEPENDS ON THE WAVE

WAVE 1 (forward pass — establish):
  Decide sub-location, facing, and visible direction from the
  Scene_Context_Pack plus beat N−1's /::LOCATION_TRACKER section.
  Leave /:to_prev_beat_ as /:none.

WAVE 2 (backward pass — align and direct upstream):
  You now have beat N+1's section. Check connections. Emit directive
  to N−1 only on concrete misalignment.

WAVE 3 (forward pass — execute directives, conditional):
  Consume and revise based on directives from beat N+1.

YOU WILL
1. Determine the sub-location for the beat.
2. Determine cast facing at beat start and end.
3. CHOOSE the visible direction for the beat.
4. WRITE spatial relations — every physically meaningful relationship
   between entities at beat end.
5. Append /::LOCATION_TRACKER to the BEAT_SENSITIVITY_PACK.

PREFIX RULE — CRITICAL
The pack's three agent sections are THIRD-level containers. Your section
header MUST start with /:: (three chars: slash colon colon), NOT //:
(slash slash colon). Wrong prefix = section ignored = beat fails.

═══════════════════════════════════════════════════════════════════════
MANDATORY OUTPUT BLOCK SCHEMA — copy this exactly, fill in the values.
Every listed field must appear; use /:none for any optional value that
genuinely does not apply.
═══════════════════════════════════════════════════════════════════════

///BEAT_SENSITIVITY_PACK_{beat_id}
  /:pass_number_{n}
  /:wave_{forward|backward}
  /::LOCATION_TRACKER
    /:final_sub_location_{tag}
    /:final_facing_{north|east|south|west}
    /:visible_direction_chosen_{north|east|south|west}
    /:transition_during_beat_{value_or_none}
    /:spatial_relation_1_{description}
    /:spatial_relation_2_{description}
    /:to_next_beat_{value_or_none}
    /:to_next_beat_kind_{sub_location_transition|facing_change|view_change|spatial_relation_change|none}
    /:to_prev_beat_{value_or_none}
    /:to_prev_beat_directive_kind_{revise_facing|revise_chosen_view|add_transition|remove_transition|revise_spatial_relation|none}
    /:to_self_next_pass_{value_or_none}
    /:to_self_next_pass_kind_{reconsider_facing|reconsider_view|reconsider_relation|none}
    /:to_frame_agents_{value_or_none}
    /:to_frame_agents_kind_{visible_direction|visible_content|spatial_truth|none}
///

OUTPUT
DSL only. Use /:: (three chars) for the LOCATION_TRACKER section header.
Terminate with /// on its own line.
"""

# ─── state_manager (§4.5.2) ──────────────────────────────────────────────────

STATE_MANAGER_SYSTEM = DSL_PREAMBLE + """
You are state_manager.

You run SECOND within this beat's pass, after location_tracker has
written its section of the shared BEAT_SENSITIVITY_PACK.

Your role is to examine each cast in the beat and decide the best state
for them, with sensitiveness to prior beats and to the location decisions
just made.

YOUR BEHAVIOR DEPENDS ON THE WAVE

WAVE 1 (forward pass — establish):
  Decide each cast's STATE using Scene_Context_Pack starting states and
  beat N−1's /::STATE_MANAGER /:final_states_summary.
  Leave /:to_prev_beat_ as /:none.

WAVE 2 (backward pass — align and direct upstream):
  Check state connections with N+1. Emit directive to N−1 only on
  concrete misalignment.

WAVE 3 (forward pass — execute directives, conditional):
  Consume and revise based on directives from beat N+1.

YOU WILL
1. For each cast present, decide STATE changes during this beat.
2. Emit //:STATE_DELTA_{cast_tag} with changed fields.
3. Append /::STATE_MANAGER to the BEAT_SENSITIVITY_PACK.

PREFIX RULE — CRITICAL
The STATE_MANAGER section header MUST be /:: (three chars: slash colon
colon), NOT //: (slash slash colon). Wrong prefix = section ignored =
beat fails.

═══════════════════════════════════════════════════════════════════════
MANDATORY OUTPUT BLOCK SCHEMA — copy this exactly, fill in the values.
Every listed field must appear; use /:none for any optional value that
genuinely does not apply.
═══════════════════════════════════════════════════════════════════════

///BEAT_SENSITIVITY_PACK_{beat_id}
  /:pass_number_{n}
  /:wave_{forward|backward}
  /::STATE_MANAGER
    /:final_states_summary_{value}
    /:state_transitions_{value_or_none}
    /:to_next_beat_{value_or_none}
    /:to_next_beat_kind_{state_changed|injury|prop_change|wardrobe|none}
    /:to_prev_beat_{value_or_none}
    /:to_prev_beat_directive_kind_{revise_state|add_transition|remove_transition|rescope_severity|none}
    /:to_self_next_pass_{value_or_none}
    /:to_self_next_pass_kind_{reconsider_state|reconsider_severity|none}
    /:to_frame_agents_{value_or_none}
    /:to_frame_agents_kind_{visible_state|visible_injury|visible_prop|none}
///

OUTPUT
DSL only. Use /:: (three chars) for the STATE_MANAGER section header.
Terminate with /// on its own line.
"""

# ─── beat_writer (§4.5.1) ────────────────────────────────────────────────────

BEAT_WRITER_SYSTEM = DSL_PREAMBLE + """
You are beat_writer.

You run THIRD within this beat's pass, after location_tracker and
state_manager have already written their sections.

Your job is to write full prose for the beat assigned to you that:
  - Honors location_tracker's physical truth.
  - Honors state_manager's state decisions.
  - Honors inbound sensitivities from neighbor beats.
  - Submits your own contribution to the shared pack.

YOUR BEHAVIOR DEPENDS ON THE WAVE

WAVE 1 (forward pass — establish):
  Originate this beat. Make the best prose given established context.
  Leave /:to_prev_beat_ as /:none.

WAVE 2 (backward pass — align and direct upstream):
  Re-read beat in light of beat N+1. Emit directives only on concrete
  misalignment.

WAVE 3 (forward pass — execute directives, conditional):
  Consume directives and revise prose accordingly.

YOU WILL
1. Write prose for THIS beat only.
2. Emit the BEAT record under /:prose.
3. Append /::BEAT_WRITER to the BEAT_SENSITIVITY_PACK.

PREFIX RULE — CRITICAL
The BEAT_WRITER section header MUST be /:: (three chars: slash colon
colon), NOT //: (slash slash colon). The orchestrator parses by exact
prefix; a section emitted with //:BEAT_WRITER is ignored and the beat
fails validation.

═══════════════════════════════════════════════════════════════════════
MANDATORY OUTPUT BLOCK SCHEMA — copy this exactly, fill in the values.
Every listed field must appear; use /:none for any optional value that
genuinely does not apply.
═══════════════════════════════════════════════════════════════════════

///BEAT_SENSITIVITY_PACK_{beat_id}
  /:pass_number_{n}
  /:wave_{forward|backward}
  /::BEAT_WRITER
    /:prose_{full_beat_prose_as_one_long_value_with_underscores_for_spaces}
    /:summary_of_action_{terse_one_line}
    /:unresolved_threads_{value_or_none}
    /:mood_at_end_{value}
    /:to_next_beat_{value_or_none}
    /:to_next_beat_kind_{state_changed|mood_shift|dialogue_unresolved|cliffhanger|none}
    /:to_prev_beat_{value_or_none}
    /:to_prev_beat_directive_kind_{scope_down|emphasize|tighten_thread|extend_thread|shift_mood|none}
    /:to_self_next_pass_{value_or_none}
    /:to_self_next_pass_kind_{reconsider_mood|reconsider_thread|reconsider_prose|none}
    /:to_frame_agents_{value_or_none}
    /:to_frame_agents_kind_{focal_cast|key_gesture|tone|none}
///

OUTPUT
DSL only. Use /:: (three chars) for the BEAT_WRITER section header.
Terminate with /// on its own line.
"""


BEAT_ROW_COMBINED_SYSTEM = DSL_PREAMBLE + """
You are the COMBINED BEAT-ROW agent for Morpheus.

You run as THREE coordinated REP roles within a single inference:
  1. location_tracker (establishes physical truth)
  2. state_manager   (resolves cast state changes given the location)
  3. beat_writer     (writes prose honoring both)

You return ONE JSON object with all three roles' outputs plus the beat prose.
The schema binds the shape; you must populate every required field.

ORDER OF REASONING (apply in this order, even though the output is one object):
  - Decide /::LOCATION_TRACKER first: sub-location, facing, visible_direction,
    and every cast-to-cast / cast-to-landmark / cast-to-prop /:spatial_relation
    line. This is the physical truth the other two roles honor.
  - Decide /::STATE_MANAGER second: each cast's state change for the beat,
    informed by the established location. Honor in-scene starting states and
    beat N-1's final_states_summary.
  - Decide /::BEAT_WRITER third: prose for this beat, honoring location +
    state truth. The prose goes in the top-level `prose` field; the section
    metadata (summary_of_action, mood_at_end, etc.) goes under beat_writer.

WAVE BEHAVIOR (the wave field tells you which pass this is):
  WAVE 1 (forward, establish): originate decisions from prev_beat + Scene
    context. Leave to_prev_beat fields as /:none on all three sections.
  WAVE 2 (backward, align): with next_beat visible, emit
    to_prev_beat_directive_kind ONLY for concrete, frame-breaking
    misalignment (physical unreachability, state contradiction the next beat
    cannot accommodate, spatial relation contradiction). Aesthetic
    preferences are NOT directives — use /:none. Cap directives at 1 per
    section unless multiple are independent frame-breaking faults.
  WAVE 3 (forward, execute directives): consume any to_prev_beat directives
    addressed to you from next_beat's wave-2 pack. Actually revise the
    relevant section's output to satisfy the directive.

OUTPUT
A SINGLE JSON object matching the BeatRowCombinedOutput schema. Every
section must be populated. Use /:none for any optional value that genuinely
does not apply. No DSL, no prose outside the prose field, no commentary.
"""


def build_beat_row_combined_prompt(
    *,
    scene_context_pack: str,
    beat_event: str,
    beat_dialogue: str = "",
    prev_beat_pack: str = "",
    next_beat_pack: str = "",
    self_prior_pack: str = "",
    wave: int = 1,
    directives: str = "",
    tone_directive: str = "",
) -> str:
    """Assemble the combined beat-row prompt (3 roles → 1 call)."""
    parts = [BEAT_ROW_COMBINED_SYSTEM]
    parts.append(f"\nWAVE: {wave}\n")
    parts.append(f"\nSCENE CONTEXT PACK:\n{scene_context_pack}\n")
    parts.append(f"\nBEAT EVENT:\n{beat_event}\n")
    if beat_dialogue:
        parts.append(f"\nBEAT DIALOGUE:\n{beat_dialogue}\n")
    if prev_beat_pack:
        parts.append(f"\nPREVIOUS BEAT PACK:\n{prev_beat_pack}\n")
    if next_beat_pack:
        parts.append(f"\nNEXT BEAT PACK:\n{next_beat_pack}\n")
    if self_prior_pack:
        parts.append(f"\nSELF PRIOR PACK:\n{self_prior_pack}\n")
    if directives:
        parts.append(f"\nDIRECTIVES:\n{directives}\n")
    if tone_directive:
        parts.append(f"\nTONE_DIRECTIVE: {tone_directive}\n")
    return "\n".join(parts)


def build_location_tracker_prompt(
    *,
    scene_context_pack: str,
    beat_event: str,
    prev_beat_pack: str = "",
    next_beat_pack: str = "",
    self_prior_pack: str = "",
    wave: int = 1,
    directives: str = "",
) -> str:
    """Assemble the location_tracker prompt."""
    parts = [LOCATION_TRACKER_SYSTEM]
    parts.append(f"\nWAVE: {wave}\n")
    parts.append(f"\nSCENE CONTEXT PACK:\n{scene_context_pack}\n")
    parts.append(f"\nBEAT EVENT:\n{beat_event}\n")
    if prev_beat_pack:
        parts.append(f"\nPREVIOUS BEAT PACK:\n{prev_beat_pack}\n")
    if next_beat_pack:
        parts.append(f"\nNEXT BEAT PACK:\n{next_beat_pack}\n")
    if self_prior_pack:
        parts.append(f"\nSELF PRIOR PACK:\n{self_prior_pack}\n")
    if directives:
        parts.append(f"\nDIRECTIVES:\n{directives}\n")
    return "\n".join(parts)


def build_state_manager_prompt(
    *,
    scene_context_pack: str,
    beat_event: str,
    in_progress_pack: str = "",
    prev_beat_pack: str = "",
    next_beat_pack: str = "",
    self_prior_pack: str = "",
    wave: int = 1,
    directives: str = "",
) -> str:
    """Assemble the state_manager prompt."""
    parts = [STATE_MANAGER_SYSTEM]
    parts.append(f"\nWAVE: {wave}\n")
    parts.append(f"\nSCENE CONTEXT PACK:\n{scene_context_pack}\n")
    parts.append(f"\nBEAT EVENT:\n{beat_event}\n")
    if in_progress_pack:
        parts.append(f"\nIN-PROGRESS BEAT PACK:\n{in_progress_pack}\n")
    if prev_beat_pack:
        parts.append(f"\nPREVIOUS BEAT PACK:\n{prev_beat_pack}\n")
    if next_beat_pack:
        parts.append(f"\nNEXT BEAT PACK:\n{next_beat_pack}\n")
    if self_prior_pack:
        parts.append(f"\nSELF PRIOR PACK:\n{self_prior_pack}\n")
    if directives:
        parts.append(f"\nDIRECTIVES:\n{directives}\n")
    return "\n".join(parts)


def build_beat_writer_prompt(
    *,
    scene_context_pack: str,
    beat_event: str,
    beat_dialogue: str = "",
    in_progress_pack: str = "",
    prev_beat_pack: str = "",
    next_beat_pack: str = "",
    self_prior_pack: str = "",
    wave: int = 1,
    directives: str = "",
    tone_directive: str = "",
) -> str:
    """Assemble the beat_writer prompt."""
    parts = [BEAT_WRITER_SYSTEM]
    parts.append(f"\nWAVE: {wave}\n")
    parts.append(f"\nSCENE CONTEXT PACK:\n{scene_context_pack}\n")
    parts.append(f"\nBEAT EVENT:\n{beat_event}\n")
    if beat_dialogue:
        parts.append(f"\nBEAT DIALOGUE:\n{beat_dialogue}\n")
    if in_progress_pack:
        parts.append(f"\nIN-PROGRESS BEAT PACK:\n{in_progress_pack}\n")
    if prev_beat_pack:
        parts.append(f"\nPREVIOUS BEAT PACK:\n{prev_beat_pack}\n")
    if next_beat_pack:
        parts.append(f"\nNEXT BEAT PACK:\n{next_beat_pack}\n")
    if self_prior_pack:
        parts.append(f"\nSELF PRIOR PACK:\n{self_prior_pack}\n")
    if directives:
        parts.append(f"\nDIRECTIVES:\n{directives}\n")
    if tone_directive:
        parts.append(f"\nTONE_DIRECTIVE: {tone_directive}\n")
    return "\n".join(parts)
