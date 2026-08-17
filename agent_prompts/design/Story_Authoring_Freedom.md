# Story Authoring by Creative Freedom

## Decision

Story Atom keeps **one pipeline, one roster, one namespace owner per fact family, one output contract, and one validator set**.

STRICT, BALANCED, and CREATIVE are not three copies of the pipeline. They are three semantic operating modes supplied through the existing Creative Freedom prompt that is appended to every agent role.

This design deliberately changes **what an agent is authorized to conclude or create**, never what it is structurally allowed to emit.

```text
same source / seed
      |
      v
same pipeline + same ownership
      |
      +-- STRICT    -> preserve / extract / infer only required gaps
      +-- BALANCED  -> complete / deepen / connect
      `-- CREATIVE  -> coauthor / invent / realize a complete story
```

## What does not change

Creative Freedom must not alter:

- agent names or wave order;
- namespaces (`cast_`, `chr_`, `arc_`, etc.);
- emit envelope (`nodes`, `edges`, `patches`, `has_more`);
- required id key (`cid`);
- patch ownership;
- fan-out mode;
- scope branch selection;
- output examples as structural truth;
- deterministic validation or compilation behavior.

The role remains the owner. Freedom only changes the semantic latitude inside that ownership.

## The story-making model

The pipeline should teach story as **causal change**, not as a quota of incidents.

The reusable loop is:

```text
want / need
    -> pressure
    -> choice
    -> consequence
    -> changed condition
    -> new pressure
```

An invention earns its place when it creates or changes one of those terms.

Useful story expansion usually performs one or more jobs:

- create or sharpen a meaningful choice;
- raise the cost of an existing choice;
- collide two legitimate wants;
- set up something that later pays off;
- pay off something the story already taught us to wait for;
- bridge a causal gap;
- make a reversal arise from previous choices;
- make success carry a cost or failure reveal a new route;
- force a character's value and behavior into contact;
- make one narrative thread materially affect another.

A new character, place, prop, faction, piece of lore, event, or subplot that changes nothing is not creative story development. It is graph inflation.

## Throughline audit

A major throughline normally contains some form of:

1. setup;
2. complication;
3. escalation;
4. turn or reversal;
5. consequence;
6. payoff, resolution, or deliberate open state.

This is a causal audit, not a six-beat template. The useful questions are:

- Did the story set up what later mattered?
- Did pressure change choices rather than merely increase spectacle?
- Did a reversal come from prior conditions?
- Did the reversal alter what became possible afterward?
- Did the story answer, transform, deny, or deliberately leave open what it asked us to care about?

## How the existing owners cooperate

### `synopsis_agent` — dramatic identity

Synopsis is the earliest story-facing owner. Under BALANCED it may complete the latent pressure/change/cost/end state. Under CREATIVE it may choose and author the strongest dramatic identity that can grow from a seed.

It still does not enumerate chronology. Its job is the governing state of the story.

### Wave 2 entities — embodiments of story pressure

`cast_agent`, `location_agent`, and `prop_agent` may invent only inside their own families.

Their creative question is not “what else could exist?” but:

> What specific person, space, or object does the story need in order for a pressure, choice, consequence, contrast, or payoff to become executable?

A cast member should change the story if removed. A recurring location should enable or constrain action or acquire changed meaning. A prop should participate in causality rather than merely decorate a theme.

### `thematic_agent` — story architecture

Thematic owns the semantic architecture available before Chrono:

- `nar_` throughlines;
- `ke_` indispensable turns;
- `cfl_` conflicts/pressures/stakes;
- `thm_` arguments and counter-showcases.

Under CREATIVE this is the principal story-architecture coauthor. It may design A/B/C lines, escalations, reversals, key turns, consequences, and thematic counterpressure using the already-declared entity graph.

It does not mint events. It tells the event owner what story must become executable.

### `chrono_agent` — canonical event causality

Chrono remains the only `chr_` / `lane_` authority.

STRICT indexes source events.

BALANCED preserves source coverage while making supported connective/implied story changes selectable rather than collapsing them into summaries.

CREATIVE must not collapse upstream authored story architecture back into literal-source transcription. `nar_`, `ke_`, `cfl_`, and `thm_` are upstream authored story truth. Chrono realizes the complete causal sequence at event grain while preserving its existing lane/grain/coordinate honesty.

Creative freedom never licenses fake evidence. If an event is authored from upstream graph development rather than directly quoted by the seed, Chrono must not invent dialogue ids or pretend a source coordinate says something it does not.

### `relation_agent`, `faction_agent`, `lore_agent` — structural pressure

These owners may invent relationships, organizations, or history only when they affect present choices, leverage, obligations, constraints, knowledge, or payoff.

Worldbuilding is subordinate to story causality.

### `dlgx_agent` — words as action

Dialogue remains governed by `DialoguePolicy` per stretch. Freedom does not bypass that policy.

When authoring is allowed, dialogue should do something: bargain, refuse, conceal, confess, test, provoke, redirect, threaten, commit, rupture, repair, or force a choice.

### `arc_agent` — personal causality

Arc does not invent plot. It interprets the canonical event sequence as a personal progression: want, avoidance, contradiction, relationship posture, pressure response, cost, adaptation, refusal, recognition, or meaningful stability.

If the canonical story does not support a transformation, Arc must not manufacture one. That is a missing upstream story-development problem, not permission to smuggle events into `arc_` prose.

### Downstream containers — realization

Scene/page/cut/beat/panel/frame/video agents realize the graph that upstream owners authored. They may invent within their own moment/container semantics but do not repair missing entity ownership by minting foreign ids.

## Difference between BALANCED and CREATIVE

BALANCED asks:

> What does this existing story already want to become, and what is missing for it to become complete?

Its invention needs a concrete justification in an existing pressure, choice, setup, payoff, causal gap, or strongly implied story need.

CREATIVE asks:

> What is the strongest coherent complete story that can grow from this seed at the selected scope?

It may choose new major pressures, principals, throughlines, reversals, and consequences, but every invention still needs a causal predecessor and a downstream consequence.

## Freedom x scope

These are orthogonal controls:

```text
Creative Freedom = how far beyond the seed may the story be authored?
Scope            = how much story can this chosen form carry, and at what density?
```

A tiny seed under CREATIVE + feature scope may grow into a complete feature-sized story. The same seed under CREATIVE + short-film scope should become a complete short, not a feature squeezed into fewer scenes.

BALANCED and CREATIVE therefore must obey scope density and pacing rather than using source length as the size of the final story.

## Failure modes

### BALANCED drift

Many individually defensible additions accumulate until the source has been quietly replaced.

Guard question:

> What existing pressure, choice, consequence, setup, payoff, or causal gap requires this addition?

### CREATIVE incoherence

The graph fills with impressive characters, mythology, reversals, tragedies, romance, factions, and set-pieces that never alter one another.

Guard questions:

> What earlier setup, want, pressure, relationship, or choice causes this?
>
> What later choice, consequence, payoff, or changed condition does this create?

If neither answer is concrete, the invention is decoration.

## Why this is prompt architecture rather than a new schema

The existing namespaces already contain every layer required to author a story:

```text
syn_                  dramatic identity
cast_/loc_/prop_      story-bearing entities
nar_/ke_/cfl_/thm_    story architecture
chr_/lane_            canonical causal events
rel_/fac_/lore_       structural pressure
arc_                   personal progression
scene/page/cut         macro realization
beat/evt/panel         local realization
frame/video            visual execution
```

The missing capability was not a missing node family. It was that the freedom tier said “you may invent” while several roles still semantically behaved as if the literal source were the complete story.

The fix is therefore to make BALANCED and CREATIVE explain **how invention becomes causal story inside existing ownership**, while leaving every emitted contract unchanged.
