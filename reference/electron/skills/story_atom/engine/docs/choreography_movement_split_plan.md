# Choreography + Movement Split Plan

## Decision

Create a new pre-chrono `choreography_agent` for continuous physical story-space truth, and keep `movement_action_agent` alive by narrowing and strengthening it into the event-local acting/performance layer.

Do not merge both responsibilities into one giant motion agent.

Northstar:

```text
CHOREOGRAPHY  where everyone is and how story-space connects
CHRONO        what happens and where event boundaries are
MOVEMENT      how each indexed event is physically performed
FRAME         which instant/composition is shown
VIDEO         how those visual anchors move through time
```

## Why split the current movement agent

The current movement agent mixes two different jobs:

1. reconstructing macro whereabouts/travel continuity after chrono has already fixed the event index;
2. authoring the detailed physical performance of a `chr_` event.

The first responsibility arrives too late. If a conversation continues while characters walk, someone storms out into a hallway, or a character appears later in a bathroom, chrono should know that physical continuity before it decides what the events are.

Move macro continuity upstream. Keep event-local performance downstream.

## New choreography-agent job

`choreography_agent` runs before chrono and answers:

> Where is everyone through the story, and what minimum physical continuity connects each position to the next?

It should map:

- where cast / extras / crowds are through source time;
- location, sublocation, and meaningful spatial relation;
- where conversations physically begin and end;
- whether dialogue continues while walking/traveling;
- entries and exits;
- who remains co-present;
- paths connecting story positions;
- required traversals between rooms / halls / locations;
- meaningful posture or basic activity when it establishes the next physical state;
- the minimum physical bridge required when prose elides a transition.

Example:

```text
The argument begins in the kitchen while both characters move toward the hall.
Lyra breaks away, crosses the hallway, enters the bathroom, and ends at the sink.
The next exchange begins with Lyra still at the sink while the other character remains outside.
```

If the source supports sitting on the toilet, leaning on the sink, pacing, etc., record it. If the source does not support ornamental business, do not invent it.

Rule:

> Infer continuity, not drama.

## Attestation

Choreography must distinguish:

- `stated` — source explicitly describes the physical fact;
- `implied` — source assumes the transition/state without spelling it out;
- `required` — continuity cannot work unless the physical bridge occurred.

Do not fabricate source coordinates for required motion that was never written.

## Choreography is not blocking

Choreography establishes story-space truth before frames exist.

It must not drift into:

- shot size;
- camera position;
- screen direction;
- centimeter-level body coordinates;
- final frame staging.

`blocking_agent` keeps frame-level placement later.

Prefer a dedicated namespace such as `cho_`. Exact schema may evolve, but it must preserve actors, source span, from/to/place, relevant posture/activity, co-presence, attestation, and the physical transition asserted.

## Chrono consumes choreography

`chrono_agent` remains the only authority that mints `chr_` and decides event grain.

Choreography provides physical constraints/evidence so chrono can represent:

- conversations in motion;
- exits and arrivals;
- traversals;
- changing co-presence;
- storm-outs with actual destinations;
- necessary transitions where story continuity would otherwise teleport a character.

There must be no causal loop: choreography cannot depend on `chr_`.

## Evolved movement_action_agent

After the split, movement becomes the full event-local acting/action/performance layer.

Its question becomes:

> How is this indexed happening physically performed, now, by these bodies in this already-established place?

It should own particulars such as:

- body action within a `chr_`;
- acting/performance manner;
- meaningful physical reactions;
- prop/environment interaction;
- reaches, grabs, releases, impacts, recoils, stops, turns, handoffs;
- actor-to-actor physical interaction;
- gaze / face / hand micro-action only where meaning materially changes;
- simultaneous versus shared motions;
- anticipation -> execution -> aftermath;
- event-local duration/timing where useful;
- crowd/extra motion when the event requires it.

Example:

```text
CHOREOGRAPHY:
Lyra has crossed the hall, entered the bathroom, and is leaning at the sink.

CHRONO:
chr_0044 — Lyra hears the next line while alone at the sink and does not answer immediately.

MOVEMENT:
Her hands remain planted on the sink. At the line her eyes lift to the mirror before her head does; one hand loosens, she starts to turn toward the door, stops, and settles back into the sink.
```

Movement must not invent a new destination, event, macro travel path, or story beat.

## Boundary test

Use this exact ownership test:

> If the fact answers **where are they and how did they physically get here?**, it belongs to choreography.
>
> If it answers **how do they physically perform what this `chr_` says happens?**, it belongs to movement.

## Causal placement

Recommended order:

```text
wave 2
  cast / location / prop

wave 2.5a
  dialogue

wave 2.5b
  choreography_agent

wave 3
  chrono_agent consumes choreography

wave 3.5
  movement_action_agent performs indexed events
```

If choreography also benefits from upstream semantic information in a future integration, preserve acyclic ordering. This PR should remain focused on choreography/movement ownership and not bundle the thematic+narrative merge.

## Required implementation work

- add the dedicated pre-chrono choreography namespace and agent;
- define its schema, prompt, note, examples, canon ownership, and validation;
- make chrono load-bearing on choreography output;
- remove macro travel-gap reconstruction from movement_action_agent;
- strengthen movement's per-`chr_` acting/action/performance contract;
- update frame/video consumers to receive richer event-local movement downstream;
- update roster/spec/context assembly/tests/diagnostics/docs;
- prove no choreography agent depends on `chr_` and movement remains event-local.

## Success criteria

1. Choreography establishes continuous whereabouts before chrono.
2. Chrono can index conversations-in-motion, exits, arrivals, traversals, and physical bridges when event grain warrants them.
3. Movement no longer discovers global travel after chronology is fixed.
4. Movement remains a first-class full acting/performance layer inside each `chr_`.
5. Choreography does not drift into blocking.
6. Movement does not drift back into macro travel.
7. Authority remains acyclic and testable.
8. Frame and video layers receive richer performed movement without being asked to invent missing story-space continuity.
