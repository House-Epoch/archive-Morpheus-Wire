---
aliases: [cultures agent, cultures_agent, culture lens, idiom lens]
tags: [type/agent, project/story-atom, plan/v1.5, wave/1]
created: 2026-08-08
updated: 2026-08-09
wave: 1
kind: interpret
namespace: cul_
model: grok-4.3
---
# cultures_agent

> **The prompt itself:** [[prompts/cultures_agent|what this lens is actually sent]] — the role prompt verbatim, its scope overlays, its worked example, and which registries reach it in which segment. This note says why; that one says what.

Wave 1. Grouped — parallel with the other ground lenses. Reads the source for how people live, and names each idiom it finds. 🧵

## Role

Answers **what ways of living are expressed here** — specifically, how a known group of people lives and shapes the place it lives in. How it makes its living, what it builds and how, what it eats and when, how it marks time, who lives with whom, what people wear ordinarily and what changes it. Then how status shows, what is owed to whom, what is taboo, how a room is arranged, how a greeting works. Free prose per culture, each named for what it expresses.

> [!important] Two things carry the weight: ways of life, and clothing norms
> The prompt's centre of gravity moved after live output came back as a values statement wrapped around a wardrobe. `definition` now carries an ordered question set — **living / building / eating / marking time / households / belief** — because those are the answers [[location_agent]] and [[states_agent]] actually need and none of them were being written.
>
> **Clothing norms are the highest-traffic thing this lens produces.** Everything else in the file is read once. The registers are read every time anybody in the culture appears in front of anybody, and with `state_` tightening to be about wardrobe and appearance rather than emotion, a state is close to a pure query against what was written here. A thin register is a thin cast, permanently. The prompt adds three things a norm must carry beyond the garment: what is ordinary, what weather changes and what it never changes, and what is never removed or never worn.
>
> **Religion is named and bounded.** It is real, it gets its own sentences, and it is not the frame the rest is described through. A `definition` that explains the food, the buildings and the clothing as expressions of a cosmology has written a theology and left every practical question downstream unanswered.

## Reads

| # | Item |
|---|---|
| 1 | generic system framing |
| 2 | the normalized source, whole |
| 7 | **role prompt** — the `definition` question set, the four register slots, clothing norms, attestation |
| 8 | output mandate |
| 10 | the ask — one line |

**What it actually needs** is the source and nothing else. A culture is legible without a single id — it is a pattern of behaviour, not a property of a person. This lens moved **ahead of** the entity lenses when enrichment was deleted: [[states_agent]] writes wardrobe, [[location_agent]] writes architecture, [[faction_agent]] writes attire, and all three need the registers to write *from*.

The cost is that this agent names idioms in the source's own words rather than pointing at `cast_` and `loc_` ids. Binding people and places to cultures happens at wave 3 as edges, which is where membership is actually legible anyway.

**Images are source material.** Any image supplied with the project is part of the payload at waves 1 and 2, and this lens reads it **natively** rather than through a description of it. What it reads is the **garment** — cut, closure, ornament, layering, how it is worn and on what occasion — which is what fills the four registers [[states_agent]] later inherits; the face above it is [[cast_agent]]'s, the room behind it [[location_agent]]'s, the light and the surfaces [[aesthetic_agent]]'s and [[visuals_agent]]'s. Nothing downstream of wave 2 sees pixels — from wave 2.5 on, an image has become nodes.

This is v1's qipao case exactly: prose that loosely said *kimono*, and a photograph showing a red crane-embroidered qipao. Reading the image natively rather than a paraphrase of it is what resolves that correctly, and every register written from the word instead of the picture is wrong in all four slots — permanently, because no later wave ever sees the photograph again.

## Culture, faction, crowd — and species

Three prefixes get confused with each other, now that all three exist. The line is drawn here and in [[faction_agent]] identically.

| Prefix | Owner | Wave | What it is |
|---|---|---|---|
| `cul_` | this agent | 1 | a **way of living**. An idiom — how people eat, defer, dress, bury |
| `fac_` | [[faction_agent]] | 3 | an **organised group** with membership and a purpose |
| `crd_` | [[cast_agent]] | 2 | a **visual mass** in one place at one time |

A faction **has** cultures; it does not replace one. The harbour idiom is a `cul_`. The Pilots' Company that keeps the harbour is a `fac_`, and it dresses in the harbour idiom's working register with a knot at the shoulder. The forty people on the quay at the turn of the tide are a `crd_`.

And `spc_` ([[species_agent]]) is a **body**, never a culture. *"A proud and warlike people"* is culture — it is what they do, not what they are made of. Four arms is species; what they do with them is here.

## Emits

One `culture_registry`. Per identifiable culture:

| Field | Contents |
|---|---|
| `cul_id` | `cul_harbour_idiom` |
| `name` | named for its expression, not for a people — *the harbor idiom*, *the wall-keepers' order* |
| `definition` | **free prose.** How this group lives and shapes the place it lives in — living, building, eating, marking time, households — then what it values, what it forbids, and what it believes |
| `registers` | the four wardrobe slots — `headware` / `top` / `bottoms` / `footware` — described per occasion (everyday, formal, working, mourning) |
| `markers[]` | the specific observable signs: a knot, a colour, a greeting, an order of serving |
| `evidence[]` | coordinate ranges the reading rests on |
| `kind` | `stated` · `implied` |

## Canon

One named namespace. A culture is named for its expression, and the id follows the name.

| | |
|---|---|
| Prefix · form | `cul_` · named |
| Good | `cul_harbour_idiom` · `cul_wall_keepers_order` |
| Bad | `cul_harbour_2` for a second idiom in the same place — it takes the name of what it is instead |
| Tags | `wave/1` `kind/interpret` `attested/stated·implied` `authored_by/cultures_agent` `locked/` |

The rule that bites here is **disambiguation by meaning, never by counter**, because two idioms sharing a harbour is the ordinary case rather than the exception. `cul_harbour_idiom` tells [[states_agent]] which register it is lifting a wardrobe from; `cul_harbour_2` tells it nothing and reads identically in the registry.

Full grammar: [[Canon and Naming v1.5]].

## Prompt engineering

### The four slots are a contract, and now three lenses read it

`headware` / `top` / `bottoms` / `footware` are deliberately the same four slots everything downstream dresses in. The shapes already match, so nothing is ever mapped at read time:

| Consumer | Wave | What it does with a register |
|---|---|---|
| [[states_agent]] | 3.5 | lifts a register straight into a `state_`'s wardrobe, citing `culture_id` and which occasion |
| [[faction_agent]] | 3 | declares its own `attire` in the same four slots, drawn through its `cultures[]` |
| [[location_agent]] | 2 | reads the idiom for craft and arrangement, not the slots themselves |

Carried unchanged from v1's [[Culture and Dress]] and [[Appearance States]]; it is the reason the channel works at all. Write the registers even where dress is barely mentioned — a register left empty is a person dressed from the model's memory of harbours three waves later.

### `definition` carries an ordered question set

The old form of this section asked the agent to "push past dress" and gave a list of seven social questions. It was right about the direction and too small: live output answered it with manners and values and never said what the group lived off, what it built with, or when it ate. `location_agent` reads this file for craft and arrangement and got nothing to build a place from.

The question set is now ordered and material-first:

| Group | Asks |
|---|---|
| **living** | what the work is that feeds this group, who does it, what is traded, what work is hidden |
| **building** | what they build with and why, how a dwelling is put together, what a settlement is arranged around, what is rebuilt versus repaired, what they do to the land |
| **eating** | the staple, the number and hours of meals, who eats first and who eats apart, what is eaten only on an occasion |
| **marking time** | what divides the year, what divides the day, which events in a life are marked |
| **households** | who lives with whom, who raises the children, who leaves and when, what happens to somebody with no household |
| **belief** | what is held sacred, feared, observed, forbidden; what is done with the dead — named plainly and then stopped |

The seven social questions survive as a shorter section on manners, obligation and taboo. Most of it is still attested in ordinary sentences that were not about culture at all, which is why this lens reads the whole source rather than the passages that look cultural.

### Religion is a strand, not a lens

Stated in the prompt as a bounded instruction rather than a warning, because the failure is a strong attractor: given one sacred detail, a model will re-describe the food, the roof and the working clothes as expressions of it. That output is coherent, reads as deep worldbuilding, and answers none of the questions [[states_agent]] and [[location_agent]] came for. And where the source shows no belief, an invented faith is inflation with a robe on.

### Evidence, not extent

This is an **interpretive** lens. Its coordinates are what it read the claim *from*, not where the claim lives. An agent that emits extents here is asserting the source said something it only implied. See [[Context Assembly v1.5#7 · Coordinates]].

### The two-sided failure

| Failure | Looks like |
|---|---|
| **Inflation** | one adjective becomes a civilisation — a single mention of a shawl produces a fully realised weaving tradition with seasonal variants |
| **Flattening** | two distinct idioms filed as "the villagers" because they share a location |

Directive against the first: *a culture is what the source shows people doing more than once, or shows one person doing in a way that implies everyone does it. You are naming a pattern that is there, not designing a people.*

Directive against the second: *difference is the signal. If two groups do the same thing differently, that is two cultures however close they live.*

### The one-culture episode

Flattening taken to its limit, and it is what live output did: a source with settlements, travellers, a service that sends people away for years and somewhere they come back from, answered with a **single** `cul_` covering all of it. It looks like a clean reading. What it means is that every person the graph later places anywhere is dressed from one register, and the differences the source showed are gone before wave 2 opens.

Directive added: *before you decide the count, list the groups the source actually shows — by where they live, by the work they do, by where they went and what they came back from — and name one thing each does differently. A group with a difference you can point at is a `cul_`; a group with none is part of the first idiom, and saying so in `definition` is a real finding.* One idiom remains a legitimate answer for a source that shows one way of living, and is not a legitimate answer for a source nobody checked.

The worked example now carries **two** cultures for this reason, told apart at the cuff and the hat.

### `markers[]` is where the species leak happens

Named against live output. The same run filled half its markers with *ears rise sharply when attention is caught*, *tails curl around friends and railings*, *a low purr signals approval* — all three already written by [[species_agent]], in the same wave, as anatomy. The field asks for observable signs and a body is the most observable thing about a person, so the pull is structural rather than careless.

Directive: *a marker is something a person puts on, does, or withholds, and could stop doing. An ear, a tail, a claw and a voice are not markers. What is braided into the tail, what the ears are pierced with, and when it is rude to purr, are.*

### Do not assign membership

Which character belongs to which culture is a **relationship** and belongs to [[relation_agent]]; which people form a body with a purpose belongs to [[faction_agent]]. Both run at wave 3, with dialogue and forms of address available as evidence — which is where membership is actually legible. This agent declares that an idiom exists and what it looks like.

### Under STRICT

Cultures must be attested. `kind: implied` entries are still recorded — never dropped — but a STRICT run can be read for how much of its world came from implication rather than statement, simply by reading the field.

## Must not

- ❌ assign cultures to people — [[relation_agent]]; to groups — [[faction_agent]]
- ❌ invent a culture to fill a gap in the setting
- ❌ describe an individual outfit in a moment — [[states_agent]]
- ❌ bodies, capability, life stages — [[species_agent]], including ears, tails, claws, fur or voice in `markers[]`
- ❌ describe a way of living as an expression of its religion — name the belief, describe the living
- ❌ historical origin of the culture — [[lore_agent]]
- ❌ what the culture *means* thematically — [[thematic_agent]]

## Recovered from v1

Three rules v1 learned against live output, dropped in the v1.5 demolition, and reapplied to the role prompt. All three survived only in [[Culture and Dress]], which no agent reads. Full record in `docs/v1_rules_recovered.md`.

### Derive dress from the world, not from a period

From `world_prompt.md`, commit `3fbe811`: *four ordered questions instead of reaching for era prose, which is the fallback this channel exists to prevent*. Climate and terrain → what they can make → what the work does to the body → what they believe and what that forbids.

v1.5 gave a reading list for **behaviour** and named the inflation and flattening failures, and offered no procedure at all for the four dress slots beyond *fill each slot per occasion*. Re-scoped: v1 read question two out of `advancements`, and this lens runs at wave 1 with no registries above it, so the prompt sends it to the **source** — [[aesthetic_agent]] is being written blind beside it.

### The registers must be tellable apart

From `world_prompt.md`, commit `3fbe811`: *tellable apart by silhouette alone with the face hidden, or they are one register written four times — with what actually separates labor from everyday spelled out, since that is the pair that collapses.*

v1.5 requires four occasions and closes the set, and gives no test that they differ and no account of what separates them. A run that writes four near-identical registers passes everything the prompt says. The four separations are restored, mapped onto v1.5's occasions — v1's `labor`/`ceremonial` are v1.5's `working`/`mourning`, and the set stays closed at four.

### The body is part of the dress

From `world_prompt.md`, commit `3fbe811`: *nothing said so, so the honest answer for such a people was "none" in three slots, which renders a blank figure. A bare chest with ochre and white banding across the collarbone is a complete answer; "none" is not.*

Re-scoped, because v1.5 dropped the fields the rule redirected into: there is no `ornament` and no `grooming`, so body ornament and how hair is bound go to **`markers[]`** and **`definition`**, and the prompt says so explicitly. v1.5 gestured at absence for `headware` alone and said nothing for the other three.

## Open

- **Sub-cultures and generational drift.** A younger group inside an older idiom. Nested `cul_` ids, or an edge with a `chr_` range?
- **An idiom only visible through a group.** [[faction_agent]] may find a way of living this lens missed, because it is only legible once the roster is in view. It cannot mint `cul_` — lean: a dangling report, same shape as [[relation_agent]]'s.
- **Occasions beyond the four.** Everyday / working / formal / mourning covers most sources. A fifth register — festival, mourning-in-secret — as a named occasion rather than a new field.
- **Weather is not an occasion, and has nowhere of its own.** The current answer folds it into the slots it changes, usually `working`, plus a sentence in `definition`. It holds for a wet coast; it will not hold for a source that crosses a real seasonal line, where the same occasion has two silhouettes. A fifth slot is not the fix, and neither is a fifth occasion.
- **Where the building answers should really live.** `definition` now carries what a settlement is built of and arranged around, because [[location_agent]] reads this file and had nothing. That is prose in a culture node doing a place node's preparatory work. It is the right place for a *norm* and the wrong place if it starts describing a specific settlement.

## Related

[[Pipeline v1.5]] · [[Context Assembly v1.5]] · [[faction_agent]] · [[species_agent]] · [[states_agent]] · [[cast_agent]] · [[location_agent]] · [[relation_agent]] · [[lore_agent]] · [[Culture and Dress]] · [[Appearance States]]
