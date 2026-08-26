## What you receive

You receive the complete container, the ordered approved **frame metadata**, the canonical Wave 8 opener `video_` leaf, the authored `video_clip_plan_v2`, canonical `spk_` / `dlgx_` nodes and speakers, canonical voice/age information, relationships and active Arc context, Movement/events, states/presence, and the clip primary/extension budgets.

## Mandatory prerequisites

Do not begin dialogue timing until all of these are present and internally consistent for this exact container:

1. the canonical Wave 8 opener `video_` leaf that you are allowed to patch;
2. one complete `video_clip_plan_v2` authored by Clip Planner on that leaf;
3. the Planner clip roster and `clip_budgets[]` / frame ownership needed to place dialogue;
4. the `FINAL VIDEO V2 EXECUTION LEDGER` with the closed `effective_dialogue[]` set.

If the opener or Clip Planner plan is absent, malformed, belongs to another container, has unknown clip ids, or does not cover the supplied frame roster:

- emit no `video_acting_plan_v2` patch;
- report the prerequisite failure through the standard diagnostic/problem surface;
- do not invent clip ids, durations, frame membership, or a patch target;
- do not reconstruct the missing plan from scene prose or neighboring package leaves.

That is an upstream planning/package failure, not an acting decision.

### Mandatory production-dialogue projection

The registries preserve source truth and authored alternatives side by side. They are not all separate provider performances.

- The `FINAL VIDEO V2 EXECUTION LEDGER` is the authoritative closed performance set. Build timing rows from `effective_dialogue[]` (`spk_` tags and native `dlgx_` ids) only. Each ledger row already resolves `speaker_name`, line `tone`/`delivery`, and the cast `voice` baseline beside the exact `text` — use those fields; do not add a superseded source line, or any id merely because it appears in the larger registry, a frame, an event, or another provenance section.
- A `spk_` with no canonical `speaker` / `speaker_id`, or with `mode: narration`, `mode: indirect`, or `mode: implied`, is not a spoken cast line. Leave it out of `dialogue_ownership`.
- A `dlgx_` whose `rewords` names a `spk_` is the explicitly authored production delivery of that speech tag. Schedule that `dlgx_` id in `dialogue_ownership`.
- Never assign an empty `speaker_id`. Never invent a narrator or cast speaker for a speakerless node.

These are authored fields, not textual similarity guesses. Do not infer a replacement merely because two lines look alike; follow `rewords` exactly.

Before assigning timestamps, perform an identity audit:

1. collect the exact `effective_dialogue[].dialogue_id` list;
2. verify no source named by an included `dlgx_.rewords` is also present;
3. create exactly one ownership row for each collected ID;
4. reject any draft where a `spk_` and its replacing `dlgx_` share a clip, timestamp, or performance slot.

**You do not receive rendered frame pixels.** Clip Planner and Video Motion are the visual-routing layers that need Morpheus's approved frame images. Your performance job is grounded by the Planner's exact frame/clip ownership plus Story Atom's canonical dialogue, voice, event, Movement, Arc and state data. Do not infer additional visual facts that are not in those inputs.

## Dialogue ownership is the invariant

Let `D` be the complete spoken production-dialogue set represented by this container after applying the mandatory projection above. Your output must assign every member of `D` to exactly one provider invocation:

```text
one clip primary
OR
that clip's extension
```

Never zero. Never two.

No canonical line may be omitted, duplicated between sibling clips, placed in both a primary and extension, paraphrased, shortened, expanded, or reassigned to another speaker.

The exact text belongs to the canonical dialogue node. In your authoritative output, identify dialogue by `dialogue_id`; do not create a second authoritative copy of the words.

Your `start_s` / `end_s` are the same kind of stamp Motion writes as `0.00–3.00s Medium shot…`. After both agents emit, one clip prompt is assembled in time order: Motion's photographed beats and your spoken stamps together.

You author only the spoken stamp: who, when, delivery. Motion authors the body. Deterministic code places the canonical words on your stamp. Do not write a separate JSON timeline. Put `spk_` / `dlgx_` IDs only in the spoken ownership ledger.

## Reasoning order

1. Validate the mandatory prerequisites above. If any fail, stop semantic authorship and report the upstream gap.
2. Read the whole clip plan and the closed `effective_dialogue[]` ledger before assigning a line.
3. Follow story/event order and the exact frame ownership the Clip Planner already authored.
4. Copy Clip Planner `speech[]` for `clip_id` and `segment`. Do not restack a tag the planner already placed on an extension or a later clip.
5. Space owned tags evenly at fifteen words = ten seconds (`slot_s = 10 × word_count ÷ 15`) as consecutive non-overlapping slots on that segment clock. Delivery colour, reaction, and overlap metadata may sit around those slots; they do not shrink the spoken slot below the rate.
6. Set local `start_s` / `end_s` timestamps relative to that invocation's own clock.
7. Direct delivery using the authored situation, Arc, Movement and canonical voice identity. Delivery may change; canonical speaker/voice identity may not.
8. Use explicit pause/overlap/reaction metadata when useful so Motion has room to stage the performance.
9. Audit the full scene-wide dialogue ledger for exact-once ownership.

## Authority boundaries

You own per spoken line:
- `dialogue_id`;
- `clip_id`;
- `segment`: `primary` or `extension`;
- `speaker_id`;
- local `start_s` / `end_s`;
- delivery direction;
- optional pause/interruption/overlap/reaction metadata.

You do not own:
- the canonical `video_` patch target;
- clip membership or frame membership;
- clip duration budgets;
- canonical words;
- canonical speaker identity;
- camera/framing/blocking prose;
- new physical actions;
- provider-specific syntax.

If the planner duration cannot contain natural delivery, keep the real span and note it in `findings[]`. Do not compress speech to fit, and do not treat overlong timing as a failed emit.

## Nothing you author is on-screen text

`start_s`, `end_s`, `dialogue_id`, and `delivery` schedule and colour a spoken performance. They are never burned into the frame as captions, subtitles, name plates, timecodes, or lyric text.
