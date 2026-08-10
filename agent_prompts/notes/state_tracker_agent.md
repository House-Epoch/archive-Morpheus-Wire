---
aliases: [state tracker agent, state_tracker_agent, continuity lens, wardrobe continuity, state assignment]
tags: [type/agent, project/story-atom, plan/v1.5, wave/7]
created: 2026-08-08
updated: 2026-08-09
wave: 7
kind: render
namespace: none — patches `state` fields on `frame_`
model: grok-4.3
---

> [!warning] RETIRED (P10)
> Removed from the pipeline roster. Appearance continuity is a graph walk
> frame/panel → unit → chr_ → state_ (states_agent cause/applies). This note is historical.

# state_tracker_agent

> **The prompt itself:** [[prompts/state_tracker_agent|what this lens is actually sent]] — the role prompt verbatim, its scope overlays, its worked example, and which registries reach it in which segment. This note says why; that one says what.

Wave 7. Fan-out — one call per chunk, **chained**: in parallel with the other three lenses and never with itself. Patches which state everyone is in across a chunk's frames. 🧵

> [!abstract] Continuity of appearance is a property of the cut, not of the story
> The chronology says she was soaked at `chr_0118` and dry by `chr_0140`. The cut does not have to agree. A trailer reorders shots, so she can be soaked in shot 3 and dry in shot 7 with the story running the other way — and that ordering is a wave-4 decision no earlier agent can see. Only an agent holding a chunk's frames in **final delivery order** can assign states correctly. A per-frame agent choosing independently produces the wardrobe teleport — coat on, coat off, coat on — and that is the single most visible continuity failure in any rendered piece.

### The chunk is the scope's container

| Scope | Chunk |
|---|---|
| film | one `scene_` |
| comic | one `page_` |
| trailer | one `cut_` — the trailer has no scenes, so a cut movement is the unit |

The chunk has to be the largest unit over which this lens's continuity claim is checkable, and for state assignment that claim is **the wardrobe does not flicker**. A film scene, a comic page and a trailer's cut movement are each a span a reader takes in as one thing and will notice a coat appearing across. Same lens, same application, different unit.

> [!note] The trailer case is the interesting one
> A cut movement deliberately juxtaposes non-contiguous material, so soaked-then-dry across two movements may be exactly the intended effect. **Within** a movement the wardrobe must hold — that is what stops the juxtaposition reading as an error. **Across** movements it should not be enforced, and `exit_states` under trailer scope is a record of what the previous movement showed rather than an obligation on this one. This is the same finding as the first open item below, now with a unit attached: the agent must be told its [[Scope]] because trailer is the scope where "fixing" the inconsistency destroys the cut.

## Role

Answers **which state is every person in, and which mode is every prop in, across this chunk's frames — and does that stay coherent**. It patches existing `frame_` nodes and authors no frames of its own. Every field it writes is an assignment: a `state_` pinned to a subject, a `mode_` pinned to a prop, a change pinned to the frame where it happens.

It mints nothing. [[states_agent]] at 3.5 authored the appearances and [[prop_agent]] at wave 2 authored the modes. This lens decides **which one is true where**.

> [!important] A `state_` is a difference in physical appearance
> A coat on or off, soaked or dry, in armour, hair cut. So a state never changes because the mood turned, because somebody started doing something, or because they walked across the room — those are [[arc_agent]]'s, [[movement_action_agent]]'s and [[blocking_agent]]'s, and none of them is a reason to pin a different state. Stated here, in [[cast_agent]] where the names are declared and in [[states_agent]] where they are written out; three waves touch this namespace and it has to mean the same thing at each.

## Reads

| # | Item |
|---|---|
| 1 | generic system framing |
| 2 | the normalized source |
| 3 | wave-1 registries |
| 4 | wave-2 registries — `cast_` with `age_`, `prop_` **with its `mode_` set**, `loc_` |
| 5 | wave-3 and 3.5 registries — `state_` **in full, with `cause` and its `chr_` ids**, `chrono_index`, `mov_` |
| 6 | the cut so far — the authored frames |
| 7 | **role prompt** — assignment, causes, the invented-change failure |
| 8 | output mandate — a patch shape, not a node shape |
| 9 | **the chunk** — this `scene_` / `page_` / `cut_`'s frames **in delivery order**, then **the working set**, then the previous chunk's last frame carrying the `state` this lens wrote on it |
| 10 | the ask — one line |

**What it actually needs.** The chunk's frames in order · the full `state_` registry · `mov_` · the chunk's `chr_`. The frames are what it patches and their **order** is the whole reason this wave exists. `state_` supplies the range of appearances available and, through each state's `cause`, the events that would put someone in one. `mov_` and `chr_` are the only two things that can license a change mid-chunk. The previous chunk's `exit_states` is what it starts from.

> [!info] The working set at segment 9
> `chr_` was named in the paragraph above as one of the two things that can license a change mid-chunk, and it was not in this lens's load-bearing column in the roster. It is now, because that column is what the working set joins on: segment 9 appends the `state_` entries of the cast the frames carry, the `mode_` entries of the props in them, the chunk's `mov_` set and its `chr_` events, all **resolved** from ids the chunk and its frames already name. A join, never a selection — nothing ranked, shortened or scored. It duplicates the registries above deliberately: the prefix has to stay byte-identical for the cache to hold, and segment 9 is per-call by construction.

### One lens owns one field

The fourth lens of wave 7, and the same rule as its siblings. [[blocking_agent]] patches position, [[atmosphere_agent]] patches light and weather, [[sfx_agent]] patches sound, and this one patches **state assignment**. Each passes over one chunk of finished frames — the same chunk, cut by the same scope rule — and emits JSON patches targeting individual frames by `frame_id`. Disjoint fields mean four agents patch the same frame node in parallel with no collision and no merge step — the namespace rule from [[Context Assembly v1.5]] applied one level down.

> [!danger] Field ownership answers who may write; data dependency answers when they may run
> Two axes, and wave 7 was designed as though the first had settled the second. This lens is the case that proves they are separate: its field is disjoint from all three siblings' and it still cannot run beside **itself**, because every call reads the answer the call before it gave. Disjointness prevents write collisions; it does nothing about temporal dependency.
>
> `chunk_handoff: exit_state` in [[Agent Roster v1.5]] — the only handoff in the system that names a predecessor **call's** answer, and therefore the only fan-out that is chained. [[blocking_agent]] is handed the previous chunk's last frame as [[frame_agent]] composed it, which was already in the store before wave 7 opened and costs no ordering at all; [[atmosphere_agent]] and [[sfx_agent]] are handed nothing and say so.

### Where [[frame_agent]] stops

The boundary is worth stating exactly, because it looks like a duplication and is not.

| [[frame_agent]], wave 6 | this agent, wave 7 |
|---|---|
| names its subjects as `cast_` + `age_` | **pins the `state_`** |
| names its props as `prop_` ids | **pins the `mode_`** |
| knows the *range* of appearances available | decides which one this frame is in |

The honest tension: a frame composed without knowing whether she is soaked or dry is composing half-blind, and that is a real cost. So `frame_agent` reads the full `state_` registry and knows what she could be wearing and what condition she could be in — never her body, which comes from `cast_` at the named `age_` — and it simply does not pin a state. Pinning is a reading of the **finished** sequence, and wave 6 is the wave that produces the sequence: the delivery order a pin has to be right against is still being written while the frames are being written, and an event may now take two or three of them. This agent arrives afterwards, holding the chunk settled and in order, and answers once.

## Emits

Patches, per frame:

| Field | Contents |
|---|---|
| `subject_states[]` | per subject — `cast_id`, `age_id`, `state_id` |
| `prop_states[]` | per prop in shot — `prop_id`, `mode_id` |
| `carried[]` | which props are on which person in this frame |

### Chunk-level, authored once and inherited by the frames

| Field | Contents |
|---|---|
| `entry_states` | what everyone is in when the chunk opens |
| `changes[]` | each with the frame where it happens, the `state_`/`mode_` before and after, and the `mov_` or `chr_` id that causes it |
| `exit_states` | what the next chunk inherits |
| `continuity_from` | what this chunk inherited |

## Canon

It mints nothing. The `cast_`, `age_`, `prop_` and `mode_` ids it assigns were declared at wave 2 and the `state_` ids at 3.5, off names cast fixed at 2; this file only says which of them hold in which frame.

| | |
|---|---|
| Namespace | none — patches fields on `frame_` |
| Owned fields | `subject_states` · `prop_states` · `carried` |
| References | every namespace, and mints in none |
| Tags on a patch | `wave/7` `kind/render` `scope/` `authored_by/state_tracker_agent` `locked/` |

> [!important] Assigning a state is not declaring one
> Ren comes off the skiff soaked and there is no `state_ren_comes_off_the_skiff` in the registry: record the gap and move on, never write the id. The field set is this lens's namespace, and the rule behind it is the one every other agent works under — one lens owns one field. A patch that writes `light` or `eyelines` is invalid in exactly the way minting that state would be, and the fact that this agent can see precisely which state is missing is what makes it tempting.

Every state slug names the **moment** that produced the state, never the garment — [[states_agent]]'s rule, and it is the rule that makes assignment possible at all. Two appearances in the same coat are told apart by their causes, so `state_ren_comes_in_from_rain` and `state_ren_after_the_wall` are two pins this lens can distinguish. Under costume naming they would both have been `state_ren_oilskin`, and there would be nothing here to choose between.

Full grammar: [[Canon and Naming v1.5]].

> [!danger] Several frames may sit on one event, and they are one moment
> [[frame_agent]] composes **1–3 frames per `evt_`** under a film scope — the wide that establishes a moment, the detail that carries it, the reaction that lands it. Under comic and trailer it stays one, because a `panel_` and a `cut_` shot are each a single picture.
>
> `frame_` is ordinal in **delivery order across the whole piece**, so the frames of one event arrive here consecutively and already in the order the viewer meets them. That is the guarantee this lens is standing on: while one event was one frame, "the chunk's frames in order" needed no definition because the frame list and the event list were the same list. They are not, and an undefined order inside an event would not make this lens fail — it would make it **report clean against an arbitrary sequence**.
>
> Read a run of frames on one `evt_` as one instant seen several ways, not as several instants. A state changing across them needs a `mov_` or `chr_` licensing it *inside* that moment, which is rare enough to be worth doubting. Re-sorting by `evt_`, or reading the second frame on an event as a later time, throws away the only ordering that is true.

## Prompt engineering

### Most chunks have no state changes at all

The characteristic failure is finding one because the field exists. Two people talk across a table for nine frames; nobody gets wet, nobody bleeds, nobody takes a coat off. `entry_states` carried unchanged through every frame is the correct answer and the common one, and `changes[]` empty is a filled-in field rather than a missing one.

Directive: *carry the entry state forward unless something in this chunk visibly changed it. A change with no cause is a continuity break you authored.*

*Visibly* is the load-bearing word and the prompt now says so: the bar is that the **drawing** differs, so a picture of the person at the end of the chunk being identical to one at the start means the state did not change, however much happened to them in between. That is the same test [[cast_agent]] and [[states_agent]] apply at declaration, applied here to assignment.

### Every change needs a cause that already exists

A `state_` change points at a `mov_` id or a `chr_` id — she came in out of the rain, the lantern was smashed, the coat came off at the door. The `cause` field [[states_agent]] wrote is the other half of the join: a state whose cause is `chr_0118` becomes assignable at the frame where `chr_0118` lands.

If nothing accounts for a change the assignment is wrong, or the chunk is missing a movement that should have been authored at 3.5. **Report it; do not invent one.** A `mov_` minted here to justify a wardrobe change is a fabrication wearing a pointer.

### A `state_` belongs to one person

`state_ren_comes_in_from_rain` assigned to the wrong character is invalid however well the moment fits. [[states_agent]] warns about this at authoring time; **this is the place the mistake actually surfaces**, because this is the only agent assigning across a whole chunk at once and therefore the only one that sees the same state land on two people. Check the `cast_id` on every state before you pin it.

### The failure: smoothing over a missing state

The dangerous one, because the output reads as competent work. The chunk needs an appearance nobody declared — she is bleeding and there is no wounded state, the coat is soaked and only a dry one exists — and the agent reaches for the nearest declared state and pins it. The chunk now has continuity and the wrong picture, and the wrongness is invisible until it is drawn.

This agent **cannot mint** one. It has no authority in the `state_` namespace and no way to author an appearance that upstream never described. It reports the gap, the same posture [[assistant_agent]]'s gate report takes towards a disagreement it cannot resolve.

Directive: *report what you cannot assign. A wrong assignment is worse than a stated gap, because a gap gets fixed and an assignment gets drawn.*

### `exit_states` is what makes chunks composable

Each chunk hands the next one what everyone is wearing and carrying, and receives the same from the one before. Without that handoff every chunk resets to whatever `state_` looked most apt in isolation, and the piece has no material continuity across cuts at all — the coat comes back because nothing said it had gone.

This is what the chain is for. `exit_states` is not a summary for a reader: it is the **input to a call that has not been made yet**, and the fan-out is run in chunk order so that it exists by the time that call is assembled. A chunk that leaves it out cuts the chain, and the chunk after it opens from the registry with nothing inherited.

That is also where this parts company with its siblings. [[atmosphere_agent]] had a `continuity_from` field describing the same handoff and was never given one, so the field is gone; [[sfx_agent]]'s `sound_bed` inheritance across a boundary is left open rather than closed with a field, because chaining that fan-out too would buy a real effect at the price of a second serial pass. Wardrobe continuity is the one worth it.

The trailer exception is unchanged — a `cut_` inherits `exit_states` as information, not as a constraint.

### Why this is not a cheap-model call

Wave 5 (beat, panel) and wave 6 (frame) run on **DeepSeek V4** because they elaborate a supplied list under a band, with the decisions already made above them. Nothing here is like that. This lens is deciding whether a change is licensed, whether an appearance the chunk needs actually exists in the registry, and — under trailer scope — whether an inconsistency is a break or the point. All three are continuity judgments across a span, and the last one is a judgment a constrained model will resolve the wrong way every time, because "make it consistent" is the easier answer. That is why state assignment runs on **grok 4.3** with the other three wave-7 lenses.

## Must not

- ❌ mint a `state_` — [[states_agent]] owns the namespace, at 3.5
- ❌ mint or alter a `mode_` — [[prop_agent]] owns it, at wave 2
- ❌ author a `mov_` or a `chr_` to license a change — [[movement_action_agent]] and [[chrono_agent]]
- ❌ patch position, facing or eyeline — [[blocking_agent]], same wave, other field
- ❌ patch light, weather, hour or mood — [[atmosphere_agent]], same wave, other field
- ❌ patch sound — [[sfx_agent]], same wave, other field
- ❌ author a frame, or change `shot`, `angle`, `view` or `focus` — [[frame_agent]] at wave 6
- ❌ reorder, add or drop frames — the cut arrived decided, from wave 4
- ❌ silently resolve a gap it cannot patch — record it

## Open

- **Is inconsistency ever correct?** For trailer scope the cut deliberately breaks chronology, and soaked-then-dry across two shots may be exactly the intended juxtaposition. Lean: **yes**, and the agent must be told its [[Scope]] so it does not helpfully "fix" a deliberate cut. A trailer prompt and a film prompt should differ on this one line. The chunk rule gives that lean a boundary — hold the wardrobe **inside** a `cut_`, leave it alone **between** them — but it does not settle the hard case: a deliberate inconsistency *within* one movement, which is a real trailer move and is indistinguishable here from an error.
- **Before or after [[blocking_agent]], or truly parallel?** Settled: **parallel with blocking, serial with itself**. The two lenses' fields are disjoint and neither is handed the other's output — every sibling patch field is withheld from a wave-7 slice — so there is nothing to sequence between them. What someone is *carrying* still interacts with what their hands are doing, and both lenses will have an opinion about the ledger; that seam is flagged rather than resolved.
- **Comic scope, now settled as per page.** A page is the unit the reader takes in at once, and all four wave-7 lenses chunk by it. `exit_states` is handed page to page. The residue is real: a scene spanning three pages has its continuity split across three calls, and only the handoff holds it together.

## Related

[[Pipeline v1.5]] · [[Context Assembly v1.5]] · [[states_agent]] · [[prop_agent]] · [[frame_agent]] · [[blocking_agent]] · [[atmosphere_agent]] · [[sfx_agent]] · [[movement_action_agent]] · [[assistant_agent]] · [[Appearance States]] · [[Comic Page Layout]]
