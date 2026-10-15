---
aliases: [Story Atom v1.5, lens pipeline, v1.5 plan, the pipeline]
tags: [type/plan, project/story-atom, area/architecture, status/built]
created: 2026-08-08
updated: 2026-08-08
status: built and run live — 866 tests passing; one 1,503-row episode taken through three scopes, 2026-08-08
supersedes: single world phase, entity enrichment phase, evidence_extract_agent
---
# Story Atom v1.5 — Lens Pipeline

Design note, now also a description. Records the 2026-08-08 conversation, and **the shape below is built, running, and has been run over a real episode** — twenty-nine agents, the eleven waves in `WAVE_ORDER`, the three constraints, and the branch structure in the diagram, all executing across 508 calls of a 1,503-row source. 🧪

> [!important] This note used to say nothing here was implemented
> It said so in its status field and in its first line, and both were true when they were written. They stopped being true and the note did not, which is the ordinary way a design document turns into a historical artifact: it goes on describing an intention after the intention has been carried out, and a reader who trusts it plans work that is already done.
>
> The three constraints are the part to check that against, because they are the part that could have quietly failed. **Constraint 1 holds:** `canon.validate` returns problems and never a corrected id, the store writes verbatim, and the rehydrator leaves an unresolved token exactly as written. **Constraint 2 holds**, at 72 characters, with the reflow rules below implemented as stated. **Constraint 3 holds** — registries serialise whole and output is written in ids. The named mechanical exceptions — **three of them now, not two** — are all present and all still only report.
>
> What is *not* settled is marked as such where it appears. Do not read "built" as "closed", and do not read "run" as "cheap": §7 carries a measured tension between the tier argument and the bill that this note states rather than settles.

> [!tip] The companions
> [[Agent Roster v1.5]] — every agent · [[Context Assembly v1.5]] — payload, context contract, model tiers · [[Canon and Naming v1.5]] — ids, tags, the standing instruction · [[Architecture v1.5]] — the store, editing, and gates · [[Diagnose v1.5]] — reading back what the agents actually wrote · [[Agent Graph and Context Engine]] — next: shape non-collapse, hot sets, serving packs

> [!abstract] v1.5 in one line
> v1 gave one `world` agent ten jobs at low resolution, then spent a later phase re-describing what it had declared. v1.5 gives each agent **one job at full resolution including the description**, and the ids they mint become the shorthand language every later agent writes in.

---

## Constraint 1 — the mechanical layer may move, never judge

The pipeline runs code. The rule is not *no code* — it is that **code has no authority over content.**

| Verb | May | May not |
|---|---|---|
| **Normalize** | reflow to fixed-width rows, preserve indent, concatenate at stable offsets, assign coordinates | decide what is a scene break, strip "noise", detect speakers, classify anything |
| **Slice** | assemble a payload from declared graph position | rank by relevance, similarity-search, summarise to fit, "smart" trim |
| **Call** | retry on transport failure, time out, bound concurrency, route providers | retry because the answer *looks wrong* — that is a judgment, and judgments come from agents |
| **Store** | write verbatim, append to an index, record ids and coordinates exactly as given | correct ids, coerce shapes, fill defaults, normalise spelling, dedupe, migrate aliases |
| **Rehydrate** | literal lookup and substitution | guess when an id is missing — leave the raw token visible instead |

**What this deletes from v1:** `normalize.py` (2,845 lines), integrity remarks, placeholder detection, alias migration, entity-slot coercion, the re-ask loop, continuity checks, coverage codes, scope adherence. All of it was code judging content.

**What replaces it:** [[assistant_agent]]'s **gate report** — a reading over the same coordinate substrate, produced on demand rather than on a schedule.

> [!important] The honest trade
> A code check is cheap, deterministic and never wrong about what it can measure. An agent check is expensive, non-deterministic and can miss. What you buy is that **nothing is ever silently corrected.**

**Three mechanical exceptions are legitimate, and all three for one reason: each of them moves and reports rather than judging.** None reads a sentence, scores it, ranks it, or changes what an agent said. Each observes a fact about **the run** — that something upstream moved, that a forbidden namespace has rows in it, that one id now names two things — and each hands the fact to a person instead of acting on it. That is the test a fourth exception would have to pass.

**Staleness marking.** Nodes are marked **stale** when an upstream one changes. See [[Architecture v1.5]].

**The emptiness check.** Counting the rows in a namespace the run's freedom tier forbade. Under STRICT [[dlgx_agent]]'s wave is not called at all, so a non-empty `dlgx_` means the machinery did not do what it was told — a fact about **the run**, not a judgment about content. Nothing reads a line, nothing is scored, nothing is deleted; the count is compared against zero and the number is reported.

> [!danger] It is unconditional, or it is not a check
> The argument for a separate `dlgx_` namespace is that a STRICT run is verified by reading whether a namespace that should be empty is empty. Nothing in the pipeline was doing that reading, and [[assistant_agent]]'s gate report is produced **on demand** — so a run that never opened a gate never performed the check the whole namespace exists for. The count therefore runs at **package time** as well as in the gate report, on every run, whether or not anyone asks.

**Refusing a same-run id collision.** A cid that another call of the same run already wrote is not written a second time. The store reads a re-used cid as a **new version** of that node, which is right for a re-run of one call — superseding its own earlier answer is what versioning is for — and exactly wrong for two blind siblings of one fan-out that each minted `frame_0001` off a local counter. That run emitted 212 frames and kept 70, with `frame_0001` written eleven times and every call reporting `problems: []`. The second write is now **refused**, and the refusal is the whole of it: nothing is renamed, suffixed, merged or repaired. The node stays verbatim in the recorded output and in the call's `output.json`, **its edges are held back with it**, and a problem naming both calls and the id says what happened.

> [!important] Uniqueness is a protocol fact, not a reading
> This is the exception that looks least like the other two and is the same move. The code is not deciding which of the two nodes is better, or which call was right — it cannot and it must not. It observes that one id now names two things, which is a fact about the run in exactly the way the emptiness count is. What it refuses is a **write**, never a **claim**: the losing node is not deleted, not corrected, not hidden and not renamed into a free id, because a suffixed id is one nobody authored and holding a node under a name its author did not choose is the silent correction this constraint exists to forbid.
>
> The edges going with the node is the part that is easy to get wrong. An edge from a refused node would attach this call's pointers to *the other call's* node, which is the very failure the refusal was raised against, arriving one field lower down.
>
> And the thing that stops the collision happening is a naming rule rather than this one — owner-scoped ids, `frame_scene_0002_0001`, in [[Canon and Naming v1.5]]. This is what speaks up where a namespace has not got one yet. Left to the store, a collision resolves silently in favour of whichever call returned last, and silence is the single outcome constraint 1 exists to prevent.

## Constraint 2 — coordinate-normalized source

Intake writes fixed-width `.txt` — **72 characters per row** — so any agent can point *in and out* of the source by row and column. Coordinates and entity ids are the **two universal join keys**, and they are what let blind parallel lenses compose with no reconciler.

### Why 72, and what the reflow may do to reach it

The design said "predictable" and left the number open; building it forced a choice. 72 is wide enough that ordinary prose breaks between clauses rather than inside them, and narrow enough that **two digits address every column of a row** — so a column token is `c%02d`, a row token is `r%04d`, and `(r0412c04–r0412c37)` has exactly one meaning that resolves to the same characters every time. The constant is `ROW_WIDTH`, and a stored grid records the width it was built at, because a coordinate is only as stable as the width it was written against.

Reaching that width is the largest single act the mechanical layer performs on the source, so every rule of the reflow is constraint 1 again in different clothes:

- **The indent is preserved on every continuation row.** A wrapped paragraph carries its original indent as leading spaces all the way down, so the shape of the manuscript survives the move instead of being flattened by it.
- **A word wider than the row is split, not dropped.** A URL or a long compound is cut mid-word and continues on the next row. Dropping it would be code deciding that a piece of the source did not matter.
- **A blank source line stays a blank row.** This is the most tempting thing in the file to collapse and the one that would cost the most. Whether a blank line is a scene break, a paragraph gap or noise is a *reading*, and readings belong to agents — see the `Normalize` row above, which forbids exactly this decision by name.
- **Rows are numbered continuously across concatenated files, at stable offsets.** A second file appended after the first begins where the first ended, so nothing already cited moves. Each row records the file it came from, which is what turns a coordinate back into a filename without renumbering anything.

> [!warning] The width is part of the contract, not an implementation detail
> Change it and every coordinate ever written against a stored grid points at different characters. The citations still parse and still resolve — they are simply, silently wrong about what the source said. A stored grid is therefore read back exactly as it was written, padding included, and is never re-padded, renumbered or repaired on the way in: a grid that came back wrong is a fact to report, not a thing to fix.

## Constraint 3 — read full, write pointer

`dialogue_agent` extracts every line into one `dialogue_extract`. Downstream agents read it **in full** and are instructed to **write** using `dlg_` ids. A mechanical watcher substitutes the real line back at package time.

Comprehension stays intact — the agent knows what a line weighs before placing it. Drift becomes impossible — output is a pointer. Output collapses to a fraction of its prose size. And a dropped item is visible: an id in no output was dropped, readable with no code.

It generalises. Every declaration lens mints a vocabulary; downstream reads registries whole and writes in ids across the board.

---

## The wave model

**Waves 0–2.5 are fully shared. Scope first reaches [[chrono_agent]] at wave 3 as a *logic*, not a limit. Wave 4 is where the medium branches structurally.**

```mermaid
flowchart TD
    I[Wave 0 · Intake · mechanical] --> W1

    subgraph W1[Wave 1 · The ground · source only]
        AE[aesthetic_agent]
        VI[visuals_agent]
        CU[cultures_agent]
        SP[species_agent]
    end
    W1 --> W2

    subgraph W2[Wave 2 · Entities · full descriptions]
        CA[cast_agent]
        LO[location_agent]
        PR[prop_agent]
    end
    W2 --> DL[Wave 2.5 · dialogue_agent<br/>alone · mints the vocabulary]
    DL --> W3

    subgraph W3[Wave 3 · Lenses · 6 parallel, blind to each other]
        CH[chrono_agent<br/>scope-sensitive]
        RE[relation_agent]
        FA[faction_agent]
        NA[narrative_agent]
        TH[thematic_agent]
        LR[lore_agent]
    end
    W3 --> DX[Wave 3.2 · dlgx_agent<br/>authors what the source narrated<br/>grok 4.3 · roster then per exchange<br/>NOT CALLED under STRICT]
    DX --> W35

    subgraph W35[Wave 3.5 · Cross-reading · reads wave 3]
        AR[arc_agent]
        VW[viewer_agent]
        MO[movement_action_agent]
        ST[states_agent]
    end

    W35 --> SEAM{{scope decides}}
    SEAM -->|film| SC[Wave 4 · scene_agent]
    SEAM -->|trailer| CT[Wave 4 · cuts_agent<br/>branch ends here]
    SEAM -->|comic| PG[Wave 4 · page_agent]

    SC --> BT[Wave 5 · beat_agent<br/>expands chr_ events into finer evt_]
    PG --> PN[Wave 5 · panel_agent]

    BT --> FR[Wave 6 · frame_agent<br/>per scene / page / cut<br/>1–3 frames per evt_ · 1 per panel_ / cut_]
    PN --> FR
    CT --> FR

    FR --> W7
    subgraph W7[Wave 7 · Frame lenses · per scene / page / cut]
        BL[blocking_agent]
        AT[atmosphere_agent]
        SF[sfx_agent]
        TR[state_tracker_agent]
    end

    PK -.-> AS[assistant_agent<br/>outside the waves · edits the graph]
    AS -.-> W3
    W7 --> PK[Wave 8 · Package · mechanical]
    PK -.-> DG[Diagnose · storyatom check<br/>reads what the agents wrote<br/>records · never gates]
```

Every agent outside waves 5 and 6 runs on **grok 4.3**, [[dlgx_agent]] at 3.2 included; waves 5 and 6 are the DeepSeek pair. Full roster with namespaces, models and one-line roles: [[Agent Roster v1.5]].

---

## One call per target

A fan-out divides the work into units, and **every unit gets exactly one call.** There is no second call for any target, and the ask says so in the prompt.

That is a change. There used to be a continuation loop: an agent that returned `has_more: true` was handed the same payload again with an ask naming what it had already covered, and it was asked until it stopped saying so. Exactly two agents used it — [[dialogue_agent]] and [[chrono_agent]] — and the run artifacts are why it is gone.

**Neither of them was ever truncated.** Every pass of both came back `finish_reason: stop`, and chrono spent three calls producing 8,006 output tokens against an output ceiling of 131,072. The loop was not compensating for size; nothing involved was anywhere near a size. What it was doing was **licensing an early stop** — offering a flag that means *I will finish later* to an agent with no cursor, no way of knowing how much source was left, and nothing that could hold it to the promise. The promise was not kept. Chrono's third pass restarted mid-source and broke `lane_seq` monotonicity, and dialogue never reached roughly 40% of the speech in the source after seven passes whose entire purpose was completeness.

**What replaces it is the agent owning its own completeness.** One call, the whole source in view, and an ask that says this is the only call it gets. Nothing got smaller: the job seven passes were failing to finish is now asked for once, and it is asked for whole.

> [!warning] `has_more` was inverted, not deleted
> It used to mean *ask me again*. It now means **I did not finish the job in my role prompt** — either the agent said so itself, or the provider stopped it at the output ceiling — and it is recorded as a problem with the agent's name on it. Nothing asks again, because there is nothing to ask again *with*: the next call would carry the same payload and the same instruction, which is precisely how the seven passes happened.
>
> So the flag is a **report** now, and the sentence it produces is the only thing standing between a namespace that is missing half its content and one that reads complete. Both continuation agents said the same thing from opposite ends: an agent that stops early is not out of room, it has been told that stopping is on offer.

The loop was also holding a ceiling — an authored container hit its band and the loop stopped asking for more. The prompt holds the band now, and this layer records a container that came back over it and **trims nothing**. A trimmed container is one nobody authored and nobody can debug, and it looks exactly like a container that came back the right size. See [[Density Band]].

---

## The seven ideas the shape rests on

### 1 · Lenses, not phases

Each agent reads the whole source looking for **one kind of thing**. One agent with ten jobs works at low resolution; ten agents with one job each work at full resolution — and the source is a cached prefix, so the fan-out is nearly free. See [[Context Assembly v1.5]].

### 2 · Declare and describe together

Enrichment is deleted. [[cast_agent]] declares people *and* describes them; [[location_agent]] declares places *and* authors the wrap; [[prop_agent]] declares objects *and* every mode. The v1 split existed because one call could not carry both — lensing removes that pressure, and the handoff was lossy anyway, since enrichment worked from the world phase's paraphrase rather than from the source.

> [!warning] Category overload is not cardinality overload
> One agent doing ten categories was the v1 problem. One agent doing forty characters is a different problem wearing the same clothes. The answer is **fan out inside the lens** — a roster call, then one call per entity, same role prompt, same namespace, varying the ask and never the payload.

### 3 · One id grammar, and the id is the protocol

`guid` for the store, `cid` for the prompt. Named entities, ordinal sequences, and **owner-scoped** sub-entities — `state_ren_after_the_wall`, not `state_after_the_wall`, which makes assigning it to `cast_sett` self-evidently wrong on sight. A failure class v1 had to keep warning about, killed by a naming rule. The slug names the moment and never the garment, so the examples here are moments: a canonical example that violated the owning agent's slug rule would teach the violation alongside the form. See [[Canon and Naming v1.5]] and [[states_agent]].

### 4 · Two geometries, six 60° slices

v1's compass views are gone. Compass bearings are absolute, which makes them meaningless indoors. **Orbital** wraps a place from outside, anchored on a declared `facing`. **Radial** wraps it from inside, anchored on the `entrance`. Orbital if you can go around it; radial if you can be inside it. Slices are **neutral base state** — weather and light never go in them, because [[atmosphere_agent]] overlays them at wave 7 and a slice with dusk baked in cannot be reused at noon.

### 5 · Scope supplies a logic, never a limit

A count ceiling on an index is a licence to drop — tell [[chrono_agent]] "at most 300 events" and it stops at 300 with the last third of the source unindexed and nothing able to tell. So [[Scope]] does not cap the count; it supplies an `event_grain_directive` that **defines the unit**. Same source, different unit, complete coverage either way, and the count is a consequence rather than a target. It is the fourth of a pattern v1 already had — `segmentation_directive`, `dialogue_directive`, `pacing_rule`.

### 6 · Blind parallel readings, joined by two keys

Wave 3's six lenses cannot see each other. That is deliberate: independent readings that agree are stronger evidence than one reading everything inherits. [[narrative_agent]] and [[chrono_agent]] both read the story and cite coordinates; wave 3.5 joins them. Where they disagree, [[assistant_agent]] surfaces it instead of one silently winning.

### 7 · Strong where it is irreversible, cheap where it is constrained

Waves 1–4 make few calls, each permanent, each requiring cultural and visual judgment — the class of decision that produced v1's qipao failure. Waves 5 and 6 make thousands, each tightly constrained by everything already supplied, and run on **DeepSeek V4**. Everything else — including wave 7, where a patch is small but continuity across a chunk is judgment — runs on **grok 4.3**. Model tier tracks decision authority. It was also assumed that cost fell the same way, and on a measured run it does not: see the callout below.

**Wave 3.2 is not the exception it looks like.** [[dlgx_agent]] is handed the speaker's four voice qualities and the whole `dlg_` extract as worked examples, which specifies how a person sounds and not what they say. The line itself is invented where the source wrote none — the least constrained decision in the back half of the pipeline, not the most — so it runs on **grok 4.3** with everything outside 5 and 6, in the roster-then-per-exchange shape its own note argues for. What the specification buys is a legible failure, not a cheaper call: a line in the wrong voice reads wrong against the extract in the same payload.

> [!warning] The tier argument and the bill do not agree at wave 7, and this is the unsettled part
> Measured on the live run: **wave 7 made 148 calls averaging 306,923 prompt tokens and cost $24.34 — 70% of a $35.46 run.** Waves 5 and 6 made 37 calls each, averaging 237,926 and 333,965 tokens, and cost **22 and 21 cents between them.** Wave 6 carries a *larger* payload than wave 7 and costs roughly a hundredth of it.
>
> The difference is entirely the tier. Wave 7 is grok, and every one of its calls crosses the 200,000-token long-context threshold, which doubles every rate — and the higher tier applies to **every token in the request**, not only the tokens past the line. Nothing about the work changed; the payload got long enough to reprice itself.
>
> The argument above is still the argument: a patch is small, but continuity across a chunk is judgment, and it is the last chance to catch a break. What the numbers add is that the argument is about the **patch** and the bill is about the **payload** — and the payload is 307k, the same size as [[frame_agent]]'s, which this same document calls the most constrained call in the system and puts on DeepSeek for that reason. Both of those are true and they pull opposite ways.
>
> Recorded rather than resolved. Nothing here has moved wave 7 to DeepSeek, and nothing here says $24.34 is the right price for four lenses over a chunk.

---

## Where a run stops to be looked at

Optional gates, per wave. The one that pays for itself sits after **3.5** — roughly twenty calls above it, hundreds to thousands below, and it is the last scope-independent point. Reviewing twenty calls before authorising two thousand is not a process bolted on; it is the seam the pipeline already has.

Gates, conversational editing and provenance are one feature: **the gate is where you look, the SDK is how you change it, provenance is what makes the change survive a re-run.** See [[Architecture v1.5]].

---

## Decisions taken

- ❌ recurrence and confidence scoring on interpretive lenses
- ❌ deterministic code checks — contradicts constraint 1
- ❌ shipping downstream agents a *gloss* of dialogue; they get the full file, the constraint is on output only
- ❌ the entity enrichment phase, entirely
- ❌ compass directional views — replaced by orbital / radial 60° slices anchored on the structure
- ❌ `evidence_extract_agent` — replaced by the narrower [[relation_agent]]
- ❌ `story_agent` and `conflict_agent` — absorbed by [[narrative_agent]]
- ✅ voice as four qualities on [[cast_agent]] — pitch, timbre, tone, delivery — baseline, against which per-line values are departures
- ✅ three cast tiers, `cast_` / `xtr_` / `crd_`; the tier declares how much pipeline a person consumes, not how important they are
- ✅ the story half lensed too — threads, change, pressure, motion and disclosure as separate agents
- ✅ motion at 3.5, so it is scope-independent and the trailer gets it too
- ✅ the wave is the cache unit; fan-out varies the ask, never the payload
- ✅ images are source material — waves 1 and 2 read them natively, nothing after 2.5 sees pixels
- ✅ the narrator is a **cast voice**, extracted by [[dialogue_agent]] as `mode: narration`
- ✅ an [[assistant_agent]] outside the waves, with `search` · `grep` · `link` · `edit` over the store
- ✅ `dlgx_` belongs to [[dlgx_agent]] at **wave 3.2** — after wave 3 because a line needs `rel_`, `fac_`, `nar_`, `cfl_`, `chr_` and the whole extract; before 3.5 because everything at 3.5 reads dialogue as evidence
- ✅ **one freedom-gated wave, and only one.** Under STRICT wave 3.2 is not called at all, and the emptiness of `dlgx_` is how a STRICT run is checked
- ✅ **one call per target, and no continuations.** `has_more` inverted to mean *I did not finish* and is reported, never re-asked
- ✅ **a same-run id collision is refused, not versioned** — the node kept verbatim, its edges held back, both calls named
- ✅ a **recording layer** that reads what the agents wrote against their own contracts, keeps the observations, and compares runs — [[Diagnose v1.5]]
- ✅ the trailer re-trace **continues** the `vw_` sequence — [[viewer_agent]] runs a thin second pass over the cut's shot order, `delivery` and `tension` only, each entry carrying `retrace_of` rather than re-issuing the id it re-reads

## Open threads

- **The gate report is on demand.** With `contradiction_agent` retired, nothing produces it unless a gate asks for it
- **No quality judge** — the report checks internal agreement, not whether the piece is good
- **Music and score** — [[sfx_agent]] takes effects; score may not be a reading of the source at all
- **Trailer state continuity** — a reordered cut may *want* an appearance inconsistency; [[state_tracker_agent]] must know the scope
- **Wave 7 costs 70% of a run and the tier argument is about the patch, not the payload.** Stated in §7, unresolved. Either the argument extends to the payload or the payload has to come down; deciding it by watching the bill would be cost choosing the design
- **One namespace is owner-scoped in form and colliding anyway.** `subloc_` is declared owned by its `loc_`, and that was not enough: [[location_agent]]'s roster call and its per-location calls are handed the same place deliberately, so two blind calls mint the same id from the same reading and owner-scoping has nothing left to separate them by. The live run emitted ten sub-locations and landed five, every one of them named after itself with no owner segment at all. The collision was refused and reported rather than swallowed, which is the exception above working exactly as designed and is not a fix. Closing it is a decision about what the roster call is *for*, not a wording change. See [[Canon and Naming v1.5]] §2
- **Agent graph → context engine** — parallel ordinal collapse, peer-node law, hot-set assembly, serving packs. Parked and sequenced in [[Agent Graph and Context Engine]]

## Related

[[Agent Roster v1.5]] · [[Context Assembly v1.5]] · [[Canon and Naming v1.5]] · [[Architecture v1.5]] · [[Diagnose v1.5]] · [[Agent Graph and Context Engine]] · [[assistant_agent]] · [[Agent Pipeline]] · [[Story Graph]] · [[Context Engineering]] · [[Pipeline shape beats prompt text]] · [[Story Atom]]
