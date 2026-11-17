---
skillId: storyhouse/continuity-revision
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
  - story.card_patch/1
  - story.prop_progression/1
  - contract.conflict_alert/1
  - media.reference_manifest/1
next: storyhouse/reference-creation
---

# continuity-revision

Apply deliberate creative revisions across story scenes, wardrobe, and entity progressions while preserving valid unrelated work and resolving garment-vs-wear conflicts cleanly.

## Layer 1 · Entry Orientation

Read the target card facet, `expectedRevision`, applicable story occurrence interval, and downstream invalidation impact (`input_fingerprint` vs `output_hash`).

## Layer 2 · Task Procedure

1. As `worker`, distinguish a baseline design change (e.g., changing a garment on `Wardrobe`) from an in-story event (`Progression` triggering a `State` interval).
2. A garment change from shirt to dress preserves generic damage intent (e.g., `hem_tear`) while invalidating incompatible wear (`sleeve_tear` on a sleeveless dress); a fresh replacement garment clears old wear.
3. Submit scoped `story.card_patch/1` updates preserving omitted fields so unrelated scenes and cached references stay valid.
4. Inspect any returned `contract.conflict_alert/1` (`blocking: false`) and follow `whereToFix` + `howToFix` + `suggestedPatches`.

## Layer 3 · Contract & Tool Discipline

Use `D12` job-scoped tools (`story.card.read`, `story.card.patch`, `story.dependencies.inspect`). Never mark `out_of_date` manually; the `engine` computes staleness from `input_fingerprint` and `output_hash`.

## Layer 4 · Deep Context Handles

Load `context.impact_graph` and `context.progression_timeline` by bounded handles when tracing cross-scene propagation.

## Layer 5 · Recovery, Repair & Handoff

- **Repair:** On stale revision conflict, re-read the latest card revision and re-apply the patch; on `wardrobe_state_wear_conflict`, apply `suggestedPatches` to the exact `primaryCardId` and `primaryFacet` named in `whereToFix`.
- **Handoff:** Return patched revisions plus invalidated recipe list and load `storyhouse/reference-creation`.
