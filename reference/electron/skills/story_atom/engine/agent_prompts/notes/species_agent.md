---
aliases: [species agent, species_agent, kinds of being, genotype lens]
tags: [type/agent, project/story-atom, plan/v1.5, wave/1]
created: 2026-08-08
updated: 2026-08-13
wave: 1
kind: declare
namespace: spc_
model: grok-4.3
---
# species_agent

> **The prompt itself:** [[prompts/species_agent|what this lens is actually sent]] — the role prompt verbatim, its scope overlays, its worked example, and which registries reach it in which segment. This note says why; that one says what.

Wave 1. Grouped — parallel with the other ground lenses. Declares what kinds of being exist here, and what their bodies are. 🦴

> [!abstract] Why species is its own lens
> Species sat in `the retired v1 world phase` (retired) as a bare `species[]` list, which was fine while nothing consumed it. Now [[cast_agent]] hands every person a `genotype`, [[states_agent]] cannot say what a garment sits on without knowing what body it sits on, and [[frame_agent]] cannot draw one at all. A list of names does not answer any of those. A body does.

## Role

Answers **what kinds of being exist in this world, and what is true of their bodies**. Form, scale, capability, limit, senses, and the life stages a member of that kind passes through. One entry per kind, human included.

`general`, `male` and `female` are the **first** descriptions of a body the pipeline permits: this one, of the kind — split so a plate can take the shared body plus the one sex it needs. [[cast_agent]] then writes the person. [[states_agent]] at wave 3.5 writes what is *on* that body and what a moment did to its surface, and writes no body at all — so a gap left here is not filled later by a lens with a better view of it. It is filled by a frame, from memory.

## Reads

| # | Item |
|---|---|
| 1 | generic system framing |
| 2 | the normalized source, whole |
| 7 | **role prompt** — bodies as ground, life stages, what a kind cannot do |
| 8 | output mandate |
| 10 | the ask — one line |

**What it actually needs** is the source and nothing else — the same load-bearing subset as every wave-1 lens. A kind of being is legible without a single id: it is a pattern of bodies in the prose, not a property of anyone in particular. It is ground for the same reason [[cultures_agent]] and [[aesthetic_agent]] are ground — **a person is described *as* a kind of being before anything else is true of them**, exactly as they are described inside an idiom and a look. See [[Declare before you draw]].

**Images are source material.** Any image supplied with the project is part of the payload at waves 1 and 2, and this lens reads it **natively** rather than through a description of it. What it takes from a picture is the **body** — scale, proportion, limbs, covering, how a typical adult is built — which is the one thing an image states unambiguously and prose almost never does; an image showing a non-human body is evidence here before it is evidence for anyone's wardrobe, which belongs to [[cultures_agent]] and [[states_agent]]. Nothing downstream of wave 2 sees pixels — from wave 2.5 on, an image has become nodes.

## Emits

One `species_registry`.

| Field | Contents |
|---|---|
| `spc_id` | `spc_human`, `spc_reef_folk` |
| `name` | in the source's own terms — never a taxonomy this agent invented |
| `aliases[]` | every referring expression the source uses for the kind |
| `general` | **the shared body.** Scale, proportion, limbs, covering, colouring range — what every adult of this kind shares. No sexed traits |
| `male` | male-specific body the source shows. Empty if the source shows one body |
| `female` | female-specific body the source shows. Empty if the source shows one body |
| `lifespan` | how long one lasts, where the source establishes it |
| `life_stages[]` | see below |
| `capabilities` | what this body can do that a human's cannot |
| `limits` | what it cannot do |
| `sensory` | how it perceives, and specifically where that differs from a human's |
| `reproduction_and_kinship` | **only** where the source establishes it *and* it bears on how members stand to each other |
| `evidence[]` | coordinate ranges the reading rests on |
| `kind` | `stated` · `implied` |

### `life_stages[]` — the load-bearing link

| Field | Contents |
|---|---|
| `stage` | the name the source uses — *child*, *unfledged*, *elder*, *second growth* |
| `marks` | what visibly distinguishes it — size, covering, colour, bearing |
| `boundary` | what ends it, where the source says |

[[cast_agent]] mints `age_` ids, and an `age_` is a stage **of a species**. A kind with four life stages and a kind with two produce different cast registries, because the ages a person can be declared at are the stages their body passes through. Without this field an `age_` is an unanchored guess at how people grow here.

### `limits` is why this file matters

What a body **cannot** do constrains every downstream lens harder than what it can. A kind that cannot go more than an hour from water makes every scene inland structural rather than incidental; a kind that does not sleep deletes a whole class of beat. Same reasoning as `restraint` in [[aesthetic_agent]] and `reticence` in `narration_agent` (both v1 fields; the second is retired with its agent) — the negative field is the one that gives later agents something to push against, and it is the one an agent will skip if the prompt does not demand it.

## Canon

One named namespace, one entry per kind of being.

| | |
|---|---|
| Prefix · form | `spc_` · named |
| Good | `spc_human` · `spc_reef_folk` — the source's own term for the kind |
| Bad | `spc_reef_folk_juvenile` — a life stage is not a kind of being |
| Tags | `wave/1` `kind/declare` `attested/stated·implied` `authored_by/species_agent` `locked/` |

The rule that bites here is the **namespace boundary**. `life_stages[]` names the stages a body passes through; it does not mint ids for them. [[cast_agent]] reads those stages back and mints `age_ren_adult` under the person. This lens mints in `spc_` and nowhere else.

Full grammar: [[Canon and Naming v1.5]].

## Prompt engineering

### A single-species source still declares one

`spc_human` with a filled `general` is not a wasted node. It is what stops frames drifting, and it is where the source's **own physical norms** get stated. A world of sailors is built differently from a world of scribes — weathered, heavy-shouldered, scarred at the hands — and if nobody writes that down, wave 6 draws the model's default person forty times.

Directive: *every source declares at least one species. If everyone in it is human, describe what human means here.*

### The failure: the bestiary

Given one mention of a non-human, this agent produces a full speculative-biology entry — ecology, diet, migration, mating rituals, a lifespan in years the source never gave. It is internally consistent, it is a pleasure to read, and none of it is in the story. It is the same shape as the genre-import failure in `the retired v1 world phase` (retired): coherent, confident, and not this story's world.

Directive: *declare the kinds of being the story shows and the facts it establishes about their bodies. A gap is a gap — do not complete the pattern.*

A kind mentioned once, with no body described, is a legitimate entry with `general` nearly empty and `kind: implied`. That is a better output than a filled one.

### The second failure: encoding culture as biology

*"They are a proud and warlike people"* is [[cultures_agent]]'s and it is not a property of a body. So is *they bury their dead at sea*, *they do not speak first*, *their weavers are honoured*. The pull is strong because fantasy convention writes species and culture as one thing, and because a body plus a temperament reads as a fuller entry than a body alone.

| Belongs here | Belongs to [[cultures_agent]] |
|---|---|
| four arms | what they do with them |
| sees in the dark | works at night |
| lives two hundred years | reveres its elders |
| a crest that flushes colour | when it is polite to hide it |

Directive: *species is anatomy, capability and life stage. Everything about how they live belongs elsewhere.*

### Evidence, not extent

A species is nowhere in particular. Its coordinates are what the reading rests **on** — the two lines that established the wings, the moment nobody was surprised by the height. See [[Context Assembly v1.5#7 · Coordinates]].

## Must not

- ❌ individuals, and any particular person's body — [[cast_agent]]
- ❌ customs, dress, temperament, ways of living — [[cultures_agent]]
- ❌ where a kind came from, what it once was, who made it — [[lore_agent]]
- ❌ what one is wearing, and what a moment did to their surface — wetness, injury, exhaustion, mud to the knee — [[states_agent]], which owns that and owns **nothing** of the body `general` / `male` / `female` describe
- ❌ era, technology, physical law — `the retired v1 world phase` (retired), which keeps `species[]` only as a pointer at this registry
- ❌ assign a `spc_` to anyone — [[cast_agent]] writes `genotype`

## Recovered from v1

One rule v1 stated, dropped in the v1.5 demolition, and reapplied to the role prompt. Full record in `docs/v1_rules_recovered.md`.

### Three fields, one kind — never one paragraph that names both sexes

From `world_prompt.md` ## Species, commit `47d55b9`: *for every species present, give as much identifying information as the fields allow, including male vs female differences … aim for minimum coverage of both counterparts where sexual dimorphism or gendered appearance exists.*

The one-paragraph slots (`baseline_form` + `variation`) put both sexes — and often a census of classes — into every plate. The live Orchids failure was a commander age plate that received "courtesans like Mei". The split is the fix: `general` is shared anatomy; `male` and `female` hold only what differs; Morpheus reads `general` plus the field that matches `cast_.gender`. Do not emit `baseline_form` or `variation`.

Kept inside the anti-bestiary constraint — *a gap is a gap, do not complete the pattern* — so it cannot license invented biology.

## Open

- **Hybrids and mixed heritage.** A `cast_` pointing at two `spc_` ids, or a declared hybrid species with its own entry? Lean: **two ids on the cast entry** where the source treats it as parentage, a declared `spc_` only where the source treats the mixture as a kind in its own right.
- **Does a species carry a default `cul_`?** Lean **no** — it conflates body with idiom and it is exactly the failure named above. Members of one kind living two ways is common and the registry must be able to say so. Membership stays an edge, drawn by [[relation_agent]].
- **Non-persons.** Animals, mounts, the thing in the water. A `spc_` with no `cast_` pointing at it, or [[prop_agent]]'s? Lean `spc_` where the source gives it a body worth drawing.
- **Where reference images land.** Settled as of the `## Reads` note above — a body in a picture is read here, natively, before it is anyone's wardrobe. What remains open is a picture of a body this lens has no other evidence for: a `spc_` declared from an image alone, with no sentence anywhere behind it.

## Related

[[Pipeline v1.5]] · [[Context Assembly v1.5]] · [[cast_agent]] · [[cultures_agent]] · `the retired v1 world phase` (retired) · [[states_agent]] · [[lore_agent]] · [[Declare before you draw]]
