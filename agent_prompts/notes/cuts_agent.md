---
aliases: [cuts agent, cuts_agent, cut, trailer cut, shot selection]
tags: [type/agent, project/story-atom, plan/v1.5, wave/4]
created: 2026-08-08
updated: 2026-08-08
wave: 4
kind: compose
namespace: cut_
model: grok-4.3
---
# cuts_agent

Wave 4. Exclusive — **trailer scope only**, one call. Selects and reorders images into trailer movements, and emits shots directly. ✂️

> [!abstract] Its scope ends at wave 4
> A trailer goes **cut → frames**. There is no beat layer, because the `scene → beat → frame` cascade **manufactures chronology** — it takes a container, decomposes it into ordered moments, and hands each moment to a picture. A trailer is not a decomposition of a story. It is a **selection and reordering of images**. Running it through beats would rebuild the very sequence the cut exists to break. This is the clearest instance of [[Pipeline shape beats prompt text]] in the system: the fix is deleting a wave, not writing a better prompt.

## Role

Answers **which images does this piece show, in what order, and what does each of them refuse to explain**. It selects from an authored event set and reorders it against story order on purpose.

## The three branches

| Scope | Wave 4 | Wave 5 | Wave 6 |
|---|---|---|---|
| film scopes | [[scene_agent]] | [[beat_agent]] | [[frame_agent]] |
| trailer | **`cuts_agent`** — *ends here* | *skipped* | [[frame_agent]] |
| comic | [[page_agent]] | [[panel_agent]] | [[frame_agent]] |

## Reads

| # | Item |
|---|---|
| 1 | generic system framing |
| 2 | the normalized source |
| 3 | wave-1 registries |
| 4 | wave-2 registries |
| 5 | wave-3 **and 3.5** registries — `chrono_index`, `dialogue_extract` **with the `dlgx_` lines authored at 3.2**, `narrative_registry`, `arc_`, `viewer_trace`, `mov_` with phases, `state_` |
| 7 | **role prompt** — the four movements, the shot floor and ceiling, withholding |
| 8 | output mandate |
| 9 | — no fan-out and no continuation; one call over the whole event index |
| 10 | the ask |

**What it actually needs.** `chr_` · `vw_` · `mov_` · `dlg_` · [[Scope]]. The event index is the pool it draws from, the viewer trace says what each image *was* doing so the cut knows what it is destroying, the movement registry with its phases supplies what an image can be an instant of, and the dialogue extract supplies stingers.

## A cut is measured in shots, not containers

Every other wave-4 branch counts containers. This one counts **shots** — v1's trailer policy declares `shot_floor=20` and `shot_ceiling=40`, and both ends are real.

Under twenty and the cut has no montage to compress — it is a scene with titles on it. Past forty it has stopped selecting. [[Density Band]] does not apply in its usual form: a trailer's constraint is a shot budget across the whole piece, not a density per container.

## Structure — four movements, no resolution

`hook` → `promise` → `escalation` → `button`. The hook buys attention with an image. The promise states what kind of thing this is. The escalation raises the stakes across a compressed run. The button is the last image and the last sound, and it does not resolve — **a trailer that resolves has spent the film.**

## What "finished" means here is not what it means anywhere else

`has_more` no longer carries this distinction, because it no longer carries anything scope-specific: with the loop gone it means one thing everywhere — **I did not finish my job** — and it is reported, never granted. See [[dialogue_agent]] for the run that decided that.

The distinction itself survives, and it moves into the role prompt as the agent's own completeness test:

| Scope | Done means |
|---|---|
| full-feature | no source material remains unsegmented |
| **trailer** | the four movements are built — *not* that material is covered |

A trailer covering thirty per cent of the source can be legitimately finished. A feature covering ninety-nine per cent is not. No amount of general prompting fixes this; the call is identical and the sentence in the role prompt is the whole difference — [[Pipeline shape beats prompt text]], with the sentence now aimed at the agent instead of at a loop.

## Emits

One `cut_` per movement. Each **shot** becomes exactly one `frame_` at wave 6 — there is nothing between.

> [!info] The trailer's 1–1 is the strictest in the system, and it is earned
> Under the film scopes [[frame_agent]] may spend up to three frames covering one `evt_`, because there an event is the unit of *happening* and a frame is the unit of *rendering*. This branch has no `evt_` at all — it skips wave 5 — and a **shot is already one picture**. There is no coverage decision left for wave 6 to make, which is exactly why this agent's shot list is the trailer's final image count: nobody downstream is going to add a reaction cut you did not ask for. See [[Scope]].

| Field | Contents |
|---|---|
| `cut_id` | `cut_0002` |
| `movement` | `hook` · `promise` · `escalation` · `button` |
| `order` | position in the trailer |
| `shot[]` | the shots below, in delivery order — **embedded values**, inside this node |

`has_more` is not one of these. It is the run's flag, it sits once at the top level of the answer beside `nodes[]`, and a copy of it on a node is a field nothing reads. It was a row in this table, [[page_agent]]'s and [[scene_agent]]'s, which is one document telling three lenses to put a top-level key on every node they write.

### Shots

A shot is an **embedded value**. There is no `shot_` namespace, nothing is minted for one, and a shot carries no id — it lives inside the `cut_` that holds it. That is the tell the emit tables now use throughout: a sub-table with an id row is a peer node in its own right, and a sub-table without one is a value inside its parent. This one has no id row.

| Field | Contents |
|---|---|
| `chr_id` | the event this image is lifted from |
| `mov_id` + `phase` | which motion, and which of `anticipation` / `execution` / `aftermath` |
| `cast_present[]` | `cast_` / `xtr_` / `crd_` ids |
| `dlg_id` | a line used as a **stinger** — a `dlg_` or a `dlgx_` id. Optional, and rare |
| `withholds` | what this shot deliberately does not show |
| `misleads` | what the audience is being led to believe, wrongly |
| `duration_feel` | how long it sits — a flash, a hold, a breath |

## Canon

One ordinal namespace, assigned in **delivery** order — position in the trailer.

| | |
|---|---|
| Prefix · form | `cut_` · ordinal · delivery |
| Good | `cut_0003` — the third movement, `escalation`, zero-padded to four |
| Bad | a `cut_` numbered from the story order of the images it lifts |
| Tags | `wave/4` `kind/compose` `scope/trailer` `authored_by/cuts_agent` `locked/` |

The rule that bites here is that **delivery order and source order diverge further in this file than anywhere else in the system**, because reordering against the story is the work rather than a side effect of it. The skiff crossing the harbour can open the trailer and close the film; `cut_0001` may hold the last image the source contains. The `chr_` ids inside a shot remember where it came from, and the `cut_` number is always, only, where it is shown.

Full grammar: [[Canon and Naming v1.5]].

## Prompt engineering

### Dialogue is a stinger here, not coverage

v1's feature `dialogue_directive` says *block every spoken line*. That is right for a feature and wrong here. A trailer uses three or four lines total, each landing on a cut, each doing the work of a title card. [[Dialogue Coverage]] is a feature concept; this branch does not inherit it.

Directive: *a `dlg_` id on a shot is a stinger. If more than a handful of shots carry one, you are cutting a scene, not a trailer.*

### It reads the disclosure trace in order to subvert it

[[viewer_agent]] hands this agent a trace in **story order** — what the audience knew, when, and what was being withheld. The trailer's job is to break that sequence. The trace is not a constraint; it is the map of what is being surrendered.

Moving `chr_0052` to the hook means spending an eleven-event withhold to buy an opening image. With the trace in hand that is a decision. Without it, it is an accident that reads as a mistake in the finished piece.

Directive: *state, per shot, what the audience is being led to believe wrongly. A trailer's images are true and its implications are not — name the implication.*

The re-trace afterwards is settled, and it is not this agent's. Once the shots are ordered, the inherited `vw_` entries describe a sequence that no longer exists, so [[viewer_agent]] runs a thin second pass over the shot order — `delivery` and `tension` only, with `holds[]` recomputed. That pass **continues** the `vw_` sequence rather than re-issuing the ids it re-reads, and each new entry carries `retrace_of` naming the story-order entry it derives from. What this agent does is reference `vw_` and leave it alone: re-authoring the trace in place would overwrite the very reading the cut is supposed to be measured against.

### Failure: the compressed synopsis

The characteristic failure and it looks competent. Given a whole story the agent produces a short version of it, in order, with the beats intact. That is a summary. A summary explains; a trailer withholds.

Directive: *you are selecting images and withholding the reasons for them. A shot earns its place by what it makes the viewer want to know, not by what it explains.*

The test: if the shot list read aloud tells someone the plot, it has failed regardless of how good each image is.

### Failure: trailing off

The second failure, carried from v1's rule verbatim: *compression is achieved by cutting material, never by trailing off.* A short trailer is a trailer with fewer shots, not a trailer that stops before its button. Every run reaches `button`, even at twenty shots.

## Must not

- ❌ author events the index never listed — [[chrono_agent]]
- ❌ emit beats — there is no wave 5 on this branch
- ❌ author motion — [[movement_action_agent]] ran at 3.5; cite `mov_` id and phase
- ❌ write or reword a spoken line — `dlgx_` belongs to [[dlgx_agent]] at wave 3.2; place ids from either namespace, mint neither
- ❌ compose the picture — [[frame_agent]] at wave 6 takes each shot
- ❌ resolve the story — the button is the end of the trailer, not of the film
- ❌ mint `scene_` — a movement is not a scene

## Open

- **Does the shot ceiling bind per movement or across the cut?** Forty across the whole piece is v1's reading. Per-movement floors would stop a four-shot button, but they also invite even distribution, which is exactly wrong for escalation.
- **Does the trailer sample motion differently?** [[movement_action_agent]] suspects it wants `execution` almost exclusively where a feature wants anticipation and aftermath. Unsettled whether that is a directive here or at wave 6.
- **Music and title cards.** Neither is modelled. `duration_feel` is standing in for rhythm that a cut really carries in sound.

## Related

[[Pipeline v1.5]] · [[Context Assembly v1.5]] · [[scene_agent]] · [[page_agent]] · [[chrono_agent]] · [[viewer_agent]] · [[movement_action_agent]] · [[dialogue_agent]] · [[frame_agent]] · [[Scope]] · [[Pacing]] · [[Dialogue Coverage]] · [[Pipeline shape beats prompt text]] · [[Scope Adherence]]
