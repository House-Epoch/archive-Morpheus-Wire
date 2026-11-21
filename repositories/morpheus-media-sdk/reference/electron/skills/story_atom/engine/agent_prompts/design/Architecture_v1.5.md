---
aliases: [architecture, Architecture v1.5, document map, graph store, gates, editing SDK]
tags: [type/architecture, project/story-atom, plan/v1.5, status/built]
created: 2026-08-08
updated: 2026-08-09
status: built — 866 tests passing · run live over a 1,503-row episode, 508 calls, three scopes, 2026-08-09
---
# Architecture v1.5

Where the graph lives, how it is read, how a person edits it, and where a run stops to be looked at. 🏗️

> [!abstract] The shift
> v1 wrote JSON to a sandbox folder and rendered a PDF at the end. v1.5 makes the graph a **living document map** — an Obsidian-shaped, machine-readable node set in a cloud store, editable in conversation at any point, with optional human gates between waves.

> [!important] This note used to say "in conversation — nothing built"
> It said so in its status field and in its tag, and both were true when they were written. The store, the projection, the editing SDK, the gates and the provenance rules below are now code — `storyatom/store/`, `storyatom/assistant/`, `storyatom/waves/gates.py` — and the suite is green at 496 tests.
>
> The status was flipped across the folder on 2026-08-08 rather than on this note alone: [[Context Assembly v1.5]] moved with it, and [[Pipeline v1.5]] — already flipped — took the same evidence into its status line. [[Canon and Naming v1.5]] and [[Agent Roster v1.5]] carry no status field, and were left carrying none rather than being given one here. A folder where one document says *built* and the next says *in conversation* is harder to read than one that is uniformly wrong, because a reader cannot tell the notes that were checked from the notes nobody touched.
>
> What the build settled is under [[#Settled by the build]], with the answer beside the question that was open. What it did not settle is still under [[#Open]] — being built is not an argument for closing anything.
>
> The suite has since gone to 866, and — the thing that actually changed this note — the store has been **run**, over a 1,503-row episode: 508 calls, three scopes off one spine, 80 `chr_` events carrying 128 beats, 515 frames and 568 authored lines. Being green and having held a real graph are different claims, and the sections below now rest on the second one. What the run found is under [[#Run identity — versioned nodes, not overwrites]], and it is a fault this note's own versioning rule caused.

---

## 1 · The document map

Every node in the graph is a **document**: frontmatter fields, a prose body, and wikilinks that *are* the edges.

```markdown
---
id: cast_ren
type: cast
wave: 2
authored_by: cast_agent
run: r_0007
species: [[spc_human]]
station: harbourmaster's daughter
role: protagonist
voice: {pitch: low, timbre: gravelled, tone: flat, delivery: finishes every sentence}
states: [[state_ren_comes_in_from_rain]], [[state_ren_dressed_to_petition]]
factions: [[fac_wall_keepers]]
evidence: [r0412-r0428, r0466]
---
She comes in out of the rain and does not mention it…
```

Two properties make this worth doing rather than storing bare JSON:

1. **A person can read it.** The graph is browsable in Obsidian without any tooling. The wiki PDF stops being the deliverable and becomes *a view* — one rendering of a map that was already legible.
2. **A machine can traverse it.** Fields are typed, links are edges, and `[[wikilinks]]` resolve without a schema lookup. The same artifact serves the agent, the query and the reader.

This is the northstar's *"accumulative agentic graph-building"* taken literally — the accumulation is visible while it happens rather than assembled at the end.

---

## 2 · SQL is the store, markdown is the projection

> [!important] The store must be SQL, not files
> Files cannot take concurrent writes from sixteen parallel agents, cannot be queried, and give no place to hang provenance. Markdown is the **view**, regenerated from the store — never the source of truth.

Three tables carry almost everything, and a fourth — `tags` (`project`, `node_cid`, `namespace`, `value`) — is an index over them. Columns as built, in `storyatom/store/schema.sql`:

| Table | Holds |
|---|---|
| `nodes` | `guid` (primary key), `cid`, `project`, `run`, `type`, `wave`, `scope`, `authored_by`, `version`, `is_current`, `fields` (JSON), `body`, `locked` (JSON array of field names), `stale`, `stale_reason`, `cid_history` (JSON array), `created_at` |
| `edges` | `id`, `project`, `from_cid`, `to_cid`, `type`, `evidence`, `span_from`, `span_to`, `authored_by`, `run` |
| `patches` | `id`, `project`, `node_cid`, `field`, `before`, `after`, `author` (`human:<id>` · `agent:<name>`), `kind`, `run`, `at` |

`edges` is a real table rather than a field because relations carry **spans** — a relation that holds until `chr_0041` is a row with a range, and that is the shape [[arc_agent]] queries. `patches` is the audit surface, and with no deterministic validation anywhere in the pipeline it is the only witness to what happened.

> [!important] `kind` is what makes that witness readable, and this table used to omit it
> `patches.kind` is one of `write` · `edit` · `lock` · `unlock` · `rename` · `stale`. Without it the trail is a list of values that moved with no account of *what kind of act moved them* — an agent re-running its wave, a person editing, a lock being set or handed back, a rename, a staleness flag. §3 below argues that those are different acts and that telling them apart is the whole of what makes conversational editing safe. `kind` is the column where that difference is actually written down, so a summary that dropped it left §3 reading as an intention rather than as a schema.

**`edges` records its writer too.** `authored_by` and `run` sit on every edge, exactly as they do on every node and every patch row. §5 says one lens owning one namespace *"becomes enforceable at the store level for free: the writer is recorded on every patch"* — that holds for relations as much as for fields, and a summary showing only `from`/`to`/`type` made the claim narrower than the store makes it. It is also what turns *"which agent asserted this relation"* into a query rather than an inference from whichever node the edge happens to hang off.

**Three columns on `nodes` the design grew into.** `scope` is NULL on everything waves 0–3.5 write, which is what makes *"three wave-4 branches over the same stored nodes"* a filter rather than three runs. `stale` and `stale_reason` are the **Marked** half of §3's cascade question — the flag, and the sentence that says which re-run would answer it. `cid_history` is how a rename survives contact with the graph: after Ren becomes Wren every pointer still says `cast_ren`, nothing is rewritten, and the read resolves through the history instead.

Coordinates ride on nodes as ranges into the fixed-width source, so *"what claims touch rows 456–470"* is one query. That is what makes the unclaimed-source sweep possible without any code counting anything: `query.unclaimed_rows` reads coverage as the **complement** of what the extent-emitting nodes claimed, in their fields, their bodies and their outgoing edges. There is no coverage field to get right and nothing tallies anything, which is the only way a sweep like this stays inside constraint 1. It was drafted as `contradiction_agent`'s job; that agent is retired and the sweep is now a query, which is where it always belonged.

### Run identity — versioned nodes, not overwrites

A re-run **appends**. Writing a node at a `cid` that already exists adds a new version and leaves the previous row on the table with `is_current = 0`; every read follows `is_current`, so the graph a person browses is always the living one and the superseded rows are the trail behind it. A `patches` row is written per field that **actually moved** — a re-run that reproduces a value writes a version and no patch, because an audit surface that records non-events is one a person learns to skim.

> [!important] Versioning is what makes the locked-field rule mean anything
> An in-place update has to decide, at write time, whether the agent's value or the person's survives, and whichever it drops is gone. A version carries the locked fields forward over the top of what the re-running agent wrote **and keeps what the agent wrote on the table**, so *"what did it say before she changed it"* is a query rather than a regret. Storage was the price; this is what the price bought.

### A collision inside one run is refused, not versioned

Appending is the right answer to *the same call, run again*. It is the wrong answer to *two calls that cannot see each other*, and the first live run is where that distinction stopped being academic.

Fourteen `frame_agent` calls each minted `frame_0001, frame_0002…` off its own local counter, because a blind sibling of a fan-out has nothing else to count from. The store read every re-used id exactly as this section says it should — as a new version of that node — so each call's frames superseded the last call's. **212 frames emitted, 70 survived. `frame_0001` was written eleven times, and every one of those calls reported `problems: []`.** Nothing was broken. The store did precisely what is written above, and the rule was being applied to a case it was never about.

Two changes, at two different levels, and they are not alternatives to each other.

**The mint is owner-scoped**, which is what stops the collision: `frame_scene_0002_0001` is mintable only by the call that was handed `scene_0002`, and where a frame is delivered is a field, `delivery_order`, rather than a piece-wide number a blind call would have to guess. That is [[Canon and Naming v1.5]] §2's business, not this note's.

**The store's writer keeps a ledger**, which is what says so when the mint fails anyway. A cid is claimed by the label of the call that wrote it; a second claim under the *same* label is a re-run and is left to version normally, and a claim under a **different** label is refused. Three properties of the refusal are the whole of it:

- **Nothing is renamed, suffixed or merged.** Suffixing would put an id in the graph nobody authored; writing would supersede work this call cannot see. The refusal is the only move that invents nothing.
- **The node is kept verbatim** — in the recorded output and in the call's `output.json` on disk — and a problem naming *both calls and the id* says what happened. Quarantined, not deleted.
- **Its edges are held back with it.** An edge off a refused node would attach this call's pointers to the other call's node, which is the exact failure the refusal exists to stop.

> [!warning] One namespace is still minting into the collision, and this is where it is recorded
> The canon declares `subloc_` owned by its `loc_`, and the ids the live run actually minted carry no owner segment — `subloc_dance_terrace`, not the owner-scoped form. [[location_agent]] fans out one call per wrappable place, so two blind calls naming a landing, a terrace or a kitchen produce one id, and the run lost half its sublocations to it. The ledger is what made that legible instead of silent: every loss is a refusal with two call names and an id on it, rather than a versioned overwrite nobody could see. It is an open fault against [[Canon and Naming v1.5]] §2 and [[location_agent]]'s mint, not against this note, and it is written here because the ledger is where the evidence lands.

The important part is what this is not. It is not a judgment about content — the one thing this layer still refuses to make. Identity uniqueness is a **protocol fact**: two nodes wearing one id is not a disagreement to be recorded, it is a graph that cannot be read. Contradiction is still recorded and never resolved; a collision is not a contradiction.

**The tension this created, which the design did not see.** [[Canon and Naming v1.5]] §1 says a node's `guid` **never changes** — it is the identity that survives a rename. The store makes `guid` the **primary key** of `nodes`, and `nodes` now holds one row per version. Both cannot hold literally: a primary key will not carry two rows, and a supersede produces a second row.

The resolution: the guid is minted once and **always sits on the row with `is_current = 1`.** A supersede writes the new version onto the node's own guid and re-stamps the row being archived with a fresh UUIDv7. A lookup by guid therefore always finds the living node, and a write returns the same guid on every re-run of a `cid` — which is the whole of what anything downstream depends on.

Nothing addresses a superseded version by guid. A version is reached through its `cid`, and the trail a person actually reads is `patches`; the archived rows have no reader of their own. The re-stamp is invisible to every consumer.

> [!warning] Written down because it reads as consistent until somebody implements it
> *"The guid never changes"* and *"guid is the primary key of a versioned table"* sit in two documents without either one looking wrong. The contradiction surfaces only at the insert. Anyone who later moves versions onto their own table, or hands a guid to something that stores it, is re-opening this — and should know that a guid points at **the node**, never at a version of it.

### Cloud, and what it buys

- **Partial re-runs.** Re-run wave 5 for one scene without touching the other forty.
- **Multiple scopes off one spine.** Waves 0–3.5 are scope-independent; a comic, a trailer and a feature are three wave-4 branches over **the same stored nodes**, not three runs.
- **Concurrency.** Sixteen agents writing at once needs a store that expects it.
- **Prompt-cache alignment.** The registries a wave hands its agents are a query result. Serialise it once per wave, hash it, and the prefix is provably identical across the fan-out — see [[Context Assembly v1.5]]. *(And a shared prefix is not a cached prefix: the provider has to be told which conversation the call belongs to, and until it was, the design was inert at 0.7%. That is [[Context Assembly v1.5]]'s to explain and it is the most expensive thing either note has learned.)*

### `--scope` is where the second bullet stops being a diagram

*Three wave-4 branches over the same stored nodes* describes the store correctly and describes no deliverable at all. A project that holds a feature, a short film and a comic at once cannot render "the wiki" — there are three, over one cast and one dialogue extract, and a package that read the whole store would hand a reader a comic's pages interleaved with a feature's scenes.

`package --scope` is the answer, and it is a **read filter, not a second store**. A scoped package reads the shared spine plus one branch: waves 0 through 3.5 write `scope` as NULL and are read by every medium, and a wave-4-and-later node carries the scope that made it. The store's own `nodes(scope=X)` deliberately returns *only* nodes carrying that scope — deciding to also return the scope-independent ones is a reading, and readings do not belong in the store — so the widening happens one layer up, where a package is what wants it.

Two consequences worth stating, because both are places a filter could have been made to judge and was not. **Edges, patches and the source are not filtered.** An edge from a shared node to a scoped one is still an edge, and dropping it would hide the join rather than scope it. And **the output paths carry the scope** — `wiki/project_wiki.comic.pdf`, `map/comic/` — because three scoped runs against one sandbox would otherwise write three times to four filenames and leave whichever finished last. An unscoped run keeps hitting the original names exactly, which is what keeps the service contract true for a project that only ever had one medium.

---

## 3 · Conversational editing

A custom agent SDK sits over the store so a person can change the graph in plain language, at any time, without re-running anything.

> *"Ren is older — she should read as late thirties, not late twenties."*
> *"The harbour is colder than this. Push the palette blue and take the warmth out of `vis_ground`."*
> *"`fac_wall_keepers` shouldn't wear the sash. That's the other order."*

The editing agent resolves the request to node ids, writes field-level patches, and reports what it touched. It edits **the map**, not a prompt — which means the change is durable, addressable and visible to everything downstream.

### Provenance is what makes this safe

> [!warning] Human edits must be sticky
> Edit a node, re-run its wave, and a naive pipeline overwrites the edit. That single failure would make conversational editing worthless — nobody edits a document that forgets.

The rule: a field written by a human sets `locked` on that field. A re-running agent **reads locked fields as given and writes around them.** It is not blocked; it is informed. Ren being late thirties is now an input to every state, frame and arc that follows, exactly as if `cast_agent` had said it.

Unlocking is explicit and it is the person's call. A `patches` row records both.

### The cascade question

Editing `cast_ren`'s age does not automatically redraw forty frames. Two options, and the second is the one to build:

| | Behaviour |
|---|---|
| **Eager** | patch, then invalidate and re-run everything downstream. Correct, expensive, and surprising |
| **Marked** | patch, then mark dependent nodes **stale** and tell the person what is now inconsistent. They choose what to re-run |

Staleness is computable from the edges — the graph already knows what points at what. This is the one place a mechanical process is allowed to act on the graph's shape, and it is legitimate because it **moves and reports, it does not judge**: it never edits a node, only flags one.

---

## 4 · Blocking gates

Optional, configured **per wave**. When a gate is on, the run stops after that wave and waits for a person.

### Where a gate is worth having

| After | Why |
|---|---|
| **wave 1** | the register and the idiom are set here, and every description downstream is written inside them. Four calls to review |
| **wave 2** | declaration is irreversible — a person left out at wave 2 vanishes from the finished piece |
| **wave 3.5** | **the one that pays for itself.** The last scope-independent wave, and the last cheap one |
| **wave 4** | the cut is chosen. Reviewing the shape before it is elaborated is cheaper than after |

> [!important] The 3.5 gate is the economic argument for the whole design
> Waves 0–3.5 are on the order of twenty calls. Waves 4–7 are hundreds to thousands, and they run on a cheaper model precisely because everything above them is settled. Reviewing twenty calls before authorising two thousand is not a quality process bolted on — it is the natural seam the pipeline already has.

### What a gate shows

Not a diff. The gate payload is:

- the wave's new nodes, as document-map pages
- [[assistant_agent]]'s report, produced on demand when the gate asks for it
- any `dangling` references — [[relation_agent]] pointing at an entity nobody declared, an `xtr_` [[dialogue_agent]] found a line for
- unclaimed stretches of source

Three of those four are queries over the store. The report is the one reading, and it is drawn by the assistant rather than by a `contradiction_agent` because that agent was retired: with nothing standing between the waves producing a cross-reading of its own, the gate is the thing that asks for one. A gate whose report cannot be produced still opens with the other three and says in a sentence what it could not read — a gate that refuses to open teaches people to turn gates off.

Gates and conversational editing are one feature. **A gate is where you look; the SDK is how you change it; provenance is what makes the change survive.** None of the three is much use alone.

### A gate blocks. The recording instrument never does, and that is a different job

`storyatom/diagnose/` reads what the agents actually wrote against their own contracts, keeps the observation as a dated record, and compares one run with the next. It exists because the live run passed 496 tests while producing a graph two thirds destroyed — the unit tests prove the *modules* work, and every fault that day was a **shape** failure sitting in artifacts on disk that nobody was reading.

It is deliberately **not** a fourth thing in the list above. It does not stop a run, fail a build or block a wave, and `storyatom check` always exits zero: a diagnostic with a non-zero exit becomes a thing people route around, and this one is worth exactly as much as it is read. Its governing rule is the mechanical layer's rule one more time — *observe shape, never judge content* — and the loop it closes runs outside the pipeline altogether: run, read the record, edit a role prompt, run again, compare. A gate asks a person to approve a wave. This asks a person to fix a prompt.



---

## 5 · What this does not change

The pipeline's rules are untouched by any of it:

- **The mechanical layer may move, never judge.** Normalize, slice, call, store, rehydrate. The store is bigger and smarter; it still holds whatever an agent said, verbatim, and corrects nothing.
- **One lens owns one namespace** — and at wave 7, one lens owns one field. Both become enforceable at the store level for free: the writer is recorded on every patch.
- **Contradiction is recorded, not resolved.** The store holds disagreements as rows, not as a merge conflict to settle.
- **Read full, write pointer.** Rehydration is a join at render time.

---

## Settled by the build

Three of the four questions this note left open were answered by building it. The answers sit here beside the questions rather than replacing them, because a question that was open for a reason is worth reading next to whatever closed it.

- **Markdown round-trip — closed, read-only.** The lean held, and it held by the projection simply never growing a parser. `storyatom/store/projection.py` renders a page and nothing anywhere reads one back: `project_all` writes `map/<type>/<cid>.md`, its docstring says so in as many words, `storyatom map` repeats it, and no module in the package parses a page. Editing a file under `map/` changes nothing and is overwritten without comment by the next render. That is a harsher answer than "the SDK is the write path" sounds, and it is the one that keeps the single-source rule true rather than aspirational.
- **Cost of the projection — closed, and cheaper than *render on read*.** The worry was thousands of pages regenerated on every patch. Nothing renders on a patch at all. A patch writes rows; the markdown is materialised only when something asks for it — `storyatom map` and wave 8's `write_map` render the whole store, and a gate calls `project_node` for the wave's new nodes only. The fan-out was never there to avoid, because the write path and the render path were never wired to each other in the first place.
- **Where the gate lives — closed: a file, which is the queue answer.** A gated wave writes `gates/<wave>.json` with the rendered `.md` beside it, and the run *ends*, with a zero exit code — stopping to be looked at is the feature, not the failure. Nothing is held open: `is_resumed` reads the file, `resume` stamps `"resumed": true` onto it, and the next `run` walks through. The three-day stop was the case that decided it, and the process that opened the gate is long gone by the time somebody releases it. Releasing is a stamp rather than a delete because the gate is also the record of what a person was shown before they said go, and deleting it would leave the graph with no account of what was approved.

## Open

- **Multi-user.** Two people editing one project. Still open, and the build made the gap exact rather than closing it: `nodes.locked` is a JSON array of **field names** and nothing else — there is no owner on it. Who set the lock *is* recorded, one table over, as `author: human:<id>` on a `patches` row with `kind: lock`. Nothing reads that back at write time. `patch_field` refuses a locked field unless the author is *some* human making an *edit*, so the second person overwrites the first person's lock without ever being told there was one. Field-level locks were the right primitive and they are doing the job they were built for, which is surviving a re-run — but a lock with no owner is a claim against the pipeline, not against another person. Closing this needs an owner on the lock itself and a rule for what happens when two of them collide, and neither exists.
- **Serving the graph as a context engine.** The store is the memory; packs for a task (frame render, gate, edit) are not yet a first-class surface. This bullet named three prerequisites and **two of them are now closed**: parallel mint identity, by owner-scoped ids and the collision refusal in §2, and segment-9 hot sets, by the working set [[Context Assembly v1.5]] §2 describes — which is a pack in everything but name, joined over one agent's declared load-bearing subset. What is left is the surface itself, and the one prerequisite still genuinely open below. See [[Agent Graph and Context Engine]].
- **Peer-node admission — the instance is closed, the rule is not.** A node an agent writes *inside* another node is not in the graph, and nothing about the write says so. `beat_agent` once returned 291 `evt_` objects nested inside its `beat_` nodes and not one `evt_` node, so every event wave 6 was told to draw resolved to nothing on all fourteen calls — each reporting `problems: []`, because from the store's side a beat with a rich `events[]` field is a beat that wrote its fields. That case is fixed, and it was fixed where it belonged: the **mandate** now asks for peers as peers, and the latest run holds 465 real `evt_` nodes at ids like `evt_beat_scene_0005_0001_0001`. The store did not change, and must not — promoting a nested object to a node is the mechanical layer deciding what an agent meant, which is the one thing it may not do. What stays open is the general rule: there is still no way for an agent to *ask* that a nested peer be admitted, so the next namespace that buries one is found the same way this one was. `storyatom/diagnose/` now observes the shape and names it `buried_peer` — a report, not an admission, and the difference is the whole of what is left.

## Related

[[Pipeline v1.5]] · [[Context Assembly v1.5]] · [[Agent Roster v1.5]] · [[Agent Graph and Context Engine]] · [[assistant_agent]] · [[Story Graph]] · [[Project Sandbox]] · [[Wiki PDF]] · [[Story Atom Service]]
