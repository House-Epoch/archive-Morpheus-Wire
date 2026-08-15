---
aliases: [movement agent, movement_action_agent, action lens, travel, motion, performance]
tags: [type/agent, project/story-atom, plan/v1.5, wave/3.5]
created: 2026-08-08
updated: 2026-08-08
wave: 3.5
kind: compose
namespace: mov_
model: grok-4.3
---
# movement_action_agent

> [!important] Narrowed at wave 2.7: where the bodies are is no longer discovered here
> This lens used to carry two jobs — reconstructing macro whereabouts after the index was fixed, and authoring the physical performance of an indexed event. The first was in the wrong place, and structurally so: at 3.5 `chr_` is already minted, so noticing that an argument continues into a hallway, or that a storm-out has to land somewhere, is noticing it one wave after the only agent that could act on it. The finding was recorded and the events stayed wrong.
>
> [[choreography_agent]] is that reading at **wave 2.7**, before the index, and [[chrono_agent]] is load-bearing on it. What is left here is the whole of the event-local layer and it is stronger for being only that:
>
> ```text
> CHOREOGRAPHY  where everyone is and how story-space connects
> CHRONO        what happens and where event boundaries are
> MOVEMENT      how each indexed event is physically performed
> FRAME         which instant/composition is shown
> VIDEO         how those visual anchors move through time
> ```
>
> The boundary test has one form: *where are they and how did they physically get here* is `cho_`; *how do they physically perform what this `chr_` says happens* is this. Reaches, grabs, releases, impacts, recoils, stops, turns, handoffs, prop and environment interaction, actor-to-actor contact, the reaction that carries meaning, simultaneous versus shared motions, anticipation → execution → aftermath, and the crowd's motion where the event has a crowd in it.
>
> The failure that replaces *leaving the gap unfilled* is **re-deriving the journey**: authoring a crossing the continuity walk already holds, from a call that can see two events where the walk saw the whole story. Where the two disagree, this one was guessing.

> **The prompt itself:** [[prompts/movement_action_agent|what this lens is actually sent]] — the role prompt verbatim, its scope overlays, its worked example, and which registries reach it in which segment. This note says why; that one says what.

Wave 3.5. Grouped, parallel with arc and viewer. Authors who does what, where they move, and how. 🏃

> [!abstract] Motion is a property of the story, not of a cut
> People cross the same yard whether the source becomes a feature, a comic or a trailer. Nine days east is nine days east in every medium; only the number of pictures changes. Authoring motion at 3.5 makes it **scope-independent** — the last wave before the medium decides — so every scope *samples* one authored motion instead of re-deriving its own. It also means the trailer, which skips beats entirely and goes cut → frames, still gets motion at all.

## Role

Answers **who does what, where they move, how they move, and in what manner** — physical motion descriptions of actions and performances, authored across the story's events rather than inside a rendered container.

Movement is the verb layer of the story. Wave 3 recorded that Ren was at the harbour and later at the tower; this authors the crossing, the hand on the rail, the way she took the stair.

## Reads

| # | Item |
|---|---|
| 1 | generic system framing |
| 2 | the normalized source |
| 3 | wave-1 registries — `aes_` `vis_` `cul_` `spc_` |
| 4 | wave-2 registries — `cast_`, `loc_` with its wrap, `prop_` |
| 4b | `dialogue_extract` — every `dlg_`; `authored_dialogue` — every `dlgx_` from wave 3.2, empty under STRICT |
| 5 | wave-3 registries — `chrono_index` with lanes and gaps, `rel_` |
| 7 | **role prompt** — the five kinds, `attested`, phases, the choreography failure |
| 8 | output mandate |
| 9 | **the slice** — this `chr_` event, or a short run of events in one place |
| 10 | the ask — one line |

**What it actually needs** is `chr_` with its participants and gaps, `cast_` for who is capable of what and how they carry it, `loc_` with its wrap for what a body can actually cross, `prop_` for what is handled, and `dlg_` for lines that land inside an action. `rel_` matters more than it looks: how a ledger is handed over depends on what the two people are to each other.

### Fan-out shape

One call per chrono event, or per small run of events sharing a location. Segments 1–8 are byte-identical across the fan-out; only the slice and the ask vary. [[frame_agent]] at wave 6 later samples what this authored — it does not extend it.

## Emits

One `movement_registry`.

| Field | Contents |
|---|---|
| `mov_id` | `mov_chr_0031_0001` |
| `chr_events[]` | the `chr_` ids this motion connects or sits inside |
| `kind` | `travel` · `traversal` · `action` · `motion` · `micro` |
| `actors[]` | `cast_` / `xtr_` / `crd_` ids |
| `objects[]` | `prop_` ids handled |
| `from` / `to` | `loc_` / `subloc_` ids, or a spatial relation within one place |
| `means` | on foot, by skiff, carried, dragged — for travel and traversal |
| `duration` | how long it takes, and which `chr_` gap it fills |
| `description` | what physically happens, in order |
| `performance` | the manner of execution — how this actor does this, now |
| `phases` | `anticipation` → `execution` → `aftermath` |
| `attested` | `stated` · `implied` · `required` |
| `source` | coordinate range, where the source states it |

### The five kinds

| Kind | Span | Example |
|---|---|---|
| `travel` | between locations, over time | nine days east; the crossing; the approach by water |
| `traversal` | across one location | crossing the yard, climbing to the gallery, descending |
| `action` | an executed deed on a person or object | taking the ledger, striking, forcing a door, handing it over |
| `motion` | the body without displacement | turning away, standing, reaching, flinching |
| `micro` | hands, face, gaze | only where the absence would change the meaning |

### Two actors at once

Where two actors move as **one motion** — a handover, a struggle, a lift — that is one `mov_` with both in `actors[]`. Where they move independently in the same moment, that is two `mov_` entries citing the same `chr_` event.

The principle underneath is that **the unit is declared by what the motion is, not by counting actors.** A lift has one shape, one duration and one `performance`; split across two entries, each half would have to agree with the other about something neither of them owns. Two people crossing a yard on their own errands share nothing but a clock, and one entry would have to write a single `performance` for two unrelated intentions.

That is also why no overlap marker field is needed. Two entries citing the same `chr_` event already say they are simultaneous, and a marker would restate the event id in a second place that can then disagree with it.

---

## Canon

One namespace, **owned by the `chr_` event the call was handed**, in **source** order — the order the source states the motion, never the order a cut shows it.

| | |
|---|---|
| Prefix · form | `mov_` · owned by the `chr_` · source |
| Good | `mov_chr_0031_0001` — the first motion of `chr_0031`: Ren takes the skiff across to the harbour office |
| Bad | `mov_0114` — a bare ordinal, which every event's call counts to on its own |
| Bad | a position reissued after that crossing was cut, closing a hole that was information |
| Tags | `wave/3.5` `kind/compose` `attested/stated·implied·required` `authored_by/movement_action_agent` `locked/` |

> [!danger] A per-event fan-out cannot mint a global ordinal
> This agent runs one call per indexed event and `mov_` was a global ordinal. **104 nodes emitted, 57 survived, `mov_0001` written fifteen times**, every call reporting `problems: []`. The id is now the event id in full, then the motion's zero-padded place inside that event.
>
> Source order survives the change intact, because `chr_` is itself source-ordered: `mov_chr_0031_0002` sorts after `mov_chr_0031_0001`, and both sort after everything in `chr_0030`. There is no `delivery_order` field here and there must not be one — at 3.5 the cut does not exist yet.
>
> A motion spanning two events is minted under **the event whose call authored it** and names both in `chr_events[]`. The owner in the id is provenance; `chr_events[]` is coverage. Two facts, one of them an id.

The rule that bites here is the **`attested/` tag**, because `required` is the value only this agent produces in quantity. A crossing the source never describes but the story cannot do without — Ren is at the harbour in one event and holding the ledger in the counting-house in the next — is authored as motion and labelled `required`. That label is the one thing that makes invented movement findable later. Leave it off and an inference is indistinguishable from a reading, in a file the whole back half draws from.

Full grammar: [[Canon and Naming v1.5]].

## Prompt engineering

### `performance` — the same action is not the same twice

Handing over a ledger is one `action`. It is a different performance when it is reluctant, when it is a challenge, and when it is a surrender — the hand that stays on the cover, the shove across the counter, the release before the other hand arrives. The deed is identical; what it means is entirely in the execution.

Directive: *key `performance` to the actor's `personality` from [[cast_agent]] and to what this moment costs them. A performance that would fit any character in the piece has not been written.*

This is why the agent runs at wave 3.5 on a strong model rather than late and cheap. Manner is judgment; displacement is bookkeeping.

### `attested: required` is why this agent exists

The three values are not a confidence scale. They are three different *kinds* of motion:

- **stated** — the source says it happened
- **implied** — the source assumes it without saying it
- **required** — the story does not work unless it happened

That last one is the capability nothing else in the system has. If someone is at the harbour at `chr_0004` and at the tower at `chr_0007`, a traversal is **required** whether or not a word was written about it. No other lens notices this. Chrono records a gap; nobody fills it. Frames render two locations and leave a reader to assume a journey the graph never contained.

Directive: *check every actor's position against the previous event on their lane. Where they have moved and nothing accounts for it, author the movement and mark it `required`.*

### Elision is a choice, not a hole

The opposite failure, and it follows immediately from the rule above. A hard cut from the dock to the tower can be a deliberate elision — the piece is *saying* something by refusing to show the journey. Filling every gap with travel turns a sharp cut into a montage.

Directive: *`required` movement establishes that a transition occurred. It does not entitle it to a frame. Whether it is shown is the cut's decision, not yours.*

### `phases` is what makes frames better

Anticipation, execution, aftermath. The reason to author these explicitly is that a frame is a **sample of a motion**, and which instant you sample decides whether the action reads. The moment before the blow, the blow, and the moment after are three different pictures with three different meanings, and a frame agent choosing blind picks whichever the prose happened to describe.

Handing frames a phased motion means the frame can choose its instant deliberately — and means one long action can be sampled at three points rather than summarised at one.

> [!note] Wave 6 can now actually spend those three samples
> This paragraph was written while one `evt_` was exactly one `frame_`, which made "sampled at three points" a thing a *scene* could do across three events and never a thing one moment could do. Under the film scopes [[frame_agent]] composes **1–3 frames per `evt_`**, so an event carrying a phased motion can be covered at anticipation, execution and aftermath inside the moment itself. The three phases and the ceiling of three are not the same number by design and should not be read as a mapping — the coverage of a moment is often a wide, a detail and a reaction rather than three instants of one action — but a phased motion is the single most common reason a moment genuinely earns more than one picture, which is why authoring all three phases here matters more than it did.

### The failure: choreography

Given an event, this agent will produce a fight breakdown. Every shift of weight, every step, every glance. Most events contain **one** motion that matters and a great deal of incidental adjustment that does not.

Directive: *a motion earns a record when its absence would change what the moment means. Everything else is a body existing in a room.* Reserve `micro` for gestures that carry — the hand that will not let go, the look away before answering.

### Motion is physical, never emotional

*"She moves away from him"* meaning she withdraws emotionally is not a movement. It is an arc turn or a relation change, and it belongs to [[arc_agent]] and [[relation_agent]]. This agent records displacement, contact, handling and manner.

## Must not

- ❌ assign camera, framing or shot size — [[frame_agent]] at wave 6
- ❌ resolve absolute geometry or screen direction — [[blocking_agent]] at wave 7
- ❌ author events not in `chrono_index` — motion connects events, it does not add any
- ❌ segment, group or order into scenes — wave 4 owns that
- ❌ interpret meaning — [[thematic_agent]]
- ❌ author or reword dialogue — cite `dlg_` ids

## Its neighbours

| Agent | Line |
|---|---|
| [[frame_agent]] (wave 6) | **samples** this. Movement is the verb; a frame is one instant of it, named by phase |
| [[blocking_agent]] (wave 7) | the geometry across a scene's frames. Movement is *what happens*; blocking is *where, in the space, consistently* |
| [[sfx_agent]] (wave 7) | grounds footsteps, impacts, doors and water in `mov_` ids rather than inventing them per frame |
| [[arc_agent]] (wave 3.5) | runs **beside** this and cannot read it. Arcs describe interior change, movement physical — they join on `chr_` ids |
| [[chrono_agent]] (wave 3) | records that time passed; movement says what crossed it |
| `staging_agent` (retired) | largely absorbed. Source-attested motion arrives here as `attested: stated` |

## Open

- **Does the trailer sample motion differently?** It skips beats and goes cut → frames, so it meets `mov_` with no intermediate container. A trailer probably wants `execution` almost exclusively where a feature wants anticipation and aftermath. Leaning: same registry, scope-specific sampling directive at wave 6.
- **Fan-out grain.** One call per `chr_` event, or one per run of events in a single location? The run gives continuity of position within a place; the event gives a cleaner cache. Leaning: per run, capped short.
- **Crowd movement.** A `crd_` that surges, disperses, parts. One `mov_` for the mass — but a crowd has no position, only a place.

## Related

[[Pipeline v1.5]] · [[Context Assembly v1.5]] · [[chrono_agent]] · [[relation_agent]] · [[arc_agent]] · [[viewer_agent]] · [[frame_agent]] · [[blocking_agent]] · [[sfx_agent]] · `staging_agent` (retired) · [[Frame Geometry]]
