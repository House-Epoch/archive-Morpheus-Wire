---
skillId: storyhouse/scene-development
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
  - story.resolved_scene/1
  - story.card_patch/1
  - story.presentation_plan/1
  - contract.conflict_alert/1
next: storyhouse/world-character
---

# scene-development

Write or revise dramatic action, dialogue, and performance direction inside a story scene while preserving continuity and strict facet ownership.

## Layer 1 · Entry Orientation

Read the current brief, target `story.resolved_scene/1`, incoming entity states, and declared output workspaces. Keep story scenes distinct from SpatialLang staged scenes.

## Layer 2 · Task Procedure

1. As `worker`, develop dramatic beats toward the scene's narrative purpose.
2. Put exact spoken words in `dialogue` facets and acting/expression/delivery intention in `performance_direction`; performance prose never silently alters selected dialogue words.
3. Link participants via Dual Link Index (`@entity` for Class Lexicon identities, `@card` for wardrobe/state/event cards).
4. Submit changes through `story.card.patch` with optimistic `expectedRevision`; never emit `engine`-owned status or fingerprint fields.

## Layer 3 · Contract & Tool Discipline

Use `D12` job-scoped tools (`story.scene.read`, `story.card.patch`, `story.presentation.patch`). Maintain Image-Over-Text discipline: keep active directing prose focused on the dramatic moment rather than static appearance dumps.

## Layer 4 · Deep Context Handles

Retrieve adjacent scene transitions or full dialogue fragments via `context.resolved_scene`, `context.adjacent_scenes`, or `context.time_points`.

## Layer 5 · Recovery, Repair & Handoff

- **Repair:** When a `contract.conflict_alert/1` or `prerequisite_notice` returns, inspect `whereToFix` and apply the narrow `howToFix` patch instead of rewriting unrelated scenes.
- **Handoff:** Return patched scene revisions and load `storyhouse/world-character` or `storyhouse/continuity-revision`.
