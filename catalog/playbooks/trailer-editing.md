---
skillId: storyhouse/trailer-editing
version: 1.0.0
role: worker
lifecycleState: external-seat-qualified
mediums:
  - trailer
compatibleContracts:
  - story.presentation_plan/1
  - media.shot_packet/1
  - media.assembly_recipe/1
next: storyhouse/media-execution
aliases:
  - trailer-direction
---

# trailer-editing

Curate and direct an independent `medium: "trailer"` arrangement (`90–120s` default or `30s` teaser) with complete dramatic beats, spoiler discipline, and closed-mouth voiceover spans for Higgsfield `Seedance 2.5`.

## Layer 1 · Entry Orientation

Read audience/spoiler intent, target trailer duration (`30s` teaser or `90–120s` default), story occurrence map, and accepted visual/audio assets. Trailer shots carry their own `medium: "trailer"` `Shot` records and never require a completed full film.

## Layer 2 · Task Procedure

1. As `worker`, structure hook, setup, turn, escalation, and button beats across complete dramatic moments rather than truncating spoken lines mid-utterance.
2. Mark non-on-screen narration and voiceover spans explicitly as closed-mouth VO (`closed_mouth` / `voiceover`) when pairing narration over action shots.
3. Reuse approved character/prop/style references (`Smart Baseline Reuse`) and compile trailer `media.shot_packet/1` + `media.assembly_recipe/1` targeting `seedance_2_5` (`audio_references` attached when audio-anchored).

## Layer 3 · Contract & Tool Discipline

Use `D12` job-scoped tools (`story.presentation.patch`, `media.shot_packet.compile`, `media.assembly.plan`).

## Layer 4 · Deep Context Handles

Fetch `context.story_occurrences`, `context.accepted_assets`, and `context.audio_anchors` via bounded handles.

## Layer 5 · Recovery, Repair & Handoff

- **Repair:** If pacing exceeds the teaser/trailer target window, adjust beat selection in `story.presentation_plan/1` or `workspace_tp_overrides` rather than cutting a spoken sentence midway.
- **Handoff:** Return trailer presentation plan + shot packets and load `storyhouse/media-execution` or `storyhouse/assembly-delivery`.
