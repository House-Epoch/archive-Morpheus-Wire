---
aliases: [aesthetic agent, aesthetic_agent, look lens, register, genre as look]
tags: [type/agent, project/story-atom, plan/v1.5, wave/1]
created: 2026-08-08
updated: 2026-08-09
wave: 1
kind: interpret
namespace: aes_
model: grok-4.3
---
# aesthetic_agent

> **The prompt itself:** [[prompts/aesthetic_agent|what this lens is actually sent]] — the role prompt verbatim, its scope overlays, its worked example, and which registries reach it in which segment. This note says why; that one says what.

Wave 1. Grouped — one of four parallel lenses. Names the look and era the piece is told in. 🎞️

> [!abstract] Genre is half a fact about the story and half a fact about the picture
> `story.genre` says what kind of telling this is. This agent says what that kind of telling **looks like** — the qualities, the period, the register. A medieval world can be told plainly at eye level in daylight, or told as ceremony at a distance in smoke, and nothing in `world_agent` (retired), [[cultures_agent]] or [[lore_agent]] can say which, because none of them are describing the telling. They describe what is true, how people live, and what happened.

## Role

Answers **what look is this made in**. Not the mood of the story — the register: what the light does, what surfaces are made of and what state they are in, what the palette is, what scale things sit at, what character the place and its people have. The qualities a viewer would recognise within three seconds and no dialogue. It **names**; [[visuals_agent]] specifies.

> [!danger] The register never says how the picture is made, and never cites anybody else's
> Two prohibitions, added against live output, and they are the load-bearing part of this prompt now.
>
> **No medium.** Waves 1 through 2.5 are the shared spine — one `aes_` serves the comic, the feature and the trailer cut from the same source ([[Scope]], `storyatom/package/scoped.py`). A register that has decided how the thing is made is wrong for every cut except the one the model was picturing. The obvious words are easy to block; the ones that get through are the phrases that only make sense once manufacture is settled — *grain* and *stock* assume photography, *linework* and *flats* assume drawing, *shallow focus* assumes a lens, *rim light* assumes a stage. The role prompt carries the full table and one test: **could this sentence be true of the same world both drawn and photographed?**
>
> **No references.** Not a named film, studio, director, illustrator, game or franchise; not *in the style of*. A reference is a substitute for a description, it points at something the reader may not know, and it borrows somebody else's work instead of describing this one. The correction is mechanical: ask what made you reach for the name, and write that. `references[]` is gone as a field — see below.

## Reads

| # | Item |
|---|---|
| 1 | generic system framing |
| 2 | the normalized source, whole |
| 7 | **role prompt** — register, the two prohibitions, refusals, the mood-board failure |
| 8 | output mandate |
| 10 | the ask — one line |

Wave 1 has no registries to read — see [[Context Assembly v1.5]]. Nothing precedes it.

**What it actually needs** is the source, and within it the sentences that were never about plot: what light comes through the harbour window, whether a ledger is described as foxed or as new, whether the skiff is *weathered* or *battered* or *worn to the grain*. A source states its register in its adjectives and its choice of detail long before it states its genre. This agent is reading for the author's eye, not the characters' world.

**Images are source material.** Any image supplied with the project is part of the payload at waves 1 and 2, and this agent reads it **natively** rather than through somebody's description of it. What it takes from a picture is the **light and the surfaces** — where the light comes from and what it does, what things are made of, how worn or how new they are, what colours dominate — and it shares that with [[visuals_agent]]; the person in the image belongs to [[cast_agent]], the street to [[location_agent]], the garment to [[cultures_agent]], the object to [[prop_agent]]. Nothing downstream of wave 2 ever sees pixels: from wave 2.5 on an image has become nodes, so whatever register this lens failed to read out of one is not recoverable later.

The image is read for the **world it shows, never for how the image itself was made**. A supplied plate was drawn, photographed or generated somehow, and that is a fact about the plate. Reading its manufacture back out as the register is the most direct route to a medium being asserted at wave 1 by the one lens that was never asked the question.

## Emits

One small `aesthetic` file. There is exactly one per piece.

| Field | Contents |
|---|---|
| `aes_id` | `aes_main`. One per piece; the plural form exists only for a piece that deliberately changes register partway |
| `register` | **free prose, one line.** The whole look said in one breath: *"a working coast in fog and salt, everything the colour of municipal paint, and nothing in use younger than the people using it"*. No medium, no reference |
| `qualities[]` | three to five qualities that together **are** this look — each with the observable it produces |
| `period_characteristics` | what the era looks like *as a made object* — how things are joined, finished, ornamented, mended and worn; which materials this world has and what they do as they age |
| `advancements` | what this world can **do** — and therefore what it can make. Tools, light sources, transport, textiles, printing, joinery |
| `principles[]` | the rules it runs on, read for how they show. A world where iron rusts in a week builds differently from one where it does not |
| `restraint` | what this look explicitly refuses |
| `evidence[]` | coordinate ranges the reading rests on |
| `kind` | `stated` · `implied` |

Two fields left in this revision. `references[]` is gone because the project does not cite other people's work at all. `medium_affordances` is gone because it was the one field whose *name* required a medium to be settled, in a node the architecture explicitly shares across every scope — it asked a scope-independent lens for a scope-dependent answer, and live output duly wrote camera instructions into the shared spine.

### `advancements` and `principles[]` — inherited from the retired `world_agent`

Capability is a **look** before it is a fact. What a world can do decides what its objects are made of, how its rooms are lit, how far a person travels between two shots and what a garment is woven from. An aesthetic written without it produces a register that floats — sun-bleached and handheld over a world with no stated way of getting anywhere.

> [!note] The other half went to [[lore_agent]]
> `constraints[]` — what this world **cannot** do — sits with lore, because a limit shapes *structure* rather than surface. *No message travels faster than a rider* appears here as roads, sealed letters and no wires on the skyline; it appears in lore as every plan that depends on warning someone becoming a journey. One fact, two lenses, two purposes. Which is the v1.5 pattern working as intended rather than a split down the middle.

Directive: *read capability for what it puts in the frame. If an advancement changes nothing anyone could photograph, it belongs to lore, not to you.*

### `qualities[]` — what replaced `references[]`

| Field | Contents |
|---|---|
| `name` | the quality, in plain words — *light comes from living things, never from fixtures* |
| `shows_as` | the observable any picture of this world would have to contain |

The reach for a named work is a real instinct with a real reading underneath it, and the reading survives the name being thrown away. `qualities[]` is where it goes. *"A single opening as the only light source, and two thirds of every room left dark"* is the whole of what the citation was carrying, minus the citation. A quality with no `shows_as` is an adjective and produces nothing downstream.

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

The hardest line to hold, and the one that keeps four wave-1 lenses from collapsing into each other. If Ren's coat is oilcloth because that is what harbour workers wear, that belongs to [[cultures_agent]]. If every coat in the piece reads as a silhouette because the light in this world always comes from behind people, that belongs here.

Directive: *every entry must survive the question "would this still be true if somebody else told the same story?" If the answer is yes, it is world, culture or lore. Only what a different telling would change belongs to you.*

### Wave 1 means everything downstream is described inside a declared look

This is [[Declare before you draw]] at the top level of the pipeline. [[cast_agent]] and [[prop_agent]] read `aes_` before they write a word, so a character is described *in* a register rather than described neutrally and stylised afterwards. The order is the argument: a look decided late can only be laid over choices already made, and nothing laid over the top changes what detail was chosen. (The old wording here was *a look applied late is a filter* — a post-production word, in the one prompt that now forbids naming a medium.)

### Three tiers, and this is the top one

| Tier | Owner | Scope |
|---|---|---|
| **register** | this agent | piece-level, constant |
| **spec** | [[visuals_agent]] | piece-level, executable |
| **overlay** | [[atmosphere_agent]] | per scene, varying |

The look does not change when the weather does. Fog in the third scene is an [[Atmosphere]] overlay on a constant register; it is not a new aesthetic. An agent that lets the register drift scene to scene has taken atmosphere's job and left the piece with no identity at all.

### `restraint` is the load-bearing field

A look defined only by what it includes has no edges. Every picture made downstream at wave 6 is made with a strong prior toward generic prestige — everything behind the subject softened away, cold shadows, a bright edge tracing every figure — and without a stated refusal it will drift there call after call, each picture individually defensible.

So: *this look refuses to lose the background; what is behind a person is always readable.* *This look refuses saturated skies.* *This look refuses symmetry outside the two formal scenes.* Three refusals do more work downstream than twelve inclusions.

Directive: *name at least three things this look will not do. A refusal is worth more than an addition, because the additions are already in the model's hands and the refusals are not.*

A refusal is stated as a quality the look will not have, never as a technique it will not use — *refuses shallow focus* has already settled that there is a lens, and *refuses to lose the background* forbids the same thing in a form that survives being drawn.

### The failure that shipped: deciding how it is made

Live output, run `interknotted-ep1`: the register opened *"a painterly animated world … rendered with hand-crafted warmth"*, the neighbouring `vis_main` put *"visible film grain on every surface"* beside it, and `restraint` refused *"shallow focus"*. Three different manufactures asserted in one wave, none of them this lens's call, all of them inherited by every later agent and by every scope cut from the same spine.

Directive: *read your register line back and strike every word that would be false if this were drawn, and every word that would be false if this were photographed. What is left is the register.*

### The failure: the mood board with no argument

Given a source, this agent will reach for prestigious names that share nothing between them, and the aggregate is not a look, it is a taste. The opposite failure is the same fault inverted: three details about rain and a coat become an entire genre imported wholesale, which is v1's qipao failure wearing a different hat.

Both are now blocked at the source by the no-references rule. What is left of the directive is the agreement test: *three qualities that agree beat ten that impress. If two pull in opposite directions, either state which one governs, or drop both.*

### The other failure: describing the mood instead of the look

*"Melancholy, haunted, a sense of things ending."* That is the story's mood, [[thematic_agent]] half-owns it, and no picture can be made from it. The test is mechanical: could someone making the picture act on this sentence without asking a question? *"Ending"* fails. *"Late afternoon, always; the piece never sees noon"* passes.

## Must not

- ❌ name or imply a medium, in any field — the fault that reaches every cut of the piece
- ❌ name or gesture at another person's work — no film, series, studio, director, illustrator, painter, photographer, game, franchise, book, or named movement standing in for a description
- ❌ add a field for how the register survives one medium — it is written once and serves every cut
- ❌ specify palette, contrast, light behaviour or texture — [[visuals_agent]]
- ❌ vary the look per scene — [[atmosphere_agent]], as an overlay
- ❌ state what is true in the world — `world_agent` (retired)
- ❌ describe how people live, dress or eat — [[cultures_agent]]
- ❌ describe what happened before — [[lore_agent]]
- ❌ name what the piece is *about* — [[thematic_agent]]
- ❌ compose a picture or choose what one contains — [[frame_agent]], wave 6

## Open

- **One `aes_` or several?** A piece with a genuine framing device — a present that is cold, close and colourless against a remembered past that is warm, wide and over-bright — genuinely has two registers. Leaning: allow several `aes_` ids, and let [[scene_agent]] bind scenes to one, rather than pretending the change is atmosphere. The constraint added with the no-medium rule: a second register is a second set of qualities, never a second manufacture.
- **Where does medium affordance live now that `medium_affordances` is gone?** Nowhere in `aes_`, deliberately. If the answer *"a six-panel page holds this register differently from a two-hour cut"* is worth writing down, it belongs in [[Scope]] as a property of the medium, not in a node the architecture shares across all five.
- **Reference images.** Settled as of the `## Reads` note above: each wave-1 and wave-2 lens reads a supplied image natively, for its own kind only, and for the world it shows rather than for how the image was made. What is still open is the multi-image case — six plates that disagree about the register, with no statement of which one governs.
- **Does anything downstream still want a citation?** Settled: no. The `borrows` field was a defence against a name-drop and it kept the name. `qualities[]` keeps the reading and throws the name away, which is what the defence was reaching for.
- **Enforcement.** Both prohibitions are prompt-level only. A cheap post-hoc check over `aes_` and `vis_` for the banned vocabulary would catch what a prompt cannot, and there is nowhere in [[Diagnose v1.5]] it currently sits.

## Related

[[Pipeline v1.5]] · [[Context Assembly v1.5]] · [[visuals_agent]] · [[atmosphere_agent]] · `world_agent` (retired) · [[cultures_agent]] · [[Atmosphere]] · [[Declare before you draw]] · [[Scope]] · [[Creative Freedom]]
