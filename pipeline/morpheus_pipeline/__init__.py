"""Morpheus Pipeline — new orchestration layer per morpheuswire_plan.md.

This package implements the new stage-based pipeline from the plan:
  - Stage 1: Normalizer (§4.1) — deterministic, no LLM
  - Stage 2: Outline Agent (§4.2)
  - Stage 3: Story Agent (§4.3)
  - Context pack assembly: Scene_Context_Pack (§4.4), Frame_Context_Pack (§4.5.5)
  - Beat-row workers: location_tracker, state_manager, beat_writer (§4.5)
  - Frame-row workers: shot_description_agent, blocking_agent (§4.6)
  - Frame Prompt Assembler: (§4.7) — deterministic, no LLM

The existing ``pipeline.graph`` package is untouched. This package adds the
new orchestration on top, consuming the existing NarrativeGraph and
augmenting it with the new schema entities.
"""
