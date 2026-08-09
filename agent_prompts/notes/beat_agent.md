---
aliases: [beat agent, beat_agent, beats, events, the renderable atoms]
tags: [type/agent, project/story-atom, plan/v1.5, wave/5]
created: 2026-08-08
updated: 2026-08-08
wave: 5
kind: compose
namespace: beat_, evt_
model: deepseek-v4
---
# beat_agent

Wave 5. Fan-out — one call per scene, in parallel. **Film scopes only.** Opens a scene's grouped events out into what actually happens, in order. 🥁

> [!abstract] An event is the unit of happening, not the unit of rendering
> v1 carried these as one object and v1.5 pulls them apart. An `evt_` is what **happens**; a `frame_` is a **picture of it**, and [[frame_agent]] gives one event between one and three of them at wave 6. Separating them is the point: how much *happens* and how many *pictures it takes* are two different questions, and while a single atom answered both, only one of them was ever actually being asked. What survives the correction is that `evt_` is still where cost is decided — every event you author buys at least one frame, and events remain the lever every density argument downstream is really about. What is gone is the arithmetic: **the event count is the floor on the frame count, three times it is the ceiling, and it is no longer the frame count itself.**

## Role

Answers **what actually happens inside this scene, in order, at the resolution the band asks for**. It does not decide *what* happens; [[chrono_agent]] did that at wave 3 and [[scene_agent]] grouped it at wave 4.

What it does is **expand**. The `chr_` ids its scene wraps are what the story *tells* — the events as the source recounts them, at whatever grain the prose reached for. An `evt_` is what actually *happens*, at the grain a picture can hold. One indexed event opening into three instants is the ordinary case rather than an overreach: *she refuses him and walks out* is one thing the story tells and three things that happen. Going the other way — one `evt_` per `chr_`, straight down the supplied list — is not fidelity. It is the expansion skipped, and it leaves wave 6 composing a picture of a summary.

This note used to under-describe that job, and the reason is worth naming: while an event and a frame were the same object it was possible to argue about density for pages without ever stating what the grain of an event was, because *an event is a frame* stood in for it. They are two objects now, so the grain has to be said out loud. **The grain is what one picture can hold.** How many pictures that moment then gets is [[frame_agent]]'s decision, inside a band of one to three.

## Which branch this is

Wave 5 is **scope-sensitive**, like wave 4 above it.

| Scope | Wave 4 | Wave 5 |
|---|---|---|
| full-feature · feature-length · short-film | [[scene_agent]] | **`beat_agent`** |
| trailer | [[cuts_agent]] | *skipped* — a cut emits shots directly |
| comic | [[page_agent]] | [[panel_agent]] |

The comic identity — beat = page, event = panel — is no longer handled here. [[panel_agent]] owns it, because a page is composed as a whole, which is a different call shape entirely.

## Reads

| # | Item |
|---|---|
| 1 | generic system framing |
| 2 | the normalized source |
| 3 | wave-1 registries |
| 4 | wave-2 registries — `cast_` with `age_` and `state_`, `loc_` with its wrap, `prop_` with modes |
| 5 | wave-3 registries — `chrono_index`, `dialogue_extract` **with the `dlgx_` lines authored at 3.2**, `narrative_registry` |
| 6 | the cut so far — the full scene set from wave 4, plus the `mov_` registry from 3.5 |
| 7 | **role prompt** — beat authoring, the band, the failure modes |
| 8 | output mandate |
| 9 | **the scene slice** — this scene and its band, then **the working set** |
| 10 | the ask — one line |

**What it actually needs.** Its scene · `chr_` · `dlg_` · `nar_` · `mov_`. The scene supplies the boundary and the disclosure summary, the `chr_` ids supply the material, the dialogue extract supplies the lines it places, the threads say what each moment is serving, and the movement registry supplies the motion the events are instants of.

> [!info] The working set at segment 9
> Row 9 used to name the scene's `chr_`, `dlg_`, `dlgx_` and `mov_` **ids** and stop there, leaving the objects behind them a hundred thousand characters up the payload. Segment 9 now appends a working set: those same objects, resolved. It is a join on ids the slice already carries and never a selection — nothing ranked, shortened or scored — and it is bounded by this agent's load-bearing column in the roster, which is what makes that column operative rather than advisory. It duplicates the registries above deliberately, because the prefix has to stay byte-identical for the cache to hold and segment 9 is per-call by construction.

### Fan-out shape

One call per scene, launched in parallel, because **scenes are independent once segmented**. Segments 1–8 are byte-identical across the whole fan-out; only the scene slice and the ask vary. Forty scenes is one cache write and thirty-nine reads. Prime the cache with one call before opening the parallelism; see [[Context Assembly v1.5]].

## Why this one is cheap

> [!important] The live experiment
> This is the model assignment worth measuring. Beats decide **density** and **what gets dramatised**, which is real judgment — not the mechanical filling-in that wave 6 does. But the event list, the band and the scene are all supplied, so the judgment is **bounded** on every side. Run it cheap, measure scope drift, promote it if it drifts. See the model section of [[Context Assembly v1.5]].

## Emits

### Beats

| Field | Contents |
|---|---|
| `beat_id` | `beat_scene_0012_0003` |
| `scene_id` | the scene it belongs to |
| `order` | position within the scene |
| `intent` | what this beat is *for* — one line |
| `source_events[]` | `chr_` ids this beat opens out |
| `events[]` | `evt_` **ids**, in delivery order — never the event objects themselves |
| `dialogue[]` | `dlg_` and `dlgx_` ids delivered in this beat |
| `cast_present[]` | `cast_` / `xtr_` / `crd_` ids |
| `movements[]` | `mov_` ids this beat contains |
| `turn` | does the scene pivot here |

`turn` stays on the beat, because the beat is where the pivot is **visible**. It does not move up to the scene: a scene is a container, and the pivot is a property of the moment inside it. A `turn` field on [[scene_agent]]'s node could say nothing except which beat turned, which is the beat already saying so, copied one level up where it can go stale. The scene **reads** the turn off its own beats and owns no field for it.

### Events

An event is a **peer node**, not a field on the beat. Beat and event both go in the top-level `nodes[]`, side by side, and `events[]` holds ids. The cross-field rule is checkable in both directions and both directions failed live: every id in a beat's `events[]` has one peer `evt_` node in the same response, and every `evt_` node is named by exactly one beat's `events[]`.

> The v1.5 emit table read *the `evt_` atoms below*, and the worked example made `events` a list of ids with each `evt_` a peer. One document, two shapes. The model took the prose: **291 event objects nested inside their beats, keyed `evt_id`, and not one `evt_` node written**, because the runner walks top-level `nodes[]` and nothing else. Wave 6 then composed frames against an event registry that did not exist, and every call reported `problems: []`. The ambiguity, not the model, is what failed — so it is settled here, shown in the example, and checked in `tests/test_mandates.py`.

| Field | Contents |
|---|---|
| `evt_id` | `evt_beat_scene_0012_0003_0001` |
| `order` | position within the beat |
| `description` | what is happening **at this instant** |
| `cast_age_state` | the composite pointer — `cast_` **at** `age_` **in** `state_` |
| `prop_state` | `prop_` **in** `mode_` |
| `location` | `loc_` / `subloc_` |
| `motion_phase` | which phase of which `mov_` — `anticipation` · `execution` · `aftermath` |
| `dialogue[]` | `dlg_` and `dlgx_` ids |
| `disclosure` | does this event give the audience something |

## Canon

Two namespaces, both **owned** and both in **delivery** order. A beat belongs to the scene the call was handed; an event belongs to the beat the same call just minted it under.

| Prefix | Form | Example |
|---|---|---|
| `beat_` | owned by the `scene_` · delivery | `beat_scene_0012_0003` — the third beat of `scene_0012` |
| `evt_` | owned by the `beat_` · delivery | `evt_beat_scene_0012_0003_0001` — its first instant: Sett sets the ledger down, unopened |

Tags: `wave/5` `kind/compose` `scope/full-feature·feature-length·short-film` `authored_by/beat_agent` `locked/`.

> [!danger] This note predicted the collision and supplied no allocation mechanism
> The rule used to be that **`evt_` numbers run across the whole piece, not per beat**, and the sentence beside it read: *every call in this fan-out mints into one namespace and none of them can see the others.* Both halves were true and together they are a contradiction — a piece-wide count is a count each blind call arrives at alone. The run bore it out: **71 beat and event nodes emitted, 49 survived, `beat_0002` written five times**, and every call reported `problems: []`. The same run nested 291 `evt_` objects inside beats and wrote **not one `evt_` node**.
>
> So the count restarts and the id carries the owner that makes it unambiguous. `evt_beat_scene_0012_0003_0001` is the first instant of the third beat of `scene_0012`, and no other call can write it because no other call was handed `scene_0012`. Where a beat or an event lands is `delivery_order`, a field — and neither of them is a piece-wide count, because a call handed one scene cannot take one.

The rule that bites now is the reverse of the old one: **dropping the owner.** A bare `evt_0007` is the shape that collides, and it is also the shape the id used to have, so it is what the model reaches for. Write the whole owner every time.

Full grammar: [[Canon and Naming v1.5]].

## Prompt engineering

### The composite pointers are where v1 broke silently

`cast_age_state` is a character **at an age in a state** — all three parts or the reference is ambiguous. `cast_ren` alone does not say whether we are looking at the boy on the rail in `lane_2` or the man with the skiff in `lane_1`, and it does not say whether he is soaked, in the good coat, or bleeding. A frame agent handed a bare `cast_` id composes whichever it guesses, and nothing records that a guess occurred.

The same holds for `prop_state`: the ledger shut, the ledger open, the ledger burnt are three pictures.

Directive: *emit all three parts, always. A `state_id` belongs to one character — never carry one across cast ids because the description sounded right.*

### `motion_phase` is inherited, not invented

[[movement_action_agent]] now runs at **3.5**, before the medium decides, so beats arrive with the motion already authored and phased. An event is an instant of a motion; naming which phase is what lets [[frame_agent]] compose the moment before the blow rather than whichever moment the prose described. Directive: *point at an existing `mov_` and name its phase. If an event needs a motion the registry does not contain, say so — do not author one.*

### Failure: inflation to fill the band

The characteristic failure and it always looks diligent. Given a floor of five beats per scene the agent produces five where three happened, padding with reaction shots, establishing moments and someone crossing a room for no reason. Every added beat costs events, and every event costs **at least one** frame and may cost three. The frame is still the most expensive unit in the system, and a padded beat is now the cheapest way to buy several of them at once.

Directive: *the band is a ceiling and a floor on what the scene supports, not a quota to reach. A scene with three beats in it has three beats.* Overage **and** underage are both recorded as scope drift and surface visibly — nothing is silently corrected in either direction, and an under-band scene is a signal about the segmentation above it that padding destroys.

### The frames band is in front of it and is not its to spend

The resolved run policy now carries a **frames band** alongside the event band — one to three, unscaled by freedom, on every film scope. It belongs to [[frame_agent]]; this agent never emits a frame count and never nominates one. It is in the payload because it is what makes the event count a floor rather than a total: a scene padded by two events has not bought two pictures, it has bought somewhere between two and six. Read the two bands together before deciding a thin scene needs filling out.

The inverse consolation is the one worth stating, because it is what the correction actually buys here: a moment that wants both the wide and the reaction **is not a reason to author a second event**. It is one thing happening, and wave 6 can give it two pictures. See [[Density Band]].

### Failure: authoring dialogue

Beats **place** lines; they never write them. A beat that improves a line, tightens it, or supplies the obvious retort the source left out has drifted the dialogue with nothing to detect it — the whole point of read-full-write-pointer is that output is a pointer and there is nothing to reword.

Directive: *place `dlg_` and `dlgx_` ids only. A line the source never had is a `dlgx_`, authored by [[dlgx_agent]] at wave 3.2, and it is placed here exactly as a `dlg_` is — never minted here and never reworded.*

### Reference versus delivery

Writing *"she refuses him"* in a beat `intent` is **referring**, and prose is correct there. Putting the refusal on screen is **delivering**, and that must be a `dlg_` id. State the distinction explicitly or the agent pointer-ifies its own descriptions and the beats become unreadable.

## Must not

- ❌ author events the index never listed — [[chrono_agent]] owns what happened
- ❌ regroup, reorder or rebound its scene — [[scene_agent]]
- ❌ write or reword a spoken line — `dlgx_` belongs to [[dlgx_agent]] at wave 3.2; place both namespaces, mint neither
- ❌ author motion — [[movement_action_agent]] at 3.5; cite `mov_` and phase
- ❌ author panels or trailer shots — [[panel_agent]], [[cuts_agent]]
- ❌ compose the picture, or decide how many pictures a moment gets — [[frame_agent]] at wave 6 owns both
- ❌ set light, weather or sound — [[atmosphere_agent]] and [[sfx_agent]] at wave 7
- ❌ drop a supplied `chr_` id — every one arrives in some beat's `source_events[]`

## Open

- **How much of the viewer trace does it see?** The full [[viewer_agent]] trace, or only the scene's `disclosure` summary? Leaning the summary — it keeps the payload uniform across the fan-out, and per-event disclosure is a judgment the trace can make better afterwards than this agent can make in advance.
- **Two beats sharing one `mov_`.** A long traversal spans several beats. One `mov_` referenced from each with different phases, or a phase-slice per beat? Leaning the former, since the registry is the single authored motion.

## Related

[[Pipeline v1.5]] · [[Context Assembly v1.5]] · [[scene_agent]] · [[panel_agent]] · [[cuts_agent]] · [[chrono_agent]] · [[dialogue_agent]] · [[viewer_agent]] · [[movement_action_agent]] · [[frame_agent]] · [[Density Band]] · [[Pacing]] · [[Scope Adherence]]
