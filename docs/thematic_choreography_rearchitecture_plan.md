# Thematic + Choreography Rearcitecture

## Core decision

Merge the current `narrative_agent` and `thematic_agent` into one upstream `thematic_agent`, move that interpretive pass before `chrono_agent`, and add a new upstream `choreography_agent` that maps continuous physical truth across the story before chrono grains it into events.

Do **not** delete the movement layer. Narrow and evolve `movement_action_agent` so it becomes the performed acting/execution layer *inside* indexed `chr_` events rather than the layer responsible for reconstructing missing travel and continuity after chrono has already decided event boundaries.

The intended distinction is:

- **thematic_agent** — why this part of the story matters; threads, key turns, conflicts, thematic arguments/showcases.
- **choreography_agent** — where everyone is, where they go, and what physically connects the story from one source position to the next.
- **chrono_agent** — what actually happens and where the event boundaries are.
- **movement_action_agent** — how each indexed happening is physically performed by bodies, objects, and interactions.

## Finding: narrative and thematic are not dead, but their current separation is weak

The current `narrative_agent` is still consumed downstream: `scene_agent` reads `nar_` for dramatic turns and writes `narratives[]`, and `viewer_agent` uses `nar_` to attach disclosure to a story thread. `thematic_agent` is also consumed by `viewer_agent` via `thm_`.

The opportunity is therefore not to remove unused artifacts. It is to collapse two parallel interpretive readings that currently inspect nearly the same moments while being unable to see one another, then give their combined result to `chrono_agent` before chronology is authored.

Keep the useful graph families unless a later migration proves otherwise:

- `nar_` — story threads
- `ke_` — indispensable story turns
- `cfl_` — pressures/conflicts
- `thm_` — thematic arguments/showcases

The redundancy is primarily in **agent ownership and timing**, not in the semantic distinction between those node types.

## New upstream thematic_agent

The merged thematic agent should run after canonical dialogue extraction and before chrono. It reads the whole source and produces one coherent map of:

- story threads and their beginnings/turns/landings;
- moments the story cannot lose;
- conflicts/pressures and escalation points;
- thematic arguments and counter-showcases;
- the objects, places, cast, and dialogue that carry those meanings.

It should own `nar_`, `ke_`, `cfl_`, and `thm_` in one holistic pass.

Northstar:

> Map what story is being told, what it turns on, what pressures drive it, which moments are indispensable, and what those moments mean.

It must not mint `chr_` or decide event grain. Before chrono exists, all source moments are anchored by normalized source coordinates plus upstream ids such as `dlg_`, `cast_`, `loc_`, and `prop_`.

Chrono then consumes this map as semantic guidance rather than discovering story importance independently.

## New choreography_agent

The choreography agent runs beside the merged thematic pass, also after dialogue extraction and before chrono.

Its job is **continuous physical truth across the story**.

It should answer, for every relevant cast/extra/crowd lane:

- where the actor is at each source span;
- what sublocation or meaningful spatial relation they occupy;
- whether they are standing, seated, leaning, walking, pacing, lying down, driving, riding, etc. when that physical state matters;
- who is physically with them;
- when they enter or leave a place;
- where a conversation physically begins and where it ends;
- whether a conversation continues while walking/traveling;
- what path connects one location/state to the next;
- when they leave another character's sight or become co-present again;
- the minimum required physical bridge when the prose omits a transition.

Example:

A source says a character storms out of the room, then soon answers from the bathroom. Choreography should be able to map the necessary continuity:

1. argument begins in room;
2. character breaks from the group and exits;
3. traverses hallway;
4. enters bathroom;
5. arrives at sink / toilet / other supported destination posture if stated, implied, or physically required;
6. subsequent dialogue occurs from that spatial state.

Do not invent ornamental business merely to make the path cinematic. Infer continuity, not drama.

### Attestation

Reuse the useful distinction currently carried by movement:

- `stated` — source explicitly gives the physical fact;
- `implied` — source strongly assumes it without stating it directly;
- `required` — continuity cannot work without some physical transition/state, though the source elides it.

A `required` bridge should be the minimum physical fact necessary to make the story continuous. Do not invent a hesitation at a photograph, a dramatic stumble, a gesture, or emotional business merely because it would be filmable.

## Proposed choreography representation

Use a dedicated choreography namespace, with exact prefix to be chosen during implementation (`cho_` is the preferred candidate because `chg_` reads as “change”).

Each choreography entry should be coordinate-anchored and may describe either a maintained spatial state or a transition.

Candidate fields:

- `cid`
- `actors[]` — `cast_` / `xtr_` / `crd_`
- `extent` / coordinate span when attested
- `from`
- `to`
- `place` / `subloc_`
- `spatial_relation`
- `body_state` / posture when materially relevant
- `activity`
- `movement`
- `co_present[]`
- `visibility_relation` where materially useful
- `attested`
- `source`

Do not turn this into centimeter-level blocking. Choreography is story-space continuity, not frame geometry.

## Chrono consumes both maps

Reframe chrono as the owner of event grain sitting between semantic and physical continuity maps.

Inputs should include:

- normalized source;
- cast/location/prop registries;
- canonical dialogue;
- merged thematic/story-structure map;
- choreography/spatial-continuity map;
- run scope event-grain directive.

Chrono should use thematic data to preserve meaningful turns and choreography data to avoid impossible teleportation, invisible starts/stops, and conversations whose physical travel disappears from the event index.

Neither thematic nor choreography may mint events. They provide constraints/evidence; `chrono_agent` alone owns `chr_`, lane ordering, event boundaries, participants, and event grain.

## Movement agent is not dead

`movement_action_agent` currently combines two distinct responsibilities:

1. reconstructing macro continuity/travel gaps between events;
2. authoring the physical execution and performance of actions inside events.

The first responsibility moves to `choreography_agent` upstream.

The second becomes the evolved movement agent's entire purpose.

### Evolved movement_action_agent

After chrono, one call per `chr_` (or very short continuous event run) should answer:

> How is this indexed happening physically performed?

It should become closer to a full acting/action execution layer while remaining photographable and graph-grounded.

It owns particulars such as:

- body actions within the event;
- interaction with props and environment;
- handoffs, grabs, releases, impacts, turns, stops, reaches, recoils;
- actor-to-actor physical interaction;
- facial/gaze/hand micro-action only where meaning materially changes;
- performance manner;
- anticipation → execution → aftermath;
- timing/duration of the performed action where meaningful;
- simultaneous independent motions versus one shared action;
- crowd/extra physical behavior when the event requires it.

Example:

Choreography says:

> Lyra is now in the bathroom, leaning at the sink after leaving the argument.

Chrono says:

> `chr_0044`: Lyra receives the next line while alone at the sink and decides not to answer immediately.

Movement then authors the performance particulars:

> Her hands remain planted on the sink. Her shoulders rise once with the breath she is trying to control. At the line, her eyes lift to the mirror before her head does. Her right hand loosens from the porcelain but does not leave it. She starts to turn toward the door, stops, and settles back into the sink.

Only details supported by character, event meaning, physical context, and allowed inference should be authored. It should not invent a new event, destination, or story beat.

### Movement versus choreography boundary

**Choreography owns:**

- macro whereabouts;
- continuous travel/traversal across source spans;
- entries/exits;
- conversation travel path;
- where a transition ends;
- co-presence/visibility continuity;
- basic posture/activity when needed to establish story-space continuity.

**Movement owns:**

- action execution within a `chr_`;
- acting/performance;
- meaningful physical reactions;
- detailed prop/body interaction;
- event-local motion phases;
- manner and timing of execution.

A useful test:

> If the fact is necessary to answer “where are they and how did they physically get here?”, it belongs to choreography. If it answers “how do they physically perform what this event says happens?”, it belongs to movement.

## Pipeline ordering

Recommended causal order:

```text
wave 1
  foundation agents

wave 2
  cast / location / prop

wave 2.5a
  dialogue_agent

wave 2.5b
  thematic_agent      choreography_agent
  (merged nar+thm)     (spatial truth)
          \              /
           \            /
             chrono_agent
                 |
        other wave-3 lenses
                 |
              wave 3.5
   arc / viewer / movement_action / states / presence
```

The exact numeric label may remain `2.5` as long as the scheduler encodes the causal sub-order honestly. Do not run thematic/choreography blind beside dialogue if their prompts claim they read `dlg_`.

## Why movement still matters after choreography

Choreography intentionally does not decide full acting. If it did, it would become enormous, would be forced to author scene-local microbehavior before event grain exists, and chrono would receive a bloated performance script rather than a spatial continuity map.

Movement intentionally does not reconstruct global travel anymore. If it did, Story Atom would still be discovering physical continuity only after event boundaries were fixed.

Keeping both produces a clean hierarchy:

```text
THEMATIC     why this matters
CHOREOGRAPHY where everyone is / how story-space connects
CHRONO       what happens / event boundaries
MOVEMENT     how each event is physically performed
FRAME        which instant/composition is shown
VIDEO        how authored visual anchors move through time
```

## Required implementation work

- merge `narrative_agent` responsibilities into the new upstream `thematic_agent`;
- preserve or deliberately migrate `nar_`, `ke_`, `cfl_`, `thm_` downstream contracts;
- remove the old standalone narrative dispatch only after every downstream consumer is migrated;
- move thematic/story-structure production before chrono;
- add `choreography_agent` before chrono with a dedicated namespace/schema;
- make chrono load-bearing on both thematic/story-structure and choreography outputs;
- update prompt/roster/context assembly ordering so dialogue precedes thematic/choreography if they consume `dlg_`;
- narrow `movement_action_agent` by removing responsibility for global travel-gap reconstruction;
- strengthen movement's performance/acting/execution contract per `chr_`;
- update `scene_agent`, `viewer_agent`, wave specs, canon, context assembly, examples, tests, diagnostics, and any serving/export logic that assumes old wave ownership;
- add regression tests proving no causal loop (`thematic/choreography` never depend on `chr_` while chrono consumes them);
- add tests proving choreography continuity feeds chrono and movement remains event-local.

## Success criteria

1. `narrative_agent` no longer runs as a separate blind interpretive sibling.
2. One upstream thematic pass owns story threads, key turns, conflict pressure, and thematic showcases.
3. Existing `nar_`/`ke_`/`cfl_`/`thm_` semantics remain available downstream or are explicitly migrated with no silent loss.
4. Choreography establishes continuous story-space before chrono decides event grain.
5. Chrono can distinguish conversations that occur while traveling from static conversations and can index meaningful spatial transitions where needed.
6. Required travel/placement is no longer first discovered at movement wave 3.5.
7. Movement remains alive as the event-local acting/action-performance layer.
8. Movement no longer duplicates choreography's macro path/whereabouts responsibility.
9. Frame/video layers receive stronger motion performance without needing to invent physical acting downstream.
10. The architecture remains acyclic and authority boundaries are testable.
