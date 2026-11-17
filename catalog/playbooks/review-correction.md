---
skillId: storyhouse/review-correction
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
  - contract.validation.perceivable/1
  - contract.validation.structural/1
  - contract.conflict_alert/1
  - media.comic_balloon_patch/1
next: storyhouse/assembly-delivery
---

# review-correction

Inspect produced media against frozen inputs (`inputFingerprintSha256`, `outputSha256`), build 9-dimension perceivable `ReviewReceipt`s, and emit gentle actionable `contract.conflict_alert/1` and deduplicated `Correction` cards carrying exact `whereToFix` and `howToFix` guidance.

## Layer 1 · Entry Orientation

Read the exact frozen input packet, produced output SHA-256, `contract.validation.structural/1` status, OCR/ASR measurement results, and active `Correction` cards. A structurally valid artifact can still fail perceivable quality.

## Layer 2 · Task Procedure

1. As `worker`, evaluate all applicable perceivable dimensions (`contract.validation.perceivable/1`: identity/state consistency, spatial/camera continuity, post-scale top-right label `>= 14px` legibility, Whisper `S-14` ASR alignment, muted MV master sync, Comic OCR & Graphical Normalization contrast, Flipbook page-audio sync, UI contrast/zero-ghost-copy) pinned strictly to `(inputFingerprintSha256, outputSha256)`.
2. Mark unexecuted checks explicitly as `not_run` (never false-pass).
3. Emit gentle (`blocking: false`) `contract.conflict_alert/1` and deduplicated `Correction` records (`target + time_range + issue_type + subject`) with mandatory **`whereToFix`** (`primaryCardId`, `primaryCardType`, `primaryFacet`, optional `conflictingCardId`/`conflictingCardType`/`conflictingFacet`) and **`howToFix`** + **`suggestedPatches`**.
4. Choose the smallest repair axis (card patch, `State reference`, `media.comic_balloon_patch/1` overlay, prompt directing tweak, or isolated shot regeneration).

## Layer 3 · Contract & Tool Discipline

Use `D12` job-scoped tools (`review.receipt.write`, `review.correction.emit`, `media.comic_patch.apply`, `story.card.patch`). Never block immediate artifact delivery behind review or emit credit/wallet estimates.

## Layer 4 · Deep Context Handles

Fetch `context.review_artifacts`, `context.ocr_audit`, and `context.asr_alignment` via bounded handles.

## Layer 5 · Recovery, Repair & Handoff

- **Repair:** On repeated identical alert or unclear defect, report `inconclusive` / uncertainty honestly with exact observed vs expected evidence.
- **Handoff:** Return `contract.validation.perceivable/1` receipt + `Correction` patches and load `storyhouse/assembly-delivery` or the targeted authoring playbook (`continuity-revision`, `comic-composition`, `film-direction`).
