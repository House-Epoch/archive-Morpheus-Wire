---
aliases: [visuals agent, visuals_agent, palette, visual spec, look spec]
tags: [type/agent, project/story-atom, plan/v1.5, wave/1]
created: 2026-08-08
updated: 2026-08-09
wave: 1
kind: interpret
namespace: vis_
model: grok-4.3
---
# visuals_agent

> **The prompt itself:** [[prompts/visuals_agent|what this lens is actually sent]] — the role prompt verbatim, its scope overlays, its worked example, and which registries reach it in which segment. This note says why; that one says what.

Wave 1. Grouped — parallel with [[aesthetic_agent]]. Writes the executable half of the look. 🎨

> [!abstract] Aesthetic names, visuals specifies
> *"A working coast in fog and salt, and nothing in use younger than the people using it"* is a register. It is not something a frame agent can act on. This agent turns the same reading of the same source into a spec: named colour roles, contrast behaviour, how light arrives, what surfaces do, what the piece keeps returning to. Everything downstream that draws anything reads this file.

> [!danger] The spec never says how the picture is made
> Waves 1–2.5 are the shared spine — one `vis_` serves the comic, the feature and the trailer, and nothing downstream re-reads the source to correct it. A spec that has decided how the image is *manufactured* is therefore wrong for every cut but one, permanently. This lens is the likeliest offender in the whole system, because a spec is supposed to be concrete and the most concrete words available are manufacture words: grain, stock, linework, flats, focal length, rim light, brushwork, held cel, the grade. They are concrete about the wrong object. The test is *could this sentence be true of the same world both drawn and photographed*. See [[aesthetic_agent]], which carries the same prohibition and the same table.
>
> **The failure that shipped.** Live output, run `interknotted-ep1`: `vis_main` put *"visible film grain on every surface"* in `texture`, beside an `aes_main` that opened *"a painterly animated world … rendered with hand-crafted warmth"* and a `restraint` refusing *"shallow focus"*. Three manufactures asserted in one wave, all inherited by the comic cut of the same source. The `texture` field's own description invited it — it used to read *"grain, surface, edge quality"* — and so did the worked example, which taught *"Grain is visible and constant."* Both are rewritten.

## Role

Answers **what does this piece look like, stated concretely enough to render**. Palette schema, contrast behaviour, texture, light behaviour, depth, and the one image the piece keeps making. Not the register itself, the era, or the qualities that name the kind of telling — those are [[aesthetic_agent]]'s.

**Nobody names another person's work.** The old prompt said the reference points were [[aesthetic_agent]]'s, which was true when that lens had a `references[]` field. It does not: the field is now `qualities[]`, and a named film, studio, director, illustrator, painter, photographer, game or book is a sentence this system does not contain at all. Leaving one out is not a boundary this lens is respecting on another's behalf.

## Reads

| # | Item |
|---|---|
| 1 | generic system framing |
| 2 | the normalized source, whole |
| 7 | **role prompt** — palette roles, executability, the pretty-adjective failure |
| 8 | output mandate |
| 10 | the ask — one line |

**What it actually needs** is the source's own imagery — not its plot. The colours the source actually names, the light it actually describes, what it says about surfaces. If the harbour is described three times and green water appears in all three, that is a palette role with evidence. If green never appears and the piece is a maritime thriller, a green palette is genre memory, not a reading.

**Images are source material.** Any image supplied with the project is part of the payload at waves 1 and 2, and this agent reads it **natively** rather than through a paraphrase. It is the strongest evidence a palette role will ever get — the colour is *there*, in a way three adjectives about harbour water are not — and contrast behaviour, edge quality and how far the layers sit apart are legible off a picture and almost never stated in prose. Read it for its **colour and its light**, which this lens shares with [[aesthetic_agent]], and not for its contents: the person is [[cast_agent]]'s, the street [[location_agent]]'s, the garment [[cultures_agent]]'s, the object [[prop_agent]]'s. Nothing downstream of wave 2 sees pixels — from wave 2.5 on, an image has become nodes.

Read a picture for the world it shows, never for how the picture was made. A supplied image was drawn, painted, photographed or generated, and that is a fact about the image rather than about this piece; reading its manufacture back out as the spec is how a medium gets asserted at wave 1 by a lens nobody asked the question.

> [!warning] It cannot read `aes_`
> Wave 1 is grouped and fully parallel, so this agent runs blind to [[aesthetic_agent]]'s output. It derives its own spec from the same source. That is a real tension and it is discussed below.

## Emits

One `visual` file. One per piece.

| Field | Contents |
|---|---|
| `vis_id` | `vis_main` |
| `palette` | named colour **roles** — see below |
| `palette_logic` | why this scheme, what it means, and **when it breaks** |
| `contrast` | how far the piece pushes light to dark, and where in the piece it pushes hardest |
| `light_behaviour` | sources, quality, direction tendencies, what shadows do |
| `texture` | what surfaces are made of, what condition they are in, and how the edge between two of them behaves — never how the image itself was manufactured |
| `depth` | how the layers separate and what sits in front of what; what stays readable behind a person |
| `signature_image` | the one composition the piece keeps returning to |
| `evidence[]` | coordinate ranges the reading rests on |
| `kind` | `stated` · `implied` |

`texture` and `depth` are the two rows that changed, and they changed because their old wording was the proximate cause of the shipped failure. *"Grain, surface, edge quality"* names one photographic artefact first and two neutral qualities after it; *"how focus and layering work"* cannot be answered without a lens. There is no field for how the spec survives one medium and none is to be added — the same decision [[aesthetic_agent]] made about `medium_affordances`, for the same reason.

### palette

| Role | Contents |
|---|---|
| `ground` | the base the piece sits on — walls, water, weather, the colour of most of the frame |
| `flesh` | how skin reads against the ground |
| `accent` | the colour that means something when it appears |
| `void` | what the darks are made of — neutral black, blue, warm brown, ink |
| `signal` | the colour reserved for danger, arrival or a turn |

Each role carries a **described value** — *"a cold green-grey, like harbour water under cloud"* — and **where it appears**. Roles may be omitted where the source gives nothing; roles are never invented to complete the set.

## Canon

One named namespace, one node per piece.

| | |
|---|---|
| Prefix · form | `vis_` · named |
| Good | `vis_main`; `vis_harbour_winter` where a piece carries more than one spec |
| Bad | `vis_palette` — the id names the spec, not the field it happens to lead with |
| Tags | `wave/1` `kind/interpret` `attested/stated·implied` `authored_by/visuals_agent` `locked/` |

The rule that bites here is that **the slug is derived from the name once, then frozen**. Revise the palette and the id does not follow it; a rename re-slugs through `cid_history[]`, so every frame already written against the old handle still rehydrates.

Full grammar: [[Canon and Naming v1.5]].

## Prompt engineering

### Roles, not values

A hex code is the wrong artefact. This spec is read by an illustration model, a photographic model and possibly a page designer, and none of them will honour a number the same way. A **role** survives being rendered by any of them, and it is what lets a frame at wave 6 say *"the accent appears, on the ledger, and nowhere else in the frame"* without hardcoding a colour that engine cannot hit.

It also survives the piece being re-run in a different medium. The role is the decision; the value is a rendering of it.

Directive: *name the job the colour does before you name the colour. A role with a described value is a spec; a value with no role is a swatch.*

### `palette_logic` must state where the scheme breaks

A palette with no exception is decoration. A palette with a stated exception is dramaturgy. The field has to say both what the scheme means and the one place it is deliberately violated: the accent has been a single thread on Sett's cuff for the whole piece, and in the scene at the harbour it floods everything.

That exception is worth more than the rest of the field combined, because it is the one instruction a frame agent cannot infer. Given a stable palette, forty frames will render it stably — which is right thirty-nine times and wrong once, at exactly the moment that mattered.

Directive: *state the scene or condition where the palette is broken, and what breaks it. If nothing breaks it, say so explicitly — a stated absence is a decision, an omitted one is an oversight.*

### It is written to be read by deepseek-v4

[[frame_agent]] at wave 6 is the primary consumer, it writes more nodes than anything else in the pipeline — one to three per event, everywhere an event exists — and it runs on **deepseek-v4** — see [[Context Assembly v1.5]]. That is a genuine constraint on the prose, not a caveat, and it is the sharpest one this file works under. Every entry has to be unambiguous to a model that will not ask a follow-up question and will resolve ambiguity toward whatever is most common in its training data.

The tier is what makes it bite. Wave 6 is on the cheap model *because* everything above it has already been decided — the entities, the geometry, the palette, the motion with its phases, the wardrobe, the dialogue ids. A frame composes inside a fully specified frame, which is the shape a cheaper model handles well. It is only that shape if the specification is actually one. This lens runs at wave 1 on grok 4.3 and writes with a wave-1 model's fluency; it is read four hundred times over by calls on a cheaper tier, each holding a single event and nobody to check with.

That asymmetry is the whole risk. An ambiguity here is not a question that comes back. It is a gap filled from priors — filled the same way every time, because the priors do not vary between calls. The failure is not one bad frame. It is four hundred frames agreeing on a house style nobody chose, which is the hardest kind of wrong to see, because it looks like consistency.

So: short declarative sentences, one instruction each, physical nouns, no metaphor carrying load. *"Light comes from one source, usually low and to one side; shadows are long and hard-edged"* survives the trip. *"Light that remembers"* does not.

Directive: *leave nothing for the reader to resolve. A cheap model does not ask which reading you meant; it picks one, and it picks the same one four hundred times.*

### The failure that shipped: specifying how it is made

It arrives dressed as rigour. Asked for something concrete in `texture` and `depth`, the model reaches for the most concrete vocabulary it has, which is the vocabulary of manufacture — and writes *"grain is visible and constant"* and *"focus holds all three layers"*, declaring a camera and a lens for a piece that may be drawn. Neither sentence is imprecise; both are precise about the wrong object. This lens specifies **the world in the picture**, never the picture.

Directive: *read `texture`, `depth` and `light_behaviour` back and strike every word that would be false if this were drawn, and every word that would be false if this were photographed. What is left is the spec.* And the corollary for `restraint`-shaped prose anywhere in the file: *state a refusal as a quality the look will not have, never a technique it will not use — refuses shallow focus has decided there is a lens; refuses to lose the background forbids the same thing and survives being drawn.*

### The failure: the beautiful unusable spec

Given a literary source, this agent writes literary output — *"melancholy blues, the colour of forgetting"*, *"a light that withholds"*. It reads well, it flatters the source, and no frame agent can act on a single word of it. The output looks like the best file in wave 1 and is the least useful.

Directive: *every entry must be actionable by someone who has not read the source. If a sentence cannot be followed without interpretation, rewrite it until it can.*

### The other failure: palette from genre memory

The inverse fault, and it is the one v1 punished. A source with fog and a dock produces teal-and-orange, because that is what the model has seen. A period piece produces sepia. The palette has to be read out of **the source's own imagery** — the colours it names, the materials it describes, the light it puts in rooms — with coordinates attached.

Directive: *every palette role cites evidence. A role you cannot point at is a role you imported.*

### Evidence, not extent

Interpretive lens. Its coordinates are what the reading rests on, never a claim that the source stated a palette. [[Context Assembly v1.5]] holds the distinction.

## Parallel with aesthetic, or 1a then 1b?

The honest statement of the tension, since this is the one structural question the note cannot settle on its own.

| Parallel (current) | Sequenced 1a → 1b |
|---|---|
| Wave 1's prefix stays byte-identical for all four lenses; one cache write, three cheap reads | The spec is derived from a *named* register rather than re-derived from prose |
| Two independent readings that agree are stronger evidence than one inherited reading | No possibility of the two files describing different pieces |
| Disagreement is visible rather than absorbed | Costs one extra prefix segment and serialises the cheapest wave in the system |

**Lean: keep them parallel.** The two are joined downstream anyway — [[frame_agent]] reads `vis_`, [[atmosphere_agent]] reads both, [[location_agent]] reads both from wave 2 onward — so the register and the spec meet in the hands of the agents that use them, which is where a mismatch is actually legible. Wave 3 runs eight lenses blind for the same reason.

The counter-argument is real and this is **open**: unlike wave 3's lenses, these two describe *the same object*, so their independence buys less than it does elsewhere. If runs show the spec and the register pulling apart, 1a → 1b is a one-segment fix.

## Must not

- ❌ name or imply a medium, in any field — the spec says what the world in the picture is like, never how the picture is manufactured
- ❌ add a field for how the spec survives one medium — it is written once and serves every cut
- ❌ name or gesture at another person's work — no film, series, studio, director, illustrator, painter, photographer, game, franchise, book or named movement standing in for a description. Not [[aesthetic_agent]]'s either; nobody in this system writes one
- ❌ name genre, era or period — [[aesthetic_agent]]
- ❌ vary anything per scene — [[atmosphere_agent]] overlays weather, time and light per scene
- ❌ describe a specific place's colours — [[location_agent]], which reads this file to do it
- ❌ describe an outfit's colours — [[cast_agent]] and its `state_` entries
- ❌ compose or frame — [[frame_agent]]
- ❌ emit hex, ratios or numeric values as the primary form — describe the role, and let the render layer resolve it

## Open

- **1a / 1b sequencing** — the table above. The sharpest open question in wave 1.
- **Is the role vocabulary fixed?** `ground` / `flesh` / `accent` / `void` / `signal` is a proposed set. A fixed vocabulary lets [[frame_agent]] be prompted once and reused; a free one fits each piece better. Leaning fixed, with roles omitted rather than renamed.
- **Per-location palette overrides.** The harbour and the counting-house are not the same colour. Does that live in `vis_` as a variation, or in each `loc_` wrap? Leaning: the wrap, since [[location_agent]] reads `vis_` and can vary from it knowingly.
- **`signature_image` under a comic scope.** One recurring composition is a strong instruction for stills and a strange one for a page of six panels. Possibly a per-scope form — see [[Comic Page Layout]].

## Related

[[Pipeline v1.5]] · [[Context Assembly v1.5]] · [[aesthetic_agent]] · [[atmosphere_agent]] · [[frame_agent]] · [[location_agent]] · [[Atmosphere]] · [[Frame Geometry]] · [[Declare before you draw]] · [[Scope]]
