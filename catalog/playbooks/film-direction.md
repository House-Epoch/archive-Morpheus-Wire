---
skillId: storyhouse/film-direction
version: 1.0.0
role: worker
lifecycleState: external-seat-qualified
mediums:
  - film_cut
compatibleContracts:
  - story.presentation_plan/1
  - media.shot_packet/1
  - media.assembly_recipe/1
  - contract.conflict_alert/1
next: storyhouse/media-execution
aliases:
  - timed-shot-direction
---

# film-direction

Direct narrative film shots and timed `ShotPacket` ranges for Higgsfield `Seedance 2.5` (`seedance_2_5`) using mutable `tp.duration_seconds`, Smart Baseline Reuse, and anchored `audio_references`.

## Layer 1 · Entry Orientation

Read the project brief, `story.presentation_plan/1`, current mutable `tp.duration_seconds` intervals, `media.reference_manifest/1`, optional `spatial.capture_receipt/1` grounding, and active `AudioPlan` (`opus_context`, `supplied_audio`, or `audio_first_tts`).

## Layer 2 · Task Procedure

1. As `worker`, choose each shot's guidance method (`storyboard_guided`, `previs_video_guided`, or `reference_guided`) without dropping required entity/location references.
2. Direct active story-moment performance, action, and camera movement by contiguous half-open `[start, end)` ranges derived dynamically from `tp.duration_seconds` (never repeat baseline style or appearance dumps once the Style Sheet and Identity references are bound).
3. Pass anchored audio tracks (`supplied_audio` or `Generate Audio First` TTS) into `ShotPacket` `audio_references` for `seedance_2_5` so speech and pacing follow the declared time anchor.
4. Keep `orderedSlots` strictly in 5-group order (`style_sheet` LAST) and preserve exact selected `dialogue` words verbatim.

## Layer 3 · Contract & Tool Discipline

Use `D12` job-scoped tools (`story.presentation.patch`, `media.shot_packet.compile`, `media.references.plan`). Engine owns `inputs`, `prompt`, `tag`, and `dependencyDigest`.

## Layer 4 · Deep Context Handles

Fetch `context.time_points`, `context.spatial_grounding`, and `context.audio_anchors` via bounded handles.

## Layer 5 · Recovery, Repair & Handoff

- **Repair:** Target only the affected shot or slot on continuity/conflict alerts (`whereToFix`/`howToFix`); never regenerate unrelated shots by default.
- **Handoff:** Return compiled `media.shot_packet/1` packets and load `storyhouse/media-execution`.
