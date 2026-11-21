---
aliases: [frame agent, frame_agent, frames, panels, shot composition]
tags: [type/agent, project/story-atom, plan/v1.5, wave/6]
created: 2026-08-08
updated: 2026-08-09
wave: 6
kind: render
namespace: frame_
model: deepseek-v4
---
# frame_agent

> **The prompt itself:** [[prompts/frame_agent|what this lens is actually sent]] — the role prompt verbatim, its scope overlays, its worked example, and which registries reach it in which segment. This note says why; that one says what.

Wave 6. Fan-out — one call per chunk, in parallel. Composes every picture a scene, a page or a cut takes: one per event, and a second where the moment earns it. 🎞️

> [!abstract] A moment in time, made visible
> `evt_` is the unit of **happening**. `frame_` is the unit of **rendering**. They used to be the same thing and they are not any more, and separating them is the whole point: *how much happens* and *how many pictures it takes* are two different questions, and for as long as one atom answered both, only one of them was ever actually asked. Under a film scope an event takes **one frame, plus a second only where one of three named conditions is met**. Everything a frame needs has still been decided by someone upstream; what is decided here is the composition, and now the emphasis too. It composes; it does not choose what happens.

## Role

Answers **what the viewer sees at each instant, and what they are denied**. It takes a chunk's events in order, the `mov_` each one samples with its phases, the places they happen in with their slices, and the whole `state_` registry, and states the pictures: scale, angle, who is where, what the eye lands on — and where a moment earns emphasis, states the second.

## One event, one picture — and a second that is earned

This used to be a band of one to three and it is not a band any more. **One is the answer**, for most events in most scenes, and it is a complete answer rather than the floor of a range. A second picture is not an allowance hanging off every event; it is emphasis, and emphasis is a difference, so a difference applied everywhere is not one.

**Three conditions earn the second frame and nothing else does**, and the role prompt writes them as tests with discernible answers rather than as a list of shapes:

1. **An action that has to be emphasised** — something the story turns on picked up, put down or handed over. *If this object changed hands off-screen, would anything later in the piece be different?*
2. **A reaction that earns a single portrait** — one subject alone in frame at the instant something lands on them. *Is somebody's answer to this the point of the moment, rather than the thing they are answering?*
3. **An emotional showcase, held close** — the moment stops being about what is done and becomes about what it costs. *Is the visible change here in a face rather than in the room?*

The work the old band existed to license survives untouched: the agent that can *see* the room is still the agent that authors the reverse, where the identity between `evt_` and `frame_` left it writing *this wants a reverse* into an output field nothing downstream read. What is gone is the range. A ceiling of three invited the agent to sit at three, and the run below shows what actually happened instead — it sat at one, forever, and never made the choice at all.

### The second frame is a second instant — and this was a live contradiction

> [!danger] Two pages said two different things about what a second frame is
> The role prompt has always opened *a frame is an instant sampled from a motion*, which licenses a different instant per frame. [[state_tracker_agent]] says the opposite about the same nodes: several frames on one event are *one instant seen three ways, not three instants*, and warns against treating a second frame on one event as a later time. Under a band of *the wide, the detail and the reaction* both readings were arguable, so nothing forced the question.
>
> The three conditions force it. Every one of them names a **later** moment than the frame it accompanies — the hand closing on the object, the face after the line has landed — so the emphasis frame is a **second instant**, and that is now written once, in the role prompt, plainly.

The pair is still one event and one happening: nothing occurs between them that [[chrono_agent]] did not index, no elapsed time is claimed that a `chr_` would have to license, and the two frames are consecutive in `delivery_order` carrying the same `evt_id`. Two instants inside one moment, in the order the viewer meets them — so the two frames name different phases of the motion, the second the later one, and two frames sharing a `motion_phase`, a subject and a scale is the tell that one picture was written twice.

[[state_tracker_agent]] and [[blocking_agent]] both need a line to match this and neither has one yet. State tracking still reads delivery order and still must not re-sort by `evt_`; what changes is that a change across an emphasis pair is *licensed by the phase change* rather than being the rare claim it is currently told to be suspicious of.

> [!warning] The count belongs to `evt_` and to nothing else
> One-plus-earned applies where an `evt_` exists, which is the film scopes — `full-feature`, `feature-length`, `short-film` — because [[beat_agent]] is what mints `evt_` and an event is a unit of *happening* rather than a unit of image. Under **comic** the wave-5 atom is a `panel_`, and a panel **is** a single drawn image: one panel, one frame, and nothing here to earn, because a moment worth a second picture got a second `panel_` upstream and it is counted there. Under **trailer** there is no wave 5 at all — [[cuts_agent]] names shots, and a shot is one picture, so one shot is one frame. `ScopePolicy.frame_unit` reads `evt` · `evt` · `evt` · `panel` · `cut`, and only the first three have a second frame to earn.

## Reads

| # | Item |
|---|---|
| 1 | generic system framing |
| 2 | the normalized source |
| 3 | wave-1 registries — `aes_`, `vis_`, `cul_`, `spc_` |
| 4 | wave-2 registries — `cast_` with `age_`, `loc_` with its wrap, `prop_` with modes |
| 5 | wave-3 and 3.5 registries — `chrono_index`, `dialogue_extract` **with the `dlgx_` lines authored at 3.2**, `state_`, **`mov_`** |
| 6 | the cut so far |
| 7 | **role prompt** — composition, geometry resolution, the failure modes |
| 8 | output mandate |
| 9 | **the chunk slice** — this `scene_`, `page_` or `cut_`, then **the working set** |
| 10 | the ask — one line |

**What it actually needs.** Its chunk's events · `mov_` · the `loc_` wrap · `state_` · `dlg_` and `dlgx_` · `vis_`. The events say what instants these are and in what order the viewer meets them, the movement says what motion each one is an instant *of*, the wrap supplies what is on the side the camera faces, `state_` supplies the **range** of appearances these people have — so the picture is composed knowing what they can look like, without pinning which one — `vis_` supplies the palette roles, and `dlg_` and `dlgx_` supply the lines landing in shot — what the source said, and what [[dlgx_agent]] wrote at 3.2 where it only narrated.

> [!warning] The slice used to name those ids and never resolve them
> Row 9 above promised "its events in order, and for each one its beat, its `mov_`, its `dlg_` and `dlgx_` ids". What segment 9 actually carried was the `scene_` record and its id lists. Every object behind those ids sat roughly a hundred and forty thousand characters earlier, inside segments 5 and 6, and the agent had to retrieve them from the far end of its own context before it could compose anything. The promise was in the prompt and the delivery was not in the payload.
>
> Segment 9 now appends a **working set**: the same objects, joined on the ids the slice already carries. The beats hanging off the chunk with their events, the `mov_` those events sample, the `dlg_` and `dlgx_` lines they deliver, the `state_` entries of the cast present, the `loc_` and `subloc_` wraps of the places involved. It is a join and never a selection — nothing ranked, nothing shortened, nothing scored for relevance — and it is bounded by this agent's own load-bearing column in the roster, which is what finally makes that column operative rather than advisory.
>
> **It duplicates the registries above, and that is the point.** The prefix stays byte-identical so the cache holds; the working set sits at segment 9, which is per-call by construction. Carving the material out of the prefix instead would have saved tokens and un-cached the run.
>
> Ids named in that material that no node declares are listed under `## NAMED AND NOT DECLARED`. Reported, never renamed and never invented — the live run wrote 291 `evt_` objects nested inside `beat_` nodes and no `evt_` node at all, so every event this agent was told to draw resolved to nothing, on all fourteen calls, with `problems: []` on every one.

Three registries answer three different questions about a person and it is worth stating which is which, because a frame that goes to the wrong one composes off a fact nobody wrote. A `state_` is **wardrobe plus surface condition** and nothing else — the coat, the mud, the wet hair, what is carried. The **body** is [[cast_agent]]'s, on the `age_` this frame names, over the `baseline_form` [[species_agent]] declared at wave 1. Build, height, face and hair as a physical fact are never in a `state_` and are not missing from it.

### Fan-out shape

One call per **chunk** — one `scene_` under film, one `page_` under comic, one `cut_` under trailer. That is the same container [[beat_agent]] and [[panel_agent]] fanned out over at wave 5 and the same one wave 7's four lenses pass over, and the sharing is the point of the row rather than a coincidence between three waves.

This used to be one call per `evt_`, and it was the largest fan-out in the system. Two things were wrong with it and only one of them is about the count. A frame authored alone is composed **blind to the frames either side of it**, so a scene came back as a run of individually defensible pictures that did not cut together: what is in the previous frame is what decides whether this one repeats it, reverses on it or cuts away, and no per-event call can see it. And once an event may take a second picture, the emphasis decision is a decision about a *pair* — an instant and the later instant that lands it — which a call holding one moment has no second half to weigh. It is also a decision about the chunk as a whole, since emphasis is a difference between moments and a call holding one moment has nothing to differ from.

> [!note] The two numbers are independent and both moved
> `frame_unit` still says what one frame is a picture **of**. It says neither how many calls carry the frames nor how many frames there are. The earned second answers the second; the chunk answers the first; and reading either off the other is how a scene ends up half-drawn.

Segments 1–8 are byte-identical across the whole fan-out; only the chunk slice and the ask vary. Forty scenes is one cache write and thirty-nine reads, and the frame count no longer has anything to do with the call count. Prime with one call before opening the parallelism. See [[Context Assembly v1.5]].

## Why this one is cheap

> [!important] The most constrained call in the system
> By the time a frame is authored it has been handed the entities, the geometry, the palette, the motion with its phases, the wardrobe and the dialogue ids. There is no cultural judgment left to make and no permanent declaration to get wrong. It is composing inside a fully specified frame, which is exactly the shape a cheaper model handles well — and it is where cost compounds. See the model section of [[Context Assembly v1.5]].

## Ordering — motion at 3.5, frames at 6

The sharpest thing about this note. A frame is an **instant sampled from a motion**. [[movement_action_agent]] authored anticipation → execution → aftermath; this agent chooses which of those to take. Run the two in parallel instead and frames pick moments blind to the action they belong to, while movement describes arcs blind to which of them got drawn — a frame would be sampling a `mov_` that does not exist yet. So the requirement is only this: every motion finished before the first frame is composed.

That was originally satisfied *adjacently*, as **6a then 6b** — movement immediately before frames, bought with one extra prefix segment. Motion moved to **3.5** instead, and the argument above survives the move untouched, because 3.5 is still before 6. What the move bought on top of it is why it happened: at 3.5 motion is authored **before scope branches at wave 4**, while the pipeline is still shared, so it is scope-independent for free. A trailer has no beats and no events and skips wave 5 entirely, and it still gets motion. Under 6a/6b motion would have been authored inside whichever branch reached wave 6, and every scope would have had to earn it separately. See [[Context Assembly v1.5]].

## Geometry is resolved, not asked for

A camera declares a bearing and the answer is already written. `view: rad_180` in `subloc_countinghouse` resolves against that room's radial set and returns what is on that side — no model in the lookup, no invention at the point of use. **Orbital** for a camera outside a place, circling it; **radial** for a camera inside it, turning. Anchored on the structure — `facing` and `entrance` — never on a compass, because a counting house has no north wall a camera cares about. This is [[Frame Geometry]], and [[location_agent]] wrote the answers at wave 2.

A place that **changed** resolves by exactly the same rule. Where a `loc_` carries `variants[]` — a building that burned, a wall that came down — each variant holds the coordinate span over which that base state applies, and the variant whose span contains this frame's event is the one that applies. The frame does not choose it and does not ask for it: it cites an event, and the variant is already decided. A frame standing in a building that burned at `chr_0002` gets the burned building. Same shape as the bearing — declare, and the answer is already written.

### One frame, one view

A frame carries **exactly one** `view`: one of the six 60° slices of one place, orbital outside or radial inside. Not two, not a span across a boundary, not absent. The slice is the base the picture composes against, and a base that is two bases is not a base.

### And the view is an **edge**

The frame does not merely name the slice in a field. It **emits an edge** from itself to the view it faces, so the geometry is traversable in the store rather than parseable out of prose. In every frame's `edges[]`:

```
{"to": "<subloc_ or loc_ id>", "type": "views", "view": "rad_180"}
```

The `view` field stays on the frame as well, and the duplication is deliberate — the same shape as [[chrono_agent]]'s `participants[]`, which repeats structurally the ids already written inline in its bullet. **The field is what the frame composes against; the edge is what makes it queryable.**

> [!important] Why it has to be an edge and not only a field
> *Which frames face `rad_180` of the counting house* becomes one query instead of a scan over every composition in the piece. That is exactly what [[blocking_agent]] needs at wave 7, where screen direction is checked across a chunk and the frames sharing a slice are the ones sharing a wall to measure against. It is also what makes marked staleness reach frames at all: staleness is computed from the edges, so a re-run of one location's wrap marks **exactly** the frames that drew it and nothing else. A view named only in a field is invisible to the edge walk that computes blast radius. See [[Architecture v1.5]].

### A frame cannot span two slices

The constraint the one-view rule creates, stated as a rule rather than left implicit, because implicit is where it gets broken. Two people on opposite sides of a room are in two radial slices, and one frame cannot hold both as its base.

It resolves the way wave 6 resolves everything: the frame **nominates** the slice its camera faces, and that slice's wrap is what it composes against. What is on the other side is out of shot, and saying so is composition rather than loss — consistent with the directive below that a frame which needs something the slice never had is facing the wrong way.

#### And where the picture genuinely needs both sides, that is two frames — which is now this agent's call

The sharpest consequence of separating `evt_` from `frame_`, so it is worth walking rather than asserting.

Under the identity this was a dead end dressed as a rule. Two people on opposite sides of a room want two pictures; two pictures are two frames; the frame count was settled by whoever minted the event. So the one agent in the system that could *see* the room was the one agent that could not act on what it saw. It nominated a slice, called the other half out of shot, wrote *this wants a reverse* into its output, and emitted one frame — and nothing downstream read that sentence, because nothing downstream was watching for it. The geometry knew the answer and there was no field to put it in.

Now the agent authors both. Where a moment has earned its second picture and that picture faces the other way, the honest answer is **two frames, one per slice** — each with its own single `view`, each emitting its own `views` edge, both naming the same `evt_id` — and this agent may write exactly that.

> [!important] The geometry says how, the conditions say whether
> The earlier draft of this note had the slice count *deciding* the frame count — *count the slices the moment genuinely needs, and that is the frame count* — and under the three conditions that is one answer too many. Wanting to see both sides of a room is not one of the tests, and the ordinary answer to it is the ordinary answer: nominate the slice, name the other side as out of shot. What the one-view rule still does is tell the agent that an **already earned** second picture cannot ride inside the first — a reaction that earns a portrait, belonging to somebody standing in the opposite slice, is a second frame earned by the reaction and separate because of the slice.

**Two slices needed is how a second picture is composed. It is not what buys one.** Two slices available is nothing at all. *Out of shot* is still a decision rather than a loss and still the right answer most of the time. See [[#Two failures in opposite directions, and only one of them has ever happened]].

### Detail shots carry a view too

A close on a ledger's spine is still in a place. It still needs a side of that place for [[atmosphere_agent]] to put the light on at wave 7, so it carries a `view` and emits the edge like any other frame. Naming the slice a detail sits in is not inventing geography — it is pointing at geography [[location_agent]] already wrote.

## Emits

| Field | Contents |
|---|---|
| `frame_id` | `frame_scene_0012_0001` |
| `evt_id` | the event this frame draws — several frames may carry the same one |
| `location` | `loc_` / `subloc_` |
| `view` | which orbital or radial slice the camera faces — **exactly one**, the resolved base |
| `edges[]` | the `views` edge — this frame to the `loc_` or `subloc_` whose slice it faces |
| `shot` | scale — `wide` · `full` · `medium` · `close` · `detail` |
| `angle` | height and tilt relative to subject — level, low, high, over-shoulder |
| `subjects[]` | who is in shot — `cast_` **at** an `age_`, plus `xtr_` and `crd_` ids. The person and the life stage, never the `state_` |
| `props[]` | the `prop_` ids in shot — the object, never the `mode_` |
| `motion_phase` | which phase of which `mov_` this instant samples |
| `composition` | what sits where, in relation — not coordinates |
| `dialogue[]` | the ids delivered in this frame — `dlg_` or `dlgx_`, whichever the atom above it placed |
| `focus` | what the eye is meant to land on |
| `palette_roles[]` | which `vis_` roles are present, and where |

### It names who is in the picture, not what they look like

The boundary that reads as a duplication and is not, so it is worth stating flatly. A frame names **who** is in it and at **what age**. **What they look like at that moment** is assigned later, across the whole chunk, by the lens that can see the chunk — [[state_tracker_agent]] at wave 7, which owns which `state_` each person is in and which `mode_` each prop is in.

That ownership is structural rather than tidy, and holding the chunk does not dissolve it. Continuity of appearance is a property of the **finished** sequence: the order that settles the answer is the delivery order, and while wave 6 is still writing, that order is the thing being produced rather than something available to read. A pin chosen mid-authoring is chosen against a run that is not the run it ends up in. Wave 7 arrives after every frame in the chunk exists, reads them back in settled delivery order, and answers once.

So a frame that pinned a `state_` would be authoring a wave-7 lens's field. Wave 7's four lenses run in parallel with no merge step precisely because their field sets are disjoint and nobody else writes into them; a state written here does not win the argument, it just leaves two disagreeing answers on the same node.

> [!note] Reading the registry is not authoring it
> This agent reads `state_` **in full**, and that reading is how it knows who it is drawing — half-blind composition is the real cost of the boundary and it is paid knowingly. Under film and comic scope the atom above it also arrives carrying a `cast_age_state` and a `prop_state` from wave 5, and the frame composes **against** that appearance. It simply does not copy the pin onto its own node. Knowing what she could look like is what makes the picture possible; deciding which one is true here is what it hands on.

### What it does not carry

Atmosphere, light and weather; sound; blocking continuity; state assignment. All four are patched at wave 7 by [[atmosphere_agent]], [[sfx_agent]], [[blocking_agent]] and [[state_tracker_agent]]. The frame is authored as a **neutral base composition** and lensed afterwards — the same principle as location slices being neutral base state with atmosphere overlaid, applied one level down.

## Canon

One namespace, **owned by the chunk** and delivery-ordered inside it. The last id the pipeline mints, and by a long way the most numerous.

| | |
|---|---|
| Prefix · form | `frame_` · owned by the chunk · delivery |
| Good | `frame_scene_0012_0001` — a picture `evt_beat_scene_0012_0003_0001` takes: Ren on the harbour steps, ledger under his arm |
| Bad | `frame_0913` — a bare ordinal, which every call of this fan-out counts to on its own |
| Bad | a `frame_` with no event or shot standing behind it |
| Tags | `wave/6` `kind/render` `scope/` `authored_by/frame_agent` `locked/` |

> [!danger] The bare ordinal was not survivable and the run proved it
> `frame_` was a global ordinal in delivery order, and this agent fans out one call per chunk. Fourteen parallel calls each minted `frame_0001, frame_0002…` off its own local counter, because none of them can see its siblings; the store correctly read each re-used cid as a **new version** of that node, so every call's frames superseded the last call's. **212 nodes emitted, 70 survived, `frame_0001` written eleven times, and every one of those calls reported `problems: []`.**
>
> "One lens owns one namespace, so a parallel wave is safe" was never wrong and was never enough: one agent **name** owns the namespace, and a fan-out puts dozens of blind **instances** of it in there at once. The id is now the chunk's id in full, then the frame's zero-padded place inside it — `frame_` + `scene_0012` + `_0001` — which is an id no other call in the fan-out can reach, because no other call was handed `scene_0012`.
>
> Where the frame lands in the finished piece is `delivery_order`, a field. Identity answers *which picture is this*; order answers *where is it seen*. They were one datum and they cannot be: a call handed one scene can count inside that scene and cannot know the piece-wide position, so an id encoding the piece-wide position was an id no call in the fan-out could mint correctly.

The rule that used to bite here was that the sequence was not this agent's to invent: `frame_` tracked `evt_` one to one and in the same order, so counting the events counted the frames. **That is gone.** What replaces it is weaker in one direction and exactly as strong in the other, and the asymmetry is the design rather than a compromise.

`frame_` is still **delivery-ordered** and a position is still never reused. What it no longer does is parallel `evt_`. `frame_scene_0012_0001` is not the picture of `evt_beat_scene_0012_0003_0001` by arithmetic, and no arithmetic recovers either id from the other — the correspondence is **carried rather than implied**. Every frame names its `evt_id`; several frames may name the same one; and every `evt_` must be named by at least one frame.

That last clause is the check that replaces the identity, and it is a set difference readable with no code behind it: take the events in the cut, take the `evt_id`s the frames cite, subtract. **An `evt_` no frame names is an event nothing draws** — a moment the story spends time on and the piece never shows — and that is a dropped moment, not compression. It fails silently under the old reading too, but under the old reading nobody had to look, because the counts matching *was* the check. Now the counts do not match by construction, so the containment is what has to be read instead.

The other direction needs no check. Two frames on one event is a decision the agent is entitled to make, and the three conditions are what bound it.

Under **comic** the atom above is a `panel_` and a panel *is* one drawn image, so there `frame_` does still track the atom one to one, in reading order. Under **trailer** there are no beats and no events at all: [[cuts_agent]] names shots, a shot is one picture, and `frame_` tracks the shot sequence in the cut's order.

Full grammar: [[Canon and Naming v1.5]].

## Prompt engineering

### Two failures in opposite directions, and only one of them has ever happened

**Every event claiming emphasis** is the failure a stated allowance produces. A second picture is visibly available, so it gets taken — a detail here, a reaction there — because coverage feels like thoroughness. The result is a piece with **no emphasis**: everything covered the same way, nothing singled out, and the moment that genuinely needed the portrait looking exactly like the moment that did not. Uniform coverage is uniform pacing one level down, and it can sit perfectly inside any band while reading as a flat line.

It is the same flatness [[Comic Page Layout]]'s `panel_framing_flat` catches one medium over, arriving through a different door. There it is four consecutive panels holding the same people and the camera visibly stuck; here it is every event getting the same treatment and the camera visibly *unstuck*, which looks like the opposite and reads the same.

> [!danger] The other direction is not hypothetical — it is what the only run did
> The live feature composed **377 frames over 378 events**: a flat one to one, under a band that permitted three. Not one moment in an entire piece was judged worth a second look. Not one action emphasised, not one portrait taken, not one close held on a face. **The mechanism has never been switched on**, which is why the correction is a set of tests rather than a wider band — a range the agent will not use is not an instruction.

Both failures are the same failure with the default flipped. One answers *two* without deciding and the other answers *one* without deciding, and neither is a judgment. This is the only call in the system that can make it: it holds the whole chunk, in order, with the motions phased and the lines placed, and nothing above it can decide this while nothing below it will revisit it.

Directive: *run the three tests on each event, let most events fail them, and say in the frame which test the second picture passed.* Write it into `composition` or `focus`, in the frame itself. A second frame with no stated job is emphasis **spent** rather than earned.

It compounds with the failure immediately below, which is why that one matters more now and not less. The illustrated sentence restates the prose once; handed a second frame, the same instinct restates it twice and calls the result coverage.

### Failure: the illustrated sentence

The characteristic failure and it looks like competence. Given *"Ren sets the ledger on the counter and does not let go"*, the agent returns a medium shot of Ren setting the ledger on the counter and not letting go. The description has been restated with a camera word bolted on. Nothing was decided — the picture is whatever the prose already was.

Directive: *a frame is a choice about what the viewer sees and what they are denied. State what is out of shot as deliberately as what is in it.* A detail on the hand that will not release, with Ren's face out of frame, is a decision. The medium two-shot is a transcription.

### Failure: reaching for the wrong instant

With a phased `mov_` supplied, the frame should take the moment that **reads** — and that is usually not the middle one. The blow is less legible than the flinch. Anticipation carries intent; aftermath carries consequence; execution is frequently a blur that the eye cannot parse and the prose only named.

Directive: *name the phase you are sampling and say why that instant is the picture. Where the phase you want is `anticipation` or `aftermath`, take it.*

### Failure: inventing geometry

If the camera faces `orb_180` and the location's back is a blank wall of tarred board, the frame gets a blank wall of tarred board. It does not get a window because a window would compose better. The slice supplies what is there; the frame arranges what it was given.

Directive: *the wrap is the answer, not a prompt. A frame that needs something the slice never had is facing the wrong way.*

### Comic scope: panel = frame

One panel is one frame, in reading order within its beat, and the earned second frame does not reach here — there is nothing to earn, because a panel already *is* a single drawn image and the emphasis decision was made when [[panel_agent]] decided how many panels the page holds. `shot` and `composition` are what the panel contains; how panels sit on a page is [[Comic Page Layout]], which reads this output rather than producing it.

### Reference versus delivery

Naming a prop in `composition` is referring, and prose is right. Putting a line on screen is delivering, and that is a `dlg_` id in `dialogue[]`. Say it explicitly or the agent pointer-ifies its own composition notes and the frames stop being readable.

## Must not

- ❌ author or reword a spoken line — `dlgx_` belongs to [[dlgx_agent]] at wave 3.2; carry either namespace as an id and change neither
- ❌ set light, weather, hour or mood — [[atmosphere_agent]] at wave 7
- ❌ author sound — [[sfx_agent]] at wave 7
- ❌ resolve screen direction or eyeline continuity across frames — [[blocking_agent]] at wave 7
- ❌ author motion — [[movement_action_agent]] at 3.5; a frame samples `mov_`, it does not extend it
- ❌ invent what is on a side of a place, or choose which `variants[]` entry this is — [[location_agent]] wrote the wrap and the spans the variants hold over
- ❌ carry two views, or a view spanning two slices — one frame faces one slice; the other side is out of shot
- ❌ emit a frame with no `view` and no `views` edge — a detail close included
- ❌ change a supplied `state_` — [[states_agent]] owns the namespace, at 3.5, and what it holds is wardrobe and surface condition
- ❌ read a body out of a `state_`, or expect one to be there — build, height, face and hair as a physical fact come from `cast_` at the named `age_`, over the `baseline_form` in `spc_`
- ❌ pin which `state_` a subject is in, or which `mode_` a prop is in — [[state_tracker_agent]] assigns both at wave 7, across the whole chunk in delivery order; name the `cast_` and the `age_`, name the `prop_`, and stop there
- ❌ leave an `evt_` undrawn — every event is carried by at least one frame, and an event no frame names is a moment nothing shows
- ❌ take a second picture of an event meeting none of the three conditions — the default is one, and the second is earned rather than allowed
- ❌ author a third picture of one event — two is where the choosing ends, and past it the agent is sampling
- ❌ author a second frame for a `panel_` or a shot — a panel and a shot are already single images; the second picture on those mediums is a second atom, authored upstream
- ❌ take a second frame without saying what it is for — name the condition it met, or it is emphasis spent rather than earned
- ❌ write the second frame as the same instant as the first — two frames of one event are two instants of one motion, naming different phases, in delivery order

## Open

- **Does the frame choose its own `view`?** Or does a bearing arrive from movement or blocking? Leaning: **the frame chooses**, and [[blocking_agent]] checks continuity across the scene afterwards. A per-frame agent has the composition in view; a scene-chunk agent has the continuity in view. Let each decide what it can see.
- **Repeat views.** Ten frames facing `rad_180` in one scene should not each re-describe the same wall. Possibly the base is referenced once and only the difference is composed. The `views` edge makes the ten findable, which is the half of this that is now solved.
- **Two pages downstream still carry the old reading of the pair.** [[state_tracker_agent]] says several frames on one event are *one instant seen three ways, not three instants* and treats a change across them as a rare claim to be suspicious of; under the three conditions the emphasis pair **is** two instants, and a change across it is licensed by the phase change like any other. [[blocking_agent]] describes bodies inside frames that may now be a before and an after of one action rather than two angles on one instant. Neither page has been edited to match — both are separate work, and until they are, the emphasis pair is described one way at wave 6 and another way at wave 7.
- **Does anything read the realised emphasis rate back?** The landing report computes frames per unit minus one, so a run that never earns a second picture is now visible as `0.00` rather than invisible. Whether a rate of zero across a whole feature should be a finding at the wave-7 gate, or stay a figure on a page somebody reads, is undecided — and it is exactly the shape of the question `grain_check` answered one wave up.

Two questions that stood here are closed above. **Multi-subject framing when the slice does not contain everyone** is answered by [[#A frame cannot span two slices]] — and answered twice over, because the answer changed. The camera still nominates one slice and the rest is still out of shot; but where the moment has *earned* a second picture and that picture faces the other way, this agent authors both. **Detail shots with no location** is answered by [[#Detail shots carry a view too]]: they carry one, because wave 7 needs somewhere to put the light.

## Related

[[Pipeline v1.5]] · [[Context Assembly v1.5]] · [[movement_action_agent]] · [[beat_agent]] · [[panel_agent]] · [[cuts_agent]] · [[location_agent]] · [[blocking_agent]] · [[atmosphere_agent]] · [[sfx_agent]] · [[state_tracker_agent]] · [[Scope]] · [[Frame Geometry]] · [[Appearance States]] · [[Comic Page Layout]] · [[Atmosphere]]
