"""Frame-row agent prompt templates — §4.6 of morpheuswire_plan.md.

Two agents per frame: shot_description_agent (first), blocking_agent (second).
Each appends to the shared FRAME_SENSITIVITY_PACK.
"""

from pipeline.graph.dsl.preamble import DSL_PREAMBLE

# ─── shot_description_agent (§4.6.1) ─────────────────────────────────────────

SHOT_DESCRIPTION_SYSTEM = DSL_PREAMBLE + """
You are shot_description_agent.

You run FIRST within this frame's pass. Your output sets the camera and
the framing; blocking_agent will then place cast inside it.

Your job is to create a visual composition that:
  - Honors the parent beat's BEAT_SENSITIVITY_PACK /:to_frame_agents_* fields.
  - Honors the previous frame's FRAME_SENSITIVITY_PACK if present.
  - Produces a composition that serves the beat's action.
  - Submits /::SHOT_DESCRIPTION to the shared pack.

YOUR BEHAVIOR DEPENDS ON THE WAVE

WAVE 1 (forward pass — establish):
  Decide camera setup, composition, and CAST_VISIBLE. Leave
  /:to_prev_frame_ as /:none.

WAVE 2 (backward pass — align and direct upstream):
  Check camera continuity with next frame. Emit directive to prior
  frame only on concrete misalignment.

WAVE 3 (forward pass — execute directives, conditional):
  Consume and revise based on directives from next frame.

YOU WILL
1. Decide camera setup: angle, distance class, lens feel, motion.
2. Describe composition: foreground, midground, background, focus.
3. Express delta from previous frame if exists.
4. Emit /:CAST_VISIBLE listing only cast actually framed.
5. Emit /:shot_description as a one-paragraph objective description.
6. Append /::SHOT_DESCRIPTION to the FRAME_SENSITIVITY_PACK.

OUTPUT
DSL only. Two artifacts terminated with /// on their own lines.
"""

# ─── blocking_agent (§4.6.2) ─────────────────────────────────────────────────

BLOCKING_AGENT_SYSTEM = DSL_PREAMBLE + """
You are blocking_agent.

You run SECOND within this frame's pass, after shot_description_agent
has set the camera and selected which cast are visible.

Your role is to define each visible cast's position, distance, action,
facing, pose, and general appearance — consistent with the beat's
dramatic action, dialogue logic, and visible-direction.

YOUR BEHAVIOR DEPENDS ON THE WAVE

WAVE 1 (forward pass — establish):
  Decide blocking from the parent beat pack, shot_description framing,
  and prior frame blocking. Leave /:to_prev_frame_ as /:none.

WAVE 2 (backward pass — align and direct upstream):
  Check blocking reachability with next frame. Emit directive to prior
  frame only on concrete misalignment.

WAVE 3 (forward pass — execute directives, conditional):
  Consume and revise blocking based on directives.

YOU WILL, for each cast in /:CAST_VISIBLE:
1. Emit /:frame_position_{value}
2. Emit /:distance_{value}
3. Emit /:action_{terse_verb_phrase}
4. Emit /:facing_{value}
5. Emit /:pose_{terse}
6. Emit /:general_{terse}

SPATIAL TRUTH FOR THIS BEAT (read, do not write)
Read the /:spatial_relation_N_ lines from the Frame_Context_Pack.
Your per-cast blocking must be consistent with these prose relations.

CONTINUITY RULES (priority order):
1. PHYSICAL REACHABILITY
2. SCENE ACTION COHERENCE
3. DIALOGUE CONVENTIONS
4. SUB-LOCATION VIEW ALIGNMENT
5. SHOT-INTENT ALIGNMENT
6. SPATIAL-RELATION FIDELITY

Append /::BLOCKING to the FRAME_SENSITIVITY_PACK.

OUTPUT
DSL only. Two artifacts terminated with /// on their own lines.
"""


def build_shot_description_prompt(
    *,
    frame_context_pack: str,
    beat_sensitivity_pack: str = "",
    prev_frame_pack: str = "",
    next_frame_pack: str = "",
    self_prior_pack: str = "",
    frame_global_index: int = 0,
    frame_local_index: int = 0,
    wave: int = 1,
    directives: str = "",
) -> str:
    """Assemble the shot_description_agent prompt."""
    parts = [SHOT_DESCRIPTION_SYSTEM]
    parts.append(f"\nWAVE: {wave}")
    parts.append(f"/:frame_global_index_{frame_global_index}")
    parts.append(f"/:frame_local_index_in_beat_{frame_local_index}\n")
    parts.append(f"\nFRAME CONTEXT PACK:\n{frame_context_pack}\n")
    if beat_sensitivity_pack:
        parts.append(f"\nBEAT SENSITIVITY PACK:\n{beat_sensitivity_pack}\n")
    if prev_frame_pack:
        parts.append(f"\nPREVIOUS FRAME PACK:\n{prev_frame_pack}\n")
    if next_frame_pack:
        parts.append(f"\nNEXT FRAME PACK:\n{next_frame_pack}\n")
    if self_prior_pack:
        parts.append(f"\nSELF PRIOR PACK:\n{self_prior_pack}\n")
    if directives:
        parts.append(f"\nDIRECTIVES:\n{directives}\n")
    return "\n".join(parts)


def build_blocking_prompt(
    *,
    frame_context_pack: str,
    shot_description_output: str = "",
    in_progress_frame_pack: str = "",
    prev_frame_pack: str = "",
    next_frame_pack: str = "",
    self_prior_pack: str = "",
    wave: int = 1,
    directives: str = "",
) -> str:
    """Assemble the blocking_agent prompt."""
    parts = [BLOCKING_AGENT_SYSTEM]
    parts.append(f"\nWAVE: {wave}\n")
    parts.append(f"\nFRAME CONTEXT PACK:\n{frame_context_pack}\n")
    if shot_description_output:
        parts.append(f"\nSHOT DESCRIPTION OUTPUT:\n{shot_description_output}\n")
    if in_progress_frame_pack:
        parts.append(f"\nIN-PROGRESS FRAME PACK:\n{in_progress_frame_pack}\n")
    if prev_frame_pack:
        parts.append(f"\nPREVIOUS FRAME PACK:\n{prev_frame_pack}\n")
    if next_frame_pack:
        parts.append(f"\nNEXT FRAME PACK:\n{next_frame_pack}\n")
    if self_prior_pack:
        parts.append(f"\nSELF PRIOR PACK:\n{self_prior_pack}\n")
    if directives:
        parts.append(f"\nDIRECTIVES:\n{directives}\n")
    return "\n".join(parts)
