---
aliases: [narrative agent, narrative_agent, thread lens, threads, key events, conflict lens, story layer]
tags: [type/agent, project/story-atom, plan/v1.5, wave/3]
created: 2026-08-08
updated: 2026-08-08
wave: 3
kind: compose
namespace: nar_ ke_ cfl_
model: grok-4.3
---
# narrative_agent

> **The prompt itself:** [[prompts/narrative_agent|what this lens is actually sent]] — the role prompt verbatim, its scope overlays, its worked example, and which registries reach it in which segment. This note says why; that one says what.

Wave 3. Grouped. The full story as events, threads and pressure. 🧶

> [!abstract] It absorbed two agents
> `story_agent` and `conflict_agent` are deleted. Threads, the moments the piece cannot lose, and the oppositions that produce both were three notes describing one reading. Splitting them meant three calls over the same text, each half-blind to the others, then a fourth to rejoin them. One lens, three emitted families, one attention.

## Role

Answers **what story is being told, what it turns on, and what is pushing against what**.

It is a **wave-3 lens** like the other five: it reads the source directly and produces its own reading. It does not inherit a structure and rearrange it.

## Reads

| # | Item |
|---|---|
| 1 | generic system framing |
| 2 | the normalized source, whole |
| 3 | wave-1 registries — `aes_` `vis_` `cul_` `spc_`, full |
| 4 | wave-2 registries — `cast_registry`, `location_registry`, `prop_registry`, full |
| 5 | wave-2.5 — `dialogue_extract`, full |
| 7 | **role prompt** — the removal test, stakes per side, the re-telling failure |
| 8 | output mandate |
| 9 | — *(no fan-out; one call over the whole source)* |
| 10 | the ask — one line |

**What it actually needs** is the source plus `cast_`, `loc_` and `prop_`: threads run through people, and conflicts are usually **over** a declared object or place. `cast_`'s `wants`, `avoids` and `moral_line` are what make stakes writable per side rather than per protagonist. `prop_` and `loc_` give `over` something concrete to name. `dialogue_extract` arrives from wave 2.5, upstream and complete, and it is what lets a turn be named rather than ranged: a thread whose hinge is a refusal can point at the refusal.

### It runs parallel to chrono, and cannot select from it

This is the significant change from the earlier plan, where this agent ran at wave 5 and *selected* key events out of `chrono_index`. It now runs **beside** [[chrono_agent]], blind to it. There are no `chr_` ids to cite when this call is made.

So it cites **coordinate ranges** — the other universal join key — and wave 3.5 resolves ranges to `chr_` ids. Same for themes: [[thematic_agent]] is parallel too, so `themes[]` is written **by name** and resolved to `thm_` ids at 3.5.

The trade is real and worth stating. Lost: the structural guarantee that a thread could never reference an event the index missed. Gained, and larger — **two independent readings of the same text.** An event both lenses find is corroborated; a moment chrono lists and no thread claims is a finding about the piece, not a bookkeeping error. Where they disagree, [[assistant_agent]]'s **gate report** surfaces it instead of one artifact silently winning — on demand rather than at 3.5, because `contradiction_agent` was retired as a wave and nothing produces the cross-reading unless a gate asks for it. See [[Context Assembly v1.5#Everything else is grouped, on purpose]].

The mixed citation style that results is **deliberate, not an inconsistency**: this lens cites `dlg_` ids because dialogue is upstream and resolved, and coordinate ranges for events and themes because chrono and thematic run beside it and stay unresolved until 3.5. What is citable as an id is exactly what already exists when the call is made.

## Emits

One `narrative_registry`. At top level: `logline` (the piece in one line), `time_span` (how long it covers, across every thread) and `genre` (the register of **this telling**). Then three families.

### `nar_` — threads

| Field | Contents |
|---|---|
| `nar_id` | `nar_the_ledger` |
| `title` | the thread in its own terms |
| `spine` | free prose — what this thread is, from where it starts to where it lands |
| `events[]` | **coordinate ranges**, in order — not `chr_` ids |
| `dialogue[]` | `dlg_` ids the thread turns on — upstream from wave 2.5, so cited as ids |
| `principals[]` | `cast_` ids the thread runs through |
| `themes[]` | theme **names**, resolved to `thm_` at 3.5 |
| `resolution` | resolved · unresolved · abandoned · displaced |

### `ke_` — key events

| Field | Contents |
|---|---|
| `ke_id` | `ke_ledger_refused` |
| `extent` | coordinate range |
| `dialogue[]` | `dlg_` ids delivered in it — a key event can name the lines that carry it |
| `weight` | how much the piece rests on it |
| `narratives[]` | `nar_` ids it serves |
| `why` | free prose — one or two lines |

These are **the moments the piece cannot lose.** Everything downstream that has to cut, compress or choose — [[scene_agent]], [[cuts_agent]], [[page_agent]] — is choosing against this list.

### `cfl_` — conflicts

| Field | Contents |
|---|---|
| `cfl_id` | `cfl_debt_called_in` |
| `name` | the opposition in its own terms |
| `between` | the sides — `cast_` / `crd_` ids, or a named force where a side is not a person |
| `kind` | interpersonal · internal · institutional · environmental · circumstantial |
| `over` | what is contested — usually a `prop_` or a `loc_` |
| `stakes` | free prose, **per side** |
| `escalations[]` | where the pressure rises, in order — coordinate ranges, or `dlg_` ids where the escalation is something said |
| `resolution` | how it ends, or that it does not |

## Canon

Three named namespaces, all minted here, in one pass, by one attention.

| Prefix | Form | Example |
|---|---|---|
| `nar_` | named | `nar_the_ledger` |
| `ke_` | named | `ke_ledger_refused` |
| `cfl_` | named | `cfl_debt_called_in` |

Tags: `wave/3` `kind/compose` `authored_by/narrative_agent` `locked/`.

The rule that bites here is that **the three families must not collide with each other.** A thread and the conflict inside it are different objects and get distinct slugs — `nar_the_ledger` alongside `cfl_debt_called_in`, not one slug worn twice under two prefixes. Three families from one call is exactly the condition under which a slug gets reused and nobody notices until something downstream points at the wrong one.

Full grammar: [[Canon and Naming v1.5]].

## Prompt engineering

### A thread is defined by what it would lose

The characteristic failure is producing one thread per character, or one per location, because those groupings are easy and always available. They are not threads; they are indexes.

> **Test:** remove this thread's events. What stops making sense?

If nothing does, it was a grouping. If the ending stops landing, it is a thread.

### Events belong to more than one thread, and that is the point

A range appearing in three threads is not a mistake — it is a **convergence**, and convergences are where a piece's structure actually lives. An agent tidying each event into exactly one thread has flattened the story into a schedule.

Directive: *assign an event to every thread it genuinely serves. Where one moment carries three threads at once, say so — that moment is doing the most work in the piece, and it is almost certainly a `ke_`.*

### Threads are not acts, and they don't all finish

Act shape belongs to [[Scope]] and arrives at wave 4. A thread is the same thread whether the source becomes a feature, a comic or a trailer; only its *treatment* changes. Nothing here anticipates the cut.

`resolution` reflects that. Offering only resolved/unresolved makes the agent round everything to one of them; `abandoned` (the source drops it) and `displaced` (it resolves inside a different thread) are both common and both structurally different from an open ending.

### Stakes are per side, or they are not stakes

The characteristic conflict failure is a single stakes sentence written from the protagonist's view — *"she could lose the harbour."* An opposition where only one party has something to lose is not a conflict, it is an **obstacle**. Asking for both sides forces the agent to work out what the other party actually wants, which is where most thin antagonists get exposed.

Directive: *state what each side loses. If you cannot say what the other side is risking, you have not found a conflict — you have found someone's problem.*

### `over` should usually be a concrete id, and not every conflict has a villain

Conflicts are legible when they attach to a thing — the ledger, the wall, the crossing, the debt — all declared with full descriptions by wave 2, so a conflict pointing at `prop_ledger` gives frames a physical object to compose the pressure around. An abstract `over` (*trust*, *the future of the harbour*) is sometimes correct, but if every conflict in a piece is abstract the agent is describing themes rather than reading conflict.

`kind` exists so the agent stops looking for an opponent. Internal conflict has one person on both sides. Environmental and circumstantial conflict have no second party at all — the storm, the tide, the nine days it takes to get anywhere. Institutional conflict has a structure rather than a face, and is the one most often mangled into a person who happens to work for it.

### `escalations[]` is where pacing comes from — and the antagonist failure

An ordered list of the points where pressure rises is the raw material for [[Pacing]] and for [[viewer_agent]]'s tension. A conflict recorded only as a beginning and an end gives segmentation nothing to shape a rhythm from.

**Many conflicts escalate entirely in dialogue** — the accusation, the refusal, the thing said that cannot be unsaid. Since [[dialogue_agent]] runs upstream at 2.5, those steps take `dlg_` ids: an escalation that *is* a line names the line rather than the rows around it. Ranges stay right for escalations that are not spoken — the door that gets locked, the ship that does not arrive.

It is also the check on the characteristic conflict failure: given a story with pressure, this agent will produce an opponent who wants the opposite of what the protagonist wants, because that is what conflict looks like in the abstract. Many sources do not contain one.

Directive: *find every point where this got worse, in order. A conflict that escalates once and resolves is a different shape from one that escalates six times. And if you cannot list the ranges where an opposition made things worse, it is not in the story.*

### The failure: re-telling instead of structuring

The larger one. Handed the whole source and asked for the story, this agent will write a beautiful synopsis and call it a structure. The output is a **skeleton with citations** — threads, weights, escalations, all pointing at coordinates and ids. **Prose should be the shortest part of the file.**

Directive: *every claim points at a coordinate range, a `dlg_`, a `cast_`, a `loc_`, a `prop_` or a theme name. A sentence pointing at nothing is decoration.*

### Genre is the register of *this telling*

Carried unchanged from v1, and distinct from two neighbours it is routinely confused with. The **world's era** is what is true of the place; `aes_` is the **look** the piece is made in; `genre` is what kind of story is being told with them. The same world can be shot as a thriller or as a romance, and the three resolve as separate layers at frame time.

## Must not

- ❌ index every event — [[chrono_agent]] runs beside it and owns the complete list
- ❌ cite `chr_` or `thm_` ids — they do not exist yet; cite ranges and names
- ❌ describe how a person changes — [[arc_agent]] at 3.5
- ❌ track what the audience knows and when — [[viewer_agent]] at 3.5
- ❌ declare entities, or author dialogue
- ❌ set act structure or scene boundaries — [[Scope]] owns act shape, at wave 4

## Open

- **Is this now too broad?** Three families and a top level is the widest brief in wave 3, and the honest worry is that pressure gets less attention than it did as its own note. The counter-argument is why it was merged: a thread and its central conflict are very often **the same object**, and one antagonistic force running through three threads is better recorded once and pointed at three times than written out three times in three thread entries. Re-splitting is cheap and revisitable — **after a real run**, on evidence, not before.
- **Weight scale.** What is `weight` grounded in, with no `chr_` denominator available at call time? Possibly nothing more than a small ordered set.
- **Range granularity.** How precisely must `events[]` range for 3.5 to resolve to `chr_` ids cleanly? Too loose and one range swallows four bullets. A piece with three timelines may also not have one logline — per-thread plus a whole?

## Related

[[Pipeline v1.5]] · [[Context Assembly v1.5]] · [[chrono_agent]] · [[thematic_agent]] · [[assistant_agent]] · [[arc_agent]] · [[viewer_agent]] · [[scene_agent]] · [[cuts_agent]] · [[Scope]] · [[Pacing]]
