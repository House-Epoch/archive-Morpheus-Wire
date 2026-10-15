---
aliases: [arc agent, arc_agent, character continuity, character progression]
tags: [type/agent, project/story-atom, plan/v1.5, wave/3.4]
updated: 2026-08-15
wave: 3.4
kind: interpret
namespace: arc_
model: grok-4.3
---
# arc_agent

Arc is the **character-continuity layer over the canonical `chr_` timeline**.

Northstar:

> `chr_` says what happens and when. `arc_` says who this person is through that stretch of the story. `mov_` says how the current event is physically performed.

## Causal position

```text
CHRONO 3
   ↓
ARC 3.4
   ↓
MOVEMENT 3.5
```

Arc is downstream of Chrono because its progression is bounded by canonical `chr_` ids. Movement is downstream of Arc because event-local acting/performance must know the active character phase before deciding how the authored happening is physically executed.

Viewer, States, and Presence remain independent 3.5 siblings. Moving Arc earlier does not make them Arc consumers.

## What Arc authors

One `arc_` per genuinely followed featured `cast_` when the story contains meaningful character continuity to describe.

Preserve the macro summary:

- `cast_id`
- `from`
- `to`
- `shape`
- `cost`
- `visible`
- meaningful relation/faction turns

Add required `progression[]` when an Arc is emitted. Each progression entry contains:

- `from_chr`
- `to_chr`
- `text`

The bounds are inclusive and describe one coherent character phase. One phase may cover one event or many contiguous events. Do not emit one phase per event merely because events exist.

The prose answers:

> **Who is this person during this stretch?**

Useful dimensions include emotional position, behavioral tendency, response to pressure, wants/avoidance, relationship posture, decision style, broad physical bearing, and what is changing or holding steady.

## Authority boundary

Arc does **not**:

- create or subdivide `chr_`;
- retell chronology;
- author room-to-room continuity or traversal, which belongs to Choreography;
- author event-local gestures/actions, which belong to Movement;
- author staging/camera/blocking;
- author video timing;
- force a transformation where the story follows a stable character.

Broad bearing across a phase is Arc. A gesture at an instant is Movement.

## Stable characters and the no-node rule

A featured character may remain stable and still have meaningful progression because the pressure and cost around that stability change.

```text
featured + changing   -> arc_ with progression[]
featured + stable     -> arc_ with progression[] when the story follows that stability under pressure
incidental/mis-tiered -> no arc_
```

`progression[]` is not permission to manufacture an Arc for every `cast_`.

## Graph relation

`arc_.progression` is a **bounded range** over `chr_`, not an enumeration of every event in the phase.

```text
arc_lyra
  progression:
    from_chr: chr_0013
    to_chr:   chr_0030
```

Runtime may mechanically validate bounds/order/existence and resolve which phase is active at a given event. Runtime must never choose phase meaning or rewrite the prose.

## Downstream consumers

- **Movement** receives active Arc for participants and translates character truth into event-local performance.
- **Page** may use relevant Arc for rhythm/emphasis without rewriting it.
- **Panel** receives Arc beside `mov_` and chooses the drawn instant without printing raw Arc prose into the picture prompt.
- **Frame** receives Arc beside `mov_` and `chr_` for visual emphasis; Arc cannot override authored Movement.
- **Video** receives Arc directly as behavioral-continuity context beside Frames and Movement; Arc cannot invent new action, dialogue, development, or clip timing.

## Structural validation only

Mechanical checks may verify:

- progression exists when an Arc is emitted;
- every phase has prose and valid `chr_` bounds;
- bounds resolve and run forward;
- active progression can be resolved for an event;
- scheduling is `Chrono → Arc → Movement`;
- downstream load-bearing contracts expose Arc where required.

Character phase selection, emotional interpretation, and behavioral meaning remain agent-authored.