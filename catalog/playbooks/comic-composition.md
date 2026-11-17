---
skillId: storyhouse/comic-composition
version: 1.0.0
role: worker
lifecycleState: external-seat-qualified
mediums:
  - comic_book
  - animated_flipbook
compatibleContracts:
  - story.presentation_plan/1
  - media.shot_packet/1
  - media.comic_balloon_patch/1
  - media.comic_flipbook/1
next: storyhouse/dialogue-audio
---

# comic-composition

Compose `2:3` native lettered comic pages via Higgsfield `Nano Banana 2.1` (`nano_banana_2_1`) with panels, speech balloons, captions, and SFX, paired with the non-destructive Graphical Normalization & Correction Layer (`media.comic_balloon_patch/1`).

## Layer 1 · Entry Orientation

Read the scene's `story.presentation_plan/1`, selected exact `dialogue` words, speaker identities, `media.reference_manifest/1`, and page intent. A comic book does not require a prior storyboard or video pass.

## Layer 2 · Task Procedure

1. As `worker`, structure `2:3` comic pages in `story.presentation_plan/1` with reading order, expressive beat selection, speaker assignments, and active story-moment directing prose (Image-Over-Text; no baseline style/appearance dumps).
2. Compile `media.shot_packet/1` targeting `nano_banana_2_1` (`4K`, `2:3`) so `Nano Banana 2.1` generates native comic pages complete with panels, speech balloons, captions, and SFX containing the page's exact dialogue.
3. Enforce deterministic 5-group slot order with `style_sheet` always LAST (`ImageN`).
4. When OCR/vision inspection detects missing, garbled, wrong-font, or low-contrast dialogue—or when dialogue is edited later in Studio—emit `media.comic_balloon_patch/1` (`graphical_override`, `balloon_bbox`, `clean_infill`, crisp `font_spec`, `contrast_ok`) so the `engine` composites SVG/CSS balloon infill + replacement typography via `sharp` directly over the generated artwork **without regenerating the illustration**.

## Layer 3 · Contract & Tool Discipline

Use `D12` job-scoped tools (`story.presentation.patch`, `media.shot_packet.compile`, `media.comic_patch.apply`). Verbatim dialogue words must survive unchanged unless explicitly authored via `story.card.patch`.

## Layer 4 · Deep Context Handles

Fetch `context.comic_page_ocr`, `context.dialogue_lines`, and `context.reference_slots` via bounded handles.

## Layer 5 · Recovery, Repair & Handoff

- **Repair:** Never pay to regenerate artwork solely for lettering, font, contrast, or dialogue text edits; iterate `inspect -> patch -> re-composite` through `media.comic_balloon_patch/1`.
- **Handoff:** Return normalized comic page packets/patches and load `storyhouse/dialogue-audio` (for Animated Voiced Comic Flipbook) or `storyhouse/assembly-delivery`.
