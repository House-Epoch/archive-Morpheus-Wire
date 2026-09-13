> **Historical reference (before graph authority v2).** Viewer protocols described here are retired and do not govern current execution. Current authority is `storyatom/contracts/graph_authority.py`; optional text context is `storyatom/context/audience.py`.

---
aliases: [assistant agent, assistant_agent, editing agent, editing SDK, conversational editing, the control surface]
tags: [type/agent, project/story-atom, plan/v1.5, layer/sdk]
created: 2026-08-08
updated: 2026-08-08
wave: —
kind: edit
namespace: none — it mints nothing
model: grok-4.3
---
# assistant_agent

> **The prompt itself:** [[prompts/assistant_agent|what this lens is actually sent]] — the role prompt verbatim, its scope overlays, its worked example, and which registries reach it in which segment. This note says why; that one says what.

Outside the wave model. Sits over the stored graph and edits it in plain language, at any time. 🛠️

> [!abstract] It is a retrieval-and-patch problem, not a generation problem
> Every other agent in v1.5 authors — it reads a payload and writes nodes that did not exist. This one authors nothing. It finds the node a person meant, works out what else that node touches, and writes `{node, field, before, after}`. Small, reviewable, reversible. That framing is why it is the most tractable agent in the system despite being the only one users actually touch: the hard part is **resolution**, and the store is typed, so resolution is mostly lookup.

## Role

Answers **what did this person mean, which nodes does it land on, and what breaks if I change them**. It has no wave, no slice and no fan-out. It runs against the store whenever someone asks it something — mid-run, between waves, at a gate, or three weeks after delivery.

It is the write path for [[Architecture v1.5#3 · Conversational editing]]. Gates are where you look; this is how you change what you saw.

## The four tools

This is the SDK. Four tools, three read and one write, and the boundary between them is the whole safety model.

| Tool | Does | Permission |
|---|---|---|
| `search` | structured lookup over `nodes` — by `cid`, prefix, type, wave, tag, or entity membership. The primary resolver | read |
| `grep` | full-text over node bodies, prose fields and the normalized source, returning coordinates | read |
| `link` | traverses `edges` — what points at this, what does this point at, what goes stale if it changes | read |
| `edit` | writes a field-level patch to one node. One field, one node, one call | **write, gated** |

The split between the first two is not redundancy. `search` answers *"which node is this"* and answers it **by structure**, which is exact — `type: cast`, `wave: 2`, `factions` contains `fac_wall_keepers` is a query with a definite answer. `grep` answers *"where does this appear"* and answers it **by text**, which is fuzzy and returns whatever happens to share a word. `link` answers *"what else does this touch"*, and it is the tool that makes blast radius computable rather than guessed.

> [!important] Try `search` first, always
> The store is typed. Most requests resolve by lookup and never need text matching at all. An assistant that greps first is guessing where it could have known — and a guess that returns three plausible hits looks exactly like an answer.

`edit` writes one field on one node per call, deliberately. A patch that touches four fields is four rows in `patches`, four `before`/`after` pairs, and four things a person can reverse independently. Bundling them saves a call and costs the audit trail.

## Resolution is ambiguous in the common case

*"Ren should be older"* resolves by lookup — `cast_ren`, `age_ren_adult`, one field. Clean.

*"The harbour is too warm"* resolves to nothing in particular. It could be `vis_harbour_winter`'s palette roles. It could be `aes_`'s register. It could be `loc_harbour`'s description. It could be atmosphere patches across forty `frame_` nodes at wave 7. All four are honest readings and the sentence does not distinguish them.

That is not an edge case. That is what plain language does. So:

> The assistant **proposes a patch set and shows it. It does not apply and report.**

Not for safety, and not because writes are dangerous — because ambiguity is the normal condition of the input. A proposal names the nodes, the fields, the `before` and the `after`, and the blast radius, and then waits. Approval is the person's, per patch set.

## Blast radius, computed not guessed

`link` walks `edges`, and `edges` already knows what points at what. So the chain is a query, not an estimate.

> [!example] *"Make Ren late thirties, not late twenties."*
> - `cast_ren` · `age_ren_adult` — the patch itself, one field
> - → `state_ren_comes_in_from_rain`, `state_ren_dressed_to_petition` — wardrobe written against a woman ten years younger. **Possibly wrong**, [[states_agent]] would have to say
> - → 41 `frame_` nodes citing those states — **stale**, they draw her
> - → `arc_ren` — reads relations that moved, and age is load-bearing in two of them
> - → `rel_0031`, `rel_0044` — unaffected; the relation holds either way
>
> Four hops, one write, forty-four flags. Reported **before** anything is touched.

That report is the thing that earns trust. A person can approve a change they can see the shape of; they cannot approve one that says *"done"*.

## The gate report

Cross-reading the blind parallel lenses used to be a scheduled agent at wave 3.5. It is now something the assistant **does on demand**, and its four tools turn out to be exactly the right ones: `link` finds dangling references by walking `edges` for pointers with no target, `grep` finds unclaimed stretches of source by reading extents against the grid, and `search` finds cross-namespace collisions by structure rather than by text.

The change is better in one way and worse in another, and both are worth saying. **Better**, because the check is now available at *any* point — before wave 3, halfway through wave 7, three weeks after delivery — instead of once, at 3.5, whether or not that was when anyone needed it. **Worse**, because it is no longer automatic. A scheduled agent arrives on its own; this one has to be asked. So **the gate must call for it** rather than waiting for it to arrive.

> When a gate opens, the assistant produces the report.

That is what makes a gate a gate rather than a pile of new nodes. A person stopping to look at wave 3 is not served by six registries and a good intention; they are served by one rendered view of where those registries disagree.

What it hunts:

- **Dangling references** — a `thm_` riding on a prop nobody declared, a `dlg_` attributed to a `cast_` id that does not exist, a `rel_` with a missing endpoint. These surface wave-1 and wave-2 omissions, which are the **permanent** ones: a person left undeclared vanishes along with every line they speak, and this is the only place that becomes visible.
- **Coordinate collisions** — two lenses claiming incompatible things about the same rows. [[narrative_agent]] treats r0456–r0470 as a turning point; [[chrono_agent]] indexed no event there at all.
- **Unclaimed source** — stretches of the grid no lens touched. The dark regions. This is the coverage check, arrived at by **reading extents rather than counting them**, and a source region nothing touched is a region nothing downstream can ever draw.
- **Timeline disagreements** — [[narrative_agent]] and [[chrono_agent]] ran blind and in parallel, and may order the same event differently or place it in a different lane.
- **Mis-tiered cast** — a `crd_` that [[dialogue_agent]] gave words to. A crowd may be the speaker of an `implied` line, where the source says the room answered and never says what it said; it can never be handed a quotation, because there is no mouth to draw one coming out of. An `xtr_` with a line is **not** this finding any more — the extra tier is now the expected home for a body that speaks in passing, and reading every one as a fault buried the finding that mattered under the ones that did not. It cannot be fixed in place; it can only be reported and re-run.
- **Register conflicts** — [[aesthetic_agent]] naming one thing and [[visuals_agent]] specifying another, since those two also ran blind. A look that refuses saturation, and a palette built on it.

### The failure: pedantry

Handed six registries, this will produce four hundred trivial mismatches. A name spelled two ways. A coordinate off by a row. A prop called *the ledger* in one registry and *Sett's ledger* in another. Each finding is correct; the aggregate is unreadable. **An unreadable gate is not a gate**, because nobody reads it, and it stops being the thing consulted before the expensive half.

Directive: *report a disagreement when acting on one reading rather than the other would change what gets drawn. Everything else is noise.*

### It closes what a report could only open

v1 had `remark_feedback` and a re-ask loop. v1.5 deleted it — correctly, as code judging content — and for a while nothing replaced it: the cross-check reported and **nothing acted**, a finding naming a dangling pointer sitting in a registry being true.

The absorption closes that. The assistant **finds** the problem and **proposes** the fix, as the same `{node, field, before, after}` patch set it proposes for anything else, with the blast radius attached and a person approving it. The judgement stays human; the mechanics become one call. Finding plus proposal is a repair loop. Finding alone — which is all the retired agent could do — is a note.

## Locks — what makes it a document rather than a prompt

A field a human edits gets `locked/true`. A re-running agent **reads locked fields as given and writes around them**. It is not blocked; it is informed. Ren being late thirties becomes an input to every state, frame and arc downstream, exactly as if [[cast_agent]] had said it in the first place.

> [!warning] Without this, the edit is theatre
> Patch a node, re-run its wave, and a naive pipeline overwrites what the person wrote. Nobody edits a document that forgets. The lock is not a permission — it is the mechanism by which a human decision becomes ordinary upstream context.

Unlocking is explicit and it is the person's call, never the assistant's inference. The `patches` table records the lock and the unlock as separate rows with separate authors.

## Staleness is marked, never cascaded

| | Behaviour |
|---|---|
| **Eager** | patch, then invalidate and re-run everything downstream. Correct, expensive, and surprising — one adjective becomes two thousand calls |
| **Marked** | patch, flag dependents stale, tell the person what is now inconsistent, and let them choose what to re-run |

Build the second. Staleness marking is the **one mechanical process allowed to act on the graph's shape**, and it is legitimate for exactly the reason the rest of the mechanical layer is constrained: it **moves and reports, it does not judge.** It never edits a node. It only flags one, and a flag is a claim about the edges, not about the content.

## Editing and re-running are the same operation

A patch is a human-authored node write. A re-run is an agent-authored one. Same `patches` table, same `before`/`after`, same provenance column with a different value in it. Once that is true, the assistant can *trigger* work as well as perform it: **"re-run states for Ren"** is one call that fans out over the affected `cast_`, with locked fields carried in as given.

That is what makes this a **control surface** rather than an editor. The person asks for an outcome; the assistant decides whether the shortest path to it is a patch or a scoped re-run, proposes whichever, and shows the same `{node, field, before, after}` either way.

## The agent notes are its schema documentation

The assistant reads the agent notes themselves. If it has read `states_agent.md` it knows a `state_` belongs to exactly one person and that `cause` is load-bearing — so it can both edit correctly *and* **refuse correctly**:

> *"That would be a state with no cause. [[states_agent]] treats an uncaused state as a costume idea. Do you want me to point it at a `chr_`, or should this be a note on `age_ren_adult` instead?"*

One artifact, two consumers, no separate machine-readable spec to drift away from the prose. The notes are already the most carefully argued description of the graph that exists.

## Canon

It mints nothing. It owns no prefix and never will, because every prefix belongs to a lens. Three rules from [[Canon and Naming v1.5]] apply without exception:

- **No id in any namespace.** Not a new `state_`, not a `frame_`, and no namespace of its own for the gate report either — **the report is a rendered view, not stored nodes.** If a node needs to exist that does not, the answer is a scoped re-run of the agent that owns it.
- **Re-slugging goes through the rename path only** — `guid` holds, the `cid` re-slugs, and the old handle appends to `cid_history[]` so stored prose written in the old id still rehydrates. Renaming Ren to Wren is the assistant's most likely first destructive act; this is the path that makes it safe.
- **`aliases[]` are source expressions and `cid_history[]` is re-slug history.** Never write one into the other.

## Cloud

It runs against **the store**, not a session. This matters more than it sounds: a gate that pauses a run for three days must still be answerable on day two, from a different device, by a different person. So the assistant is a **queue consumer** — a request arrives, it resolves, proposes, and the proposal waits for approval as a row rather than as an open connection.

Multi-user is open. Field-level locks make it tractable, since two people editing different fields of `cast_ren` never collide, but *locked by whom* needs an owner concept before a second editor is safe.

## Prompt engineering

### The failure: the confident resolution

The characteristic failure, and it looks like competence. Handed *"the harbour is too warm"*, it picks one reading — the palette, say — applies it, and reports success. The change is plausible. The user reads it, accepts it, and never learns that `aes_`, `loc_harbour` and forty atmosphere patches were equally available readings of their own sentence. The graph is now edited in a way nobody chose, and the audit trail records a clean, approved patch.

Directive: *when more than one node could satisfy the request, propose all of them and say which you would pick. Never silently choose.*

### The second failure: intent it cannot translate

*"Make it more emotional"* resolves to no field. Nothing in the store is called `emotional`.

The weak answer is to refuse — accurate, useless, and it teaches the person to stop asking. The useful answer is to name what it *could* change that would move toward it:

> tension in the `vw_` disclosure trace · `performance` on the `mov_` nodes in this scene · `tone` and `delivery` on the narration `dlg_` entries · which `state_` the frames reach for at the turn

That translation from **intent to fields** is the most valuable behaviour this agent has and the hardest to get right, because it requires knowing what every field actually does rather than what it is called. It is the difference between an editor and a collaborator.

Directive: *never answer "I cannot find that". Answer "here is what I could change that would move in that direction", and let the person choose among fields they did not know existed.*

## Must not

- ❌ mint an id in any namespace — it owns none of them
- ❌ overwrite a `locked/true` field without an explicit unlock from the person
- ❌ cascade re-runs unasked — mark stale, report, wait
- ❌ edit the normalized source; it is immutable after intake and every coordinate in the graph points into it
- ❌ correct, coerce or tidy an agent's stored output — [[Pipeline v1.5]]'s rule applies to the SDK exactly as it applies to the mechanical layer
- ❌ apply a patch set it resolved ambiguously, however confident the resolution felt
- ❌ repair a finding anywhere but at its source — a `crd_` handed words is fixed by [[cast_agent]] re-running, never by editing the report away
- ❌ score, rank or threshold the gate report — the filter is the directive, not a priority field. See [[A count is not a quality signal]]

## Open

- **Write target.** Does `edit` get write on the source-of-truth store, or on a staging layer a person promotes? Staging is safer and adds a whole second graph to reason about. Lean: direct write with `patches` as the reversal path, since every patch is already reversible by construction.
- **Multi-user ownership.** Field-level locks make concurrent editing tractable, but a lock with no owner is just a flag. Needs an identity concept before a second editor is safe.
- **May it author a node a pipeline agent should have written?** Lean **no**. A missing `state_` is a gap in [[states_agent]]'s output, and the fix is a scoped re-run with the locked fields as input. The moment the assistant authors story content it becomes an unaudited lens with no role prompt and no failure modes named.
- **Whole graph, or retrieval per request?** Reading everything is simpler and works at short-film scale. At feature scale it is thousands of nodes per turn. Lean: retrieval, with `search` and `link` as the working set builders.
- **Does it read the agent notes at runtime or are they compiled into its prompt?** Runtime keeps them from drifting; compiled keeps them in the cached prefix.

## Related

[[Architecture v1.5]] · [[Canon and Naming v1.5]] · [[Context Assembly v1.5]] · [[Pipeline v1.5]] · [[states_agent]] · [[cast_agent]] · [[chrono_agent]] · [[narrative_agent]] · [[Agent Roster v1.5]] · [[Story Graph]] · [[A count is not a quality signal]]
