---
skillId: storyhouse/storyboard-composition
version: 1.0.0
role: worker
lifecycleState: external-seat-qualified
mediums:
  - storyboard
  - film_cut
compatibleContracts:
  - story.presentation_plan/1
  - media.shot_packet/1
  - media.reference_manifest/1
next: storyhouse/film-direction
---

# storyboard-composition

Select cinematic still moments via Higgsfield `Nano Banana 2.1` (`nano_banana_2_1`, `4K`) linked to exact story occurrences and shots.

## Layer 1 · Entry Orientation

Read `story.resolved_scene/1`, camera/blocking notes, cast references, and `story.presentation_plan/1`. Storyboard is a first-class declared output medium or explicit shot-guidance choice—never an unconditional prerequisite for every video or comic path.

## Layer 2 · Task Procedure

1. As `worker`, select key dramatic moments that clarify framing, eyeline, and camera transitions rather than mechanical fixed-token chunks.
2. Compile `media.shot_packet/1` (`medium: "storyboard"`, `nano_banana_2_1`, `4K`) with Smart Baseline Reuse (`Character sheet` / `Identity` for unchanged entities; `State reference` required when `hasStateChange` is true) and `style_sheet` in the LAST slot.
3. Keep caption and dialogue annotations outside raw frame art where appropriate.

## Layer 3 · Contract & Tool Discipline

Use `D12` job-scoped tools (`story.presentation.patch`, `media.shot_packet.compile`, `media.references.plan`).

## Layer 4 · Deep Context Handles

Fetch `context.resolved_scene`, `context.spatial_blocking`, and `context.reference_slots` by bounded handles.

## Layer 5 · Recovery, Repair & Handoff

- **Repair:** Restage only the affected storyboard frame on a mismatch while keeping accepted baseline references cached.
- **Handoff:** Return storyboard frame packets and load `storyhouse/film-direction` or `storyhouse/media-execution`.
