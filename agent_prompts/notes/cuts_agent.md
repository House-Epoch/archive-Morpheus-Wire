> **Historical reference (before graph authority v2).** Viewer protocols described here are retired and do not govern current execution. Current authority is `storyatom/contracts/graph_authority.py`; optional text context is `storyatom/context/audience.py`.

---
aliases: [cuts agent, cuts_agent, cut, trailer cut, shot selection]
tags: [type/agent, project/story-atom, plan/v1.5, wave/4]
created: 2026-08-08
updated: 2026-08-09
wave: 4
kind: compose
namespace: cut_
model: grok-4.3
---
# cuts_agent

> **The prompt itself:** [[prompts/cuts_agent|what this lens is actually sent]] — the role prompt verbatim, its scope overlays, its worked example, and which registries reach it in which segment. This note says why; that one says what.

Wave 4. Exclusive — **trailer scope only**, one call. Selects images out of the event pool, reorders them against story order on purpose, and emits the shots inside four movements. ✂️

> [!abstract] Its scope ends at wave 4
> A trailer goes **cut → frames**. There is no beat layer, because the `container → moment → picture` cascade **manufactures chronology** — it takes a container, decomposes it into ordered moments, and hands each moment to a picture. A trailer is not a decomposition of a story. It is a **selection and reordering of images**. Running it through beats would rebuild the very sequence the cut exists to break. This is the clearest instance of [[Pipeline shape beats prompt text]] in the system: the fix was deleting a wave, not writing a better prompt.

## Role

Answers **what does this piece promise, which images make the promise, and what does each of them refuse to answer**.

Not *which images does this piece show, in what order* — that was the v1.5 opening and it is the framing that produced the fault below. It is the question a [[page_agent|page]] answers. A trailer does not show a story; it promises one, and the shots are how the promise is made.

## The two faults the author found — 2026-08-09

### Too story-lined

The prompt walked the chronology the architecture had just deleted. [[Scope]]'s trailer policy already says *SELECT, do not cover*, *impact per shot, no resolution*, and `hook → promise → escalation → button`, and `wave5_agent=None` exists precisely so that no later stage can put the story back in order. The role prompt then spent its craft sections on container bookkeeping and never told the agent what a trailer is *for* — so the compliant reading of it is a synopsis in trailer vocabulary, which is exactly the failure that made v1 delete wave 5 in the first place.

The measurable form of the fault, counted over the pre-rewrite role prompt:

| word | count | who says it should be there |
|---|---|---|
| `question` | 0 | v1's cut agent: *it sells a question, not a plot* |
| `accelerate` | 0 | `pacing_rule`: *the cut must measurably accelerate* |
| `silence` | 0 | `pacing_rule`: *the button lands in the silence after the fastest run* |
| `residue` | 0 | `structure_directive`: *end on an image that leaves a residue* |
| `tone` | 0 | v1's trailer scope: *tone matters more than plot detail* |
| `montage` | 2 | |
| `budget` · `band` · `wave` | 9 · 9 · 18 | |

Thirty-six mentions of pipeline bookkeeping against two of the montage and none of the acceleration.

### Written like it's for a comic

Not copied sentences — sentence-level overlap with [[page_agent]] and [[panel_agent]] is one line each, and it is the harmless one about wave 4 never running siblings. What was copied is the **mental model**: a container with a fixed image budget that conceals something until the reader moves past it.

- **Concealment as a per-container device.** `withholds` on every shot is [[page_agent]]'s `turn_hook` — *what the final panel withholds* — transplanted. In a comic that is right, because the page turn is a physical device the medium gives away free. A trailer has no gutter and no turn; its withholding is one decision across the whole cut, which is what v1 carried as a `knowledge` block and what v1.5 had nowhere to put. The per-shot fields survive the rewrite because they are good; what was missing above them is now `sells`.
- **Forty-four lines of budget arithmetic** (`## Where your shot band has been replaced by a pointer` plus `### You are measured in shots, not containers`) before the form was ever described. [[page_agent]] earns that spend because a page *is* a fixed spatial container with `panel_budget` and `balloon_budget` inside it. A movement is not a container with a capacity; it is a stretch of rhythm. Cut to one section, after the craft.
- **The comic branch named four times** in a trailer prompt — a three-row branch table, a `never mint` list, a `must not` line. Replaced by one sentence.
- The uniform-distribution warning is [[page_agent]]'s uniform-grid failure with the nouns swapped. Kept, because it is true here too, but it is not the characteristic failure and it was sitting where the characteristic failure should have been.

The reason it survived is the reason the author guessed: the three wave-4 lenses share a slot, a payload shape and an emit-table convention, and a comic phrasing pasted into a trailer prompt still parses. It reads as competent. So does the output.

## What v1 knew, recovered

The v1 lens was `cut_agent`, singular, deleted whole in `08ee4c7` (*Replace the v1 pipeline with the v1.5 wave engine*) along with `schemas/cut.schema.json`, `schemas/cut_graph_example.json` and 475 lines of `tests/test_cut_synthesis.py`. Four commits built it:

| commit | what it established |
|---|---|
| `d5ff2bb` | the shape: `phase_plan` per scope, trailer runs world → story → enrich → **cut** → frames → package. Chronology is the check that matters — every shot names its source event, and cut order is measured against story order (`forward_ratio`, `hook_position`, `backward_jumps`) |
| `a128b7d` | the cut cannot be *continued*, only **revised** — "give me more" has nothing to point at in a selection, and the first continuation attempt returned the escalation again reworded and reached 27 shots by duplication with the band and the judge both passing it |
| `97a5d2d` | the craft brief: sells a question, selects then goes deep, reorders, withholds, accelerates *physically*, uses sound as structure. Plus the check that `pace` is a claim about the image — live output marked *the lighthouse pulses with internal light* as breakneck |
| `97a3cda` · `47e4188` · `500b2f5` | the inputs the cut was owed because it replaces two phases, and the appearance rule **inverted**: not *describe what the shot shows of* the appearance but *name the person, say what happens, and let the pointer say what is seen* |

### What was lost and is now back

- **The question.** v1's `knowledge` block — `discloses` is what the viewer walks away holding, `withholds` is what the cut keeps, and a fact cannot sit on both sides. Restored as `sells` on each movement, so the four can be checked against each other.
- **Physical acceleration.** v1 built it out of falling shot duration and rising images-per-second, with `montage_run` grouping shots into bursts and *a change of pace closes the run*. v1.5 had `duration_feel` as free prose — a flash, a hold, a breath — which cannot rise or fall and therefore cannot accelerate. `duration_feel` is now an ordered scale, `hold · breath · pulse · clip · flash · blink`, and `montage_run` is back with v1's closing rule.
	- The three original prose terms — `hold`, `breath`, `flash` — are kept so the field's existing readings stay legible. The three added ones deliberately avoid `beat`, `cut` and `frame`: this prompt tells the agent it authors no beats and mints no `frame_`, and a duration called *a beat* in a prompt that says *emit no beats* is the same class of collision as the comic vocabulary above.
- **The image has to earn the label.** v1's hardest-won check, from real output. Restored as prose against `duration_feel`: a short length needs a `mov_` with something committing in it.
- **The hook is never from the opening**, the escalation **interleaves**, the button is chosen for **residue not lateness**. All three are the operative content of *it reorders*, and none of them was in v1.5.
- **Each shot must add** — two shots of the same object doing the same thing are one shot and one wasted.
- **The hard stop.** Nothing goes between the fastest run and the button.

### What was lost and stays lost, deliberately

- **The written `image` field.** v1 carried prose per shot. Under v1.5 the picture is composed by [[frame_agent]] at wave 6 off `chr_` + `mov_` + `phase`, and that triple is precisely where v1 ended up anyway after `97a3cda` stripped appearance out of `image`. Carrying prose here would be a second answer to a question the pointers already answer. The discipline survives as a **selection test** — be able to say the one thing a viewer sees — rather than as a field.
- **`atmosphere.sound` and `atmosphere.life` per movement.** v1's sound-as-structure section and its "the space is not empty" rule are real craft, but atmosphere cascades from [[atmosphere_agent]] in v1.5 and extras are [[cast_agent]]'s `xtr_`. Re-authoring either here would collide. The one piece that survives is the silence before the button, which is a **cutting** decision rather than an atmosphere one.
- **`pace`, `role`, `sector`, `depth_ring`, `time_of_day`, `zone`, `excerpt` on a line.** All v1 fields, all owned by other lenses in v1.5 — [[blocking_agent]], [[frame_agent]], [[location_agent]], [[dlgx_agent]]. v1's cut carried them because it replaced the scene *and* the beat phase and nothing else was going to.
- **The revision pass.** `a128b7d`'s finding is still true and there is no second call at wave 4 to act on it. Recorded under Open.

## The three branches

| Scope | Wave 4 | Wave 5 | Wave 6 |
|---|---|---|---|
| film scopes | [[scene_agent]] | [[beat_agent]] | [[frame_agent]] |
| trailer | **`cuts_agent`** — *ends here* | *skipped* | [[frame_agent]] |
| comic | [[page_agent]] | [[panel_agent]] | [[frame_agent]] |

The table stays in this note and comes **out** of the role prompt, replaced there by one sentence. A trailer prompt that names the comic branch four times is telling the agent what medium to think in.

## Reads

| # | Item |
|---|---|
| 1 | generic system framing |
| 2 | the normalized source |
| 3 | wave-1 registries |
| 4 | wave-2 registries |
| 5 | wave-3 **and 3.5** registries — `chrono_index`, `dialogue_extract` **with the `dlgx_` lines authored at 3.2**, `narrative_registry`, `arc_`, `viewer_trace`, `mov_` with phases, `state_` |
| 7 | **role prompt** — the question, the four movements, acceleration, withholding, the shot band |
| 8 | output mandate |
| 9 | — no fan-out and no continuation; one call over the whole event index |
| 10 | the ask |

**What it actually needs.** `chr_` · `vw_` · `mov_` · `dlg_` · `dlgx_` · [[Scope]]. The event index is the pool it draws from, the viewer trace says what each image *was* doing so the cut knows what it is spending, the movement registry with its phases supplies the instants an image can be one of, and both dialogue namespaces supply stingers.

## A cut is measured in shots, not containers

Every other wave-4 branch counts containers. This one counts **shots** — v1's trailer policy declares `shot_floor=20` and `shot_ceiling=40` and v1.5 keeps both. Under twenty there is no montage to compress; past forty it has stopped selecting. [[Density Band]] does not apply in its usual form: a trailer's constraint is a shot budget across the whole piece, not a density per container.

### A frame budget supersedes the shot band

`cut_` counts rendered pictures for the whole cut and so does a `frame_budget`, so a budgeted run **deletes** *Shots in the whole cut* from the density band and points at `## THE FRAME BUDGET` instead — one quantity, one statement of it. The total is read exactly as the band was, as a target and never a gate, and the pacing floor underneath it is unaffected because a cut with no montage to compress is not a trailer regardless of what number was submitted. The budget's decomposition arithmetic assumes four units per story event at a wave 5 this branch does not have; see the open item on [[chrono_agent]].

This is now three sentences in the role prompt rather than eighteen lines at the top of it. The information did not change; its share of the agent's attention did.

## Structure — four movements, no resolution

`hook` → `promise` → `escalation` → `button`. The hook poses the question. The promise says what kind of world it is being asked in. The escalation says what it costs, across a compressed run. The button leaves it open — **a trailer that resolves has spent the piece.**

Acceleration is the part that is easy to fake and it is where the rewrite spends most of its new words. It is not a label; it is shots getting shorter and arriving closer together. `duration_feel` is the only tempo instrument on this branch — neither music nor title cards are modelled — so it carries an **ordered** scale rather than free prose:

`hold · breath · pulse · clip · flash · blink`

hook holds, promise breathes, escalation compresses `pulse → clip → flash → blink`, button is one `hold` in the silence after the fastest run. `montage_run: true` groups a shot with its neighbours into a burst and **a change of `duration_feel` closes the run**, so an accelerating montage is written as consecutive runs and not as one long run at one length. Both the flag and the closing rule are v1's.

## What "finished" means here is not what it means anywhere else

| Scope | Done means |
|---|---|
| the other two branches | no source material remains unplaced |
| **trailer** | the four movements are built — *not* that material is covered |

A trailer covering thirty per cent of the source can be legitimately finished. A feature covering ninety-nine per cent is not. `has_more` no longer carries this distinction — with the loop gone it means one thing everywhere, **I did not finish my job**, and it is reported, never granted. The distinction lives in the role prompt as the agent's own completeness test.

## Emits

One `cut_` per movement. Each **shot** becomes exactly one `frame_` at wave 6 — there is nothing between.

> [!info] The trailer's 1–1 is the strictest in the system, and it is earned
> Under the film scopes [[frame_agent]] may spend more than one frame covering one `evt_`, because there an event is the unit of *happening* and a frame is the unit of *rendering*. This branch has no `evt_` at all — it skips wave 5 — and a **shot is already one picture**. There is no coverage decision left for wave 6 to make, which is exactly why this agent's shot list is the trailer's final image count: nobody downstream is going to add a reaction cut it did not ask for. See [[Scope]].

| Field | Contents |
|---|---|
| `cut_id` | `cut_0002` — written as `cid` |
| `movement` | `hook` · `promise` · `escalation` · `button` |
| `order` | position in the trailer |
| `sells` | the question this movement sharpens — one line, and the same question the other three sharpen |
| `shot[]` | the shots below, in delivery order — **embedded values**, inside this node |

`sells` is new in the rewrite and it is v1's `knowledge` block relocated. v1 wrote the disclosure decision once, at the top level of the response, as `discloses` and `withholds` with the rule that a fact cannot sit on both sides. v1.5's envelope declares four top-level keys and none of them is a place for a whole-cut judgment, so the decision moves onto the movements — where it is arguably better placed, because *the hook poses the question and the button leaves it open* is only checkable if each movement states which question it thinks it is working on.

`has_more` is not one of these. It is the run's flag, it sits once at the top level of the answer beside `nodes[]`, and a copy of it on a node is a field nothing reads.

### Shots

A shot is an **embedded value**. There is no `shot_` namespace, nothing is minted for one, and a shot carries no id — it lives inside the `cut_` that holds it.

| Field | Contents |
|---|---|
| `chr_id` | the event this image is lifted from |
| `mov_id` + `phase` | which motion, and which of `anticipation` / `execution` / `aftermath`. With `chr_id`, this **is** the picture |
| `cast_present[]` | `cast_` / `xtr_` / `crd_` ids |
| `dlg_id` | a line used as a **stinger** — a `dlg_` or a `dlgx_` id. Optional, and rare |
| `duration_feel` | `hold · breath · pulse · clip · flash · blink`, longest to shortest |
| `montage_run` | groups this shot with its neighbours into one burst; a change of `duration_feel` closes the run |
| `withholds` | what this shot deliberately does not show |
| `misleads` | what the audience is led to believe, wrongly |

## Canon

One ordinal namespace, assigned in **delivery** order — position in the trailer.

| | |
|---|---|
| Prefix · form | `cut_` · ordinal · delivery |
| Good | `cut_0003` — the third movement, `escalation`, zero-padded to four |
| Bad | a `cut_` numbered from the story order of the images it lifts |
| Tags | `wave/4` `kind/compose` `scope/trailer` `authored_by/cuts_agent` `locked/` |

**Delivery order and source order diverge further in this file than anywhere else in the system**, because reordering against the story is the work rather than a side effect of it. The skiff crossing the harbour can open the trailer and close the piece; `cut_0001` may hold the last image the source contains. The `chr_` ids inside a shot remember where it came from, and the `cut_` number is always, only, where it is shown.

Full grammar: [[Canon and Naming v1.5]].

## Prompt engineering

### It reads the disclosure trace in order to subvert it

[[viewer_agent]] hands this agent a trace in **story order** — what the audience knew, when, and what was being withheld. The trailer's job is to break that sequence. The trace is not a constraint; it is the map of what is being spent.

Moving `chr_0052` to the hook means spending an eleven-event withhold to buy an opening image. With the trace in hand that is a decision. Without it, it is an accident that reads as a mistake in the finished piece.

The re-trace afterwards is settled and it is not this agent's. Once the shots are ordered, the inherited `vw_` entries describe a sequence that no longer exists, so [[viewer_agent]] runs a thin second pass over the shot order — `delivery` and `tension` only, with `holds[]` recomputed — **continuing** the `vw_` sequence rather than re-issuing ids, each new entry carrying `retrace_of`. This agent references `vw_` and leaves it alone.

### Dialogue is a stinger here, not coverage

v1's feature `dialogue_directive` says *block every spoken line*. Right for a feature, wrong here. Three or four lines in a whole trailer, each landing on a cut, each doing the work of a title card. [[Dialogue Coverage]] is a feature concept; this branch does not inherit it.

### Failure: the characteristic one is telling the story

Named in the author's terms after the review, and ordered so the first one is the one that actually happens: **you tell the story**, **you resolve it**, **you cover material because it exists**, **a mood reel with no build**. Then trailing off, cutting a scene, and spending a withhold unknowingly.

The pre-rewrite prompt led with *the compressed synopsis*, which is the same fault, but it followed it with three failures about **coverage and bookkeeping** and none about **rhythm** — so an agent reading the failure list learned that the danger was measuring itself against the remainder, and learned nothing about the mood reel, which is the failure the scope's own `pacing_rule` singles out.

### The worked example demonstrates the mechanics it is teaching

The old example was a three-shot `promise` reading as a small scene — ledger set down, wall, refusal — with `"misleads": "nothing — this is the shot that pays for the two before it"`. A shot that *pays* is resolution in the second movement.

The new one is a seven-shot `escalation`, because that is the movement where every mechanic the rewrite adds is visible at once: `chr_` ids from scattered parts of the story (61, 14, 72, 27, 58, 9, 44) rather than consecutive ones, `duration_feel` shortening `clip → flash → blink` across three closed runs, `montage_run` throughout, a single stinger, and a `misleads` on every shot. It stays on an unrelated source for v1's reason — a shape contract has to be unusable as content, and the first v1 example was lifted nearly verbatim into live output because it fit.

## Must not

- ❌ author events the index never listed — [[chrono_agent]]
- ❌ emit beats — there is no wave 5 on this branch
- ❌ author motion — [[movement_action_agent]] ran at 3.5; cite `mov_` id and phase
- ❌ write or reword a spoken line — `dlgx_` belongs to [[dlgx_agent]] at wave 3.2; place ids from either namespace, mint neither
- ❌ compose the picture — [[frame_agent]] at wave 6 takes each shot
- ❌ resolve the piece — the button is the end of the trailer, not of the story
- ❌ walk the index in order and label the ends `hook` and `button`
- ❌ mint another lens's prefix — a movement is not a scene and not a page

## Open

- **Nothing has ever run this agent.** The store for `interknotted-ep1-201389d835` holds **zero** `cut_` nodes; `agents/wave_4/` contains `page_agent` and `scene_agent` only. Every claim in this note about how the agent behaves is reasoning from the prompt and from v1's live runs, never from v1.5 output. The rewrite is unvalidated.
- **No revision pass.** `a128b7d` found that a cut cannot be continued, only revised, and that one attempt lands under the shot floor — v1 measured 10, 11, 12, 14, 16, 17, 18 against a floor of 20 before the revision pass existed. v1.5 gives this agent exactly one call. Expect under-band cuts, and expect the fix to be a pass rather than prompt text — the same lesson as [[Pipeline shape beats prompt text]].
- **`graph/cut.py` is still on disk and is v1 dead code.** Nothing imports it. It carries v1's checks — `cut_follows_chronology`, `cut_hook_from_opening`, `cut_static_image_at_speed`, `cut_title_is_function`, `cut_withholds_nothing` — against a field set (`image`, `pace`, `title`, `knowledge`, `source_event_id`) that v1.5 does not emit. Either the checks come back against the v1.5 shape or the file goes; leaving it is a check nobody runs and a schema nobody obeys.
- **Chronology is measurable and nothing measures it.** `forward_ratio`, `hook_position` and `backward_jumps` are computable from the `chr_` ids in delivery order, they were v1's only real defence against the synopsis, and v1.5 reports none of them.
- **Does the trailer sample motion differently?** [[movement_action_agent]] suspects it wants `execution` almost exclusively where a feature wants anticipation and aftermath. Unsettled whether that is a directive here or at wave 6.
- **Music and title cards.** Neither is modelled. `duration_feel` stands in for rhythm a cut really carries in sound, and v1's `atmosphere.sound` per movement is not available on this branch.

## Related

[[Pipeline v1.5]] · [[Context Assembly v1.5]] · [[scene_agent]] · [[page_agent]] · [[chrono_agent]] · [[viewer_agent]] · [[movement_action_agent]] · [[dialogue_agent]] · [[dlgx_agent]] · [[frame_agent]] · [[Scope]] · [[Pacing]] · [[Dialogue Coverage]] · [[Pipeline shape beats prompt text]] · [[Scope Adherence]] · [[v1 Rules Recovered]]
