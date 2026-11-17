---
skillId: storyhouse/reference-creation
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
  - media.reference_manifest/1
  - contract.conflict_alert/1
  - story.prop_state_facet/1
next: storyhouse/spatial-staging
aliases:
  - reference-direction
---

# reference-creation

Prepare role-specific visual references using Higgsfield `Nano Banana 2.1` (`nano_banana_2_1`, `4K`), Smart Baseline Reuse, EXIF-1 normalized canvases, and deterministic 5-group slot ordering.

## Layer 1 · Entry Orientation

Read entity identity, wardrobe, active progression/state, location cards, approved Style Sheet status, and clean original assets. Clean originals are immutable and never overwritten by derivative text stapling.

## Layer 2 · Task Procedure

1. **Image-Over-Text & Single-Compilation Prose:** Compile baseline style and physical appearance prose once into the `Style Sheet` and `Character sheet` / `Identity`. Once approved, style and baseline look travel solely via reference images—never repeat appearance/style dumps in shot prose.
2. **Smart Baseline Reuse:**
   - Unchanged entities reuse their approved `Character sheet` (or `Identity` for props) directly without generating redundant `State` references.
   - Entities with active `Progression` or `Wardrobe` changes (`hasStateChange: true`) **require** a `State reference`; fallback to the clean `Character sheet` is hard-blocked.
3. **Higgsfield Pin & Derivative Preparation:** Request all reference images exclusively via Higgsfield `nano_banana_2_1` (`4K`). Normalize canvas orientation to `EXIF-1` before applying top-right subject labels (`>= 14px` legible post-scale) and center yellow `STYLE REFERENCE ONLY` exclusion banners.
4. **Deterministic 5-Group Slot Order:** Order `orderedSlots` strictly as: (1) `location_references`, (2) `entity_state_prop_references`, (3) `previous_output`, (4) `blocking_still_or_previs`, (5) `style_sheet` **always LAST** (`ImageN`).

## Layer 3 · Contract & Tool Discipline

Use `D12` job-scoped tools (`media.references.plan`, `media.manifest.save`, `media.derivatives.inspect`). Engine owns `inputs`, `prompt`, `tag`, and `orderedSlots` compilation.

## Layer 4 · Deep Context Handles

Fetch `context.clean_originals`, `context.wardrobe_state_pair`, and `context.style_sheet` via bounded handles.

## Layer 5 · Recovery, Repair & Handoff

- **Repair:** If `missing_state_reference` or `wardrobe_state_wear_conflict` occurs, generate or patch the specific `State reference` / `Wardrobe` card named in `whereToFix` using `howToFix` without regenerating valid baseline sheets.
- **Handoff:** Return `media.reference_manifest/1` digest and load `storyhouse/spatial-staging` or `storyhouse/comic-composition`.
