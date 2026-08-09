---
aliases: [aesthetic agent, aesthetic_agent, look lens, register, genre as look]
tags: [type/agent, project/story-atom, plan/v1.5, wave/1]
created: 2026-08-08
updated: 2026-08-08
wave: 1
kind: interpret
namespace: aes_
model: grok-4.3
---
# aesthetic_agent

Wave 1. Grouped — one of four parallel lenses. Names the look and era the piece is told in. 🎞️

> [!abstract] Genre is half a fact about the story and half a fact about the picture
> `story.genre` says what kind of telling this is. This agent says what that kind of telling **looks like** — the references, the period, the register. A medieval world can be shot like a 1970s observational documentary, and nothing in `world_agent` (retired), [[cultures_agent]] or [[lore_agent]] can say so, because none of them are describing the telling. They describe what is true, how people live, and what happened.

## Role

Answers **what look is this made in**. Not the mood of the story — the register of the image: which works it stands beside, which period it borrows its surfaces from, what a viewer would recognise it as within three seconds and no dialogue. It **names**; [[visuals_agent]] specifies.

## Reads

| # | Item |
|---|---|
| 1 | generic system framing |
| 2 | the normalized source, whole |
| 7 | **role prompt** — register, refusals, the mood-board failure |
| 8 | output mandate |
| 10 | the ask — one line |

Wave 1 has no registries to read — see [[Context Assembly v1.5]]. Nothing precedes it.

**What it actually needs** is the source, and within it the sentences that were never about plot: what light comes through the harbour window, whether a ledger is described as foxed or as new, whether the skiff is *weathered* or *battered* or *worn to the grain*. A source states its register in its adjectives and its choice of detail long before it states its genre. This agent is reading for the author's eye, not the characters' world.

**Images are source material.** Any image supplied with the project is part of the payload at waves 1 and 2, and this agent reads it **natively** rather than through somebody's description of it. What it takes from a picture is the **grade and the grain** — the light, the stock, the ornament, the artefacts of the thing's own manufacture — and it shares that with [[visuals_agent]]; the person in the image belongs to [[cast_agent]], the street to [[location_agent]], the garment to [[cultures_agent]], the object to [[prop_agent]]. Nothing downstream of wave 2 ever sees pixels: from wave 2.5 on an image has become nodes, so whatever register this lens failed to read out of one is not recoverable later.

## Emits

One small `aesthetic` file. There is exactly one per piece.

| Field | Contents |
|---|---|
| `aes_id` | `aes_main`. One per piece; the plural form exists only for a piece that deliberately changes register partway |
| `register` | **free prose, one line.** The pitch a director says in a room: *"a coastal noir shot on expired stock, all fog and municipal green"* |
| `references[]` | comparable works, movements, periods — each with **what specifically is borrowed** |
| `period_characteristics` | what the era looks like *as a made object* — grain, lens, printing, ornament, materials, the artefacts of its own manufacture |
| `advancements` | what this world can **do** — and therefore what it can make. Tools, light sources, transport, textiles, printing, joinery |
| `principles[]` | the rules it runs on, read for how they show. A world where iron rusts in a week builds differently from one where it does not |
| `medium_affordances` | what this scope's medium does with that register — see [[Scope]] |
| `restraint` | what this look explicitly refuses |
| `evidence[]` | coordinate ranges the reading rests on |
| `kind` | `stated` · `implied` |

### `advancements` and `principles[]` — inherited from the retired `world_agent`

Capability is a **look** before it is a fact. What a world can do decides what its objects are made of, how its rooms are lit, how far a person travels between two shots and what a garment is woven from. An aesthetic written without it produces a register that floats — sun-bleached and handheld over a world with no stated way of getting anywhere.

> [!note] The other half went to [[lore_agent]]
> `constraints[]` — what this world **cannot** do — sits with lore, because a limit shapes *structure* rather than surface. *No message travels faster than a rider* appears here as roads, sealed letters and no wires on the skyline; it appears in lore as every plan that depends on warning someone becoming a journey. One fact, two lenses, two purposes. Which is the v1.5 pattern working as intended rather than a split down the middle.

Directive: *read capability for what it puts in the frame. If an advancement changes nothing anyone could photograph, it belongs to lore, not to you.*

### references[]

| Field | Contents |
|---|---|
| `name` | the work, movement or period |
| `borrows` | the single thing taken from it |

*"Dutch genre painting — **borrows**: a single window as the only light source, and the willingness to leave two thirds of the room dark."* That is usable. *"Vermeer"* alone is a name-drop and produces nothing downstream.

## Canon

One named namespace, one node per piece.

| | |
|---|---|
| Prefix · form | `aes_` · named |
| Good | `aes_main`; `aes_saltbleached_procedural` where a piece deliberately changes register partway and the two must be told apart |
| Bad | `aes_1` · `aes_2` — a counter says nothing about the look everything downstream is drawn inside |
| Tags | `wave/1` `kind/interpret` `attested/stated·implied` `authored_by/aesthetic_agent` `locked/` |

The rule that bites here is **disambiguation by meaning, never by counter**. A second register is named for what it is, because naming the register is the whole job of this lens and a number carries none of it.

Full grammar: [[Canon and Naming v1.5]].

## Prompt engineering

### The register of the telling, never a fact about the world

The hardest line to hold, and the one that keeps four wave-1 lenses from collapsing into each other. If Ren's coat is oilcloth because that is what harbour workers wear, that belongs to [[cultures_agent]]. If every coat in the piece reads as a silhouette against a bright ground because the piece is shot in high-key backlight, that belongs here.

Directive: *every entry must survive the question "would this still be true if the same story were filmed by a different director?" If the answer is yes, it is world, culture or lore. Only what a different telling would change belongs to you.*

### Wave 1 means everything downstream is described inside a declared look

This is [[Declare before you draw]] at the top level of the pipeline. [[cast_agent]] and [[prop_agent]] read `aes_` before they write a word, so a character is described *in* a register rather than described neutrally and stylised afterwards. The order is the argument: a look applied late is a filter, and a filter cannot change what detail was chosen.

### Three tiers, and this is the top one

| Tier | Owner | Scope |
|---|---|---|
| **register** | this agent | piece-level, constant |
| **spec** | [[visuals_agent]] | piece-level, executable |
| **overlay** | [[atmosphere_agent]] | per scene, varying |

The look does not change when the weather does. Fog in the third scene is an [[Atmosphere]] overlay on a constant register; it is not a new aesthetic. An agent that lets the register drift scene to scene has taken atmosphere's job and left the piece with no identity at all.

### `restraint` is the load-bearing field

A look defined only by what it includes has no edges. Every frame call downstream is made at wave 6 by deepseek-v4 with a strong prior toward generic prestige — shallow focus, teal shadows, a rim light on everything — and without a stated refusal it will drift there call after call, each frame individually defensible.

So: *this look refuses shallow focus; the background is always legible.* *This look refuses saturated skies.* *This look refuses symmetry outside the two formal scenes.* Three refusals do more work downstream than twelve inclusions.

Directive: *name at least three things this look will not do. A refusal is worth more than an addition, because the additions are already in the model's hands and the refusals are not.*

### The failure: the mood board with no argument

Given a source, this agent will produce twelve prestigious references that share nothing — a Tarkovsky, a Wong Kar-wai, a Dürer, a Polaroid — and the aggregate is not a look, it is a taste. The opposite failure is the same fault inverted: three details about rain and a coat become an entire genre imported wholesale, which is v1's qipao failure wearing a different hat.

Directive: *three references that agree beat ten that impress. If two references pull in opposite directions, either state which one governs, or drop both.*

### The other failure: describing the mood instead of the look

*"Melancholy, haunted, a sense of things ending."* That is the story's mood, [[thematic_agent]] half-owns it, and no picture can be made from it. The test is mechanical: could a photographer act on this sentence without asking a question? *"Ending"* fails. *"Late afternoon, always; the piece never sees noon"* passes.

## Must not

- ❌ specify palette, contrast, light behaviour or texture — [[visuals_agent]]
- ❌ vary the look per scene — [[atmosphere_agent]], as an overlay
- ❌ state what is true in the world — `world_agent` (retired)
- ❌ describe how people live, dress or eat — [[cultures_agent]]
- ❌ describe what happened before — [[lore_agent]]
- ❌ name what the piece is *about* — [[thematic_agent]]
- ❌ compose a frame or choose a shot — [[frame_agent]], wave 6

## Open

- **One `aes_` or several?** A piece with a framing device — the present in 16mm, the remembered harbour in plate photography — genuinely has two registers. Leaning: allow several `aes_` ids, and let [[scene_agent]] bind scenes to one, rather than pretending the change is atmosphere.
- **Does `medium_affordances` belong here or in [[Scope]]?** The register is scope-independent; how it survives a six-panel comic page is not. Leaning: keep a short field here, since the same reference borrows differently in stills than in motion.
- **Reference images.** Settled as of the `## Reads` note above: each wave-1 and wave-2 lens reads a supplied image natively, for its own kind only. What is still open is the multi-image case — six plates that disagree about the register, with no statement of which one governs.
- **Do references need to be nameable at all?** A named work is compact and cheap to transmit, but it smuggles in everything the model already believes about that work. The `borrows` field is the current defence.

## Related

[[Pipeline v1.5]] · [[Context Assembly v1.5]] · [[visuals_agent]] · [[atmosphere_agent]] · `world_agent` (retired) · [[cultures_agent]] · [[Atmosphere]] · [[Declare before you draw]] · [[Scope]] · [[Creative Freedom]]
