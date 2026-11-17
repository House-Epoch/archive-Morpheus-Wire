---
skillId: storyhouse/story-atom-two-step
version: 1.0.0
role: orchestrator
lifecycleState: external-seat-qualified
mediums:
  - comic_book
  - storyboard
  - film_cut
  - trailer
  - music_video
  - animated_flipbook
compatibleContracts:
  - story.class_lexicon/1
  - story.time_graph_batch/1
  - story.time_point/1
  - story.advisory_notice/1
next: storyhouse/world-character
---

# story-atom-two-step

Execute Story Atom's locked two-step comprehension architecture over deterministic 25-token TimePoint slices under `< $6.00` per 2,000 TimePoints with Dual Time Anchors (`Opus Context Duration` vs `Audio-Anchored Duration`).

## Layer 1 · Entry Orientation

Read project ID, marked source revision (25-token TimePoint slices), user's BYO LLM connection status, and selected time-anchor mode (`opus_context`, `supplied_audio`, or `generate_audio_first`).

## Layer 2 · Task Procedure

1. **Step 1 (`orchestrator` -> `worker` on `Opus 5.5 medium`):** Read cached `[System + Contract + Marked Source (25-token TimePoint slices)]` (`Cache BP 1`) to produce the frozen whole-source **Class Lexicon** (`story.class_lexicon/1`: `entity_class`, `scoped_aliases`, unchanging `base_appearance`, distinct personas, and `known_facts` carrying independent `uncertainty` and reveal `temporal_scope`). Freeze Step 1 prefix digest.
2. **Step 2 (`orchestrator` -> parallel `worker` fan-out on `Opus 5.5 low`, `50`-TP Sparse Pool + read-only `2..3`-TP neighbor margins):** Read immutable cached `[System + Contract + Marked Source + Frozen Lexicon]` (`Cache BP 2`) emitting Sparse Short-Key & Carry-Forward JSON expanded in-engine into `story.time_graph_batch/1` and `story.time_point/1` records (`max_tokens >= 16000`).
3. **Mid-Fanout Frozen-Prefix Invariant:** Step 2 workers never mutate the frozen Class Lexicon; unlisted participants emit `null` plus a `new_entity_request` notice (`origin: "model"`).
4. **Dual Time Anchors & Fluid `duration_seconds`:** Each `tp` declares fluid mutable `duration_seconds > 0` via **Opus Context Duration** (`duration_source: "model_estimate"`, `timeAnchorMode: "opus_context"`, `timing_group_ref`) OR locks to **Audio-Anchored Duration** (`duration_source: "measured_audio"`, `timeAnchorMode: "supplied_audio" | "audio_first_tts"`) before visual generation begins. Track `sequence_boundary`, `utterance_boundary`, and `speaker_turn_boundary` separately across batch seams without repeating words.

## Layer 3 · Contract & Tool Discipline

Use `D12` job-scoped tools (`story.comprehension.step1_lexicon`, `story.comprehension.step2_pool`, `story.time_point.patch`, `story.advisory.list`). Preserve strict separation between `origin: "checker"` deterministic advisory notices (`blocking: false`) and `origin: "model"` requests.

## Layer 4 · Deep Context Handles

Fetch `context.tp_pool_window` (`50` core TPs + neighbor margins) and `context.class_lexicon` using explicit pool cursors.

## Layer 5 · Recovery, Repair & Handoff

- **Repair:** On `stop_reason === "max_tokens"`, the `orchestrator` triggers deterministic binary bisection on the `50`-TP pool reading the warm combined cache (`Cache BP 2`) without invalidating completed sibling pools.
- **Handoff:** Return frozen `class_lexicon` digest, completed TimePoint coverage, nonblocking advisory notices, and load `storyhouse/world-character` or `storyhouse/dialogue-audio`.
