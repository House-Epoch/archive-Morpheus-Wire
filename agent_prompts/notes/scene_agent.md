---
aliases: [scene agent, scene_agent, scenes, film segmentation, containers]
tags: [type/agent, project/story-atom, plan/v1.5, wave/4]
created: 2026-08-08
updated: 2026-08-08
wave: 4
kind: compose
namespace: scene_
model: grok-4.3
---
# scene_agent

Wave 4. Exclusive — **film scopes only**, one call. Groups an already-authored event set into scenes under an act shape. 🎬

> [!abstract] This is the seam
> Waves 0–3.5 are **scope-independent**. The cast, the wrap, the lines, the events, the threads, the arcs, the movements, the disclosure trace — all of it is the same artifact whether the source becomes a feature, a trailer or a forty-page comic. Wave 4 is where the medium decides. Everything above it is built once and reused across every scope; everything below it is committed to one.

## Role

Answers **which events belong together, in what scene, in what order, under what act shape** — for full-feature, feature-length and short-film scope. It decides grouping and order. It does not decide what happened.

## The three branches

Wave 4 has three agents that **never run as siblings**. One scope, one branch, no merge.

| Scope | Wave 4 | Wave 5 | Wave 6 |
|---|---|---|---|
| full-feature · feature-length · short-film | **`scene_agent`** | [[beat_agent]] | [[frame_agent]] |
| trailer | [[cuts_agent]] — *scope ends at wave 4* | *skipped* | [[frame_agent]] |
| comic | [[page_agent]] | [[panel_agent]] | [[frame_agent]] |

This note is the film branch only. The trailer's shot selection lives in [[cuts_agent]]; the comic's page composition lives in [[page_agent]].

## Reads

| # | Item |
|---|---|
| 1 | generic system framing |
| 2 | the normalized source |
| 3 | wave-1 registries |
| 4 | wave-2 registries |
| 5 | wave-3 **and 3.5** registries — `chrono_index`, `dialogue_extract` **with the `dlgx_` lines authored at 3.2**, `narrative_registry`, `arc_`, `viewer_trace`, `mov_`, `state_` |
| 7 | **role prompt** — the scope's `segmentation_directive`, its band, its act template |
| 8 | output mandate |
| 9 | — no fan-out and no continuation; one call over the whole event index |
| 10 | the ask |

**What it actually needs.** `chr_` · `nar_` · `vw_` · [[Scope]]. The event index is the material, the threads say what groups, the viewer trace says what the audience is holding, and the scope supplies the band and the act shape. Everything else is context it reads to write good titles and summaries with.

## What changed from v1

In v1 this agent **segmented the source**. It read prose and decided where a scene broke, which meant it was discovering events, weighting them and bounding them at once — three jobs, the first two done worse than a dedicated lens would.

It no longer touches the source for that purpose. It groups an authored event set from [[chrono_agent]] and [[narrative_agent]]. That is a smaller and more honest job, and it structurally prevents the container layer from quietly disagreeing with the timeline — it can only group and order what chrono already listed.

## Emits

One scene file. Scenes are numbered in **delivery order** — the order the audience meets them.

| Field | Contents |
|---|---|
| `scene_id` | `scene_0004` |
| `number` | position in delivery order |
| `title` | the scene in its own terms — *the ledger stays shut* |
| `summary` | free prose, what this scene is |
| `events[]` | `chr_` ids grouped here, **in delivery order** |
| `lanes[]` | `lane_` ids present — a scene may straddle lanes |
| `narratives[]` | `nar_` ids running through it |
| `location` | `loc_` / `subloc_` |
| `cast_present[]` | `cast_` / `xtr_` / `crd_` ids |
| `props_present[]` | `prop_` ids |
| `dialogue[]` | `dlg_` and `dlgx_` ids delivered here |
| `movements[]` | `mov_` ids occurring here |
| `disclosure` | `vw_` reference — what this scene gives the audience |
| `act_position` | where it sits in the scope's act shape |
| `atmosphere_intent` | **one line** of intent — not the overlay; [[atmosphere_agent]] at wave 7 |

`has_more` is not one of these. It is the run's flag, it sits once at the top level of the answer beside `nodes[]`, and a copy of it on a scene is a field nothing reads.

## Canon

One ordinal namespace, assigned in **delivery** order — the order the audience meets the scene, never the order the events happened in.

| | |
|---|---|
| Prefix · form | `scene_` · ordinal · delivery |
| Good | `scene_0012` — twelfth in the cut, zero-padded to four |
| Bad | a scene numbered from the `chr_` ids grouped inside it |
| Tags | `wave/4` `kind/compose` `scope/full-feature·feature-length·short-film` `authored_by/scene_agent` `locked/` |

The rule that bites here is that **a scene's number is its position in the cut, not its position in the story.** The flashback to the harbour twenty years back, placed third, is `scene_0003` however low the `chr_` ids it holds may sit — `lane_` carries story order and the id carries delivery order, and the two are meant to disagree. Number from the events and every container below this one is out by the length of the flashback.

Full grammar: [[Canon and Naming v1.5]].

## Prompt engineering

### `segmentation_directive` is per scope, and it is one sentence

The call is mechanical and identical across all three film scopes. What differs is the sentence [[Scope]] supplies for when this agent has segmented enough:

| Scope | Keep segmenting while… |
|---|---|
| full-feature | *prefer over-segmentation* — while source material remains unsegmented |
| feature-length | only while **arc-bearing scenes are missing** |
| short-film | only while **the centre is not yet realised** |

Three scopes, one call, one swapped sentence — [[Pipeline shape beats prompt text]]. A feature-length cut that stops when the arcs have landed is finished even with material left over; a full-feature cut is not.

That sentence used to be the loop's stopping condition, and the loop is gone: there is one call, and the sentence is now the agent's own test on the list before it closes its JSON. The change costs nothing here, because the condition was never a mechanism — nothing counted scenes and asked again. It was always a sentence the agent read and applied to itself.

### Two orders are available and both are load-bearing

[[chrono_agent]] carries source order *and* story order. A scene agent working in delivery order still knows the true chronology, which is exactly what lets a flashback be **placed deliberately** rather than flattened. A scene that pulls `lane_2` — the harbour war, twenty years prior — into position 4 is making a choice; a run that silently sorts everything into lane order has destroyed the structure the source built.

### The band is held by prompting, never by deletion

[[Density Band]] applies here because a scene is an **authored container**, unlike the wave-3 lenses, which have no ceiling. But a ceiling is a target, not a knife.

Directive: *where the material exceeds the band, emit it and record the overage as scope drift. An over-band scene is visible and fixable; a cut event is invisible and gone.*

### Failure: re-telling the story instead of grouping it

The characteristic failure, and it looks superb. Given the full event set the agent writes eleven beautiful scene summaries — location, mood, what it means, how it turns — and quietly drops eleven `chr_` ids along the way. Nothing flags it, because the output reads like a treatment and treatments do not enumerate.

Directive: *every `chr_` id in scope appears in exactly one scene, or is explicitly listed as cut. A dropped event is invisible; a cut event is a decision.*

### Coverage and density are different axes

Carried from v1 and still the second most common confusion. A tight band makes each scene carry more per scene; it does not make the piece stop earlier.

Directive: *the band compresses density, never chronology. Cover the source from beginning to ending regardless of how tight the band is.*

### It inherits a disclosure trace in story order

[[viewer_agent]] ran at 3.5 over the event set, before any medium existed. Film scopes mostly honour that trace and reorder it in a few deliberate places — a flashback held back, a reveal moved one scene later. Knowing which event *was* the reveal is what makes withholding it a decision rather than an accident. [[cuts_agent]] takes the same trace and subverts it wholesale; that is the difference between the branches.

## Must not

- ❌ author events the index never listed — [[chrono_agent]]
- ❌ decide which events matter — [[narrative_agent]] threaded them
- ❌ author motion — [[movement_action_agent]] ran at 3.5; place `mov_` ids
- ❌ write beats — [[beat_agent]] at wave 5
- ❌ author pages, panels or trailer shots — [[page_agent]], [[panel_agent]], [[cuts_agent]]
- ❌ author the atmosphere overlay — one line of intent only
- ❌ write or reword a spoken line — place `dlg_` ids
- ❌ delete an event to fit a band — record the overage instead

## Open

- **Re-tracing disclosure after segmentation.** A second thin [[viewer_agent]] pass over the final scene order, or a field here? Leaning: a second pass, because it is the same job over a different sequence and duplicating it as a field invites two disagreeing traces.
- ~~**What the continuation pass sees.**~~ Settled by deletion. There is no continuation pass: one call, the whole event index in front of it, and the agent owns reaching the end of it. See [[dialogue_agent]] for the run that decided this.
- **Act shape.** Does [[Scope]] supply the act template outright, or does the agent derive one from `nar_` and `arc_` and declare it? Leaning supplied, so two runs of the same scope are comparable.
- **Short-film "the centre".** The directive names a thing the agent must identify for itself. Should `arc_agent` nominate the centre at 3.5 instead of leaving it to a segmentation judgment?

## Related

[[Pipeline v1.5]] · [[Context Assembly v1.5]] · [[chrono_agent]] · [[narrative_agent]] · [[viewer_agent]] · [[movement_action_agent]] · [[beat_agent]] · [[cuts_agent]] · [[page_agent]] · [[Scope]] · [[Density Band]] · [[Pacing]] · [[Pipeline shape beats prompt text]] · [[Scope Adherence]]
