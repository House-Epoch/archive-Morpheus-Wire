---
aliases: [sfx agent, sfx_agent, sound lens, sound design, effects and ambience]
tags: [type/agent, project/story-atom, plan/v1.5, wave/7]
created: 2026-08-08
updated: 2026-08-08
wave: 7
kind: render
namespace: none — patches `sound` fields on `frame_`
model: grok-4.3
---
# sfx_agent

> **The prompt itself:** [[prompts/sfx_agent|what this lens is actually sent]] — the role prompt verbatim, its scope overlays, its worked example, and which registries reach it in which segment. This note says why; that one says what.

Wave 7. Fan-out — one call per chunk, in parallel with the other three lenses. Patches what a chunk's frames are heard as. 🔊

> [!abstract] Sound had no owner at all
> [[visuals_agent]] took colour, light and texture. [[atmosphere_agent]] takes the physical condition. Between them the piece is fully seen and entirely mute. v1 bundled sound into the atmosphere channel, which in practice meant it was never really read — sound design is a genuinely different reading of a source from colour, and an agent asked for both will do the one it finds easier and gesture at the other.

### The chunk is the scope's container

| Scope | Chunk |
|---|---|
| film | one `scene_` |
| comic | one `page_` |
| trailer | one `cut_` — the trailer has no scenes, so a cut movement is the unit |

The chunk has to be the largest unit over which this lens's continuity claim is checkable, and for sfx that claim is **the sound bed holds**. A film scene, a comic page and a trailer's cut movement are each a span you can say *this is what it sounds like underneath* about. Same lens, same application, different unit.

> [!note] The trailer case is the interesting one
> A cut movement deliberately juxtaposes non-contiguous material, and sound is the thing that makes the juxtaposition read as one gesture — a single bed carried under four unrelated images is the standard trailer move, and it is a real continuity claim *within* the chunk. Across movements it should not be enforced: the bed dropping out between movements is the edit, not a break. `silence` is where this bites hardest, because a movement is the only span over which the drop can be authored deliberately rather than inherited.

## Role

Answers **what is this heard as** — the bed under it, the effects in it, how the voices land, and where the sound stops. It patches existing `frame_` nodes and authors no frames of its own.

## Reads

| # | Item |
|---|---|
| 1 | generic system framing |
| 2 | the normalized source |
| 3 | wave-1 registries — `aes_` with its `restraint` |
| 4 | wave-2 registries — `loc_` with its wrap, `prop_` with its `mode_`, `cast_` |
| 5 | wave-3 registries — `dialogue_extract` **with `delivery`**, the wave-3.2 `dlgx_` authored lines **with their `delivery`**, and the narration entries with their `distance`, `tense` and `access` |
| 6 | the cut so far — the authored frames and the `mov_` set they sample |
| 7 | **role prompt** — sourcing, silence, the failure modes |
| 8 | output mandate — a patch shape, not a node shape |
| 9 | **the chunk** — this `scene_` / `page_` / `cut_`'s frames in order, then **the working set** |
| 10 | the ask — one line |

**What it actually needs.** The chunk's frames · `mov_` · `dlg_` and `dlgx_` · `aes_`. The frames are what it patches; `mov_` is where nearly every effect comes from; `dlg_` and `dlgx_` say what is being said and how, which decides how it is heard — a line [[dlgx_agent]] authored at 3.2 lands in the frame and is heard there exactly as a quoted one is; `aes_` says what the piece refuses.

> [!info] The working set at segment 9
> Row 9 used to name the chunk's `mov_` set and its `dlg_` and `dlgx_` **ids** and stop there. Segment 9 now appends those objects **resolved**, joined on the ids the chunk and its frames already carry. A join, never a selection — nothing ranked, shortened or scored — bounded by this lens's load-bearing column in the roster, which is what makes that column operative rather than advisory. It duplicates the registries above deliberately: the prefix has to stay byte-identical for the cache to hold, and segment 9 is per-call by construction.

### It follows `mov_`

The structural fact about this agent. [[movement_action_agent]] authored travel, traversal, action, motion and micro at wave 3.5 — every displacement, every handled object, every door and every crossing of a yard. Footsteps, impacts, doors, water, cloth: all of it is already there as motion, and this lens **reads it as sound** rather than inventing sound per frame.

That link is why this agent is coherent rather than inventive. It is not imagining a soundscape; it is reading one that has been authored.

Directive: *every effect points at a `mov_` id, a `prop_` `mode_`, or a `dlg_`. Sound with no source is score, not effect.*

### Why this is not a cheap-model call

The `mov_` link constrains **where sounds come from**; it does not decide which of them earns a record, how the bed holds under them, or where the drop goes. Wave 5 (beat, panel) and wave 6 (frame) run on **DeepSeek V4** because they elaborate a supplied list under a band. This lens is weighing a chunk's worth of candidate sound against `restraint`, against `delivery`, and against `silence` — continuity judgment held across a span rather than filling in. That is why sfx runs on **grok 4.3** with the other three wave-7 lenses.

## Emits

Patches, per frame:

| Field | Contents |
|---|---|
| `ambience` | the bed — what this place sounds like with nothing happening in it |
| `effects[]` | each with **what makes it** — see below |
| `voice_treatment` | how the `dlg_` or `dlgx_` in this frame is heard — close, distant, muffled, over other noise, cut off |
| `perspective` | whose ears we are at, where the source establishes one |
| `silence` | deliberate absence, and what it makes audible |

### effects[]

| Field | Contents |
|---|---|
| `what` | the sound, described |
| `source` | a `mov_` id, a `prop_`/`mode_`, or a body — **required** |
| `weight` | how much of the frame it occupies |

### Chunk-level, inherited by the frames

| Field | Contents |
|---|---|
| `sound_bed` | what this chunk sounds like underneath everything |
| `progression` | does the sound world change across the chunk — the rain arriving, the room emptying |
| `signature` | the one sound this chunk is built on |

### What the chunk before this one hands it: nothing

> [!danger] Field ownership answers who may write; data dependency answers when they may run
> Two axes, and wave 7 was designed as though the first had settled the second. Disjoint fields are why four lenses may patch one `frame_` at once; they say nothing whatsoever about one call needing another call's answer first. `chunk_handoff` in [[Agent Roster v1.5]] is the second axis, and it is per lens.
>
> Every chunk of this lens runs at the same time as every other, so a call is handed no predecessor and there is no field for an inherited bed. That is the shape of the job rather than a hole in it: `silence` is defined against what came before it, and everything it is defined against is *inside* the chunk. A bed claimed to have been carried in from a chunk this call never saw is a guess wearing a pointer.
>
> `chunk_handoff: none` in [[Agent Roster v1.5]].

### `silence` is the load-bearing field

A sound pass that only adds is a pass that makes every frame louder. Nine frames each with an ambience and four effects is a scene that never stops, and the moment that should have landed in a dead room lands in the same wash as everything else.

Absence is a decision. It is also the one thing a per-frame agent structurally cannot express, because **silence is defined against what came before it** — the yard is quiet only relative to the hall you just left. A chunk is the smallest span over which that relation exists, which is the same argument the whole of wave 7 rests on.

Same shape as `restraint` on [[aesthetic_agent]]: the negative field is what gives the positive ones edges, and it is the field an agent will skip unless the prompt demands it.

### Comic scope changes the output

For comic, effects become **lettered SFX** — drawn marks with placement, size and weight, sitting inside the panel rather than under it. That is a different artefact from a film effect, and under comic scope the chunk **is** the `page_`, so placement is authored against the panel and not against a timeline. See [[Comic Page Layout]].

`voice_treatment` maps onto **lettering style** in the same scope — v1's comic pass already added a lettering style per line and a balloon budget per page, and *muffled through a door* is a balloon shape decision there rather than a filter.

## Canon

It mints nothing. It patches `frame_` nodes [[frame_agent]] has already composed, in ids everybody else declared.

| | |
|---|---|
| Namespace | none — patches fields on `frame_` |
| Owned fields | `ambience` · `effects` · `voice_treatment` · `perspective` · `silence` |
| References | every namespace, and mints in none |
| Tags on a patch | `wave/7` `kind/render` `scope/` `authored_by/sfx_agent` `locked/` |

The equivalent of a namespace for a wave-7 lens is its **field set**, and the rule is the same one: one lens owns one field. The ledger comes down on the counter and this file writes the knock, the room it lands in and the silence after it. It does not write the lamp guttering beside it, which is `light`, and it does not write Sett's hand still flat on the cover, which is `positions`. Every `effects[]` entry cites the `mov_` id or the `prop_`/`mode_` that caused it — citing another agent's id is always right; writing into their fields never is.

Full grammar: [[Canon and Naming v1.5]].

## Prompt engineering

### Failure: the foley list

The characteristic failure and it reads as thoroughness. Given a room, the agent produces every sound a room could make — the chair, the floorboard, the cloth, the breath, the gull, the water, the rope, the second gull. A hundred effects nobody will ever render, drowning the three that matter.

Directive: *an effect earns a record when its absence would change what the moment means. Everything else is a room existing.*

The same directive [[movement_action_agent]] runs against choreography, for the same reason and with the same wording, because it is the same failure one lens later.

### Failure: sound as emphasis

A thunderclap on the revelation. A gull cry on the realisation. Wind rising as Sett makes up her mind. Every one is defensible in isolation and together they are a score pretending to be effects.

Same shape as weather-as-mood in [[atmosphere_agent]]: **if the sound is doing dramatic work the story did not establish, it is scoring.** The two lenses fail in exactly parallel ways, which is worth stating in both role prompts — an agent that has been warned about the visual version will still commit the audible one.

### Failure: contradicting `dlg_` delivery

[[dialogue_agent]] already recorded how each line is said — muttered under other noise, cut off mid-word, said while walking away. `voice_treatment` **elaborates** that; it never overrules it. If `delivery` says the line is cut off, the treatment says what cuts it and how it sounds cut off. It does not decide the line was clearly heard because the frame is a close shot.

The distinction is the same one [[cast_agent]] and [[dialogue_agent]] hold between a baseline and a departure: `delivery` is what the speaking is, `voice_treatment` is what the hearing is, and one is downstream of the other.

### `ambience` is a place; effects are events

The bed is what the counting-house sounds like with nobody in it — the harbour through a wall, a stove, the room's own size. It comes from the `loc_` wrap and it barely changes across a chunk. Effects are things happening, and they come from `mov_`. An agent that puts footsteps in `ambience` has collapsed the two and produced a scene with no foreground.

## Must not

- ❌ author music, score or a theme — see the open question; out of scope for now
- ❌ author or reword a line — cite `dlg_` and `dlgx_` ids, and never mint a `dlgx_`; that namespace is [[dlgx_agent]]'s, at wave 3.2
- ❌ patch light, weather, hour or mood — [[atmosphere_agent]], same wave, other field
- ❌ patch position, facing or eyeline — [[blocking_agent]], same wave, other field
- ❌ author a `mov_`, or invent a motion to justify a sound — [[movement_action_agent]] at 3.5
- ❌ change `shot`, `angle` or `focus` to suit a sound perspective — [[frame_agent]] at wave 6
- ❌ author a frame for a sound that deserved one

## Open

- **Is score this agent's, its own lens, or out of scope?** Leaning **out of scope for now**. Score is a post-production decision rather than a reading of the source — nothing in the text attests to it, so any agent producing it is inventing rather than reading, which is the one thing wave 7 is shaped to avoid. If it is ever wanted it should be its own lens at its own scope, keyed to the cut and not to the scene.
- **Should `perspective` be read off the narrating position instead of being decided here?** Leaning **read it where one exists**. Whose ears we are at is the audible form of the question the narration already answers, and deciding it independently per chunk will drift from the narration within three scenes. There is no `pov_` namespace and no `narration_agent` to hold one — the narrator is a cast voice, and [[dialogue_agent]] extracts it at 2.5 as `mode: narration` carrying `distance`, `tense` and `access`. Those three are the position, and they are already in the payload. Where the source has no narrating position — a screenplay, a comic script — this lens decides and records that it did.
- **Chunk `progression` overlapping atmosphere's.** The rain arriving is one event and two lenses will both record it, one as weather and one as sound. Two records of one fact is duplication; one record is a field owned by the wrong lens.
- **Silence across a chunk boundary.** Open, and deliberately left open rather than closed with a field. The dead room only reads as dead against the loud one before it, and that previous chunk is a different call running at the same time as this one. `sound_bed` inheritance would be the mechanism, and taking it would mean chaining this fan-out the way [[state_tracker_agent]]'s is chained — a serial pass over every chunk in the piece, bought for an effect that is real but not load-bearing the way wardrobe continuity is. For now the lens is told it inherits nothing and must not claim otherwise. Sharpest under trailer scope, where the drop between movements is the whole effect and no call can see both sides of it.

## Related

[[Pipeline v1.5]] · [[Context Assembly v1.5]] · [[movement_action_agent]] · [[dialogue_agent]] · [[frame_agent]] · [[atmosphere_agent]] · [[blocking_agent]] · [[state_tracker_agent]] · [[dlgx_agent]] · [[aesthetic_agent]] · [[Comic Page Layout]] · [[Dialogue Coverage]]
