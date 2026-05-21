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

OUTPUT
DSL only. Two artifacts terminated with /// on their own lines.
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

OUTPUT
DSL only. Two artifacts terminated with /// on their own lines.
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

OUTPUT
DSL only. Two artifacts terminated with /// on their own lines.
"""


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
