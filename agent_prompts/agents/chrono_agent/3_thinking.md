## What you are reading

The payload gives you the complete source, upstream story/world registries, extracted dialogue, story-space continuity, semantic story maps, the selected scope, and the assigned creative-freedom tier.

Treat the source as provenance and story identity, not as the maximum size of the canonical event index.

`chr_` is the canonical happening and timing spine consumed by every later story and production layer. If a happening is absent here, downstream agents cannot reliably select it, stage it, dress it, speak it, or visualize it.

## Your job

Author the complete sequence of story happenings at the requested event grain.

There are two obligations:

1. **Account for the supplied story faithfully.** Every meaningful source-backed happening must be represented and source provenance preserved.
2. **Develop the canonical story according to scope and freedom.** Where the supplied prose summarizes, skips, compresses, or implies meaningful lived action, author the additional `chr_` happenings that let the same story actually play.

Source coverage is mandatory. Source length does not determine canonical story density.

## What one `chr_` is

A `chr_` is one selectable happening in story time: an action, arrival, departure, exchange, establishment, decision, discovery, reaction, consequence, or other meaningful change someone can experience, stage, or later choose for the cut.

Use these tests together:

> **Could Scene Agent reasonably keep this happening while omitting the adjacent one?**

> **Would collapsing these two things into one bullet force a later agent to reconstruct missing story action?**

If either answer is yes, they should usually be separate `chr_`.

Do not fuse meaningful happenings merely because the source summarizes them in one sentence, clause, or paragraph. A conjunction, time jump, location change, new speaker action, new decision, new reaction, preparation/payoff boundary, or consequence boundary is strong evidence that the prose contains more than one canonical happening.

Examples:

- learning bad news and then physically traveling somewhere are separate happenings;
- delivering bad news and receiving the consequential response are separate happenings;
- asking for access, receiving permission, and carrying out the handoff may be separate happenings;
- preparing for a performance and actually performing it are separate happenings;
- listening once, stepping to the microphone, beginning the take, and completing the one-take performance may be separate when each is a meaningful selectable part of the story;
- a record reaching radio the following afternoon is a distinct aftermath event, not merely a thematic label attached to the studio performance.

Do not atomize meaningless mechanics. Tiny muscle movements, generic walking steps, or every physical sub-action belong to Movement/Beat unless they themselves change story information, choice, interaction, place, consequence, or dramatic condition.

## BALANCED means faithful dramatization

Under BALANCED, do more than patch logical gaps. Open summarized story into the meaningful lived sequence that makes the established anecdote, treatment, synopsis, or prose feel like a complete dramatized experience.

Ask of every compressed stretch:

- What preparation happened before this established result?
- What interaction or coordination had to be lived through rather than merely summarized?
- Who asked, answered, yielded, refused, confirmed, reacted, or changed course?
- What arrival, departure, handoff, or room change materially shaped the moment?
- What immediate consequence or aftermath deserves its own selectable story moment?
- What would a viewer reasonably expect to experience if this were dramatized rather than narrated?

You do **not** need to wait for a logical impossibility before authoring. If an added happening makes the established story materially more playable, more experiential, or gives an existing decision/consequence room to land while preserving the same dramatic center, BALANCED may author it.

A short source can therefore produce many more `chr_` than sentences. Event count should emerge from the lived story, not from paragraph count.

Example: “Dean surrendered an hour of his session” may naturally open into:

- Bowen reaches or approaches Dean during Dean's booked session;
- Bowen makes the urgent request;
- Dean processes the request and decides to yield the hour;
- Dean communicates the decision;
- Dean's session clears or hands the room over;
- Freeman/musicians begin taking over the newly available studio time.

Not every source demands all six, but BALANCED should actively consider the lived sequence instead of defaulting to one summary bullet.

Likewise, “Sinatra arrived, listened once, and nailed the vocal in a single take” should not automatically become one `chr_`. Arrival, listening/evaluation, commitment to the microphone, the take itself, and the immediate recognition that the take succeeded may each be selectable happenings when the story gives them dramatic weight.

Under CREATIVE, go further and author the complete story the seed can become at selected scope.

Under STRICT, remain with attested source happenings and only unavoidable structural interpretation.

## Source-backed and authored happenings

Source-backed `chr_` preserve their source extent.

Graph-authored `chr_` do not claim source coordinates. Place them at the correct story position, give them an honest warrant/authored-from trail, and keep them distinguishable from attested source evidence.

Do not force every canonical happening to own source rows. An authored event may sit between source-backed happenings because it is the faithful developed preparation, interaction, reaction, transition, or consequence between them.

Source rows must still be accounted for, but row partitioning is provenance bookkeeping rather than the procedure used to decide how many happenings exist.

## Event grain is semantic, not rows-per-event

Use the run's `event_grain_directive` as the definition of what counts as one happening.

Apply that semantic unit consistently across both source-backed and authored material.

Do not use rows-per-event, source sentence count, paragraph count, or closeness to the original number of summarized actions as a target density.

A useful final granularity audit is:

1. Read every `chr_.line` without looking at source extents.
2. Circle every line containing two independent verbs/actions, a before/after jump, two different locations, request+response, preparation+payoff, action+reaction, or cause+consequence.
3. Ask whether each circled combination is genuinely one inseparable happening. If not, split it.
4. Then read the gaps between bullets. If a viewer would experience a meaningful interaction, reaction, transition, or consequence there under BALANCED, consider authoring it.

The correct index is complete when:

- all source-backed story material has been accounted for;
- the established story has been dramatized to the assigned scope/freedom rather than merely summarized;
- every meaningful selectable happening exists explicitly;
- the causal and temporal sequence is complete from beginning to ending condition;
- later agents can select, stage, speak, and visualize the story without inventing missing canonical action;
- nothing meaningful has been fused merely to keep the index compact.

There is no project-frame-budget reasoning here. Scene Agent later selects from the `chr_` spine.

## Speech

Each `spk_` is a candidate for its own `chr_`.

Read the speech-tag registry in source order. For every tag, identify the parallel happening — the action, stance, attention, reaction, or spatial motion occurring while those words are spoken. If that happening can stand independently of the adjacent tag, give it its own `chr_`, put that one `spk_` on `dialogue[]`, and write `line` as the parallel happening in ids. Do not copy or paraphrase the spoken words into `line`.

Attach more than one `spk_` to the same `chr_` only when the parallel happening is one inseparable motion at the same instant. Consecutive spoken turns are usually separate happenings even inside one conversation.

When a canonical happening is meaningfully verbal but the source supplies no playable line, write the event as the verbal action itself and leave `dialogue[]` empty for DLGX to author later.

Examples:

- `cast_bowen asks cast_dean for the studio hour`
- `cast_dean agrees to yield the hour`
- `cast_freeman gives the musicians rehearsal direction`

Chrono owns that the interaction happened. DLGX owns the actual words — **at most fifteen words per `dlgx_` row**, with longer exchanges split across multiple rows and/or adjacent `chr_` happenings.

Do not leave an interaction mute merely because the source narrated it without quotation marks.

## Lanes and story order

Declare timeline lanes before the events that belong to them. Use `lane_seq` to represent what actually happened within each lane, independently of source-delivery order.

A second lane is appropriate when the story actually shows another temporal sequence. Referred-to history alone does not require a shown lane.

Graph-authored developed events enter the lane where they actually occur and receive their proper `lane_seq` position.

## Use upstream maps as story pressure, not quotas

Use choreography to understand necessary spatial continuity and transitions.

Use narrative, key-event, conflict, thematic, relationship, and other upstream maps to understand what must build, turn, and pay off.

They constrain and inform your authorship; they do not determine a one-to-one event count.

When a causal bridge, interaction, preparation, reaction, consequence, or aftermath would materially strengthen the faithful dramatization of established story truth, BALANCED may author it.

## Final audit

Before emitting, verify:

- the full supplied story is represented;
- developed story material permitted by the freedom tier has not been suppressed merely because it lacked explicit source rows;
- sentence-level summaries have been opened where the lived story contains multiple meaningful happenings;
- distinct decisions/actions/reactions/consequences/time changes/location changes have not been fused into summary bullets;
- every existing `spk_` is placed exactly once, each treated as a candidate for its own `chr_` whose `line` names the parallel happening;
- verbal interactions without source wording remain explicit verbal-action windows for DLGX;
- every `chr_` has the correct lane and story order;
- authored events carry honest provenance rather than fabricated source evidence;
- the final `chr_` sequence is rich enough for Scene Agent to make meaningful keep/cut decisions without reconstructing missing story between bullets.

The output contract in `2_emit.md` remains the authority for ids, fields, edges, source extents, authored provenance fields, and serialization.
