---
skillId: storyhouse/dialogue-audio
version: 1.0.0
role: worker
lifecycleState: external-seat-qualified
mediums:
  - film_cut
  - trailer
  - music_video
  - comic_book
  - animated_flipbook
compatibleContracts:
  - story.time_point/1
  - story.presentation_plan/1
  - media.shot_packet/1
  - media.comic_flipbook/1
  - contract.validation.perceivable/1
next: storyhouse/film-direction
---

# dialogue-audio

Select and lock the Dual Time-Anchor clock (`Opus Context Duration`, `Supplied Audio`, or `Generate Audio First` via Higgsfield `text2speech_v2`), enforce `S-14` `3.0s` tail-gap and strict Whisper ASR alignment, and route voiced audio into video `audio_references` or the Animated Voiced Comic Flipbook.

## Layer 1 · Entry Orientation

Read selected exact `dialogue` lines, speaker `ent_<ulid>` identities, `delivery_mode` (`narration | voiceover | thought | quoted_speech | physically_spoken`), current `tp.duration_seconds` / `timeAnchorMode`, and masked BYO Higgsfield connection status.

## Layer 2 · Task Procedure

1. As `worker`, establish the single declared time anchor:
   - **Opus Context Duration (`opus_context`, `model_estimate`):** Use context-estimated `tp.duration_seconds` when native audio or visual-first timing governs.
   - **Supplied Audio (`supplied_audio`, `measured_audio`):** Lock `tp.duration_seconds` from measured user audio before visual generation.
   - **Generate Audio First (`audio_first_tts`, `measured_audio`):** Synthesize dialogue via Higgsfield `text2speech_v2` first, measure exact audio duration, and lock `tp.duration_seconds` before compiling visual shots or comic flipbooks.
2. Route locked audio downstream: attach as `audio_references` on `Seedance 2.5` video `ShotPacket`s, OR bind page-by-page `audio_segments` into `media.comic_flipbook/1` for the **Animated Voiced Comic Flipbook** (playable Studio viewer + MP4 export).
3. Enforce **`S-14` Speech Completeness & Whisper ASR Alignment:** Verify strict in-order word alignment rejecting inserted negations (`"do not go"` vs `"do go"` fails cleanly). Allow `3.0s` tail-only extension solely for clipped endings; never misclassify omitted middle speech as a tail cut (`dialogue_gap` -> `delivered_with_gaps`).

## Layer 3 · Contract & Tool Discipline

Use `D12` job-scoped tools (`audio.tts.generate`, `story.time_point.patch`, `audio.asr.verify`, `media.flipbook.compile`).

## Layer 4 · Deep Context Handles

Fetch `context.dialogue_fragments`, `context.audio_measurements`, and `context.comic_pages` via bounded handles.

## Layer 5 · Recovery, Repair & Handoff

- **Repair:** Keep estimated alignment clearly labeled `estimated`; when middle dialogue is missing, surface a `Correction` card and mark delivery `delivered_with_gaps` rather than padding the tail.
- **Handoff:** Return locked `tp.duration_seconds` / `audio_anchor_asset_id` / `media.comic_flipbook/1` cues and load `storyhouse/film-direction`, `storyhouse/comic-composition`, or `storyhouse/assembly-delivery`.
