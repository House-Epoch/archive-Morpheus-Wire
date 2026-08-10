---
aliases: [agent roster, roster v1.5, lens roster, the agents]
tags: [type/index, project/story-atom, plan/v1.5]
created: 2026-08-08
updated: 2026-08-08
---
# Agent Roster v1.5

Index of every agent. One note each, all answering the same six questions. 🧭

The spec they are written against: [[Context Assembly v1.5]]. The id grammar and tag vocabulary they all obey: [[Canon and Naming v1.5]]. The constraints and the wave diagram: [[Pipeline v1.5]]. Where the graph lives: [[Architecture v1.5]]. What these agents actually wrote when they were run, read back against the contracts on this page: [[Diagnose v1.5]]. The open plan for shape, parallel identity, and serving the graph as context: [[Agent Graph and Context Engine]].

---

## Wave 1 · The ground — source only, grouped

Written first because everything downstream is described **inside** a declared look, an idiom and a body — not described neutrally and styled afterwards. [[Declare before you draw]] at the top level.

| Note | Kind | Owns | Model | The one question |
|---|---|---|---|---|
| [[aesthetic_agent]] | interpret | `aes_` | strong | how should this look, as a made object |
| [[visuals_agent]] | interpret | `vis_` | strong | what is the executable spec for that look |
| [[cultures_agent]] | interpret | `cul_` | strong | what ways of living are expressed |
| [[species_agent]] | declare | `spc_` | strong | what kinds of being exist |

## Wave 2 · Entities — source + wave 1, grouped

Declaration **and** description in one lens. Enrichment is deleted; these three finish their own work.

| Note | Kind | Owns | Model | The one question |
|---|---|---|---|---|
| [[cast_agent]] | declare | `cast_` `age_` only | strong | who are the principals (people + animals); extras/crowds → presence_agent |
| [[location_agent]] | declare | `loc_` `subloc_` | strong | where does this happen, and what does it look like from every side |
| [[prop_agent]] | declare | `prop_` `mode_` | strong | what things are handled, and what do they look like in each condition |

## Wave 2.5 · Dialogue — alone

| Note | Kind | Owns | Model | The one question |
|---|---|---|---|---|
| [[dialogue_agent]] | extract | `dlg_` | strong · **one call, whole source** | what is said, by whom, how |

It runs alone between two waves because `dlg_` ids are a **vocabulary everything after it writes in** — chrono events claim them, relations cite them as evidence, themes carry on them. It also primes the cache for wave 3's six lenses.

> [!warning] It used to be asked again, and being asked again is what made it incomplete
> This was one of exactly two agents that ran on continuations: it returned `has_more: true` and was handed the same payload with an ask naming what it had already covered. **Seven passes reached roughly 60% of the speech in the source.** The largest returned 23,050 output tokens and the six around it averaged under 3,000, against a ceiling of 131,072 — so this was never an agent running out of room, it was an agent stopping because stopping was on offer. One call now, over the whole source, and the ask says so. See [[Pipeline v1.5]] § *One call per target*.

## Wave 3 · Lenses — source + waves 1–2.5, grouped

Six readings of the same text, each looking for one kind of thing, **all blind to each other**. The full story as events lands here. They compose through the two universal join keys: entity ids and coordinates.

| Note | Kind | Owns | Model | The one question |
|---|---|---|---|---|
| [[chrono_agent]] | index | `chr_` `lane_` | strong *(cheap candidate)* · **one call, whole source** · **scope-sensitive** | what happens, in what order, on which thread of time — at the grain its scope calls for |
| [[relation_agent]] | extract | `rel_` | strong | how does everyone stand to everyone else |
| [[faction_agent]] | declare | `fac_` | strong | what organised groups exist, and what does belonging do to a person |
| [[narrative_agent]] | compose | `nar_` `ke_` `cfl_` | strong | what story is being told, what it turns on, what pushes against what |
| [[thematic_agent]] | interpret | `thm_` | strong | what this is about, and where it says so |
| [[lore_agent]] | interpret | `lore_` | strong | what happened before, that this assumes |

[[chrono_agent]] is the other agent that ran on continuations, and an index is where the failure is worst. Its three passes spent 8,006 output tokens between them against a ceiling of 131,072, and the third **restarted mid-source and broke `lane_seq` monotonicity**. A truncated index looks exactly like a finished one — nothing between the covers announces that it is missing — so this is the one artifact where a resumption that loses its place is invisible, and it gets the single call that has the whole source in view.

## Wave 3.2 · Authored dialogue — alone, and the only freedom-gated wave

| Note | Kind | Owns | Model | The one question |
|---|---|---|---|---|
| [[dlgx_agent]] | compose | `dlgx_` | **grok-4.3** · roster then per exchange · **scope-sensitive** | what is said here that the source did not write down |

It sits after wave 3 because a line cannot be written by someone who does not know how these people stand to each other — `rel_`, `fac_`, `nar_`, `cfl_`, `chr_` and the full `dlg_` extract are the whole brief for writing a line, and they are complete only at the end of wave 3. It sits before 3.5 because everything at 3.5 reads dialogue as evidence and would otherwise be reading half of it.

> [!danger] Under STRICT this wave is not called
> Not "runs and emits nothing" — **no call is made**, and the emptiness of `dlgx_` is how a STRICT run is checked. An agent that ran and chose to emit nothing is indistinguishable from one that ran and drifted. It is the only wave in the system the freedom tier gates.

It runs on **grok 4.3**, like everything outside waves 5 and 6, and the voice already being specified is not an argument against that. `cast_`'s four qualities and the `dlg_` extract say how a person sounds; they do not say what that person says here. A `dlgx_` is words that will be spoken on screen, invented where the source wrote none — the least constrained decision in the back half of the pipeline rather than the most, and the tier tracks decision authority. What the specification does buy is a legible failure: a line in the wrong voice reads wrong against the extract sitting in the same payload, with nothing having to score it.

## Wave 3.5 · Cross-reading — reads wave 3, grouped

| Note | Kind | Owns | Model | The one question |
|---|---|---|---|---|
| [[arc_agent]] | interpret | `arc_` | strong · per `cast_` · **scope-sensitive** | what changes in a person, and where it turned |
| [[viewer_agent]] | interpret | `vw_` | strong · **scope-sensitive** | what does the audience hold, and when |
| [[movement_action_agent]] | compose | `mov_` | strong · per event · **scope-sensitive** | who does what, where they move, how, and in what manner |
| [[states_agent]] | compose | `state_` | strong · **scope-sensitive** | what is each person wearing in each appearance the story puts them in, and what did that moment do to them |
| [[presence_agent]] | compose | `xtr_` `crd_` | strong · **scope-sensitive** | non-cast bodies on each `chr_` — interact → extra, group → crowd (people + animals) |

> [!warning] This wave was described as scope-independent, and it is not
> The line that stood here read *"The last scope-independent wave. Nothing here reads the source."* Both halves were wrong by the time the wave was built, and each for its own reason.
>
> **All four are scope-sensitive.** Every one of them reads `chr_`, and [[Context Assembly v1.5]] §3 moved scope up to [[chrono_agent]] at wave 3 — so everything reading `chr_` branches with it. A reader is either handed a feature's event set or a trailer's, and the two are not the same index at a different length. That revision is the later word and this table now agrees with it: the seam where a run is still one run for every medium ends at **2.5**, not at 3.5.
>
> **[[states_agent]] does read the source.** Wardrobe draws on the culture, the faction and what the source actually says a person is wearing, and the third of those is not reachable through any wave-3 registry. It is the one agent in this wave with the source in its load-bearing subset.
>
> Two kinds were also stale here. [[arc_agent]] is **interpret**, not compose — an arc is a reading of relations that moved, not a layer authored over them — and [[viewer_agent]] is **interpret**, not judge, because it mints its own `vw_` sequence and *judge* is the kind that inherits ids only. Both agree with their role prompts and their notes; the table was the odd one out.

---

> [!important] The seam
> Waves 1–2.5 are **fully shared** — one run serves every medium. [[chrono_agent]] takes an `event_grain_directive` from [[Scope]], so it and everything downstream of it branch; the other five wave-3 lenses stay shared. Chrono is one call, so branching there is cheap. It is also the last cheap half: roughly twenty calls above, hundreds to thousands below. That is why the gate that matters sits here. See [[Architecture v1.5]].

---

## Wave 4 · Segmentation — scope-sensitive, exclusive

Three branches that never run as siblings.

| Note | Scope | Owns | Model | What it does |
|---|---|---|---|---|
| [[scene_agent]] | film | `scene_` | strong | groups events into ordered containers under an act shape |
| [[cuts_agent]] | trailer | `cut_` | strong | selects and **reorders** into shots — its branch **ends here** |
| [[page_agent]] | comic | `page_` | strong | groups events with a page-writing perspective and page-turn discipline |

## Wave 5 · Atoms — scope-sensitive

| Note | Scope | Owns | Model | What it does |
|---|---|---|---|---|
| [[beat_agent]] | film | `beat_` `evt_` | **deepseek-v4** · per scene | wraps a scene's `chr_` events into beats and expands them into finer `evt_` |
| [[panel_agent]] | comic | `panel_` | **deepseek-v4** · per page | breaks a page into panels, composed as a whole |

Trailer skips this wave entirely — a cut goes straight to frames, because running it through beats would rebuild the chronology the cut exists to break.

## Wave 6 · Frames

| Note | Kind | Owns | Model | What it does |
|---|---|---|---|---|
| [[frame_agent]] | render | `frame_` | **deepseek-v4** · per chunk — the scope's wave-4 container | a moment in time — stop-motioned out and camera-crewed |

"Per event" was right for a film and quietly wrong for the other two branches, and it has since stopped being right for the film either — twice over, and for two unrelated reasons that are easy to run together.

**The fan-out is no longer per unit of the `frame_unit`.** One call now carries a whole chunk: one `scene_`, one `page_`, one `cut_` — the same container wave 5 fanned out over and the same one wave 7 lenses over. A frame authored alone is composed blind to the frames either side of it, so a scene came back as a run of individually defensible pictures that did not cut together. It is left unresolved in the spec table and filled in from the policy at dispatch, because writing one of the three into the roster is a roster that is right for one medium and silently wrong for two.

> [!important] `evt_` is the unit of happening. `frame_` is the unit of rendering
> They used to be the same thing, and separating them is the point: *how much happens* and *how many pictures it takes* are two different questions, and while one atom answered both, one of the two was never actually asked. [[Scope]]'s `frame_unit` still names the container a frame is a picture **of**; it no longer says there is one picture per container.
>
> **Under the film scopes an `evt_` may take one, two or three frames.** A single moment can genuinely want the wide that establishes it, the detail that carries it and the reaction that lands it — that is coverage of one moment, and choosing it *is* the "planning the shot" work this wave exists to do. Three is the ceiling, and it is the same statement as [[frame_agent]]'s named failure read from the other end: past three pictures of one moment the agent has stopped choosing and started sampling.
>
> **Under comic and trailer the ratio is genuinely 1–1**, and not as a special case. A `panel_` *is* a single drawn image and a `cut_` shot *is* a single picture, so there is nothing left for a coverage decision to decide. The band is per scope for that reason, not as a concession — and a trailer, which never reaches wave 5, has no `evt_` in it to cover at all.

## Wave 7 · Frame lenses — per chunk, grouped

Four lenses pass over a chunk of finished frames — one `scene_` (film), one `page_` (comic), one `cut_` (trailer) — and write JSON patches targeting individual frame nodes. **One lens owns one field**, so all four write in parallel with no merge step.

| Note | Patches | Handed by the chunk before | Schedule | Model | What it does |
|---|---|---|---|---|---|
| [[blocking_agent]] | position | the previous chunk's last frame, as [[frame_agent]] composed it | parallel | grok 4.3 | where bodies stand across the chunk **and across the cut into it** — screen direction, eyelines, entrances |
| [[atmosphere_agent]] | light · weather | nothing | parallel | grok 4.3 | the overlay the base slices deliberately exclude |
| [[sfx_agent]] | sound | nothing | parallel | grok 4.3 | effects, ambience, silence — following `mov_` rather than invented |
| [[state_tracker_agent]] | state assignment | the previous chunk's closing `state` — a predecessor call's answer | **chained**, one chunk at a time | grok 4.3 | which `state_` each person is in and which `mode_` each prop is in, across the chunk |

> [!danger] Field ownership answers WHO MAY WRITE. Data dependency answers WHEN THEY MAY RUN. They are separate axes
> This wave was designed as though the first question had settled the second, and the disjoint-fields rule was doing both jobs. It cannot do the second one. Disjoint fields stop two calls landing on one value; they say nothing whatsoever about one call needing another call's answer first — and three of these four had contracts that required exactly that. [[state_tracker_agent]] said its slice held the previous chunk's `exit_states`. [[atmosphere_agent]] emitted `continuity_from`, *what this chunk inherits from the one before it*. [[blocking_agent]] claimed to check screen direction across a sequence whose boundaries are other chunks it cannot see. Every chunk ran in parallel and the slice carried only its own frames, so all three were causally impossible.
>
> The handoff column above is the second axis, and it decides the schedule rather than describing one. A handoff naming material an **earlier wave** already wrote costs no ordering: every frame existed before wave 7 opened, so blocking gets its boundary frame and stays parallel. A handoff naming a predecessor **call's** answer cannot be satisfied any other way, so state tracking is chained — chunk N+1 assembled only once chunk N has returned. The wave runs both schedules at once.
>
> Two rules fall out of it. **A lens handed nothing must not carry a field claiming it inherited something**; `continuity_from` is removed rather than left as a field only a guess can fill. And **every wave-7 slice shows a frame as wave 6 composed it**, with all four patch fields withheld — which of three sibling calls had landed when a payload was built is an accident of scheduling, not a fact about the piece.

> [!warning] This wave is 70% of the bill, and the tier argument does not explain why
> Measured on the live run: **148 calls, 306,923 prompt tokens on average, $24.34 of a $35.46 run.** Waves 5 and 6 made 37 calls each at 237,926 and 333,965 tokens on average, and cost 22 and 21 cents. [[frame_agent]] carries a *larger* payload than any wave-7 lens and costs about a hundredth as much.
>
> The whole of the difference is the tier meeting the size. Wave 7 is grok, and every call crosses the 200,000-token long-context threshold, which doubles every rate — and applies the doubled rate to **every token in the request**, not only the tokens past the line.
>
> The argument for grok here is unchanged and is stated below: a patch is small, but continuity across a chunk is judgment. What the numbers add is that the argument is about the **patch** while the bill is about the **payload**, and the payload is the same ~307k that gets [[frame_agent]] called the most constrained call in the system and put on DeepSeek for it. The tension is real. It is recorded rather than resolved — see [[Pipeline v1.5]] §7 and *Still open* below.

> [!danger] Now that an event can carry several frames, delivery order inside an event is load-bearing
> [[state_tracker_agent]] reads a chunk's frames **in delivery order** and assigns appearance along that walk; the wardrobe teleport is what it exists to catch. While one event was one frame the frame order and the event order were the same list, so "in order" needed no further definition. They are not the same list any more.
>
> The rule: **`frame_` is ordinal in delivery order across the whole piece.** The frames of one event are therefore *consecutive*, and within that run they sit in the order the viewer meets them — establishing wide, then detail, then reaction, if that is the coverage chosen. Leave this undefined and continuity across a chunk is being checked against an arbitrary order, which is worse than not checking it: it reports clean.

**Why these four are grok and the wave that authored their input is not.** A patch is small, and on size alone this looks like the cheapest wave in the pipeline. The tier does not track size, it tracks decision authority — and continuity across a chunk is judgment, taken over material nobody will read again before it ships. Wave 6 composes inside a fully specified moment; wave 7 is the last place a break can be caught.

## Outside the waves · the editing layer

| Note | Kind | Owns | Model | The one question |
|---|---|---|---|---|
| [[assistant_agent]] | edit | **nothing — it mints no ids** | grok 4.3 | change this, in words, at any time |

Four tools — `search` · `grep` · `link` · `edit` — over the stored graph. It proposes patch sets rather than applying them, reports blast radius from the edges, and locks what a human writes so a re-run reads it as given. It is also the repair loop: [[assistant_agent]] reports, the assistant proposes the fixes. See [[Architecture v1.5]].

## Outside the waves · the recording layer

Not an agent, and it is on this page because it is the only thing that reads the roster back the other way. [[Diagnose v1.5]] takes a finished run's artifacts and asks each agent's output whether it matches the contract this table states for it — namespaces, kind, fan-out, patch fields, envelope keys. It mints nothing, calls no model, changes nothing, and **always exits zero**: it is a recording instrument, not a gate. What it produces is a work list that names the role prompt and the section to edit, so a bad wave becomes a prompt change rather than an argument.

## Wave 8 · Package — mechanical

Rehydrate every id to its stored text, assemble the graph, render the views. No LLM. See [[Architecture v1.5]].

---

## Retired

| Note | Fate |
|---|---|
| `world` phase (v1) | split into [[aesthetic_agent]], [[cultures_agent]], [[species_agent]], [[cast_agent]], [[location_agent]], [[prop_agent]] |
| `entity enrichment` phase (v1) | deleted — description now happens in the lens that declares |
| `evidence_extract_agent` | replaced by [[relation_agent]], one narrow lens instead of one that edged everything |
| `staging_agent` | absorbed by [[movement_action_agent]] (3.5) and [[blocking_agent]] (7) |
| `story_agent` · `conflict_agent` | absorbed by [[narrative_agent]] |
| `world_agent` | **retired.** `advancements` and `principles[]` → [[aesthetic_agent]]; `era` and `constraints[]` → [[lore_agent]] |
| `narration_agent` | **retired.** The narrator is a cast voice — [[dialogue_agent]] extracts it as `mode: narration` with `distance`, `tense` and `access` |
| `contradiction_agent` | **retired as a wave.** The cross-reading survives as [[assistant_agent]]'s **gate report**, produced on demand rather than on a schedule |

> [!note] Where the retired notes live
> Every note in this table is in `_to_delete/` beside this folder, and none of them has been deleted. `conflict_agent.md`, `story_agent.md`, `staging_agent.md` and `evidence_extract_agent.md` had been sitting in the live roster folder long after the roster stopped listing them, which is the failure mode this table exists to prevent — a reader arriving at the folder rather than at this document counts thirty-four agents and finds four with no row in the spec table. They now sit with `world_agent.md`, `narration_agent.md` and `contradiction_agent.md`.
>
> Kept rather than deleted because a retired note is the only record of *why* a lens was cut, and the argument is usually the thing that gets rediscovered. The rule for the folder is simple: a `*_agent.md` in this folder has a row in `storyatom/waves/spec.py`, or it is `assistant_agent.md`, which sits outside the wave model deliberately. Anything else belongs in `_to_delete/`.

---

## The kinds

| Kind | Emits coordinates as | "Done" means |
|---|---|---|
| **declare** | first-use pointers | every one that exists has an id **and a description** |
| **extract** | **extent** — the thing is *here* | the source is covered |
| **index** | **extent**, ordered | nothing between the covers is unlisted |
| **interpret** | **evidence** — read *from* here | every supported reading is named |
| **compose** | mixed | the layer is authored across everything it covers |
| **judge** | inherited ids only | the readings have been cross-read |
| **render** | none | every atom has a picture |
| **edit** | none — it works over stored ids | the change a person asked for has been proposed |

An interpretive lens emitting extents is claiming the source said something it only implied. An extractive lens emitting evidence has stopped being extractive. The role prompt states which.

`edit` was missing from this table and from [[Canon and Naming v1.5]]'s `kind/` vocabulary, while [[assistant_agent]] carried it in its frontmatter the whole time — a kind that existed on exactly one agent and in no list of kinds. It is here now because the vocabulary is closed and a value used by an agent has to be in it.

**`judge` is currently unused.** [[viewer_agent]] was the one agent carrying it and it is `interpret`: it mints `vw_`, and *judge* is the kind for a pass that inherits ids only. The kind stays in the vocabulary because the shape it names — cross-reading without minting — is real and is what [[assistant_agent]]'s gate report does; nothing in the wave model does it today.

## Cross-cutting rules

- **Read full, write pointer.** Registries arrive complete; output is written in ids.
- **One lens owns one namespace** — and at wave 7, one field. Nothing to reconcile.
- **Ownership is not a schedule.** Field ownership answers who may write; data dependency answers when they may run, and the two are separate columns. Disjoint fields let a wave run wide; a handoff naming a predecessor call's answer chains one fan-out inside it. See wave 7.
- **One call per target, and there are no continuations.** A fan-out divides the work into units and every unit is asked exactly once; the ask says so. `has_more` now means *I did not finish my job* and is **reported, never re-asked** — the two agents that had a loop both stopped early rather than ran out of room. See [[Pipeline v1.5]] § *One call per target*.
- **The wave is the cache unit.** Uniform payload per wave; fan-out varies the ask, never the payload.
- **Declare and describe together.** Handing description to a later phase is what made v1's enrichment lossy.
- **No band on a lens.** [[Density Band]] governs authored containers. A ceiling on an index is a licence to drop.
- **Labels never filter.** `stated`/`implied`/`required` record how a claim was reached. Nothing is scored or dropped.
- **Contradiction is recorded, not resolved.**
- **One id grammar.** `guid` for the store, `cid` for the prompt; named, ordinal or owner-scoped by namespace. See [[Canon and Naming v1.5]].
- **grok 4.3 everywhere except waves 5 and 6**, where beats, panels and frames run on DeepSeek V4.
- **One wave is freedom-gated, and only one.** Wave 3.2 is not called under STRICT. Everywhere else the tier is a directive the agent reads, never a decision about whether a call is made.
- **A forbidden namespace is counted, mechanically and always.** Under STRICT `dlgx_` must be empty, so the row count is taken at package time as well as in the gate report — a fact about the run rather than a judgment about content, and the second named exception to *the mechanical layer may move, never judge*. It reports; it never deletes. See [[Pipeline v1.5]].
- **A same-run id collision is refused, not versioned.** A cid another call of this run already wrote is not written again: the store would read it as a newer version of that node, and two blind siblings of one fan-out are not versions of each other. The node is kept **verbatim** in the recorded output with its edges held back, both calls are named, and nothing is renamed or merged — the **third** named exception, legal for the same reason as the other two. See [[Pipeline v1.5]].
- **Images are source material** at waves 1 and 2; nothing after 2.5 sees pixels.
- **What the agents wrote is read back and kept.** [[Diagnose v1.5]] observes a finished run against the contracts on this page, records the observation, and compares it with the last one — so an edit to a role prompt is measurable rather than believed. It never gates.
- **Name the failure, not just the permission.** Every note says how its agent goes wrong *while looking reasonable*. Carried from [[Creative Freedom]].

## Still open

- **Reference images** — v1 read them once at the world phase. A photo of a person wants [[cast_agent]], a photo of a place wants [[location_agent]]. Probably every wave-2 lens sees them, each reading only its own kind.
- **Music and score** — [[sfx_agent]] takes effects. Score is arguably not a reading of the source at all.
- **The gate report is on demand, not automatic.** Retiring `contradiction_agent` means nothing produces it unless a gate asks. The gate must call for it.
- **No quality judge.** The gate report checks whether the readings agree with each other. Nothing asks whether the piece is any good.
- **Trailer state continuity** — a cut that reorders shots may *want* an appearance inconsistency. [[state_tracker_agent]] must know the scope so it does not "fix" a deliberate juxtaposition.
- **Silence across a chunk boundary** — [[sfx_agent]]'s dead room only reads as dead against the loud one before it, and that chunk is a different call running at the same time. Closing it means chaining a second fan-out, which is a real cost for an effect that is not load-bearing the way wardrobe continuity is. Left open, and the lens is told it inherits nothing rather than given a field to guess into.
- **Wave 7 is 70% of the bill and the tier argument is about the patch.** $24.34 of a $35.46 run, on 148 calls that each cross the long-context threshold. Either the judgment argument extends to a 307k payload or the payload has to come down; letting the invoice decide would be cost choosing the design. See wave 7 above and [[Pipeline v1.5]] §7.
- **Shape and parallel identity** — fan-out into global ordinals collapses nodes; nested domain objects never reach the store; segment 9 hot set and per-namespace contracts. See [[Agent Graph and Context Engine]].

## Related

[[Pipeline v1.5]] · [[Context Assembly v1.5]] · [[Canon and Naming v1.5]] · [[Architecture v1.5]] · [[Diagnose v1.5]] · [[Agent Graph and Context Engine]] · [[assistant_agent]] · [[Story Atom]] · [[Agent Pipeline]] · [[Story Graph]] · [[Scope]]
