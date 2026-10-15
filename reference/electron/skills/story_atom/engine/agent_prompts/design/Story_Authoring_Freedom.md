# Story Authoring by Creative Freedom

## Decision

Story Atom keeps **one pipeline, one roster, one namespace owner per fact family, one output contract, and one validator set**.

STRICT, BALANCED, and CREATIVE are not three copies of the pipeline. They are three semantic operating modes supplied through the existing Creative Freedom prompt that is appended to every agent role.

This design deliberately changes **what an agent is authorized and expected to conclude or create**, never what it is structurally allowed to emit.

```text
same source / seed
      |
      v
same pipeline + same ownership
      |
      +-- STRICT    -> preserve / extract / infer only required gaps
      +-- BALANCED  -> faithfully expand / deepen / dramatize / connect
      `-- CREATIVE  -> freely coauthor / invent / realize a complete story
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
- dramatize something the source only summarizes;
- set up something that later pays off;
- pay off something the story already taught us to wait for;
- bridge a causal or emotional gap;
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

## BALANCED is faithful expansion, not cautious completion

BALANCED has two equal obligations:

1. **preserve the source's dramatic identity**;
2. **open that identity out far enough to be fully experienced at the selected scope**.

The source remains the center of gravity, but its literal page count and level of detail are not a ceiling. A treatment may need scenes. A synopsis may need complications and consequences. A novelized summary may need dramatized exchanges and intermediate decisions. A short source selected for feature scope may need substantial original material while still remaining recognizably the same story.

BALANCED may therefore author a lot. It may add:

- supporting principals;
- relationship development;
- preparation and aftermath;
- new canonical events;
- complications and reversals that grow from existing pressures;
- B/C material rooted in existing people, obligations, values, or conflicts;
- additional spaces and props needed to make those developments playable;
- setups and payoffs;
- emotional and causal bridges the source skipped;
- intermediate arc phases that make a compressed change believable.

The test is not *how much was invented?* It is:

> **Did the invention make the source's own story more deeply experienced, or did it replace the source's dramatic center with a new one?**

BALANCED should be **generous with depth and conservative with identity**.

### What BALANCED preserves

Where the source supplies them clearly, BALANCED ordinarily preserves:

- the central premise;
- the primary dramatic question;
- the protagonist / central point of identification;
- hard world facts;
- established core character nature and important relationships;
- major source-stated turns/outcomes;
- the emotional truth of a supplied ending;
- the promises the source clearly teaches us to care about.

It may expand around and between those anchors extensively.

Where the source is unfinished or has not supplied an anchor, BALANCED may author the missing answer. It should choose the answer that feels like the most faithful completion of what is already there, rather than the most novel departure.

### How BALANCED digs deeper

For an important source element, ask:

- What does this mean personally to somebody?
- What pressure does it create?
- What choice follows from that pressure?
- What consequence has not been dramatized yet?
- What does the character want but avoid admitting?
- What does another person misunderstand or want differently?
- What relationship changes because of this?
- What setup/payoff can make this matter twice?
- What quiet preparation, recovery, hesitation, aftermath, humor, intimacy, or failure would make the turn feel earned?

This is the difference between **faithful expansion** and mere gap filling.

### Secondary lines under BALANCED

BALANCED may create B/C story material when it grows from existing dramatic roots.

A secondary line earns itself when it:

- deepens an important relationship;
- pressures or complicates the A story;
- shows a contrasting response to the same problem;
- reveals the cost of the main pursuit elsewhere;
- carries an obligation, friendship, rivalry, family tension, work pressure, or institutional demand implied by the source;
- produces a later choice, consequence, or payoff that touches the main story.

A subplot that never changes later behavior is decorative.

## CREATIVE is freer story authorship

CREATIVE asks a different question:

> What is the strongest coherent complete story that can grow from this seed at the selected scope?

It may choose new major pressures, principals, throughlines, reversals, and consequences, provided they remain causally coherent. The seed is inspiration rather than the dramatic center that must be preserved.

That is the important separation:

```text
STRICT    source is law
BALANCED  source is identity + scaffolding; expand it deeply
CREATIVE  source is seed; build the strongest story from it
```

## How the existing owners cooperate

### `synopsis_agent` — dramatic identity

Synopsis is the earliest story-facing owner.

Under BALANCED it may deepen and complete the source's latent pressure/change/cost/end state while preserving the story's center of gravity.

Under CREATIVE it may choose and author the strongest dramatic identity that can grow from a seed.

It still does not enumerate chronology. Its job is the governing state of the story.

### Wave 2 entities — embodiments of story pressure

`cast_agent`, `location_agent`, and `prop_agent` may invent only inside their own families.

Under BALANCED their question is:

> What specific person, space, or object would let the source's existing relationships, pressures, choices, consequences, or payoffs become more fully dramatized?

Under CREATIVE the question widens to whatever the newly authored story architecture needs.

A cast member should change the story if removed. A recurring location should enable or constrain action or acquire changed meaning. A prop should participate in causality rather than merely decorate a theme.

### `thematic_agent` — story architecture

Thematic owns the semantic architecture available before Chrono:

- `nar_` throughlines;
- `ke_` indispensable turns;
- `cfl_` conflicts/pressures/stakes;
- `thm_` arguments and counter-showcases.

Under BALANCED it may **develop** that architecture substantially: extend existing throughlines, create rooted secondary lines, deepen conflicts, add supported key turns, create consequences/payoffs, and make separate source threads interact.

Under CREATIVE it becomes the principal story-architecture coauthor and may design A/B/C lines, escalations, reversals, key turns, consequences, and thematic counterpressure using the already-declared entity graph.

It does not mint events. It tells the event owner what story must become executable.

### `chrono_agent` — canonical event causality

Chrono remains the only `chr_` / `lane_` authority.

STRICT indexes source events.

BALANCED preserves source coverage **and may author new canonical events required by faithful upstream expansion**: preparation, connective action, complication, aftermath, relationship movement, supported reversal, consequence, or dramatization of source-summary material. It must never fake source evidence for those authored events.

CREATIVE must not collapse upstream authored story architecture back into literal-source transcription. `nar_`, `ke_`, `cfl_`, and `thm_` are upstream authored story truth. Chrono realizes the complete causal sequence at event grain while preserving its existing lane/grain/coordinate honesty.

Creative freedom never licenses fake evidence. If an event is authored from upstream graph development rather than directly quoted by the seed, Chrono must not invent dialogue ids or pretend a source coordinate says something it does not.

### `relation_agent`, `faction_agent`, `lore_agent` — structural pressure

These owners may invent relationships, organizations, or history only when they affect present choices, leverage, obligations, constraints, knowledge, emotional interpretation, or payoff.

BALANCED uses these families to deepen the source's existing dramatic life. CREATIVE may use them to construct new dramatic machinery for the coauthored story.

Worldbuilding remains subordinate to story causality.

### `dlgx_agent` — words as action

Dialogue remains governed by `DialoguePolicy` per stretch. Freedom does not bypass that policy.

When authoring is allowed, dialogue should do something: bargain, refuse, conceal, confess, test, provoke, redirect, threaten, commit, rupture, repair, misread, reassure, avoid, negotiate, or force a choice.

BALANCED especially should use permitted authored dialogue to reveal subtext and relationship pressure the source narrated but did not quote.

### `arc_agent` — personal causality

Arc does not invent plot. It interprets the canonical event sequence as a personal progression: want, avoidance, contradiction, relationship posture, pressure response, cost, adaptation, refusal, recognition, or meaningful stability.

BALANCED should look for intermediate phases the source compressed, but only where the now-expanded `chr_` supports them.

If the canonical story does not support a transformation, Arc must not manufacture one. That is a missing upstream story-development problem, not permission to smuggle events into `arc_` prose.

### Downstream containers — realization

Scene/page/cut/beat/panel/frame/video agents realize the graph that upstream owners authored. They may invent within their own moment/container semantics but do not repair missing entity ownership by minting foreign ids.

Under BALANCED, downstream containers should give expanded consequences, relationships, hesitation, suspense, preparation, aftermath, intimacy, humor, recovery, and quiet pressure enough room to be experienced. They should not compress the richer graph back into the source synopsis.

## Difference between BALANCED and CREATIVE

BALANCED asks:

> What more can this **same story** truthfully become when we dramatize its implications, pressures, relationships, consequences, and promises at full scope?

Its invention can be substantial. The boundary is fidelity to the source's dramatic identity.

CREATIVE asks:

> What is the strongest coherent complete story that can grow from this seed at the selected scope?

It may establish a new dramatic center if that produces the stronger story.

A compact test:

> If the original author encountered the BALANCED result, would they recognize the same central story and characters, only explored more deeply?

If yes, BALANCED may keep expanding. If no, the work has crossed into CREATIVE.

## Freedom x scope

These are orthogonal controls:

```text
Creative Freedom = how far beyond the source may the story be authored?
Scope            = how much story can this chosen form carry, and at what density?
```

A tiny source under BALANCED + feature scope may need extensive faithful expansion to become a complete feature-sized telling of the same story. The same source under BALANCED + short-film scope should deepen selectively.

A tiny seed under CREATIVE + feature scope may grow into a newly coauthored feature-sized story. The same seed under CREATIVE + short-film scope should become a complete short, not a feature squeezed into fewer scenes.

**Source identity is the BALANCED anchor; scope is the capacity.**

## Failure modes

### BALANCED timid fidelity

The pipeline preserves the source so literally that it refuses to dramatize implications, aftermath, relationship movement, preparations, setbacks, consequences, or secondary pressure. The result is accurate and skeletal.

Guard question:

> What does this source imply, summarize, skip, or emotionally promise that deserves to be fully experienced?

Author it.

### BALANCED faithful-looking drift

Many individually defensible additions accumulate until the source has been quietly replaced.

Guard questions:

> What established pressure, choice, relationship, consequence, setup, payoff, character truth, or causal gap requires this addition?
>
> After adding it, is the source's original dramatic center more visible, or less?

Depth is encouraged. A new dramatic center is not.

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
