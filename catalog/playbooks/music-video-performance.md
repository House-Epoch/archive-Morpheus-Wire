---
skillId: storyhouse/music-video-performance
version: 1.0.0
role: worker
lifecycleState: external-seat-qualified
mediums:
  - music_video
compatibleContracts:
  - story.presentation_plan/1
  - media.shot_packet/1
  - media.assembly_recipe/1
next: storyhouse/media-execution
aliases:
  - music-video-direction
---

# music-video-performance

Direct visual narrative, performance, and symbolism synchronized to a measured `AudioMaster` track using muted `Seedance 2.5` video clips with explicit `vocals` `mode/facing` metadata and preserved `SourceAudio` `sound_effect` dialogue rules.

## Layer 1 · Entry Orientation

Read the measured `AudioMaster` sections/lyrics, creative brief, performer assignments, and `tp.duration_seconds` intervals locked to the master track. Never silently time-stretch the master song.

## Layer 2 · Task Procedure

1. As `worker`, map narrative, live-performance, and symbolic coverage across every section of the master track including instrumental spans (no unintended coverage holes).
2. Configure `music_video` clips in `media.shot_packet/1` and `media.assembly_recipe/1` as muted against the `AudioMaster` while declaring explicit `vocals` `mode` (`lip_sync`, `sung`, `spoken`, `silent`) and `facing` (`on_camera`, `profile`, `off_camera`).
3. Keep `SourceAudio` `sound_effect` distinct from `AudioMaster`: a `sound_effect` track must NOT mute spoken clip dialogue.

## Layer 3 · Contract & Tool Discipline

Use `D12` job-scoped tools (`story.presentation.patch`, `media.shot_packet.compile`, `media.assembly.plan`).

## Layer 4 · Deep Context Handles

Fetch `context.audio_master_sections`, `context.performer_refs`, and `context.time_points` via bounded handles.

## Layer 5 · Recovery, Repair & Handoff

- **Repair:** Align visual shot spans to the measured `AudioMaster` grid when timing drifts; verify muted clip audio policy before final assembly.
- **Handoff:** Return music-video `ShotPacket` and `AssemblyRecipe` intents and load `storyhouse/media-execution` or `storyhouse/assembly-delivery`.
