---
aliases: [thematic agent, thematic_agent, theme lens, showcases]
tags: [type/agent, project/story-atom, plan/v1.5, wave/2.7]
created: 2026-08-08
updated: 2026-08-08
wave: 2.7
kind: interpret
namespace: nar_, ke_, cfl_, thm_
model: grok-4.3
---
# thematic_agent

> [!important] Merged with `narrative_agent`, and moved before the index
> `narrative_agent` owned `nar_` / `ke_` / `cfl_` and this lens owned `thm_`, and the two ran as **blind siblings at wave 3** over the same moments — two halves of one question, with no mechanism to reconcile them when they diverged. What a moment argues depends on which thread it sits in and what is contested there, so the second half cannot be answered honestly without the first in hand.
>
> One agent owns all four now. **Four namespaces, not one:** a thread, a turn, a pressure and an argument are four different graph facts, and merging the lenses is not a reason to merge what they say. `scene_agent` wants `nar_` and `ke_`; `dlgx_agent` wants `cfl_`; `viewer_agent` wants `nar_`. Flattening them would make every one of those reads a filter over an undifferentiated bag.
>
> **The merge deletes a real wart.** A thread used to cite its themes *by name*, as strings, resolved to `thm_` ids at wave 3.5 — a join key that existed only because the lens writing threads could not see the lens writing themes. One call means a thread cites `thm_` ids directly and a showcase cites `nar_` ids directly. Nothing resolves a name, nothing collides on a generic one, and a theme a thread points at exists by construction.

> [!important] It runs at 2.7 now, and `chrono_agent` reads it
> It used to run *beside* chrono at wave 3, which meant the agent deciding what an event **is** could not see which turns were indispensable. An index blind to the semantic map swallows a key turn inside an oversized event, splits one indispensable beat into fragments, loses a conflict escalation, or separates a showcase from the action that makes it mean anything — and nothing downstream can tell, because the index is the only account of what the events are.
>
> The map is **constraint and evidence**, never an index. Chrono stays the only authority on `chr_` and on event grain, and a `ke_` is a moment the piece cannot lose rather than an event.
>
> No loop, and it is the wave number rather than a promise: `chr_` is minted at 3 and this lens runs at 2.7, so there is no index in its payload to cite. It is a blind sibling of [[choreography_agent]] — physical continuity there, semantic weight here, and chrono reads both.

> **The prompt itself:** [[prompts/thematic_agent|what this lens is actually sent]] — the role prompt verbatim, its scope overlays, its worked example, and which registries reach it in which segment. This note says why; that one says what.

Wave 3. Grouped — one of six parallel lenses. Locates, names and free-proses the thematic showcases in the source. 🕯️

## Role

Answers **what this is about, and exactly where it says so**. Not themes in the abstract — themes plus the *moments that carry them*.

> [!abstract] Why "showcase" is the right unit
> A theme with no coordinates is an essay. A showcase is a moment the source uses to express something, anchored where it happens. The theme is the name; the showcases are the evidence and the material.

## Reads

| # | Item |
|---|---|
| 1 | generic system framing |
| 2 | the normalized source, whole |
| 3 | wave-1 registries — `aes_` `vis_` `cul_` `spc_`, full |
| 4 | wave-2 registries — `cast_registry`, `location_registry`, `prop_registry`, full |
| 5 | wave-2.5 — `dialogue_extract`, full |
| 7 | **role prompt** — the interchangeability test, counter-showcases, carriers, evidence vs extent |
| 8 | output mandate |
| 9 | — *(no fan-out; one call over the whole source)* |
| 10 | the ask — one line |

**What it actually needs** is the source plus `prop_` and `loc_`. **Themes ride on objects and places** — the ledger nobody opens, the wall that outlasts the war, the door left unlocked — and as of wave 2 those arrive **fully described**, not as bare names. That is the difference between a `carriers[]` list that is a set of labels and one a frame agent can compose a shot around. `cast_` supplies the people a showcase runs through. `cul_` keeps a theme stated in the story's own idiom rather than in a borrowed one. `dialogue_extract` arrives from wave 2.5, upstream and complete, so where a line *is* the carrier it can be named by id.

## Emits

One `thematic_registry`, two levels:

### Themes

| Field | Contents |
|---|---|
| `thm_id` | `thm_ledger_debt` |
| `name` | stated in **this story's** terms, not in literary-criticism terms |
| `statement` | free prose. What the story is saying, arguing, or refusing to resolve |
| `showcases[]` | the moments below |
| `evidence[]` | coordinate ranges the theme as a whole rests on |

### Showcases

| Field | Contents |
|---|---|
| `extent` | coordinate range — the moment **is** here |
| `how` | free prose — what this moment does with the theme: states it, tests it, inverts it, costs someone something |
| `carriers[]` | `cast_` / `prop_` / `loc_` / `dlg_` ids the moment runs through |

## Canon

One named namespace. The id carries the theme's name, and the name is stated in this story's terms.

| | |
|---|---|
| Prefix · form | `thm_` · named |
| Good | `thm_ledger_debt` |
| Bad | `thm_betrayal` — literary-criticism vocabulary fits any story and so names none |
| Tags | `wave/3` `kind/interpret` `authored_by/thematic_agent` `locked/` |

The rule that bites here is that **a second theme about debt is named for what makes it second, never numbered.** `thm_ledger_debt` and `thm_debt_owed_to_the_dead` stand apart on sight in a registry; `thm_debt_1` and `thm_debt_2` do not, and the showcases hanging off them stop meaning anything the moment they are read out of order.

Full grammar: [[Canon and Naming v1.5]].

## Prompt engineering

### The interchangeability test

The characteristic failure is the literary-essay theme: *loss*, *identity*, *the cost of ambition*. These are true of the source and true of ten thousand other sources, and they give downstream agents nothing to work with.

> **Test:** could this theme statement be lifted out and dropped onto a different story unchanged? Then it is not this story's theme, it is a category.

Directive: *state the theme in terms only this story could produce. Not "trust" — "what a person is owed by someone who once saved them, and whether that debt expires."*

### A theme the story argues *with itself* is stronger than one it asserts

Ask for the counter-showcase. Where does the story undercut its own theme, show the cost of it, or give the opposing view to a character we like? A theme with showcases only on one side is usually the agent's reading rather than the story's argument.

### Objects and places carry theme better than speeches do

Prompt toward `carriers[]` that are props and locations, not only dialogue. The ledger that nobody opens, the wall that outlasts the war, the door left unlocked — these are where sources actually put their meaning, and by wave 2 they are declared with full descriptions, materials, wear and condition.

This is also what makes the registry *usable*: a frame agent that knows `prop_ledger` carries `thm_ledger_debt` can compose a shot around it. A theme statement with no carriers cannot reach the rendering layers at all.

Directive: *before writing a `dlg_` into `carriers[]`, look for the object or the place the line is about. A theme that exists only in what people say about it has not been dramatised, and cannot be shot.*

The ordering above is unchanged — but the spoken carrier is now **cheaper and more exact** than it was. [[dialogue_agent]] runs upstream at wave 2.5, so a showcase genuinely carried by a spoken line writes that line's `dlg_` id straight into `carriers[]` instead of quoting it back or leaving a range for 3.5 to resolve onto a line. The point is not that speeches carry theme better; they still mostly do not. It is that when a line *is* the carrier, it can be **pointed at** rather than reproduced — same read-full/write-pointer discipline as everywhere else.

### Evidence, not extent — with one exception

Themes are read from the source, so their coordinates are **evidence**. But a **showcase** genuinely is located — that moment is there, at those rows — so showcases carry **extents**. It is the one lens that emits both, and the role prompt has to say so explicitly or the agent will pick one and apply it everywhere. See [[Context Assembly v1.5#7 · Coordinates]].

### This is the spine

Short-film scope already asks agents to *"name the centre and test every scene against it"* — a prompt requesting something with no home in the graph. `thm_` ids give it one.

A reading can now point at a theme instead of arguing with prose: a scene that serves no `thm_` is a scene somebody can name. It is a person or [[assistant_agent]] doing the naming, never a score — [[Scope Fitness Judge]] and [[Scope Adherence]] were v1's after-the-fact measures and both are deleted, because scoring a run's conformance is code judging content. CREATIVE's *"lock the core emotional arc first"* has somewhere to lock it. A thread cites its themes as `thm_` **ids**, because the same call mints both — the name-resolution step at 3.5 existed only while two blind lenses had to refer to each other, and it is gone.

The thing v1 kept asking for as prose becomes a node.

## Must not

- ❌ rank or score themes — every theme found is recorded
- ❌ resolve what the source leaves open; an unresolved theme is recorded as unresolved
- ❌ prescribe how a scene should be shot — that is frames' job reading this, not this agent's job writing it
- ❌ describe a character's change — [[arc_agent]] at 3.5
- ❌ moralise about the source

## Open

- **Does one showcase belong to several themes?** Almost certainly yes. Many-to-many, so showcases may want their own ids rather than nesting under a theme.
- **Motifs vs themes.** A recurring image with no argument attached — the rain, the colour red. Its own field, or thin themes? Leaning: a separate `motif` list, since motifs are for the rendering layers and themes are for the structural ones.
- **Theme names as a join key.** Narrative cites by name and 3.5 resolves. That works only if names are distinctive, which the interchangeability test already pushes toward — but it makes naming load-bearing in a way the note should probably say louder.

## Related

[[Pipeline v1.5]] · [[Context Assembly v1.5]] · [[choreography_agent]] · [[chrono_agent]] · [[prop_agent]] · [[location_agent]] · [[assistant_agent]] · [[viewer_agent]] · [[frame_agent]] · [[Scope Fitness Judge]] · [[Creative Freedom]]
