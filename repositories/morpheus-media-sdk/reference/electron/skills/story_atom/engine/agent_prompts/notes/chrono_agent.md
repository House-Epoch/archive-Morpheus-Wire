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

> **The prompt itself:** [[prompts/chrono_agent|what this lens is actually sent]] — the role prompt verbatim, its scope overlays, its worked example, and which registries reach it in which segment. This note says why; that one says what.

Wave 3. Grouped — one of six parallel lenses. Indexes every event in the source, in order, tagged by timeline lane, at the grain its scope calls for. ⏳

> [!abstract] The one artifact carrying two orders at once
> Position in the list is **source order** — the order a reader meets it. The lane tag plus within-lane sequence is **story order** — the order it happened. Every other structure in the system flattens one into the other. Keeping both is what lets segmentation work in reading order while the graph still knows what actually happened when.

## Role

You are the **story-flow indexer**: write the **complete story** as an ordered list of **event bullets** — every action and change that advances a thread — **at the grain the run’s event-grain directive names**. Not an extractor — you author from what you are given; how far beyond literal source is decided only by freedom and scope. You also **place speech**: tag and disperse existing `dlg_` across the events that deliver them, and where speech is needed without `dlg_`, leave a brief summary cue (never conversation) so `dlgx_agent` can script later. Shorthand only — this is an index, not a telling.

## The unit: a `chr_` is a story-progress point, not a panel

> [!danger] The 12x drift is a granularity fault, not a discipline failure
> The index opened at **2.9 rows per event** across the party and closed at **36.0** after the offer landed, over one 1,503-row episode, and no amount of "hold the unit" in the role prompt moved it. The cause is that the bullet was being written at **panel granularity** — a line describing what a picture contains. That is dense wherever the prose is visually rich and thin wherever it is not, so the figure tracks *visibility* rather than incident, and visibility varies twelvefold across a manuscript while incident does not. The party is not more eventful than the offer. It is more visible.

The live run's opening three bullets, over eleven rows, are the whole diagnosis:

```
chr_0001  (r0011–r0018)  loc_high_forest canopy grown into terraces with bioluminescent veins and hanging lantern globes
chr_0002  (r0019–r0020)  cast_lyra stands at top of stair overlooking crowd, ears raised sharply
chr_0003  (r0021–r0021)  cast_kirya leans into cast_lyra shoulder, triumphant
```

**Not one of them is a thing that happened.** A canopy is a place and [[location_agent]] already owns it; the other two are poses. A reader of that index can say what the party looks like and not what occurs in it. The correct bullet over those rows is `cast_lyra and cast_kirya arrive at the festival in loc_high_forest`, extent `(r0011–r0027)` — and the whole 119-row party is **nine bullets**, against roughly thirty-five at the live grain.

The role prompt carries those three bullets verbatim as its worked negative example. Naming the failure abstractly had already been tried on that page and did not hold; the file now shows the run its own output.

### The two fields carry different things

| | |
|---|---|
| `line` | a **to-the-point summary**. Short. What happened, not how it looked |
| `extent` | the coordinates, as **granular** as the material needs |

The cut test, stated in the prompt as a rule the agent runs on every line: **if the line is doing work the coordinates already do, cut the line.** Twenty-nine rows of dancing — the open circle, the crowd adopting them, the bad steps, the rescue, the heel-tap, the collapse against the rail — is one bullet whose line is **`they dance`**, extent `(r0028–r0056)`. Nothing is lost: every one of those moments is at the coordinates for the wave that needs them. This is [[Context Assembly v1.5#5 · Read full, write pointer]] applied to the index itself, and a line that re-narrates its own rows has copied the source into a field that exists to point at it. The *how* belongs to [[beat_agent]] at wave 5 and [[frame_agent]] at wave 6.

### The four rules that follow from it

- **Setting rides inside the event it hosts.** Rows r0011–r0018 describe the forest; they are covered by the arrival that happens in them, which is why the extent runs `(r0011–r0027)` and not `(r0019–r0027)`. This is what keeps coverage complete without set dressing becoming a story event, and it is also where unclaimed rows come from: extents that hug only the rows a line mentions left **135 rows inside no extent** on the measured run.
- **One bullet may span many moments when they are one movement of the story.** Six distinct actions over twenty-nine rows are one bullet if the story's answer to *what happened here* is *they danced*. The tell for the other direction is exact: **writing the second half of a gesture as its own bullet is beat granularity, and it is wave 5's job.**
- **Speech is not an event.** Four exchanges of dialogue in a stretch is one bullet if what happened is that somebody brought drinks. The lines are claimed as `dlg_` ids on that bullet; a long `dialogue[]` is not evidence of a coarse index.
- **Density follows incident, not visibility.** Reframed from the old *not excitement*, which the measurement now shows was the wrong axis. The party is loud, crowded, richly described and nearly eventless. The offer is quiet, plain and is the whole episode, and it earns *more* bullets per row, not fewer.

### What it does to the arithmetic

At panel granularity the index has no natural size, because it tracks how vividly the prose is written — which is why a cap could never bind it and why the live run reached 80 bullets and was still drifting. At story-flow granularity it tracks the story, and the band becomes meaningful: 119 rows at nine bullets is about thirteen rows to a bullet. What the arithmetic will not survive is a return to panel-level bullets, which overshoots any cap by an order of magnitude and calls it thoroughness.

> [!bug] The *roughly 40–60* this page used to print was an arithmetic error, and the three-run measurement was read against it
> Thirteen rows to a bullet over a 1,503-row episode is **about 115 bullets**, not 40–60. Forty to sixty is 25–37 rows a bullet — *coarser* than the worked party example, on a page whose next rule is that the quiet stretch earns **more** bullets per row than the loud one. The two figures contradict each other and the smaller one was the more quotable, so it travelled. Against `budget.py` it is the **ceiling** that matches this grain — 100–133 events from a 400-frame job is eleven to fifteen rows a bullet — and the floor of 38–50 from a 150-frame job asks for 30–40, which is a real instruction to read the story coarsely and should be stated as one rather than dressed as the same grain. The corrected claim: **the worked example is thirteen rows a bullet at the party and about twelve across the offer, and a source of this length read at that unit comes to something over a hundred bullets.** The role prompt now says so and does the division on the page.

> [!warning] A single run is not evidence here
> `TEMPERATURE = 0.65` in `storyatom/agents/runner.py` and no seed anywhere. Eight chrono runs on near-identical prompts returned **108, 6, 127, 58, 95, 22 and 288** events, and two runs with identical operative instructions returned 41 and 15. Any claim that a prompt change moved the grain has to survive more than one sample. Two instruments on this page are known dead and should not be leaned on as evidence either: `grain_check` was emitted **zero** times across all eight runs, and `sweep_close` wrote *0 rows unclaimed* in **six of eight** runs where hundreds of rows were unclaimed. Coverage is computed from the extents, never read off the agent's own figure.

## The three-run measurement: the unit changed, and the count was taken by a borrowed cap

Three independent live runs of the rewritten prompt, same source (InterKnotted Ep1, 1,503 rows), feature-length, `--gate none`, **no frame budget submitted**. Every figure below was computed from the extents in `store.db`, never read off the agent's own fields.

| | live reference | run 1 | run 2 | run 3 |
|---|---|---|---|---|
| events | 80 | 22 | 27 | 18 |
| rows/event | 18.8 | 68.3 | 55.7 | 83.5 |
| slope, Q1→Q4 | 12.6x | 3.0x | 4.0x | 2.25x |
| rows unclaimed | 135 | 110 | 10 | 0 |
| place/pose/mood bullets | 3 in the first 3 | 0 | 0 | 0 |

**The unit changed and it is the one unambiguous win.** Not one bullet across 67 is a canopy, a stance or an atmosphere; every line has a verb of consequence and a subject; no line re-narrates its own rows. Three agents each asked what the episode is about *from the index alone* returned the same story — a departure story, the party as the life she is losing, the offer as what takes it — agreeing on the arrival, the walk home, the shuttle, the meal, the announcement, the six years, the falls, Bok's confession, and the boarding. The index reads as a debrief instead of a slideshow, which is exactly what the rewrite was for.

> [!danger] The cap the runs held was the **scene band**, read out of the density block
> All three wrote `inside the 24–70 the frame budget capped` into `sweep_close` on jobs submitted with **no frame budget at all**, and run 3 divided by it: *one every 21.5 at its floor* is `1503 / 70`. `24–70` is `Band(floor=24, ceiling=70)` for `"scene"` in `feature-length`, printed in chrono's own payload at `prefix.md:1565` as **Scenes for the whole piece: 24–70**, under a heading that calls itself a contract and an instruction to *merge or cut until it fits*. The counts 18, 22 and 27 sit at and below that floor. Earlier runs on the previous prompt — comic 288, short-film 53, trailer 22 — cite no band in `sweep_close` at all, so **the cap-hunting is new and this rewrite caused it**: the page taught the agent that a cap is a rate it can hold itself to at the row it is standing on, and then a line reading *the band in your payload lands on it* sent it to a payload whose only band counts scenes.

That reframes the variance. 18/22/27 is a spread of 1.5x where the prior study saw 6–288 on near-identical prompts, and the tightness is **not** evidence the unit stabilised the count — it is three runs converging on the same borrowed number. The unit stabilised the *lines*; the band stabilised the *count*, at roughly a fifth of what the unit implies.

**What still fails, in all three:**

- **The slope still runs the wrong way.** 3.0x, 4.0x and 2.25x, every one coarser after the offer lands. Down from 12.6x, but the *direction* is unchanged, and the page's own claim is that the correct index inverts it. The magnitude fell because the panel unit went; the direction did not move at all.
- **The pivot bought nothing.** The stretch the whole episode turns on is fused in every run: *family shares meal and cast_lyron announces colony assignment* (run 3), *cast_lyra accepts the six-year journey; cast_lyron states the conditions* followed by a bullet reacting in shock to a decision the previous bullet already made (run 2). The prompt carried a fully worked *negative* example of coarsening and only a prose description of the split, so the worked example was the only thing copied. It now carries the pivot worked at the same size, over `r0509`–`r0627`.
- **The conjunction is the drop.** *cast_kirya brings drinks and cast_bok watches from the drink table* is `chr_0007` and `chr_0008` of this page's own corrected index, fused, and it appears in runs 2 and 3 nearly verbatim; run 1 has *reflects alone at loc_observation_limb then meets cast_kirya*. The cut test asks for shorter lines and the agent obeys by fusing rather than trimming. The role prompt now separates the two: cutting words is not cutting bullets.
- **The audit fields are still not evidence.** `grain_check` fired 0, 2 and 0 times. `sweep_close` claimed *0 rows unclaimed · every extent begins where the last one ended* on run 1, which had 110 unclaimed rows in six runs and six extents that did not; and all three reported a cap that did not exist. It is now fabricating fluently rather than merely wrongly, which is worse.
- **Coverage is improved but not held.** 0 and 10 unclaimed on two runs against the reference's 135, and 110 on the third — including `r0140`–`r0179`, which is Bok failing to ask, the last song, the two of them leaving and the bridge workers, i.e. this page's own `chr_0009`. It was dropped, not merged.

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
| full-feature | one movement of the story, read at its finest resolution — every distinct movement indexed in its own right, nothing folded into a neighbour for being small or quiet |
| feature-length | a change that advances a thread or discloses something. Incidental business folds into the event it accompanies |
| short-film | a change that bears on the centre. Everything else folds up into the event it serves |
| comic | a movement read at the resolution a page is cut from, with something in it to see |
| trailer | one movement, read at its finest, with the **line** naming the visible turn inside it |

**The directive sets the resolution; it does not set what a bullet is.** A finer directive means a movement the coarser reading holds in one bullet is worth two. It never means a bullet becomes a description of a picture, and the unit section above holds at every grain in that table.

**Three of the five once did redefine the unit, and every one of them has been rewritten.** full-feature read *if two things could be shown in different shots, they are two events — prefer the finer reading*; comic read *a moment a single panel could hold*; trailer read *an image worth showing out of context… a moment that could not be a shot simply does not form an event here*. All three made the picture the test at the wave that indexes motion, and all three arrived **below** the role prompt in the payload, so the agent read the unit and then read the contradiction. The drawability test now lives at [[panel_agent]], wave 5, which authors the drawings.

The trailer's carried a second fault worth remembering, because it is the one that cost coverage rather than grain: *does not form an event here* is a sentence telling an indexer that some rows need no bullet. Seven probe runs left between 108 and 1,061 rows inside no extent and all seven reported none. A unit may say how finely to read; it may never say which rows to skip.

**The lesson about where to look.** None of the three was visible in the role prompt — the role prompt was correct throughout. They were only visible in an **assembled payload**, read in the order the agent reads it. Checking this file, or `chrono_agent.md`, cannot find this class of fault.

**Nothing supplies a ceiling.** A unit is a resolution and never a count, and a run that reaches the end of the source with four hundred bullets under a comic grain has not overrun anything. The scope does not bound the count and neither does a submitted frame budget — the section below is about where that budget went instead, and why it had to go there.

## The frame budget does not cap this index — the cap moved to wave 5

> [!danger] The old rule was right about the danger and did not prevent it
> *A ceiling on an index is a licence to drop* remains true of a bare ceiling. But the run measured after that rule was written shows it was not sufficient either: with no ceiling at all, the index drifted **9.4 → 36.9** rows per event under comic, **13.1 → 58.5** under feature-length and **31.1 → 76.5** under short-film, and left **125 / 87 / 206** source rows inside no extent. No ceiling did not buy coverage. It bought an agent with nothing to measure itself against.

`frame_budget` was briefly turned into a `chr_` band here, and it did not survive contact with the thing a cap has to be. **A global cap on an index is a number the agent can only guess against**: sweeping a manuscript, it cannot see how much source is left when it spends its tenth bullet, so it holds a rate it invented and reports having held the one it was given. Three runs submitted with *no* budget went and found the scene band, divided by it and wrote `inside the 24–70 the frame budget capped` into `sweep_close`.

So `storyatom/budget.py` spends the budget one tier down. Three quarters of it buys **beats**, wave 4 divides those by the scenes it actually cut, and each [[beat_agent]] call is handed its own share in its scene slice. **That per-scene allowance is the only cap in the system**, and it is the first one an agent can hold itself to, because it is spent inside one call over one scene the agent has read end to end.

What reaches this page is the other half of the same decision. Chrono is uncapped, permanently and by design, and the role prompt says so in those words — including that the `## THE FRAME BUDGET` section in its own payload binds somebody else. Its instruction about size is one sentence and it is a coverage obligation: **every row of the source falls inside some event's extent.**

### The count is small, and that is the finding

Three live runs of the story-flow prompt over 1,503 rows returned **22, 27 and 18** events, against the prior panel-granularity prompt's swing of 6 to 288 over eight runs. The motion of a story is stable and it does not scale with how many pictures somebody ordered, which is exactly why capping it against a frame budget was asking the wrong tier to absorb the number. The budget's stated expectation for `chr_` is a consequence, printed as one, and nothing compares a run to it.

### Widest bullets are correct, and splitting them is wave 5's job

The material that used to live here — the pivot test, the drift procedure, *a stretch where the story's terms change is not one event*, density-follows-incident, the failure modes about summarising where the story turns — moved to [[beat_agent]] with the cap. It was not wrong; it was one wave too high. A beat **is** the finer event, and splitting a movement into its turns is precisely what wave 5 is for. Left on this page beside *`they dance` over twenty-nine rows is one bullet*, it told the agent two things at once and the agent drifted.

What chrono keeps is the motion, the sweep, the coverage obligation, the lane rules, the one-unit-throughout rule and a `grain_check` that is a **position statement** rather than a drift instrument: the row reached and rows per event so far, written as the division that produced them.

Nothing enforces any of it. No code fails a run, truncates a list, merges a bullet or renumbers an index to make a total come out; the landing report in [[Diagnose v1.5]] reports `chr_` as unmeasured, because nothing banded it.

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
| 7 | **role prompt** — the single call, the unit (story flow, the summary/extent split, setting inside the event, speech is not an event) with the live run's three panel-granularity bullets as its negative example, lanes and when a second is owed, the two orders, the `event_grain_directive` with its position statement and closing statement, **no cap of any kind** and the frame budget named as somebody else's, gaps |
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
| `line` | a **to-the-point summary of what happened**, short, **written in ids inline** — never a re-telling of the rows, and cut wherever it does work the extent already does |
| `grain` | the scope's unit, recorded so the index says what resolution it was taken at |
| `extent` | coordinate range — the whole stretch the event runs over, setting included. This is where the detail lives |
| `participants[]` | `cast_` / `loc_` / `prop_` ids present — a field for querying, redundant with the inline ids on purpose |
| `dialogue[]` | `dlg_` ids delivered here |
| `lane_seq` | position within its own lane |
| `grain_check` | on the bullets where a check is taken — row reached, rows per event since the first row, rows per event over the stretch since the last check, and the rate the cap asks for where a budget supplied one |
| `sweep_close` | on the last bullet only — last row examined, events indexed against the cap where there was one, opening rows per event against closing and against the given rate, rows left unclaimed |

`grain` is the unit in the directive's own words, the same phrase on every bullet. The InterKnotted run paraphrased it into another medium's unit — a comic grain recorded on a feature-length directive — which is a wrong answer to the one question that field exists to answer.

### Events claim `dlg_` ids

Now that dialogue runs at 2.5, every event lists the lines delivered in it on `dialogue[]` **at index time**. **Mode A only** (Ratified §17): that is the sole delivery path — no extent-overlap substitute. A beat handed `chr_0003` gets exactly those claimed ids. A `dlg_` on no `chr_.dialogue[]` is unclaimed (gate: `unclaimed_dialogue`).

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

### Index the picture, or summarise the turn — the two failures the unit sits between

The characteristic failure **as measured** is the first one: the agent indexes what a shot contains, and the canopy, the stair and the shoulder become three bullets over eleven rows. The role prompt shows it that run's own output.

The opposite failure survives here in one form only: **two movements fused into one line by a conjunction.** Given an argument and a reconciliation the agent writes *"they argue and reconcile"*, and the index has one selectable moment where the story has two. It reads well and it is checkable mechanically — read every line back for *and*, *then*, *while*, *as* and the semicolon.

What separates that from a wide bullet is not the length of the extent, which is why the old wording was reachable as an argument for panel granularity. `they dance` over twenty-nine rows is one movement and one bullet; *they argue and reconcile* over the same twenty-nine rows is two movements. **Asking what turned *inside* a movement is a different question, and it now belongs to [[beat_agent]]**, which is handed the movement and its rows and opens it out.

### The sweep is the numbering, and it runs once

Source order is the id order, so reading forward and minting `chr_` ids are the same act. `chr_0001` is the first event met; every bullet after it carries a higher number and an extent starting no earlier. **Two bullets in reverse extent order mean the agent went back**, which is the restart the live run performed — and the restart is what broke `lane_seq`, because the lane counters started again with it. The invariant the role prompt now states plainly: one counter per lane, running 1, 2, 3 … with nothing repeated and nothing skipped, and **two events on one lane holding the same `lane_seq` is a broken file**.

Lanes are declared once, ahead of the first bullet. There is no such thing as a lane declared late in a single-call agent — the declaration block is part of the same answer — but there must never be a `chr_` tagged at a lane nothing declares.

Within a lane, `lane_seq` follows *what happened*, not what was met. In the ordinary case those coincide and the counter just increments along the sweep; where a lane's own events are shown out of order, the two diverge, and that divergence is the entire reason the field exists beside `chr_`.

### Failure: inconsistent grain across a long source

The failure specific to scope sensitivity, and it drops nothing, which is what makes it hard to see. The agent fine-grains the exciting stretches — the fight, the confrontation, the arrival — and coarse-grains the quiet ones, because fine detail feels warranted where the prose is dense with incident. Coverage is complete. Every row is indexed. And the piece has been silently reweighted: the quiet third of the source now supplies six bullets against the loud third's forty, so every downstream selection treats it as minor.

Directive: *apply one unit to the whole source. A quiet stretch indexed coarsely and a loud one indexed finely is not compression, it is a distortion of what the story spends its time on.*

The read is bullets per coordinate span, plotted across the source: a run with the right total and the wrong distribution fails this check and passes every other one.

#### The unit was most of the fix, and the rest of the apparatus went one wave down

> [!danger] A check the agent is told to run and never asked to show is a check that does not happen
> InterKnotted Ep1, 1,503 rows, all three scopes, under the panel-granularity prompt. Every one drifted the same direction: **9.4 → 36.9** rows per event under the comic grain, **13.1 → 58.5** under feature-length, **31.1 → 76.5** under short-film, measured across the offer. Coverage was nominally complete, `has_more` was `false`, `problems` was empty, and nothing in the artifact showed the slope.

The first defence turned out not to be discipline. **It was pricing the unit as story flow.** A bullet written as what a picture contains tracks how visibly the prose is written, and visibility varies twelvefold across a manuscript while incident does not; a bullet written as a movement costs the same whether the movement runs two rows or twenty-nine. Rewritten around motion, three runs came back at 22, 27 and 18 events — a 1.5x spread against the prior 6-to-288 — with coverage rising from 135 unclaimed rows to as few as 10 and the slope falling from 12.6x to 3.0–4.0x.

What is left on this page is small on purpose:

* **`grain_check`** is now a **position statement**: the row reached and rows per event since the first row, written as the division. It says where the sweep is, which is what makes a coverage claim checkable. It is no longer a drift instrument with a correction attached.
* **`sweep_close`**, on the last bullet: **last row examined**, **events indexed** beside the words *no cap submitted*, **opening rows per event against closing**, **rows left unclaimed**. That last figure is not decoration — the measured run left **125 rows inside no extent**, including the beat immediately after the six years land.

Neither field is read by anything. That is the point: they make the grain of the index readable **off the index**, with no code reading a story to decide whether it was indexed well.

##### What moved to [[beat_agent]], and why it is right there

The rest of the apparatus this page built up is now wave 5's, in full: **the pivot test**, **the drift procedure and its rows-per-event checks**, ***a stretch where the story's terms change is not one event***, **density follows incident not visibility**, and the failure modes about **summarising where the story turns** and **reading visibility as incident**.

None of it was wrong. It was one wave too high. Every one of those passages argues for splitting a movement into its turns, and at wave 3 that argument sits directly beside *`they dance` over twenty-nine rows is one bullet* — a file telling an agent both things drifts, and did. At wave 5 the same passages are exactly right, because a beat **is** the finer event and a `chr_` arrives with its rows attached. They were rewritten there to speak in beats over one scene rather than bullets over a source: the pivot test asks what turns inside *this* scene, and the drift check runs across the scene's own span with the correction being *move a beat*, not *add one*, because wave 5 has an allowance and wave 3 does not.

#### Nothing here is softened by a cap, because there is no cap

The count is a *consequence* of a unit applied evenly, and the only thing that ends this index is running out of source. The role prompt says outright that no heading in the payload caps it — not the density band, not a scene count, not the frame budget — and that a cap it was not handed is a fabrication with its name on it. Three runs given no budget went looking anyway and came back citing one, which is why the sentence is now a prohibition rather than a caveat.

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

- ❌ index a place, a pose, a mood or what a shot contains as an event — a bullet is a thing that happened, and setting rides inside the event it hosts
- ❌ re-narrate a bullet's own rows in its `line` — the line summarises, the extent holds the detail
- ❌ split one movement of the story into the halves of a gesture — beat granularity, and it belongs to [[beat_agent]] at wave 5
- ❌ mint a bullet whose whole content is that somebody spoke — claim the `dlg_` ids on the event that delivers them
- ❌ stop before the last row of the source — there is no second call, and no number anywhere is a point at which the sweep ends
- ❌ take a cap from anywhere — nothing caps this index, and the frame budget in its payload binds [[beat_agent]] per scene
- ❌ restart the sweep, renumber a lane or reissue a `chr_` — one pass forward, counters only rising
- ❌ vary the grain across the source — one unit, applied throughout, with the position stated in `grain_check`
- ❌ split a movement because its extent runs wide — what turns inside it is [[beat_agent]]'s at wave 5
- ❌ declare a lane for history the source only refers to — that is [[lore_agent]]'s, and a lane is owed only where the out-of-sequence moment has rows of its own
- ❌ interpret meaning, theme or significance — [[thematic_agent]]
- ❌ assign weight or importance — [[narrative_agent]] does that, beside it, on its own reading
- ❌ group events into threads — [[narrative_agent]]
- ❌ segment into scenes — a container decision at wave 4
- ❌ author motion between events — [[movement_action_agent]] at 3.5
- ❌ quote dialogue — claim `dlg_` ids; never reproduce the line
- ❌ reorder the index into story order — the list stays in source order, always

## Open

- **The density band is still in chrono's payload, and only prose stops it being taken.** The fix applied is text: `## The band governs authored containers only` now cancels *count before you close* and *merge or cut until it fits* by name, and the role prompt names the 24–70 and what three runs did with it. That is a mitigation, not a removal — the block is in the shared wave-3 prefix, so suppressing it for an index-only lens costs the prompt cache across all six lenses, which is a real trade and nothing here decides it. The clean answer is that an agent authoring no container should not be handed a band for containers at all, and the honest state is that it still is.
- **The scope units that described a picture — CLOSED, all three, in code.** This entry used to name two of them (`full-feature`'s *if two things could be shown in different shots* and the comic overlay's *a bullet has to resolve to one drawing*) and record that changing them was a policy change nobody had made. They have since been changed, and so has a third the entry never named: `trailer`'s *an image worth showing out of context… a moment that could not be a shot simply does not form an event here*. All three now set resolution only; the drawability test is [[panel_agent]]'s. What is worth carrying forward is **why the third was missed for a whole round of this work** — it was checked by reading role prompts and scope files, and the fault is not visible there. It is visible only in an assembled payload, because the directive is appended below the role prompt and reads as the last word on the unit. The check that finds this class of fault is: build the real call, for every scope, and read the directive in position.
- **Does `grain` let a re-run at a different scope reuse the index?** Leaning **no** — a comic grain is not a coarsening of a feature grain but a different question asked of the same text, and deriving one from the other reintroduces exactly the drops the unit rule exists to prevent. What it *does* buy is comparability: two indexes over one source, each stating its resolution, can be diffed at the 3.5 gate. Worth having for that alone.
- **Lane granularity — closed, against the earlier lean.** The old answer here was "a lane only where more than one event sits on it", which contradicted the role prompt's *one event on it is enough* and left the recounted memory undecided either way. The shown/referred-to test decides it without counting events: a memory somebody recounts in two sentences is **referred to**, so it is [[lore_agent]]'s and gets no lane however many events are in the telling; a memory the source **plays**, with rows of its own, is a lane even at one event, because the lane tag is the only thing carrying story order. What remains open is only the boundary case of a source that plays a memory for two rows inside a paragraph of narration — the test answers it *lane*, and no run has yet produced one to check that against.
- **Does the drift check want an eye at the 3.5 gate?** `grain_check` and `sweep_close` are prose the agent wrote, so nothing computes from them and nothing should — but the same arithmetic *is* computable from `extent` alone, which is how the InterKnotted slope was measured in the first place. A mechanical rows-per-event profile in [[Diagnose v1.5]] would order and report without judging any story, and it would catch the case these fields cannot: an index whose stated figures are wrong.
- **The trailer and the comic take no allowance, and the payload now says so rather than bending a constant.** `storyatom/budget.py` spends three quarters of the budget on beats, and neither medium has a beat: the trailer has no wave 5 at all, and a comic `panel_` **is** the drawn image, banded 1–1, so three quarters of a budget in panels would contradict the identity that band states. Both are told *this budget caps nothing on this scope*. That is honest and it is not finished — a budgeted trailer still has a frame budget and no tier holding it, and closing that means either a scope-dependent share or declaring those media unbudgeted. Nothing in a role prompt can decide it.
- **`evt_` has no place in the budget's arithmetic and it is still the unit a frame draws.** `budget.py` reads *one frame per beat plus the earned second*; the pipeline hangs a `frame_` off an `evt_`, and [[beat_agent]] authors both beats and the events inside them. Whichever is right, `frames ≈ beats × 4/3` and *one frame per `evt_`* are two answers to how many pictures a piece contains, and only a run measuring both can settle it.
- **Simultaneity.** Two lanes running at the same moment need an anchor between them. A field here, or something the gate report reads off the lanes afterwards? There is no cross-reading wave to put it in — `contradiction_agent` is retired and the `ctr_` namespace it would have minted never entered [[Canon and Naming v1.5]] §6.

## Related

[[Pipeline v1.5]] · [[Context Assembly v1.5]] · [[Architecture v1.5]] · [[dialogue_agent]] · [[narrative_agent]] · [[assistant_agent]] · [[movement_action_agent]] · [[viewer_agent]] · [[scene_agent]] · [[cuts_agent]] · [[page_agent]] · [[Scope]] · [[Density Band]] · [[Pacing]] · [[Pipeline shape beats prompt text]]
