---
aliases: [chrono agent, chrono_agent, timeline lens, timeline lanes]
tags: [type/agent, project/story-atom, plan/v1.5, wave/3]
created: 2026-08-08
updated: 2026-08-09
wave: 3
kind: index
namespace: chr_, lane_
model: grok-4.3
scope_sensitive: true
---
# chrono_agent

Wave 3. Grouped — one of six parallel lenses. Indexes every event in the source, in order, tagged by timeline lane, at the grain its scope calls for. ⏳

> [!abstract] The one artifact carrying two orders at once
> Position in the list is **source order** — the order a reader meets it. The lane tag plus within-lane sequence is **story order** — the order it happened. Every other structure in the system flattens one into the other. Keeping both is what lets segmentation work in reading order while the graph still knows what actually happened when.

## Role

Answers **what happens, in what order, on which thread of time**. Shorthand only — this is an index, not a telling.

## One call, and the agent owns its own completeness

> [!danger] The continuation loop did not compensate for size — it licensed stopping
> Chrono ran under `FANOUT_CONTINUATIONS`, and the run artifacts say what that bought: **three passes, 8,006 output tokens in total against a 131,072 ceiling**, largest pass 3,736. Six percent of what one call holds, spread over three calls. **Every pass returned `finish_reason: stop`** — nothing was ever truncated. The model chose to stop and set `has_more`, three times. A review of the same run found it had **restarted mid-source and broken `lane_seq` monotonicity**: two events sitting at the same position on one lane. The loop produced a correctness fault rather than preventing one.

So chrono is a **single call in wave order**, like every other agent in v1.5. It reads the whole source, it covers it, and the role prompt tells it plainly that there is no second chance: *an unindexed stretch is a stretch nothing downstream can ever draw*, because every later wave selects from these bullets and cannot select what was never listed. [[Pipeline shape beats prompt text]] cuts both ways — the shape that invited a stop was the loop, and removing it is the fix.

### `has_more` survives as a report, not a trigger

The field stays in the envelope and its meaning inverts. `has_more: true` no longer means *ask me again* — nothing asks. It means **I did not finish my job**, and it is surfaced: a line on the run report and a finding for the wave-3.5 gate. Keeping the field is what lets a short index say so out loud. The last `extent` in the list says where the sweep stopped; the flag beside it says that stop was not the end of the source.

## Scope supplies a logic, never a limit

> [!danger] A count ceiling on an index is a licence to drop
> Telling chrono *"at most 300 events"* makes it stop at 300 with the last third of the source unindexed and nothing able to tell. The file is well-formed. The bullets are good. Every agent downstream reads it as complete, because a truncated index looks exactly like a finished one.

So [[Scope]] does not cap the count. It **defines the unit** — what one event *is* for this piece. Same source, different unit, complete coverage either way: a trailer and a full feature index the same text end to end and arrive at very different totals, because they were counting different things, not because one stopped early.

This is not a new mechanism. [[Scope]] already rewrites `segmentation_directive` for [[scene_agent]], `dialogue_directive` for the dialogue policy and `pacing_rule` for the cut. This is a fourth of exactly the same kind — an **`event_grain_directive`**, one sentence swapped into the role prompt, the call shape unchanged. [[Pipeline shape beats prompt text]].

| Scope | What counts as one event |
|---|---|
| full-feature | any discrete change of state. If two things could be shown in different shots, they are two events. Prefer finer |
| feature-length | a change that advances a thread or discloses something. Incidental business folds into the event it accompanies |
| short-film | a change that bears on the centre. Everything else folds up into the event it serves |
| comic | a moment a single panel could hold. Prefer moments with a legible picture |
| trailer | an image worth showing out of context. Index what could be a shot — a trailer selects rather than covers, and that is stated in [[Scope]]'s own coverage rule |

**There is still no ceiling.** The count that results is a *consequence* of the unit, not a target. Nothing in the role prompt names a number, nothing compares the running total to one, and a run that reaches the end of the source with four hundred bullets under a comic grain has not overrun anything.

### The honest consequence: the shared spine now ends at 2.5

Waves 1, 2 and 2.5 are one run serving every medium. Chrono branches per scope, and everything downstream of it branches with it. The trade is small. Chrono is one call, so re-running it per scope is cheap — and five of wave 3's six lenses are still shared, as is all of wave 2.5's dialogue extract. What moves is the seam, not the architecture. **This changes the claim in [[Architecture v1.5]]** that waves 0–3.5 are scope-independent: the scope-independent spine is now waves 1–2.5, with a scope-sensitive tail running from here. The wave-3.5 gate is still the right gate; it just now reviews a per-scope index sitting on a shared base.

## Reads

| # | Item |
|---|---|
| 1 | generic system framing |
| 2 | the normalized source, whole |
| 3 | wave-1 registries — `aes_` `vis_` `cul_` `spc_`, full |
| 4 | wave-2 registries — `cast_registry`, `location_registry`, `prop_registry`, full |
| 5 | wave-2.5 — `dialogue_extract`, full |
| 7 | **role prompt** — the single call, lanes and when a second is owed, the two orders, the `event_grain_directive` with its stated rows-per-event check and closing statement, density-follows-incident, the pivot test, index-don't-summarise, gaps |
| 8 | output mandate |
| 9 | — *(no fan-out; one call over the whole source)* |
| 10 | the ask — one line |

**What it actually needs** is the source, `cast_`, `loc_`, `prop_` and now `dlg_`. It runs after wave 2 for one reason: **its bullets name entities by id rather than by whatever words the prose used in that paragraph.** "The old man" in one chapter and "Sett" in the next are one participant or two depending on nothing but the registry, and an index whose participants are prose fragments cannot be joined to anything. It runs after 2.5 for the same reason one level up — an event that contains speech should say which speech, by id, at the moment it is indexed. The wave-1 registries are in the payload for cache reasons; nothing here turns on register or palette.

## Emits

One `chrono_index` file. Lane declarations first, then the bullet index.

```
LANES
  lane_1  the harbour week — present
  lane_2  the harbour war, twenty years prior

INDEX
  chr_0001  [lane_1]  cast_ren brings the skiff in at loc_harbour ahead of the squall
                     · (r0412–r0428)
  chr_0003  [lane_1]  cast_sett refuses to open prop_ledger · dlg_0014 dlg_0015
                     · (r0456–r0470)
  ── gap: lane_1 resumes after an unstated interval ──
```

| Field | Contents |
|---|---|
| `chr_id` | sequential in **source** order |
| `lane` | `lane_` id |
| `line` | one-line shorthand, **written in ids inline** |
| `grain` | the scope's unit, recorded so the index says what resolution it was taken at |
| `extent` | coordinate range |
| `participants[]` | `cast_` / `loc_` / `prop_` ids present — a field for querying, redundant with the inline ids on purpose |
| `dialogue[]` | `dlg_` ids delivered here |
| `lane_seq` | position within its own lane |
| `grain_check` | on the bullets where a check is taken — row reached, rows per event since the first row, rows per event over the stretch since the last check |
| `sweep_close` | on the last bullet only — last row examined, events indexed, opening rows per event against closing, rows left unclaimed |

`grain` is the unit in the directive's own words, the same phrase on every bullet. The InterKnotted run paraphrased it into another medium's unit — a comic grain recorded on a feature-length directive — which is a wrong answer to the one question that field exists to answer.

### Events claim `dlg_` ids

Now that [[dialogue_agent]] runs at 2.5, every event lists the lines delivered in it. That is what makes an event renderable later without a second lookup — a beat, a panel or a shot handed `chr_0003` is handed its speech with it, rather than resolving an extent overlap to find it. It is also what makes a dropped line visible: **a `dlg_` claimed by no event is a line the index never placed.** No scoring, no code — a set difference over two files.

### Ids are written inline, not only in a field

The bullet itself is written in the shorthand language. `cast_sett refuses to open prop_ledger` is the line; `participants[]` repeats it structurally for querying. The duplication is deliberate — it is the same read-full/write-pointer discipline the rest of the system uses, applied to the index itself: compact, machine-traversable, and rehydrating to readable prose at package time when the mechanical layer substitutes names back in. **A bullet written in names instead of ids is a bullet a later agent has to re-resolve** — and re-resolution is where "the old man" and "Sett" quietly become two people again. See [[Context Assembly v1.5#5 · Read full, write pointer]].

## Canon

Two namespaces, both ordinal. Position in the sequence is source order; the lane tag is the only thing in this file that carries story order.

| Prefix | Form | Example |
|---|---|---|
| `chr_` | ordinal · source | `chr_0117` — zero-padded to four, never reused |
| `lane_` | ordinal, declared with a name | `lane_2  the harbour war, twenty years prior` |

Tags: `wave/3` `kind/index` `scope/` `grain/` `lane/` `authored_by/chrono_agent` `locked/`.

The rule that bites here is that **this file holds two orders and the id encodes only one of them.** Number bullets as the reader meets them; a flashback is `lane_2`, not a low `chr_`. The bullet itself is written with entity ids inline — `cast_sett refuses to open prop_ledger` — because a bullet written in names is a bullet a later agent has to re-resolve.

Full grammar: [[Canon and Naming v1.5]].

## Prompt engineering

### Lanes are named, never numbered

`[2]` is uninterpretable three waves downstream. `lane_2 — the harbour war, twenty years prior` is usable by every agent that reads it. The declaration block at the top of the file is not decoration; it is the only thing that makes the tags mean anything. A lane is declared for: a flashback thread, a parallel simultaneous storyline, a framing narrative, a dream or account nested inside the telling, and anything the source presents out of sequence.

#### When a second lane is owed, as a test rather than a list

The list above is a list of shapes, and a list of shapes is answerable only by recognising one. The role prompt now carries a test with a coordinate answer: **can the agent name the rows where it plays?** A stretch of rows in which the thing happens — people move in it, it has a place, somebody speaks in it — is *shown*, and shown out of sequence is a lane. A stretch of rows in which somebody says it happened is *referred to*, and referred-to history belongs to [[lore_agent]] and never enters this index. One event on a lane is still enough to owe it a declaration.

The test also has to say when the answer is one, or it becomes a prompt for inventing lanes. The InterKnotted run declared **one lane on all three scopes**, which a reviewer flagged as suspicious and the source says was right: every backward glance in that episode — a mother remembering, a trunk split by lightning years earlier, a father's old voyages — is told about and never played, so it is lore rather than a lane. The prompt says so in those terms: *the count of lanes is not a quality score.*

### Index, don't summarise

The characteristic failure. Given six events the agent writes *"they argue and reconcile"* — one bullet where six belong. It reads well and destroys the artifact, because everything downstream selects from these bullets and cannot select what was never listed.

Directive: *one bullet per unit, as the grain directive defines the unit. Compression happens later, in the bands; you have no band.*

### The sweep is the numbering, and it runs once

Source order is the id order, so reading forward and minting `chr_` ids are the same act. `chr_0001` is the first event met; every bullet after it carries a higher number and an extent starting no earlier. **Two bullets in reverse extent order mean the agent went back**, which is the restart the live run performed — and the restart is what broke `lane_seq`, because the lane counters started again with it. The invariant the role prompt now states plainly: one counter per lane, running 1, 2, 3 … with nothing repeated and nothing skipped, and **two events on one lane holding the same `lane_seq` is a broken file**.

Lanes are declared once, ahead of the first bullet. There is no such thing as a lane declared late in a single-call agent — the declaration block is part of the same answer — but there must never be a `chr_` tagged at a lane nothing declares.

Within a lane, `lane_seq` follows *what happened*, not what was met. In the ordinary case those coincide and the counter just increments along the sweep; where a lane's own events are shown out of order, the two diverge, and that divergence is the entire reason the field exists beside `chr_`.

### Failure: inconsistent grain across a long source

The failure specific to scope sensitivity, and it drops nothing, which is what makes it hard to see. The agent fine-grains the exciting stretches — the fight, the confrontation, the arrival — and coarse-grains the quiet ones, because fine detail feels warranted where the prose is dense with incident. Coverage is complete. Every row is indexed. And the piece has been silently reweighted: the quiet third of the source now supplies six bullets against the loud third's forty, so every downstream selection treats it as minor.

Directive: *apply one unit to the whole source. A quiet stretch indexed coarsely and a loud one indexed finely is not compression, it is a distortion of what the story spends its time on.*

The read is bullets per coordinate span, plotted across the source: a run with the right total and the wrong distribution fails this check and passes every other one.

#### The directive named the failure; what it lacked was a test

The first live run drifted from roughly **10 rows per bullet at the opening to 299 at the close** — the same unit nominally, applied at a thirtieth of the resolution by the end. Naming a failure is not a method for avoiding it, and a unit held as a feeling does not survive a manuscript. So the role prompt hands the agent the same check the reviewer uses, as arithmetic it can run while it writes:

1. Index the opening stretch by the unit as written, then divide rows covered by bullets spent. That figure — **rows per event** — is what the unit costs on this source.
2. Recompute it on the current stretch at every natural join: a chapter end, a scene break, a jump between lanes.
3. Same order of magnitude means the grain held. Ten or thirty times coarser is not a quieter stretch, it is the same source read at a tenth or a thirtieth of the resolution.

Two guards keep the check from becoming the failure it exists to prevent. **It is a ratio, never a total** — it never says stop and says nothing about how many bullets the index ends with. And **the fix is always more bullets, never fewer**; a check answered by coarsening what remains until the figures agree is the same drop arriving by a worse route, because the file then carries arithmetic saying the grain held.

Wobble is expected and is not the signal: a page of one continuous action genuinely costs many rows, a page of rapid exchange genuinely costs few. *A wobble is the source; a slope is the agent.*

#### The test was in the prompt and the run drifted anyway — because nothing made it state the number

> [!danger] A check the agent is told to run and never asked to show is a check that does not happen
> InterKnotted Ep1, 1,503 rows, all three scopes. Every one drifted the same direction: **9.4 → 36.9** rows per event under the comic grain, **13.1 → 58.5** under feature-length, **31.1 → 76.5** under short-film, measured across the offer. The comic index opened at about **5 rows per event** through the party and spent a bullet on a character shouting one word over the music; the pivot — the assignment, the mother's new office, the invitation, the conditions, the six years, at **r0509–r0627** — is **one bullet for 119 rows**. Coverage was nominally complete, `has_more` was `false`, `problems` was empty, and nothing in the artifact showed the slope.

The step that was missing is not another instruction. It is a **place to write the number down**. So the check now ends in output:

* **`grain_check`**, on the bullet where a check is taken: the **row reached**, **rows per event since the first row**, and **rows per event over the stretch since the last check**. Three figures the agent actually divided. A drift from five to thirty-seven is obvious the instant it is written beside a five, and invisible while it is only an intention not to drift.
* **`sweep_close`**, on the last bullet: **last row examined**, **events indexed**, **opening rows per event against closing**, **rows left unclaimed**. That last figure is not decoration either — the same run left **125 rows inside no extent**, including the beat immediately after the six years land.

Neither field is read by anything. That is the point: they make the grain of the index readable **off the index**, with no code reading a story to decide whether it was indexed well. [[Diagnose v1.5]] can count them; it does not have to judge them.

Two further additions, both aimed at the cause rather than the symptom:

* **Density follows incident, not excitement.** The drift is not carelessness — loud prose feels as though it deserves fine indexing. The prompt says it in the run's own terms: the party is loud and very nearly eventless, the offer is quiet and is the whole episode. *A bullet is bought by a change, not by a volume.*
* **The pivot test**, run before a long bullet is written rather than after. *If one bullet covers rows in which the story's terms change — an offer made, a condition set, a price named, a choice taken — it is not one event.* Name the turn and index its parts.

And the correction is stated as **forward-only**, because the sweep is: a bullet cannot be un-written, extents never run backwards, and telling the agent to "re-index the stretch it just left" invites exactly the restart that broke `lane_seq` on the earlier run. What the check buys is that the slip is caught after one stretch instead of after a third of the source, and the answer is more bullets from there to the last row.

#### The no-ceiling rule gets louder, because everything above asks for more bullets

Splitting the pivot, holding the unit through a quiet stretch, indexing the turn's parts — every one of them lengthens the index, and an agent that half-believes in a budget will feel each as a cost. The role prompt now says outright that nothing is being spent: no count is compared to a limit, no total is reported against a budget, no downstream agent is handed a number it can find too large. **A longer index is not a more expensive index. It is a truer one.**

### Unplaced events stay unplaced

Where the source is genuinely ambiguous about when something happened, the honest answer is a lane marked unplaced or overlapping — not a guess folded silently into an existing lane. A forced placement propagates into arcs, scenes and reveals with nothing recording that it was a guess.

### Gaps fall out for free

Between two adjacent events in the same lane there is either continuity or an interval. Marking the intervals costs nothing at index time and gives every downstream agent the ellipses of the story, which nothing in v1 ever captured. [[movement_action_agent]] at 3.5 consumes them directly: an actor at the harbour on one bullet and at the tower on the next, with an interval between, is a traversal authored as `attested: required`. Nothing else in the system notices that.

### It was the best cheap-model candidate in wave 3, and it runs on grok 4.3 anyway

The case for going cheap here is real and worth keeping on the page. High volume — one bullet per unit over the whole source — and **mechanical once the grain rule is clear**: the judgment is nearly all in the lane declarations, which are a handful of lines at the top of the file, and everything after that is disciplined enumeration against a registry that is already supplied. That is the shape a constrained model handles well, and unlike [[dialogue_agent]] the failure is legible — a summarising run produces visibly fewer bullets over the same coordinate span, readable by eye with no scoring and no code. Grain drift reads the same way.

> [!important] The roster's *(cheap candidate)* was a proposal, and building it answered it
> This lens runs on **grok 4.3**, and it is not waiting on a measurement to move. Volume was the argument for going cheap, and volume is not what the tier tracks — [[Context Assembly v1.5#4 · Model assignment]] settled the tier on **decision authority**, and this agent takes a grain directive and decides *what one event is* across a whole manuscript. Get that wrong and every container, beat and frame downstream is built on a mis-grained index, with complete coverage and nothing to report.
>
> It also could not move alone if somebody wanted it to. The model is derived from the **wave** in `waves/spec.py` rather than declared per agent, precisely so a high-volume lens cannot drift onto the cheap tier one column at a time; the DeepSeek waves are **5 and 6**, and wave 3 is not one of them. 3.2 was on that list for a while and came off it, which is the same argument reaching the same answer one wave over: authored dialogue is well specified and still decides something, so specification did not buy it the cheap tier either. Moving chrono means moving wave 3, which is six lenses and a different argument. The measurement is still worth taking — but it is a measurement of the failure described above, not of a decision that is one column away.

## What runs beside it

[[narrative_agent]] runs at **wave 3, in parallel with this agent** — not after it, so the story layer produces its **own** reading of the shape rather than weighting what chrono already listed. It cites coordinate ranges rather than `chr_` ids, because `chr_` ids do not exist yet when it runs, and the two artifacts are joined at wave 3.5 **by coordinates**. What is gained is two independent readings of one text; where they agree, the agreement is evidence rather than an inheritance. What is lost is the guarantee that no thread references an event chrono missed — covered by [[assistant_agent]]'s **gate report**, for which an event ranged by a `nar_` thread and absent here is exactly the reportable case. `contradiction_agent` was the wave that used to do this and it is retired, so the check is now produced **on demand** rather than at 3.5 on a schedule — a run nobody gates never performs it, which is the honest cost of the trade rather than a gap in it.

## Must not

- ❌ stop before the last row of the source — there is no second call, and no count, budget or completion limit stands between it and the end
- ❌ restart the sweep, renumber a lane or reissue a `chr_` — one pass forward, counters only rising
- ❌ vary the grain across the source — one unit, applied throughout, checked on a cadence and stated in `grain_check`
- ❌ leave a stretch where the story's terms change standing as one bullet — an offer, a condition, a price, a choice, each in its own rows
- ❌ answer a failed check by coarsening what remains — the correction is more bullets from there on, never fewer behind
- ❌ declare a lane for history the source only refers to — that is [[lore_agent]]'s, and a lane is owed only where the out-of-sequence moment has rows of its own
- ❌ interpret meaning, theme or significance — [[thematic_agent]]
- ❌ assign weight or importance — [[narrative_agent]] does that, beside it, on its own reading
- ❌ group events into threads — [[narrative_agent]]
- ❌ segment into scenes — a container decision at wave 4
- ❌ author motion between events — [[movement_action_agent]] at 3.5
- ❌ quote dialogue — claim `dlg_` ids; never reproduce the line
- ❌ reorder the index into story order — the list stays in source order, always

## Open

- **Does `grain` let a re-run at a different scope reuse the index?** Leaning **no** — a comic grain is not a coarsening of a feature grain but a different question asked of the same text, and deriving one from the other reintroduces exactly the drops the unit rule exists to prevent. What it *does* buy is comparability: two indexes over one source, each stating its resolution, can be diffed at the 3.5 gate. Worth having for that alone.
- **Lane granularity — closed, against the earlier lean.** The old answer here was "a lane only where more than one event sits on it", which contradicted the role prompt's *one event on it is enough* and left the recounted memory undecided either way. The shown/referred-to test decides it without counting events: a memory somebody recounts in two sentences is **referred to**, so it is [[lore_agent]]'s and gets no lane however many events are in the telling; a memory the source **plays**, with rows of its own, is a lane even at one event, because the lane tag is the only thing carrying story order. What remains open is only the boundary case of a source that plays a memory for two rows inside a paragraph of narration — the test answers it *lane*, and no run has yet produced one to check that against.
- **Does the drift check want an eye at the 3.5 gate?** `grain_check` and `sweep_close` are prose the agent wrote, so nothing computes from them and nothing should — but the same arithmetic *is* computable from `extent` alone, which is how the InterKnotted slope was measured in the first place. A mechanical rows-per-event profile in [[Diagnose v1.5]] would order and report without judging any story, and it would catch the case these fields cannot: an index whose stated figures are wrong.
- **Simultaneity.** Two lanes running at the same moment need an anchor between them. A field here, or something the gate report reads off the lanes afterwards? There is no cross-reading wave to put it in — `contradiction_agent` is retired and the `ctr_` namespace it would have minted never entered [[Canon and Naming v1.5]] §6.

## Related

[[Pipeline v1.5]] · [[Context Assembly v1.5]] · [[Architecture v1.5]] · [[dialogue_agent]] · [[narrative_agent]] · [[assistant_agent]] · [[movement_action_agent]] · [[viewer_agent]] · [[scene_agent]] · [[cuts_agent]] · [[page_agent]] · [[Scope]] · [[Density Band]] · [[Pacing]] · [[Pipeline shape beats prompt text]]
