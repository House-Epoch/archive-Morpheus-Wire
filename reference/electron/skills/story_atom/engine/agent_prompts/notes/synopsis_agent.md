---
aliases: [synopsis agent, synopsis_agent, synopsis, story synopsis, what the story is]
tags: [type/agent, project/story-atom, plan/v1.5, wave/1]
created: 2026-08-09
updated: 2026-08-09
wave: 1
kind: interpret
namespace: syn_
model: grok-4.3
---
# synopsis_agent

> **The prompt itself:** [[prompts/synopsis_agent|what this lens is actually sent]] — the role prompt verbatim, its scope overlays, its worked example, and which registries reach it in which segment. This note says why; that one says what.

Wave 1. Grouped — the fifth lens, parallel with [[aesthetic_agent]], [[visuals_agent]], [[cultures_agent]] and [[species_agent]]. Says what the story **is**. 📖

> [!abstract] Nothing in this system knew what the story was
> [[chrono_agent]] indexes 1,503 rows of source into story events having never been told what the piece is about. [[scene_agent]] groups those events into scenes without knowing the shape it is grouping toward. [[arc_agent]], [[narrative_agent]] and [[thematic_agent]] do produce readings — and all three run at wave 3 or later, so nothing upstream of them has any account of the story at all. This lens is that account, written where it costs least and reaches furthest.

## Role

Answers **what is this story** — who it is about, what it is weighing, what changes, what the change costs, and what the piece settles in when it stops. Seven prose fields, one node, no coordinates.

It is the only node in the graph with nowhere to point, and that is what it is for. Every other lens says what the story *contains* and says it *at a location*.

## Why wave 1

Four reasons, and the fourth is the one that makes the boundary enforceable rather than requested.

1. **Scope-independent.** One synopsis serves the comic, the feature, the short and the trailer. Wave 1 is inside `SCOPE_SHARED_WAVES` and `scripts/run_scopes.py` runs it once for a four-medium project, so the shared spine carries one reading rather than four.
2. **Early in a most-stable-first payload.** Segment 3 is the wave-1 registries block. It is complete when wave 2 opens and never changes again, so the bytes are byte-identical in every call that carries them and the provider cache holds them for the whole run.
3. **Short.** ~780 tokens rendered. See the cost table below.
4. **It cannot become a second index here, and it could anywhere else.** At wave 1 no registry exists — there is no `cast_`, no `loc_`, no `chr_`, no `dlg_` for it to name. The one wave where a whole-piece reading can be written is the one wave where it is *physically incapable* of turning into a rival account with coordinates on it.

## Why a new lens and not a second namespace on an existing one

The author's brief said *"any agent can give it"* — meaning they do not care which lens owns it, not that ownership is optional. One lens owns one namespace and that rule is load-bearing.

All four existing wave-1 lenses are **world-register** lenses, and each of their prompts says so in the same four-row table: [[aesthetic_agent]] owns the register of the telling, [[visuals_agent]] the executable spec, [[cultures_agent]] the way of living, [[species_agent]] the body. Every one of the four also carries *"the only hard line is the line between you"* and a `You must not` naming the other three. None of them answers a question about the *story*, and three of them explicitly forbid it — aesthetic: *"Name what the piece is **about** — thematic_agent"*; cultures: *"Name what a culture **means** thematically — thematic_agent"*; species: *"Say where a kind came from, what it once was"*.

Attaching a synopsis to any of them inverts that lens's own test. [[aesthetic_agent]] is the sharpest case: its governing question is *"would this still be true if the same story were told by somebody else? If yes, it is world, culture or lore."* A synopsis is precisely the thing that stays true whoever tells it. Giving it to aesthetic would mean the one lens defined by what a different telling changes now owns the one artifact a different telling cannot change.

There is a practical argument on top of the principled one. `visuals_agent`'s prompt already warns that *"drifting into the register … is a second opinion nobody asked for at the cost of the spec you were supposed to write"*, and `species_agent` is the body. Neither is a home for a story reading, and adding one would import the exact drift both prompts already name.

### The cost, measured

From the live run's `usage.json` — 508 calls, $35.4557 total.

| wave-1 call | in | out | cache hit | cost |
|---|---|---|---|---|
| aesthetic_agent (first, cold) | 28,691 | 534 | 192 | $0.0370 |
| visuals_agent | 28,718 | 626 | 23,296 | $0.0130 |
| cultures_agent | 28,702 | 873 | 23,296 | $0.0136 |
| species_agent | 28,714 | 648 | 16,576 | $0.0201 |

Wave 1 costs **$0.0837 of $35.4557 — 0.24% of the run.** A fifth wave-1 call sits beside the three cache-warm ones: ~23.3k cached input, ~5.4k miss, ~780 output → **$0.0134**, or 0.038% of the run. That is less than one `movement_action_agent` call. Carrying the node itself on the 504 calls that see it costs a further ~$0.07, so the whole lifetime footprint is about what wave 1 already costs.

The concurrency argument decides it either way. The cost argument does not make it close.

## Emits

One `syn_` node. One per piece, always, and its id is always `syn_main`.

| Field | Contents |
|---|---|
| `cid` | `syn_main` |
| `premise` | the situation and the pressure inside it. What this story *is*, not what it does |
| `follows` | who it is with, in the source's own words, and whose account we are inside |
| `turns_on` | what the story is weighing: what is asked, of whom, and what answering costs either way |
| `changes` | what is different at the end that was not true at the start. **The difference, never the route** |
| `costs` | what the change takes, and from whom |
| `ends_on` | the condition the piece closes in — what is *true* when it stops, not what happens last |
| `not_this` | the story this will be mistaken for. At least two refusals |

No `evidence[]`, no `extent`, no `edges`, no `kind`. The first three are the boundary; `kind` is dropped because `implied` would read the same on every run of every project.

### Named fields, not one prose block

The argument against a blob is not ergonomics, it is that a blob is where the enumeration hides. Ask any model for "a story synopsis" as free prose and you get a chronological paragraph: *at a festival, Lyra … then her father returns … then they hike … then she leaves.* That is [[chrono_agent]]'s job done without extents, lanes or a sweep, and it arrives looking like obedience.

Named fields kill it by construction: **no field here has a sequence as its honest answer.** Each one asks a question a *state* answers, and a state cannot be put in order.

The argument against many fields is the author's: past about eight, a synopsis is an outline, and every added field is another slot an event can be smuggled into. So seven, each admitted only because its answer cannot be a list of events.

### `changes` and `ends_on` are two fields

They collapse in most stories and they do not collapse in this one, which is why the pair earns its keep: what changes is that she chooses and goes; what it ends on is her fear at the sight of the emptiness. A single "how it ends" field would have to pick one, and picking either loses the piece.

### `not_this` is the load-bearing field

Same argument `restraint` is load-bearing for [[aesthetic_agent]]: everything downstream is a model with a strong prior, and a stated refusal does more work than an addition because the additions are already in its hands and the refusals are not. It is the field that catches the specific drift here — a downstream lens rounding the piece to the nearest genre. It takes the same guard aesthetic's does: *"refuses cliché" is a manner, not a refusal.*

## Canon

One named namespace, exactly one node.

| | |
|---|---|
| Prefix · form | `syn_` · named |
| Good | `syn_main` |
| Bad | `syn_the_last_fall` · `syn_ep1` · `syn_0001` — the id is a constant, not a title and not a counter |
| Tags | `wave/1` `kind/interpret` `authored_by/synopsis_agent` `locked/` |

`syn_` collides with nothing in `_PREFIXES_BY_LENGTH`: no existing prefix starts with `syn`, and `syn_` is not a proper prefix of any other row. The grammar already carries the single-instance NAMED pattern twice — `aes_main` and `vis_main` — so nothing here is new.

**No `attested/`**, unlike the other four wave-1 lenses. `attested` is a per-claim value and this node is one claim about the whole piece: `stated` would assert the source contains a synopsis, and `implied` would be the same value on every run of every project — a field that costs tokens in 504 payloads and discriminates nothing.

**Why `syn_main` and not a title slug.** Nothing cites this node, so a meaningful slug buys nothing downstream, while a constant id makes *is there exactly one?* a one-line check. A title-derived slug would also be a second place in the system where the piece's name gets decided.

Full grammar: [[Canon and Naming v1.5]].

## The boundary, and how it is enforced

**A synopsis says what the story IS. Every other lens says what the story CONTAINS, and each of them says it at a location.**

The mechanism is structural, not exhortative: the node carries **no coordinate range and no id**. Coordinates are the universal join key in this system — [[narrative_agent]] cites ranges precisely so 3.5 can resolve them onto chrono's index. A node with no coordinates cannot be resolved against, cannot be joined to and cannot be cited, and therefore **cannot compete with the index**.

`diagnose`'s `check_coordinates` reads the mode out of the role prompt's own `## Coordinates` section. This one says `You emit **none**`, so `COORDINATES_MODE_NONE` fires on any node that carries a range — the prohibition is checked rather than trusted.

One line each, what the four lenses this brushes own that the synopsis does not:

- **[[chrono_agent]]** owns the complete ordered index — every event as a bullet with an extent, in source order, lane-tagged, every row of the source inside some bullet. The synopsis names no event, and no sentence in it is true *because of* the order things happened.
- **[[narrative_agent]]** owns the threads, the moments the piece cannot lose, and the oppositions with their escalations. Its own prompt defines the output as *"a skeleton with citations … a sentence pointing at nothing is decoration."* The synopsis owns exactly the sentence that points at nothing, which is why that must be the only thing in it.
- **[[thematic_agent]]** owns what the piece is about *and exactly where it says so*; a theme is only a theme there when it has showcases with `carriers[]`. So the synopsis **must not name a theme** — an unlocated theme is the "essay" thematic's prompt forbids, and writing one at wave 1 hands every downstream lens a theme thematic never sanctioned.
- **[[arc_agent]]** owns what is different about *one named person* by the end, anchored on the `chr_` and `rel_` ids where it turned, one call per `cast_`. The synopsis's `changes` is about the piece, names no turns, and can be resolved onto no anchor.

The standing sentence in the prompt says it as a fact rather than a prohibition: *nothing in this system resolves against you; no lens cites you, no gate checks against you, and where a later lens disagrees with you it is right and you were wrong.*

### The enumeration test

*Read your fields back in a different order. If any of them stops being true, you wrote a sequence.*

The worked example passes it: the festival, the shuttle's arrival, the offer, the hike and the departure are the five things a chronological synopsis would list, and **not one of them is named as an event**. The party appears only as *"a party nobody knew was the last one"* inside `turns_on`, where it is a fact about the pressure rather than a thing that happened.

### The medium test

[[aesthetic_agent]]'s review is binding here and its mechanism transfers, but its vocabulary does not: a synopsis leaks medium through **form** grammar rather than **manufacture** grammar. The words to forbid are *logline, act one/two/three, opening minutes, final page, panel, shot, scene, cut to, we open on, runtime, screen, audience, viewers, readers, issue, episode, series, film, comic, feature, animated, live action*. The piece is called *the piece* or *the story*, never a container word — the container is chosen at wave 4.

The test adapts aesthetic's one question: *could this sentence be true of the same story told as a comic, as a feature and as a trailer?* *"It opens at a festival"* fails. *"Most of it is spent on the life she is leaving"* passes, and is what that sentence was reaching for.

**This source makes the test unusually sharp.** Rows r0002 and r0007 of the InterKnotted grid literally read `AN ORIGINAL ANIMATED SERIES` and `A NOVELIZED TELEPLAY`. The medium is stated in the first eight rows of the very source this lens reads, as paratext rather than as story, and a synopsis that repeats it has chosen the medium for a comic run and a trailer run that had not chosen it.

### The this-source-only test

The same rule the author gave [[aesthetic_agent]], for the same reason: no comparison to another work, no *in the vein of*, no genre label standing in for a description. A reference is the sentence written instead of the reading, it points at something every reader has seen a different part of, and the models downstream fill the gap from whatever they have most of — which is never this piece.

## Payload

`registries._minted_at(wave)` derives `WAVE_1_PREFIXES` from `canon.NAMESPACES` in `_TABLE` insertion order, so **adding the `syn_` row to canon is the entire wiring**. `context/registries.py` needs no edit. `WAVE_1_PREFIXES` becomes `('syn_', 'aes_', 'vis_', 'cul_', 'spc_')` with the row placed first.

- **Segment**: `_SEGMENTS[0]` — `SEG_WAVE1 = 3.0`, *"WAVE-1 REGISTRIES — the ground"*, `after="1"`.
- **Who does not see it**: wave 1 itself. `wave_registries` skips a segment where `now <= wave_number(spec.after)`, so wave 1 has no segment 3 at all and the five lenses stay blind to each other, exactly as their prompts promise.
- **Who does**: every agent from wave 2 on — all 25 of them, including [[chrono_agent]], [[narrative_agent]], [[thematic_agent]], [[arc_agent]] and [[scene_agent]].

### What it does to the cache

Segment 3 sits inside both hashed regions (`PREFIX_THROUGH = SEG_MANDATE`, `SHARED_THROUGH = SEG_CUT`). In the live run's wave-2 prefix, segment 3 begins at character 81,161 — roughly 21.5k tokens in, **after the whole source**. Two properties follow:

1. **It cannot perturb the expensive part.** Segments 1, 2 and 2.5 stay byte-identical, so the ~19.7k-token source stays in whatever cache prefix already holds it.
2. **It is finished before it is ever read.** The wave-1 block is complete when wave 2 opens and never changes again, so the added bytes are identical in all 504 calls that carry them. This extends the stable shared region rather than moving anything variable earlier — the property `assembly._assert_order` exists to protect.

**One thing it does break, and it is worth stating.** Placing `syn_` first changes the byte content of segment 3, so every stored `prefix_hash` and `shared_prefix_hash` from prior runs stops matching, and any provider-side cache warmed by an earlier run is cold for the first call at each wave. That is a one-time cost on the build, not a recurring one. The fan-out assertion — *every call of one fan-out reports the same `prefix_hash`* — is unaffected, because it compares calls within a run.

## Risks

1. **The prose-shaped chronology.** The dominant risk and the one the design is bent around. Field structure is the primary defence, the enumeration test is the secondary one, and the failure is named in the prompt with chrono's own measurement behind it rather than warned against generically.
2. **`not_this` degrading into a genre disclaimer.** Same shape as aesthetic's *"refuses cliché"*, and it takes the same guard.
3. **Medium leakage through form grammar.** aesthetic's manufacture table (grain / linework / lens / key light) does not catch a synopsis. This prompt carries its own table and its own one-question test.
4. **Two accounts reaching one agent.** From wave 3.5 on, a lens holds the synopsis *and* narrative's threads *and* thematic's themes. If they disagree, nothing today says which is authoritative. Mitigation is the standing sentence in the prompt; a matching sentence in the payload's own framing would close it properly, and until then this is a claim one prompt makes about itself. **This is the one residual risk not called closed.**

## Open

- **`narrative_agent.logline`.** Narrative's role prompt asks for three top-level fields on the `narrative_registry`: `logline`, `time_span` and `genre`. `logline` — *"the piece in one line"* — is the same claim as this lens's `premise`, made three waves later. It is dormant today for a structural reason rather than a safe one: the output mandate's envelope is `{nodes, edges, has_more}` and a registry-level field has nowhere to land. Measured on the live run, `logline` appears twice in `agents/wave_3/narrative_agent/prefix.md` and **zero times in any output file**; `select count(*) from nodes where fields like '%logline%'` returns 0, and the same for `time_span`. The right resolution is that `logline` is **deleted** from [[narrative_agent]], not that it lands somewhere — narrative's own strongest named failure is *"You will write a synopsis and call it a structure."* A lens whose largest failure mode is writing a synopsis should not have a field asking it for one. Owner's call.
- **A `SINGLETON` form in canon.** `Namespace` can say ordinal-vs-named and can say who mints it; it cannot say *exactly one*. A second `syn_` node would be a legal id that `validate` returns `[]` for. This is not a new hole — `vis_` has it today (*"One visual file. One per piece"*) — and the check belongs in `diagnose` reading the namespace's row count, not in the id grammar. A form would need a per-namespace flag that only one row would ever set, and `aes_` deliberately *permits* a second register.
- **Where the synopsis is rendered for a person.** `wiki/model.py`'s `_WORLD_PREFIXES` does not carry `syn_`, so the node is in the graph and in the payload but not in the reader's document. Wiki is owned elsewhere.

## Must not

- ❌ list what happens in order, in any field — [[chrono_agent]]'s index, and this would be a second one with no extents, no lanes and no sweep
- ❌ cite a coordinate, a row, a row range or a column — it emits none
- ❌ name an id in any namespace — none of them exist at wave 1
- ❌ name or imply a medium, form, container, runtime, length or delivery
- ❌ repeat a medium the source's own front matter names
- ❌ decide a structure — acts, parts, halves, turning points
- ❌ name a theme — [[thematic_agent]], with the places it shows
- ❌ trace one person's change and where it turned — [[arc_agent]]
- ❌ name threads, key moments or oppositions with sides — [[narrative_agent]]
- ❌ reference another work, or use a genre label instead of a description
- ❌ describe look, palette, way of living or bodies — the four lenses running beside it
- ❌ emit more than one node, or any id but `syn_main`

## Related

[[Pipeline v1.5]] · [[Context Assembly v1.5]] · [[Canon and Naming v1.5]] · [[aesthetic_agent]] · [[chrono_agent]] · [[narrative_agent]] · [[thematic_agent]] · [[arc_agent]] · [[scene_agent]] · [[Scope]]
