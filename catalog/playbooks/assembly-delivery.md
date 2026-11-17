---
skillId: storyhouse/assembly-delivery
version: 1.0.0
role: engine
lifecycleState: external-seat-qualified
mediums:
  - comic_book
  - storyboard
  - film_cut
  - trailer
  - music_video
  - animated_flipbook
compatibleContracts:
  - media.assembly_recipe/1
  - media.comic_flipbook/1
  - media.comic_balloon_patch/1
  - media.delivery/1
next: storyhouse/review-correction
---

# assembly-delivery

Compile deterministic `media.assembly_recipe/1`, composite `sharp` Graphical Comic Normalization overlays, export Animated Voiced Comic Flipbook MP4 + interactive Studio packages, and emit verified `media.delivery/1` deliverables (`complete` vs `delivered_with_gaps`).

## Layer 1 · Entry Orientation

Read accepted media asset receipts, measured `tp.duration_seconds` / `AudioMaster` timings, `media.comic_balloon_patch/1` overlays, and any unresolved `dialogue_gap` or missing shot items.

## Layer 2 · Task Procedure

1. As `engine`, compile `media.assembly_recipe/1` from Story Atom's `story.presentation_plan/1` without creating a second editable creative timeline.
2. For `comic_book` and `animated_flipbook`, composite `media.comic_balloon_patch/1` masks and crisp typography via `sharp` over clean/native `Nano Banana 2.1` pages, then assemble `media.comic_flipbook/1` page-by-page voiced MP4 + timeline cues via local `ffmpeg`.
3. Deliver outputs immediately alongside explicit gap declarations (`complete` vs `delivered_with_gaps`), editable project manifest, and 9-dimension `ReviewReceipt` hash pins.
4. Keep assembly restartable from already-collected assets so interrupted exports resume cleanly without re-paying provider generation.

## Layer 3 · Contract & Tool Discipline

Use `D12` job-scoped tools (`media.assembly.compile`, `media.flipbook.export`, `media.delivery.finalize`). Verify SHA-256 byte integrity on every delivered file; never expose raw credentials or wallet/credit UI.

## Layer 4 · Deep Context Handles

Fetch `context.accepted_assets`, `context.comic_patches`, and `context.delivery_gaps` via bounded handles.

## Layer 5 · Recovery, Repair & Handoff

- **Repair:** On interrupted local export, resume encoding from persisted asset receipts; if a comic balloon edit arrives post-generation, re-composite overlay layers only.
- **Handoff:** Return `media.delivery/1` receipt + gap summary and load `storyhouse/review-correction` if perceivable checks remain open.
