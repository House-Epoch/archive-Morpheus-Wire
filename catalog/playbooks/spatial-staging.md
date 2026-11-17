---
skillId: storyhouse/spatial-staging
version: 1.0.0
role: worker
lifecycleState: external-seat-qualified
mediums:
  - comic_book
  - storyboard
  - film_cut
  - trailer
  - music_video
  - animated_flipbook
compatibleContracts:
  - spatial.world_bundle/2
  - spatial.scene_request/1
  - spatial.check_report/1
  - spatial.capture_request/1
  - spatial.capture_receipt/1
next: storyhouse/film-direction
---

# spatial-staging

Author host-neutral `@spatiallang/engine` world bundles, camera/blocking staging, deterministic `sample(handle, at)` checks, and multi-pass spatial captures without exposing engine internals or banned terms.

## Layer 1 · Entry Orientation

Read `story.resolved_scene/1`, active `spatial.world_bundle/2` revision, mutable `tp.duration_seconds` intervals, and `spatial.engine_capabilities/1`. Distinguish story scenes from SpatialLang staged scenes.

## Layer 2 · Task Procedure

1. As `worker`, structure SpatialLang JSX in canonical order: places, connections, dressing, stand-ins, movement, and cameras, with explicit units and coordinate axes.
2. Bind `spatial.scene_request/1` to current mutable `tp.duration_seconds` `<Beat>` intervals so pure `sample(handle, at)` remains order-independent across forward, reverse, and random seeks.
3. Request 3-stage `spatial.check_report/1` (`static`, `sampled_state`, `rendered` visual capture stage + Zero Dead Frames 100–250ms active-motion audit). Low-FPS runs must mark jump checks `not_run` rather than false pass.
4. Request `spatial.capture_request/1` passes (`clean_color`, `callout_color`, `depth`, `normal`, `object_id`, `camera_pose`, `tag_legend`) only within explicit run authorization.

## Layer 3 · Contract & Tool Discipline

Use `D12` job-scoped tools (`spatial.bundle.stage`, `spatial.scene.check`, `spatial.capture.request`). Never import DB credentials, provider keys, or banned tokens into SpatialLang definitions.

## Layer 4 · Deep Context Handles

Fetch `context.world_bundle`, `context.spatial_diagnostics`, and `context.beat_intervals` via bounded handles.

## Layer 5 · Recovery, Repair & Handoff

- **Repair:** If staged bundle validation fails, the `engine` preserves the prior active `WorldBundleV2` pointer; isolate engine sample defects rather than masking them with scene hacks.
- **Handoff:** Return `spatial.capture_receipt/1` + `spatial.check_report/1` coverage and load `storyhouse/film-direction` or `storyhouse/storyboard-composition`.
