---
skillId: storyhouse/adaptation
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
  - story.context_packet/1
  - story.card_patch/1
  - story.advisory_notice/1
next: storyhouse/story-atom-two-step
aliases:
  - source-adoption
---

# adaptation

Inspect source documents, provisional comprehension digests, and coverage windows, then adapt useful proposals into checked authored story records without overwriting existing user edits.

## Layer 1 · Entry Orientation

Load only the current `story.context_packet/1` coverage summary, pending provisional proposals, and target scene locators. Source locators identify input position and must never be conflated with story chronology or presentation seconds.

## Layer 2 · Task Procedure

1. As `worker`, read the bounded source window and overlap margin via `story.context.read`.
2. Distinguish `provisional` comprehension proposals from `authored` cards; reading or summarizing a proposal never adopts it automatically.
3. Submit coherent groups of accepted entity/scene proposals through `story.card.patch` with explicit `expectedRevision` and `requestId`.
4. Preserve authored user overrides on re-import; route large source scripts directly to `storyhouse/story-atom-two-step`.

## Layer 3 · Contract & Tool Discipline

Use only `D12` job-scoped tools (`story.context.read`, `story.card.patch`, `story.proposal.adopt`). Respect the Dual Link Index: `@entity` resolves against `class_lexicon` (`ent_<ulid>`), while `@card` resolves against `story_private.cards`.

## Layer 4 · Deep Context Handles

Fetch deeper source passages or proposal batches using bounded continuation handles (`context.source_window`, `context.provisional_proposals`).

## Layer 5 · Recovery, Repair & Handoff

- **Repair:** On revision conflict or failed chunk, re-read current revision and resume only uncompleted source windows without repeating succeeded batches.
- **Handoff:** Return adopted card revisions, remaining provisional coverage, and load `storyhouse/story-atom-two-step` or `storyhouse/scene-development`.
