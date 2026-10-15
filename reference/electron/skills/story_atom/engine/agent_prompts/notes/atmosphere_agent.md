---
aliases: [atmosphere agent, atmosphere_agent, weather lens, light and hour, condition overlay]
tags: [type/agent, project/story-atom, plan/v1.5, wave/7]
created: 2026-08-08
updated: 2026-08-08
wave: 7
kind: render
namespace: none — patches `light` / `weather` fields on `frame_`
model: grok-4.3
---
# atmosphere_agent

> **The prompt itself:** [[prompts/atmosphere_agent|what this lens is actually sent]] — the role prompt verbatim, its scope overlays, its worked example, and which registries reach it in which segment. This note says why; that one says what.

Wave 7. Fan-out — one call per chunk, in parallel with the other three lenses. Patches the condition a chunk's frames happen under. 🌦️

> [!abstract] The exclusion upstream and the overlay here are one design
> [[location_agent]] wrote its orbital and radial slices as **neutral base state** — permanent fixtures and lasting geography, with weather, light, hour and mood explicitly forbidden. That prohibition was never about tidiness. It exists so the same counting-house can be reused at noon and at midnight, and **this agent is what supplies the difference.** Delete this lens and the rule upstream becomes an arbitrary deprivation; delete the rule and this lens has nothing left to vary.

### The chunk is the scope's container

| Scope | Chunk |
|---|---|
| film | one `scene_` |
| comic | one `page_` |
| trailer | one `cut_` — the trailer has no scenes, so a cut movement is the unit |

The chunk has to be the largest unit over which this lens's continuity claim is checkable, and for atmosphere that claim is **the light is continuous within, and free to change between**. A film scene, a comic page and a trailer's cut movement are each a span the sun is expected to stay put across. Same lens, same application, different unit.

> [!note] The trailer case is the interesting one
> A cut movement deliberately juxtaposes non-contiguous material, so one movement may legitimately hold a night shot beside a noon one. Continuity *within* the movement still means something — one condition the movement sits under, or one deliberate progression through it. Continuity *across* movements should generally not be enforced, and this lens is not the one that could enforce it — see the handoff section below. Under trailer scope the condition is a rhythm decision rather than a weather report.

## Role

Answers **what condition is this chunk happening under — hour, light, weather, air, temperature — and how does that bend the look**. It patches existing `frame_` nodes and authors no frames of its own. Every field it writes is a property of the moment, never of the place.

## Reads

| # | Item |
|---|---|
| 1 | generic system framing |
| 2 | the normalized source |
| 3 | wave-1 registries — `aes_` **with its `restraint`**, `vis_` **with its palette roles** |
| 4 | wave-2 registries — `loc_` with its wrap, `cast_`, `prop_` |
| 5 | wave-3 registries — `chrono_index`, `state_` |
| 6 | the cut so far — the authored frames |
| 7 | **role prompt** — condition, overlay, the failure modes |
| 8 | output mandate — a patch shape, not a node shape |
| 9 | **the chunk** — this `scene_` / `page_` / `cut_`'s frames in order, then **the working set** |
| 10 | the ask — one line |

**What it actually needs.** The chunk's frames · `aes_` and `vis_` · the chunk's `chr_`. The frames are what it patches, `aes_`/`vis_` say what register the condition has to be rendered inside, and `chr_` is the only thing that says what hour it is and how long since the last chunk. The source matters for the same reason it matters to [[blocking_agent]]: stated weather lives there and nowhere else.

> [!info] The working set at segment 9, and the row range that is not there
> Row 9 used to promise a **source row range** for the chunk and nothing assembled one. It is gone from the claim rather than computed — see [[blocking_agent]] for why — and the source is at segment 2, whole and at full width, on every call.
>
> What segment 9 does now append is a working set: the chunk's `chr_` events, **resolved** from the ids the chunk and its frames already name. A join, never a selection, bounded by this lens's load-bearing column in the roster. It duplicates the registries above deliberately: the prefix has to stay byte-identical for the cache to hold, and segment 9 is per-call by construction.

### Three tiers of visual register

| Tier | Agent | Wave | Scope |
|---|---|---|---|
| the register | [[aesthetic_agent]] | 1 | the whole piece — what it looks like and what it refuses |
| the spec | [[visuals_agent]] | 1 | executable — palette roles, contrast, light behaviour, texture |
| **the variation** | **atmosphere** | **7** | **per chunk — this hour, this weather, this light** |

Carried from v1's [[Atmosphere]] channel, which sat high in the DAG and **cascaded down** into everything below it. Now it patches at the end instead. Same content, opposite direction: a cascade forces every downstream node to carry a condition it may not want, a patch lands only where a condition applies.

## Emits

Patches, per frame:

| Field | Contents |
|---|---|
| `hour` | time of day — the hour the light is doing, not the clock |
| `light` | sources, quality, direction, hardness |
| `shadow` | what shadows do here, and how deep |
| `weather` | the condition, and **whether it is visible in this frame or only felt** |
| `temperature` | as it shows on bodies and surfaces — breath, sweat, damp, stiff hands |
| `air` | dust, smoke, mist, clarity — what the light has to travel through |
| `mood` | the emotional register of the light. One line |
| `palette_shift` | how this condition bends the `vis_` roles |
| `inherited_from` | per channel, which layer supplied it — the room, the chunk, or the `chr_` hour standing behind a windowless one |

### Chunk-level, authored once and inherited by the frames

| Field | Contents |
|---|---|
| `scene_condition` | the establishing state — the sentence the whole chunk sits under |
| `progression` | does the light change across this chunk |

### What the chunk before this one hands it: nothing

> [!danger] Field ownership answers who may write; data dependency answers when they may run
> Two axes, and wave 7 was designed as though the first had settled the second. Disjoint fields are why four lenses can patch one `frame_` at once; they say nothing about one call needing another call's answer first. Every chunk of this lens runs at the same time as every other, so a call is handed no predecessor at all — and it had a `continuity_from` field asking it to record what it inherited from the one before it.
>
> That field is **removed**. It could only ever have been filled by a guess, and a guess in a continuity field is worse than a blank because it reads as a handoff. The claim this lens makes is that the light is continuous **within** a chunk and free to change **between** chunks, which is precisely the claim that needs no inheritance: what dates a chunk is its `chr_`, and `chr_` is in the payload in full at segment 5.
>
> `chunk_handoff: none` in [[Agent Roster v1.5]]. Contrast [[state_tracker_agent]], whose handoff is a predecessor call's own answer and whose fan-out is therefore chained, and [[blocking_agent]], whose handoff is a frame wave 6 had already written and which stays parallel.

### A windowless interior inherits the hour, and records that it did

A cellar has a condition and no window to date it, and the tempting answer is to leave `hour` empty. It is the wrong one, and the cascade in [[Atmosphere]] already holds the right one: the narrower layer wins, with `inherited_from` recording which layer supplied each channel. So the cellar's `hour` comes from the chunk's `chr_`, and `inherited_from` says the room itself did not supply it.

> [!important] An empty field cannot say why it is empty
> Two things are lost by leaving `hour` unstated. Downstream can no longer tell an **unknowable** hour from an **unwritten** one — a room with no window and a chunk nobody got to look identical, and only one of them is a defect. And a scene in a cellar still knows it is three in the morning, which is exactly what a character climbing out into dawn needs. Inherit the hour, mark where it came from, and let `light` carry the fact that the room never sees it.

### `progression` is the field that earns the chunk grain

Most chunks have none — an afternoon is an afternoon for all nine of its frames, and `scene_condition` covers it. The ones that do are **structural**: a sunset, a lamp burning out, a fire taking hold, a squall arriving over the harbour. Those have to be paced *across* the frames, warmest at frame two and gone by frame eleven, and only an agent holding the whole chunk can pace them.

This is the same argument as screen direction on [[blocking_agent]]. Light and weather want to be **continuous within a chunk and free to change between them**. A per-frame agent produces a scene where the sun moves at random; a whole-piece agent produces one where it never moves at all.

### `palette_shift` is the load-bearing link to `vis_`

[[visuals_agent]] authored the palette as **roles** rather than raw values, and this is one of the reasons why. The `accent` under sodium light is not the `accent` at noon — but it is still the accent, still doing the same job, still the colour that means something when it appears. A role bends under a condition; a hex code just becomes a different hex code and the scheme quietly stops being a scheme.

> *Ren's cuff-thread is the `accent` at noon: one warm line against harbour grey. In the lamplit counting-house it is nearly the ground colour, and the `signal` has to do the work instead.* That is a `palette_shift`, and it is unwritable without roles.

### Why this is not a cheap-model call

Wave 5 (beat, panel) and wave 6 (frame) run on **DeepSeek V4** because they elaborate a supplied list under a band, with every decision already made upstream. This lens is doing something else: reading `restraint` against a condition it is about to author, deciding whether a source stated the weather or only implied it, and pacing a `progression` across a chunk so the light arrives and leaves in the right places. That is judgment held across a span, not filling in, and it is why atmosphere runs on **grok 4.3** with the other three wave-7 lenses.

## Canon

It mints nothing. Every id it touches belongs to somebody else; what it writes are patches onto `frame_` nodes [[frame_agent]] has already composed.

| | |
|---|---|
| Namespace | none — patches fields on `frame_` |
| Owned fields | `hour` · `light` · `shadow` · `weather` · `temperature` · `air` · `mood` · `palette_shift` |
| References | every namespace, and mints in none |
| Tags on a patch | `wave/7` `kind/render` `scope/` `authored_by/atmosphere_agent` `locked/` |

The equivalent of a namespace for a wave-7 lens is its **field set**, and the rule is the same one: one lens owns one field. A squall comes in over the harbour and this file writes the rain, the flat light off the water and the cold on Ren's hands. It does not write the sound of that rain, which is `ambience` and belongs to [[sfx_agent]], and it does not write him turning his back to it, which is `facing` and belongs to [[blocking_agent]]. A patch outside its own fields is invalid exactly as minting another agent's id would be.

Full grammar: [[Canon and Naming v1.5]].

## Prompt engineering

### Failure: weather as mood decoration

The characteristic failure. Rain because the scene is sad. Wind on the argument, gold light on the reconciliation, a cloud crossing the sun at the bad news. Every instance is individually defensible and collectively the piece becomes an illustration of its own emotions.

Directive: *atmosphere is a physical condition of a place at an hour. If it is doing emotional work the story did not establish, it is illustration.*

The second-order version is subtler and worse. Cranking every scene to a striking condition — storm, golden hour, fog, fog again — until nothing is ordinary. Then the piece has no baseline, and the one scene that genuinely needs weather has nowhere left to go. An ordinary flat grey afternoon is a decision, and it is the decision that makes the storm mean anything.

### Failure: contradicting the source

If the source says it is raining, **it is raining.** This agent supplies what was left unstated; it does not overrule what was stated. The chunk carries a source row range for exactly this reason — attested weather, attested hour, attested light all live there, and an agent that skips the rows and invents a condition will produce a beautiful dusk over a scene the author set at dawn.

Where the source states a condition, the patch records it and cites the range as **extent**. Where it does not, the patch supplies one and says so.

### Failure: drifting from `restraint`

[[aesthetic_agent]]'s `restraint` field names what the look **refuses** — no lens flare, no rain-on-glass, never a silhouette against a sunset. A chunk-level agent will reach for the refused thing precisely because it is locally striking and the refusal is a whole-piece decision that this call only sees as one line near the top of its payload.

Directive: *read `restraint` before authoring any condition. The refused image is the one you will want, because it works in this scene and costs the piece.*

### Condition is not architecture

The line back to [[location_agent]]. *Tarred board, a low ceiling, a counter worn pale at one end* — that is the slice, and it is there at every hour. *Lamplight raking along the counter, the pale end catching* — that is this agent. An agent that starts describing what the room is made of has stopped doing atmosphere and started rewriting a wrap it does not own.

## Must not

- ❌ describe fixtures, architecture or lasting geography — [[location_agent]]'s slices, and they are deliberately neutral
- ❌ patch position, facing or eyeline — [[blocking_agent]], same wave, other field
- ❌ patch sound, including rain-on-roof and wind — [[sfx_agent]], same wave, other field
- ❌ change `shot`, `angle`, `view` or `focus` — [[frame_agent]] at wave 6
- ❌ redefine a `vis_` role — it bends them per scene, it does not rename or replace them
- ❌ author a frame for a condition that deserved one — a storm breaking gets no new frame here
- ❌ contradict a stated `chr_` hour to get better light
- ❌ leave `hour` unstated because the interior has no window — a cellar inherits the hour its chunk's `chr_` supplies and records that it inherited it; an empty field cannot tell an unknowable hour from an unwritten one

## Open

- **Before or after [[blocking_agent]], or truly parallel?** Leaning **parallel** — the fields are disjoint and neither reads the other. But light and position genuinely interact: *who is lit and who is in shadow* is arguably composition, not weather, and this lens will want to say it. Flagging the seam rather than resolving it. The narrow fix is that atmosphere patches the **scene's** light and blocking patches **bodies**, with lit-versus-shadowed left to whichever runs second — which means it is not truly parallel after all.
- **Does atmosphere belong to a scene, or to a location-at-a-time?** A scene that revisits the counting-house an hour later is one scene with two conditions; two scenes in the same room an hour apart should share continuity but not state. Leaning: the unit is the chunk, with the chunk's `chr_` carrying the link — `continuity_from` used to be the answer here and it was never handed anything to fill it. A `loc_` × `chr_` key would model it more honestly.
- **Does `progression` belong here or in the cut?** A sunset pacing across nine frames is arguably a scene-structural decision that [[scene_agent]] should have made at wave 4, with this lens only rendering it.

## Related

[[Pipeline v1.5]] · [[Context Assembly v1.5]] · [[location_agent]] · [[aesthetic_agent]] · [[visuals_agent]] · [[frame_agent]] · [[blocking_agent]] · [[sfx_agent]] · [[state_tracker_agent]] · [[chrono_agent]] · [[Atmosphere]]
