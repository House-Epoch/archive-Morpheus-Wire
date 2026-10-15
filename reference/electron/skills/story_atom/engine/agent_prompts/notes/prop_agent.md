---
aliases: [prop agent, prop_agent, object lens]
tags: [type/agent, project/story-atom, plan/v1.5, wave/2]
created: 2026-08-08
updated: 2026-08-12
wave: 2
kind: declare
namespace: prop_, mode_
model: grok-4.3
---
# prop_agent

> **The prompt itself:** [[prompts/prop_agent|what this lens is actually sent]] — the role prompt verbatim, its scope overlays, its worked example, and which registries reach it in which segment. This note says why; that one says what.

Wave 2. Grouped — parallel with cast and location. Declares objects **and describes them in full, in every mode they are seen in**. 🗝️

> [!abstract] What changed
> Enrichment is deleted. Modes are no longer name-stubs handed to a later phase — this agent authors each one completely.

## Role

Answers **what things are handled in this, what they look like, and what they look like once something has happened to them**.

## Reads

| # | Item |
|---|---|
| 1 | generic system framing |
| 2 | the normalized source, whole |
| 3 | wave-1 registries — `aes_` `vis_` `cul_` `spc_`, full |
| 7 | **role prompt** — modes, handling, the catalogue failure |
| 8 | output mandate |
| 9–10 | the slice and the ask |

**What it actually needs** is the source, `cul_`, `aes_` and `vis_`. An object is **made** by someone before it is ever used: its material, ornament, wear and the way it is carried are idiom before they are function, and a ledger kept in the harbour idiom is not the ledger kept in the wall-keepers' order. And it is described **inside a declared look** rather than neutrally — the same lantern is a dark shape with one bright edge under a look that lets a room go unlit, and a warm brass object with every dent legible under one that shows everything. The register names qualities and never a way of making pictures — see [[aesthetic_agent]] — so this lens takes what is stated and infers no medium behind it. Take the palette and the mark from [[visuals_agent]] rather than inventing one per object, or two hundred props drift apart from each other and from the piece.

**The look is worn, not labelled.** 2026-08-12: `appearance` names material, make, fastening, and wear — no *Ming style*, no plastic a bronze court does not own. The object never diagnoses its holder. Wave-1 text never enters a reference prompt. Once a plate exists, downstream lenses name the object and stop describing it.

**Images are source material.** Any image supplied with the project is part of the payload at waves 1 and 2, and this agent reads it **natively** rather than through a description of it. An **object** in a picture is this lens's — its material, make, wear and scale in a hand, which is exactly the register of detail prose leaves out — while the person holding it is [[cast_agent]]'s, what they are wearing is [[cultures_agent]]'s, the room is [[location_agent]]'s, and the light and the surfaces are [[aesthetic_agent]]'s and [[visuals_agent]]'s. Nothing downstream of wave 2 sees pixels — from wave 2.5 on, an image has become nodes, so an object read loosely here is an object rendered loosely forever.

## Emits

One `prop_registry`. Per object:

| Field | Contents |
|---|---|
| `prop_id` | `prop_ledger` |
| `name` / `aliases[]` | with first-use coordinates |
| `description` | the object in full — material, scale, age, make, condition, how it sits in a hand |
| `function` | what it is for |
| `operation` | how it is used, and where the source shows it being used |
| `modes[]` | `mode_` **ids** — each one a peer node, described below |
| `seen` | is the object ever present, or is it only spoken of |
| `entered` | does the story put a character inside it — `true` only where a scene happens in there |
| `first_seen` | coordinate |

### A `mode_` entry

A mode is a **peer node**, not a field on the object. It sits in `nodes[]` beside its `prop_`, and `modes[]` holds ids — the same shape [[beat_agent]] settled for `evt_` after a live run nested 291 of them and wrote none. Every id in a `modes[]` has one peer `mode_` node in the same response.

| Field | Contents |
|---|---|
| `mode_id` | `mode_lantern_broken` |
| `name` | lit · unlit · broken · sealed · bloodied |
| `appearance` | what it looks like in this mode, in full |
| `cause` | what put it in this mode |

`cause` is load-bearing, exactly as it is on an appearance state. Without it a mode is a design idea rather than a condition the story produced. See [[A count is not a quality signal]].

## Canon

Two namespaces: objects are named, and the conditions they are seen in are owned by the object.

| Prefix | Form | Example |
|---|---|---|
| `prop_` | named | `prop_ledger` |
| `mode_` | owned by a `prop_` | `mode_lantern_broken`, owned by `prop_lantern` |

Tags: `wave/2` `kind/declare` `authored_by/prop_agent` `locked/`.

The rule that bites here is **owner-scoping**. A mode is a condition of exactly one object, so `mode_broken` is not an id at all, and `mode_lantern_broken` listed under `prop_ledger` is wrong on sight. Mode names travel well — *lit*, *broken*, *sealed*, *bloodied* — which is precisely why the owner rides in the id rather than in the field beside it.

Full grammar: [[Canon and Naming v1.5]].

## Prompt engineering

### The prop / fixture line

The distinction that decides everything this agent does:

> A **prop** can move, change hands, or change state.
> A **fixture** is part of the place and stays when everyone leaves.

A door is a fixture. A key is a prop. A ship's wheel is a fixture; the chart pinned beside it is a prop. Fixtures belong to [[location_agent]] and live in its slices; a fixture declared as a prop shows up floating in a frame with nowhere to sit.

### The failure: cataloguing set dressing

Given a rich source this agent will happily emit two hundred nouns, and now each one costs a full description. The test is not "is it mentioned" but:

> **Does anybody touch it, want it, use it, lose it, or react to it?**

A cup on a table nobody drinks from is scenery — it belongs to the room's radial slice. A cup somebody refuses to drink from is a prop, and the refusal is why.

Directive: *you are not making an inventory of the world. You are declaring the objects the story does something with, and describing those completely.*

### Modes are only what the story shows

A lantern seen lit and later smashed has two modes. A lantern seen only lit has one. Do not enumerate the states an object *could* be in — a prop with nine speculative modes is nine descriptions nothing will ever render, and it drowns the two that matter.

Directive: *a mode exists because the story put the object into it. If you cannot name the cause, it is not a mode.*

### Objects that only exist in speech

Something described, promised, feared or remembered but never present. Declare and describe it — dialogue points at it and lore may explain it. `seen: false` records the distinction without discarding the node, and it is the object's version of [[location_agent]]'s `entered`: same question, asked of a thing instead of a place. Its description is what the characters believe it to be, which may be wrong, and that is worth recording as such.

An unseen object has **no modes**. A mode needs a `cause`, and a cause is something the story showed happening to the object — nobody watched this one change, so every mode written for it would be a design idea with a plausible story attached. `seen: false` and a populated `modes[]` on the same entry contradict each other.

## Must not

- ❌ fixtures and architecture — [[location_agent]]
- ❌ who owns it, who made it, who is owed it — [[relation_agent]]
- ❌ which faction's mark is on it — [[faction_agent]]
- ❌ what it means — [[thematic_agent]]
- ❌ where it came from historically — [[lore_agent]]
- ❌ which prop a person is carrying in a given appearance — [[states_agent]]'s `carried[]` points here
- ❌ speculative modes the story never shows

## Recovered from v1

Five rules v1 learned against live output, dropped in the v1.5 demolition, and reapplied to the role prompt. Full record in `docs/v1_rules_recovered.md`.

### A thing the story goes *inside* is two nodes

From `world_prompt.md` + `world_schema_directive.md`, fixed by commit `fbea5dd`. The prop/fixture line above is correct about the **object** and silent about the **space**, and that silence is how a setting goes missing — *vehicle* reads as an object and the interior never gets built. This prompt never used the word vehicle at all.

So: `entered: true` on any object the story puts a character inside. That is the record that a `loc_` interior is owed, and it is what makes a missing one visible rather than silent. This lens mints nothing in `loc_` and points at nothing there; [[location_agent]] declares the interior and carries `object_of` back. Measured twice in `fbea5dd` — forced to choose one lens, the agent chose prop both times.

### The object, never the scene around it

From `prop_agent.md`, commit `80a08b6`. `description` and a mode's `appearance` are the thing itself; neither names the hand holding it, the room it sits in, the light on it, or what the story does with it later. Self-test: **read the slot back as if the object were alone on a table under a lamp.** v1 carried four worked negatives against one positive and they are restored.

[[location_agent]] kept its half of this rule — *describe what is still there when the weather changes and everyone leaves* — so the pair v1 deliberately symmetrised had gone asymmetric. `description`'s own "how it sits in a hand" was the tension; resolved the way v1 did, by moving the pair of hands into `operation`.

### Two modes with the same appearance are one mode

From `prop_agent.md`, commit `80a08b6`. v1.5 kept the over-generation half — *if you cannot name the cause, it is not a mode* — and lost the mirror, which is the one that **survives** a causation rule: an agent told every mode needs a cause will supply a plausible cause for a mode that looks identical to the one before it, and now the object is *open* and *unlatched* with one picture between them.

v1 pairs it with the opposite error so the agent cannot fix one by committing the other: closed on the road, open on the deck, cracked after the fall is three modes with three causes. [[states_agent]] already carries both directions, so that is the wording lifted.

### Never a placeholder in a required field

From `prop_agent.md` Completeness; present in `location_prompt.md` from the first commit `613347f` and carried unchanged through nine rewrites of both. The oldest model behaviour in the file: handed a required string with thin evidence, write *unknown* / *n/a* / *none* and the output validates. A `mode_` with `appearance: "n/a"` is a node that renders as nothing.

Not a revival of `normalize.py`'s placeholder detection — that check is retired with the rest of the deterministic content checks. This is the prose only. [[location_agent]] kept a variant for its slices, so the pattern was already in v1.5 and this was the file missing it.

### The owner segment is copied, never re-derived

From `output_mandate.md` CANONICAL NAMING. See [[location_agent]] for the full account — it re-scopes to four agents. Here: `prop_ships_lantern` plus *broken* is `mode_ships_lantern_broken`, and `mode_lantern_broken` claims a `prop_lantern` nobody declared.

### Name it in the culture's own words, not the nearest lookalike

From the `Culture is an input` sections, commit `3331590`. The generic-default half survived as *read the object out of its culture*; the **lookalike substitution** half did not. Wording lifted from [[cultures_agent]], where the rule is intact.

## Open

- **Sets and multiples.** A crate of identical lanterns: one `prop_` for the kind, or ids per instance? Leaning one id for the kind, instances distinguished only where the source distinguishes them.
- **Clothing.** A coat that changes hands is a prop; a coat that is simply what someone wears is wardrobe on a `state_` and belongs to [[states_agent]]. The line is *does it move between people or change the story*.
- **Fan-out.** Unlike cast and locations, props are usually small enough for one call. Worth watching on object-dense sources.

## Related

[[Pipeline v1.5]] · [[Context Assembly v1.5]] · [[location_agent]] · [[cast_agent]] · [[cultures_agent]] · [[visuals_agent]] · [[aesthetic_agent]] · [[states_agent]] · [[Story Graph]]
