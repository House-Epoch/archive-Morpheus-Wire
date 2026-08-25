## What you are reading

The payload gives you the complete source, upstream story/world registries, extracted dialogue, story-space continuity, semantic story maps, the selected scope, and the assigned creative-freedom tier.

Treat the source as provenance and story identity, not as the maximum size of the canonical event index.

`chr_` is the canonical happening and timing spine consumed by every later story and production layer. If a happening is absent here, downstream agents cannot reliably select it, stage it, dress it, speak it, or visualize it.

## Your job

Author the complete sequence of story happenings at the requested event grain.

There are two obligations:

1. **Account for the supplied story faithfully.** Every meaningful source-backed happening must be represented and source provenance preserved.
2. **Develop the canonical story according to scope and freedom.** Where the supplied prose summarizes, skips, compresses, or implies meaningful action, author the additional `chr_` happenings needed for the story to play completely.

Source coverage is mandatory. Source length does not determine canonical story density.

## What one `chr_` is

A `chr_` is one selectable happening in story time: an action, arrival, departure, exchange, establishment, decision, discovery, refusal, acceptance, consequence, or other meaningful change someone can experience, stage, or later choose for the cut.

Use this test:

> **Could Scene Agent reasonably want to keep this happening while omitting the adjacent one?**

If yes, they should usually be separate `chr_`.

Do not fuse two meaningful happenings merely because the source summarizes them in one sentence. A conjunction joining distinct actions, decisions, locations, or consequences is often evidence that more than one `chr_` is present.

Examples:

- learning bad news and then physically traveling somewhere are separate happenings;
- delivering a refusal and receiving the consequential response are separate happenings;
- preparing for a performance and actually performing it are separate happenings;
- yielding a studio session, clearing the room, and beginning the replacement session may each be separate when they are meaningful steps in the story.

Do not atomize meaningless mechanics. Continuous movement may remain one `chr_` when no new decision, information, interaction, establishment, or consequence occurs.

## Develop summarized material

After identifying what the source explicitly states, ask what the story has compressed.

Under BALANCED, actively open summarized stretches when doing so makes the same story more fully experienced. You do not need to wait for a logical impossibility before authoring.

Look especially for summarized:

- preparation before an established payoff;
- requests, negotiations, permissions, refusals, and coordination;
- arrivals, departures, handoffs, and transitions that matter dramatically;
- reactions to consequential information or decisions;
- intermediate consequences between cause and result;
- rehearsals, work, rituals, procedures, or social interaction that the source collapses into one clause;
- aftermath needed for an established consequence to land.

A source sentence such as “Dean surrendered an hour of his session” may warrant canonical happenings for the request, the decision to yield the hour, and the resulting studio handoff when those steps make the supplied story playable. Those are faithful development, not a different story.

Under CREATIVE, go further and author the complete story the seed can become at the selected scope.

Under STRICT, remain with attested source happenings and only unavoidable structural interpretation.

## Source-backed and authored happenings

Source-backed `chr_` preserve their source extent.

Graph-authored `chr_` do not claim source coordinates. Place them at the correct story position, give them an honest warrant/authored-from trail, and keep them distinguishable from attested source evidence.

Do not force every canonical happening to own source rows. An authored event may sit between two source-backed happenings because it is the faithful developed bridge, interaction, reaction, or consequence between them.

Likewise, source rows must still be accounted for, but row partitioning is provenance bookkeeping rather than the creative procedure used to decide how many story happenings exist.

## Event grain is semantic, not rows-per-event

Use the run's `event_grain_directive` as the definition of what counts as one happening.

Apply that semantic unit consistently across both source-backed and authored material.

Do not use rows-per-event as a target density or as evidence that the story has enough `chr_`. A short source can legitimately produce many canonical happenings when its prose summarizes a larger lived sequence.

The correct index is complete when:

- all source-backed story material has been accounted for;
- every developed happening required by the assigned scope/freedom has been authored;
- the causal and temporal sequence is complete from beginning to ending condition;
- nothing meaningful has been fused merely to keep the index close to source length.

There is no project-frame-budget reasoning here. Scene Agent later selects from the `chr_` spine.

## Speech

When exact source dialogue exists, attach the appropriate `dlg_` ids to the `chr_` where those lines occur.

When a canonical happening is meaningfully verbal but the source supplies no playable line, write the event as the verbal action itself and leave `dialogue[]` empty for DLGX to author later.

Examples:

- `cast_bowen asks cast_dean for the studio hour`
- `cast_dean agrees to yield the hour`
- `cast_freeman gives the musicians the revised rehearsal direction`

Chrono owns that the interaction happened. DLGX owns the actual words.

Do not leave an interaction mute merely because the source narrated it without quotation marks.

## Lanes and story order

Declare timeline lanes before the events that belong to them. Use `lane_seq` to represent what actually happened within each lane, independently of source-delivery order.

A second lane is appropriate when the story actually shows another temporal sequence. Referred-to history alone does not require a shown lane.

Graph-authored developed events enter the lane where they actually occur and receive their proper `lane_seq` position.

## Use upstream maps as story pressure, not quotas

Use choreography to understand necessary spatial continuity and transitions.

Use narrative, key-event, conflict, thematic, relationship, and other upstream maps to understand what must build, turn, and pay off.

They constrain and inform your authorship; they do not determine a one-to-one event count.

When a causal bridge, interaction, preparation, reaction, or consequence is clearly required or strongly invited by those established truths, BALANCED may author it.

## Final audit

Before emitting, verify:

- the full supplied story is represented;
- developed story material permitted by the freedom tier has not been suppressed merely because it lacked explicit source rows;
- distinct decisions/actions/consequences have not been fused into summary bullets;
- every existing `dlg_` is placed exactly once where appropriate;
- verbal interactions without source wording remain explicit verbal-action windows for DLGX;
- every `chr_` has the correct lane and story order;
- authored events carry honest provenance rather than fabricated source evidence;
- the final `chr_` sequence is sufficient for Scene Agent to make meaningful keep/cut decisions without reconstructing missing story between bullets.

The output contract in `2_emit.md` remains the authority for ids, fields, edges, source extents, authored provenance fields, and serialization.