---
aliases: [location agent, location_agent, place lens, orbital radial, 60 degree slices]
tags: [type/agent, project/story-atom, plan/v1.5, wave/2]
created: 2026-08-08
updated: 2026-08-12
wave: 2
kind: declare
namespace: loc_, subloc_
model: grok-4.3
---
# location_agent

> **The prompt itself:** [[prompts/location_agent|what this lens is actually sent]] — the role prompt verbatim, its scope overlays, its worked example, and which registries reach it in which segment. This note says why; that one says what.

Wave 2. Fan-out — one roster call, then one call per wrappable place. Declares places **and describes them in full**. 🗺️

> [!abstract] What changed
> Enrichment is deleted. This agent no longer stops at names — it authors the complete spatial description, including the wrap coverage that [[Frame Geometry]] resolves against. Declaration and description are one job now, done by one lens with one attention.

## Role

Answers **where does this happen, what does it look like, and what does it look like from every side**.

## Reads

| # | Item |
|---|---|
| 1 | generic system framing |
| 2 | the normalized source, whole |
| 3 | wave-1 registries — `aes_` `vis_` `cul_` `spc_`, full |
| 7 | **role prompt** — the two geometries, the neutral base state, containment, the atmosphere failure |
| 8 | output mandate |
| 9 | **the slice** — the roster, then this one place |
| 10 | the ask — one line |

**What it actually needs** is the source, `cul_`, `aes_`, `vis_` and `spc_`. **Architecture is culture** — a doorway, a roofline, a hearth and the arrangement of a room are idiom before they are function, and v1 already knew this: it deliberately put craft and building into the location views and kept weather out. What is new is that the idiom is in front of the lens at the moment of writing rather than reconstructed afterwards. `aes_` and `vis_` are upstream because the wrap is **written inside a declared look** — the same wall is a dark mass with one edge picked out under a look that lets two thirds of a room go unlit, and flat damp grey under one that shows everything. The register names qualities and never a way of making pictures — see [[aesthetic_agent]] — so this lens takes what is stated and infers no medium behind it. Six slices written without the palette drift from each other and from the piece.

**The look is worn, not labelled.** 2026-08-12: `description` and every slice name material, join, and wear so the world is already true of the place — no *Ming aesthetic*, no modern technique a court would not build with. Wave-1 text never enters a reference prompt. Once a plate exists, downstream lenses name the place and stop describing it. `spc_` matters for a reason that is easy to miss: a place built by and for a given kind of body has different doorways, different stairs, different scale. A hall made for something two and a half metres tall is not a tall hall, it is a normal hall.

**Images are source material.** Any image supplied with the project is part of the payload at waves 1 and 2, and this agent reads it **natively** rather than through a description of it. A picture **of a place** is this lens's — a street, a room, a frontage, the fixtures and the way in — and it is the only evidence a slice will ever get for the sides the prose never turned to face; the people in it are [[cast_agent]]'s, what they are wearing is [[cultures_agent]]'s, the handled objects are [[prop_agent]]'s, and the light and the surfaces are [[aesthetic_agent]]'s and [[visuals_agent]]'s. Nothing downstream of wave 2 sees pixels — from wave 2.5 on, an image has become nodes.

v1's qipao case makes the stakes plain: prose that loosely said *kimono*, against a photograph showing a red crane-embroidered qipao. Reading the image natively rather than a paraphrase of it is what resolves that, and a place built from the wrong picture at wave 2 stays wrong through every frame that stands in it.

### Fan-out inside the lens: same payload, varying ask

A source with thirty rooms is thirty radial sets. One call cannot author that at depth, and asking it to is the exact failure v1.5 exists to fix, arriving by cardinality instead of by category.

The shape follows [[Context Assembly v1.5]]'s rule — **the payload does not vary, the ask does**:

1. **One roster call.** Declares every place, its `scale`, and its containment. This has to be one call because containment only resolves with the whole set in view: two buildings on a street are only sub-locations of the street if the whole street is visible at once. It also primes the cache for everything after it.
2. **One call per wrappable place.** Description and slices. The roster is appended at segment 9, ahead of the per-place slice, so **segments 1–8 stay byte-identical across the whole fan-out** — one cache write, then N cheap reads.

Same agent, same role prompt, same namespace. A fan-out *inside* one lens, never a separate phase with its own prompts.

> [!important] The per-place call is *meant* to supersede the roster
> The two calls are handed the same unit deliberately: the roster declares the place and its rooms, and the per-place call writes them in full. `agents.runner`'s `MintLedger` refuses a same-run cid from a different call, which is right for two blind siblings and was firing on this design's own shape — the exemption covered the call's own **subject** and stopped there, so every per-place call was refused the moment it detailed a room its own roster had just named. `agents.runner._may_supersede` now covers the subject **and everything that subject owns**, derived from the owner relationship in [[Canon and Naming v1.5]] rather than from this agent's name, so a second `roster_then_each` lens is covered the day somebody adds one.
>
> Still refused, and rightly: another place's rooms. A call handed `loc_forest_trail` writing `subloc_lyra_village_home` is writing into a unit it cannot see. So is one writing `subloc_sunroot_shelf`, which claims a `loc_sunroot` nobody was handed — the exemption cannot recognise a child whose id dropped its parent, and the refusal is then the second report of the same fault.

---

## The wrap: two geometries, six 60° slices each

The replacement for v1's compass views. Compass bearings are absolute, which makes them meaningless indoors and arbitrary outdoors — a room does not have a north wall in any way a camera cares about. These are **relative to the structure**, which is what a camera actually needs.

**Orbital** — the camera **circles**. Observer outside the place, looking in, carried around it. Anchored on a declared `facing`: the aspect the story treats as the front. The door, the harbour side, the face everyone approaches from.

**Radial** — the camera **stands**. Observer at the centre of the place, turning on the spot. Anchored on the `entrance`, the way in the story uses. *Inside* here means *standing in it* — an overlook and a clearing are radial and neither has a wall, and reading it as *enclosed* is what inverted the geometry on the live run.

| Bearing | Orbital — from `facing` | Radial — from `entrance` |
|---|---|---|
| `000` | the face itself, as approached | the entrance wall — what you see turning back toward the door |
| `060` | | |
| `120` | | |
| `180` | the back — usually the least described and the most useful | what you face on walking in |
| `240` | | |
| `300` | | |

> **Radial is where a camera stands. Orbital is where a camera circles.**

### The scale table is the instruction, not a reference

| Scale | Orbital | Radial | Why the row reads this way |
|---|---|---|---|
| region | **no** | **no** | too large to circle and too large to stand at the centre of |
| settlement | **optional** — the approach only | **no** | you arrive at a village from outside it; its interiors are its buildings, and its buildings' rooms |
| building | **yes** when it has an exterior | **yes on this loc_ when the story stands inside it as one interior; otherwise its entered rooms carry radial** | you walk round a building; you also stand inside it when the story enters and no distinct rooms were minted |
| room | **no** | **yes** | you stand in a room and turn; its outside is the building's face |
| vehicle | **yes** | **yes** | the one row that takes both — circled on the pad, stood inside |
| open ground | **no** | **yes** | a clearing, a trail, a bridge, a terrace, a shelf, an overlook, open space — the camera is standing in it and turning, and there is no outside of a clearing to be carried around |

A place that gets neither still gets a `description`. The wrap is for places a camera stands in or circles, not for everything named.

> [!failure] Eight open-ground places, eight orbital wraps, zero radial
> The geometry ran **exactly inverted** on the live run, and the table it inverted was in the prompt the whole time. `loc_forest_trail`, `loc_high_forest`, `loc_twin_moon_falls`, `loc_observation_limb`, `subloc_landing_shelf`, `subloc_dance_terrace`, `subloc_food_terrace`, `subloc_sunroot_shelf` — every one open ground, every one wrapped orbital only. Twenty-three frames then asked for a radial bearing that had never been written and resolved against nothing; **290 more resolved against an orbital slice, which stands the camera outside a clearing looking in at it.** Nothing errored either way: an orbital slice is well-formed prose and a frame that reads one gets an answer.
>
> Three things read it backwards and the fix addresses all three. **The mnemonic**: *inside* reads as *enclosed*, a forest trail has no roof, so the sentence appeared to send it to orbital. It now says **stand** and **circle**, and the prompt states plainly that inside means the camera is standing in the place, not that the place has walls. **The table's status**: it was stated as a reference with no imperative and no failure attached, in a prompt where every other rule carries both — it is now the operative instruction, with a *why* column and a sentence saying the row wins over any prose above it. **The example**: `agent_prompts/examples/location_agent.json` declared `subloc_harbour_countinghouse` as a `room` carrying a **full orbital set the table forbids**, and held no open-ground place at all, so the last document read before the ask taught orbital-always. The counting house is now radial only, and `loc_coast_road` — open ground, radial only, walked through rather than set in — has been added.

> [!important] A place with neither wrap cannot be a frame's view target
> [[frame_agent]] carries **exactly one** `view` and emits an edge to the place whose slice it faces — `{"to": "<subloc_ or loc_ id>", "type": "views", "view": "rad_180"}`. There is nothing for that edge to resolve against where no slices were written. So the wrap is not decoration on the places that happen to get one: it is the precondition for a camera standing there at all. If a camera can be inside it or go around it, it is wrapped here, or it is unshootable.

## Emits

One `location_registry`. Per place:

| Field | Contents |
|---|---|
| `loc_id` | `loc_harbour` |
| `name` / `aliases[]` | every expression, with first-use coordinates |
| `scale` | region · settlement · building · room · vehicle · open ground |
| `description` | **the main description.** What this place is, in full prose. Written first — the slices elaborate it, they do not replace it |
| `has_exterior` / `has_interior` | declared, with the reason |
| `facing` | the orbital anchor, where there is an exterior |
| `entrance` | the radial anchor, where there is an interior |
| `orbital{}` | six slices, or absent |
| `radial{}` | six slices, or absent |
| `sub_locations[]` | `subloc_` **ids** — each one a peer node, never nested inside its parent |
| `entered` | does anyone go there, or is it only spoken of |
| `account_of` | whose account this place exists in, **named** — an expression and a coordinate, never an id. Absent where the place is shown |
| `object_of` | where this place is the inside of a movable object, that object **named** — an expression and a coordinate, never a `prop_` id. Absent otherwise |
| `variants[]` | where the place changes permanently — each a base state with the coordinate span it holds over |
| `first_seen` | coordinate |

On the **roster call only**, one more key beside `nodes[]`: `coverage`, a statement of the sweep over the whole source and what it caught — the settings, the ground the story moves through between them, the places only spoken of, and any stretch it could not attach to a place.

Sub-locations are not name-stubs any more. A `subloc_` is a full entry with its own description and its own radial set — a building's rooms each wrap independently.

**That radial set is the thing frames point at.** A frame in the counting house does not face a slice of `loc_harbour`; it faces one slice of `subloc_harbour_countinghouse` and edges to that `subloc_`, because the room is the space the camera is actually turning in. Wrapping a building and leaving its rooms as stubs leaves every frame inside it with nothing to resolve against.

## Canon

Two namespaces: places are named, and what sits inside a place is owned by it.

| Prefix | Form | Example |
|---|---|---|
| `loc_` | named | `loc_harbour` |
| `subloc_` | owned by a `loc_` | `subloc_harbour_office`, owned by `loc_harbour` |

Tags: `wave/2` `kind/declare` `authored_by/location_agent` `locked/`.

The rule that bites here is the **owner segment: the parent's slug without its prefix.** A `subloc_` id is two parts — **its place first, its own name second.** `loc_harbour` plus *the harbour office* gives `subloc_harbour_office`; `loc_river_town` plus *the old mill* gives `subloc_river_town_old_mill`. Not `subloc_loc_harbour_office`, which repeats the prefix, and never the room's own name alone.

> [!warning] An id that reads as its own name points at a parent nobody declared
> `subloc_old_mill` is lowercase, well-formed, has an owner segment and a slug, and passes every check the system has — because the check is a string check and no string can know that "old" is not a place. What it says is *the mill belonging to `loc_old`*, and `loc_old` does not exist. Measured on the live run of 2026-08: **ten of ten sub-locations were minted this way** — `subloc_dance_terrace`, `subloc_food_terrace`, `subloc_landing_shelf`, `subloc_sunroot_shelf`, `subloc_lyra_home` — naming five places that appear in no roster, while the five places they actually sit in were all declared and all named something else.
>
> `storyatom/store/query.py`'s `orphan_parents` is what reports it, and it reports it **after the fact**: it reads the graph, where the missing parent is visible, rather than the string, where it is not. Nothing renames anything.

Full grammar: [[Canon and Naming v1.5]].

## Prompt engineering

### Slices are the **neutral base state**

The one rule carried unchanged from v1, and the one this agent will break. A slice holds permanent fixtures and lasting geography. **Weather, light, hour, sound and mood never go in a slice.** [[atmosphere_agent]] overlays them at wave 7, and a slice with dusk baked into it cannot be reused for the same room at noon.

Directive: *describe what is still there when the weather changes and everyone leaves.*

This is also the failure mode: the agent reaches for atmosphere because atmosphere is what the prose gives it. "The harbour at dusk in the rain" is a place plus a time plus weather. Declare **the harbour**; the dusk arrives later.

### Describe the main body first, then wrap

The `description` field is authored before the slices and is not a summary of them. It is what the place *is* — its function, its condition, its scale, what it is made of, what it smells like, who it belongs to. The slices then answer *what is on this side of it*. An agent that writes six slices and derives the description from them produces six lists of objects and no place.

### `orb_180` and `rad_180` are where the work is

The front of a building and the wall you face on entering are described in almost every source. The **back** is described in almost none, and it is exactly what a camera needs the moment a scene moves. These two slices are where invention is not only permitted but required — extrapolated from the structure, its function, its idiom and the bodies it was built for.

Directive: *the sides the source never shows still exist. Build them from what the front, the function and the culture imply. Say so plainly rather than leaving the slice thin.*

### Sweep for everywhere the story enters or moves through, then state the coverage

A source announces its settings. It does not announce the ground between them, and the ground between them is where a story spends its transitions — a walk home, a corridor, a stair, a road, a bridge, a crossing where two paths divide. Those are places: people are in them, people talk in them, and a camera has to stand somewhere while it happens. The roster is therefore built by a **different reading** from the one that lists settings: walk the source end to end and mark every point where the people are somewhere new, including the somewheres they are only passing along.

> [!failure] Four scenes and forty-two frames standing in the wrong forest
> The night walk home from the festival — roughly 140 rows from r0181 — got **no place node at all**. The lantern path out of the high forest, the wide suspended bridge, the crossing where the two friends' routes divide and the long uncovered bridge to the family home were all walked and all talked in, and none was declared. Every frame in those four scenes was pointed at `loc_forest_trail`: the hiking trail the same characters set out on the **next morning**, in daylight, going the other way.
>
> It is the missing-orbit failure arriving by omission. Nothing mis-snapped a pointer — [[frame_agent]] authored it, because the nearest declared place was the only place there was. The prompt now asks for the sweep by name and asks the roster call to **state what it covered**, in a `coverage` key beside `nodes[]`: the settings, the ground between them, the places only spoken of, and any stretch of source it could not attach to a place. The runner keeps an unrecognised top-level key verbatim in the recorded output and writes nothing from it, which is the right footing — a stretch that is named is a gap somebody can close, and the statement is a report rather than a repair.

### Places mentioned but never entered still get ids

"The capital, nine days east." Nobody goes there. It gets an id and a description, because [[lore_agent]] will point at it and [[chrono_agent]] may place an event there in another lane. `entered: false` records the distinction without discarding the node. No wrap is needed for a place nobody stands in.

### A place that exists only in an account is declared here, with its teller

The city in a sailor's story, the house a witness remembers, the room in a lie. This lens declares it like any other place rather than leaving it to [[lore_agent]] — the same reason every unentered place gets a node, and one lens owns place. What it carries beyond the declaration is `account_of`: whose telling the place rests on.

The two flags are not the same fact and the difference is the whole point. `entered: false` says **nobody goes there** — the capital nine days east is as real as the harbour, it simply never hosts a scene. `account_of` says **it may not be there at all**, because its only evidence is one person's account. That second fact is the one [[lore_agent]] needs: an account can be weighed against its teller, and a place with no `account_of` is a place the story showed. Both can sit on one entry — an imagined city is unentered and account-borne at once — and neither implies the other.

### account_of names a teller, and could never have pointed at one

Recording this plainly rather than presenting the field as always having been fine: `account_of` was added as a design ratification *after* both wave-2 prompts were written — decision 8 in the v1.5 ratification record — and it is what closed a loop. Before it, the cross-references at wave 2 ran one way: [[cast_agent]] needed a place id for a fixed extra and this lens needed nothing back. The new field asked this lens for a `cast_` id in the same wave, and both lenses are blind, in one wave, off wave-1 inputs alone. Neither sibling's ids exist when the other writes. As specified, the pair was unsatisfiable — not hard, not expensive: unsatisfiable.

It was resolved by letting both fields carry **a coordinate-backed reference instead of an id**: `{"expression": "the harbourmaster", "first_seen": "r0014"}`, the source's own words with the coordinate they were read at. That is the same shape both lenses already declare identity in — `aliases[]` is a list of exactly these pairs — so the reference and the declaration are two claims of one kind, and joining them is a comparison rather than a translation.

`storyatom/store/refs.py` is the explicit later join. It runs once both registries are whole, matches the expression against each person's `name` and `aliases[]`, resolves where exactly one person answers, separates two by the coordinate, and reports everything else — no match, an ambiguity the coordinate cannot settle, or a field holding an id nobody could have had. **It never writes.** The field keeps what this lens wrote, the gate carries the join beside the dangling references, and a reference that did not resolve is a row a person reads rather than a pointer that quietly names nothing.

The alternative was a shared entity roster minted ahead of both detail passes, which buys real ids at write time and costs a sequencing step inside wave 2 — the two lenses would stop being blind to each other, and the registries they read would move between one call of a fan-out and the next, which is the one thing the prefix assertion stops the run over. The reference keeps both lenses blind and keeps the claim truthful; that is why it won.

### A place that changes permanently is one id with `variants[]`

A building that burns at `chr_0002` has two base states, not two places. It stays one `loc_id`, and the states go in `variants[]`, each a complete base state — its own description and its own slices — carrying the **coordinate span** over which it holds. Minting a second `loc_` for the burnt version is the failure this forbids: every edge, every `participants[]` entry and every earlier reference still points at the first node, and half the story quietly refers to a building that no longer stands.

The span is not annotation, it is the **resolution mechanism**, and stating that is this note's job because this lens is the only one holding a place's whole coordinate history at once. A consumer takes an event's extent and applies the variant whose span contains it. [[frame_agent]] therefore never *chooses* a base state — it is handed one, and it cannot be handed one unless the spans here are exact and do not overlap. A vague span is a variant nothing can resolve against; two overlapping spans are two answers to a question that has one.

### Containment is structural, not narrative

`subloc_` under `loc_` means physically inside. Two buildings on the same street are two `loc_`s, not sub-locations of the street — unless the source treats the street as a bounded place people are inside of. When ambiguous, prefer flatter: a wrong containment is inherited by everything downstream; a missing one costs nothing.

## Must not

- ❌ weather, light, sound, mood, time of day — [[atmosphere_agent]], applied at wave 7
- ❌ who lives there, who owns it, who is forbidden from it — [[relation_agent]] and [[faction_agent]]
- ❌ history of the place — [[lore_agent]]
- ❌ what the place means — [[thematic_agent]]
- ❌ who moves through it and how — [[movement_action_agent]]
- ❌ a wrap the scale table's row does not give, or the omission of one it does — open ground is radial and never orbital, a room is radial and never orbital, a building is orbital and, when entered as one interior with no minted rooms, radial as well. `has_interior` + `entered` with an empty room list is an unwrapped interior, not a later job
- ❌ leaving a place the story walks through undeclared because the source never announced it as a setting — the walk, the bridge, the stair and the crossing are places
- ❌ compass bearings — the anchors are `facing` and `entrance`, never north
- ❌ a `cast_` id in `account_of` — [[cast_agent]] is minting those in a sibling call at this wave and none of them exists yet; the field names the teller and cites the coordinate

## Recovered from v1

Five rules v1 learned against live output, dropped in the v1.5 demolition, and reapplied to the role prompt. Full record in `docs/v1_rules_recovered.md`.

### A thing the story goes *inside* is two nodes

From `world_prompt.md` + `world_schema_directive.md`, fixed by commit `fbea5dd`. A vehicle the story enters is **both** a `prop_` (the object from outside — modes, function, operation) and a `loc_` (the interior — wrap and sub-locations). The test is decidable and it is the only one: *does a scene happen inside it?*

v1.5 had rebuilt the same contradiction **inside one prompt** — "a ship is a vehicle and gets both wraps" against a must-not that sends anything movable to [[prop_agent]] — and left vehicles under this note's own **Open** list. Measured twice in `fbea5dd`: forced to choose, the agent picked prop both times, and seven film frames then described a sealed cabin and an empty starfield while pointing at `loc_lyr_high_forest`.

The pair is blind at wave 2, so no id cross-link is possible. It is joined by the same coordinate-backed reference the pair already uses for `place` and `account_of`: **`object_of`** on the interior, `entered: true` on the object. `REFERENCE_FIELDS` carries `("loc_", "object_of") → ("prop_",)`, so it joins at the gate like the other two and never writes.

### A place is anywhere the story is set, not anywhere on a map

From `world_prompt.md` ## Geography, sharpened by commit `2fbceaa`. The enum half survived v1.5 and the framing half did not: `scale` read as entirely terrestrial and nothing said a vehicle in flight, open space, a dream or a memory is a place. **Read the source for where it *finishes*, not only where it spends its pages.**

The downstream-consequence half is the part that was doing the work and it is now stated: a setting with no node does not stay missing, because the later waves must still place their shots and will author a pointer at the nearest thing that exists. Measured on every run in `2fbceaa`. The must-not "invent a place the source does not show" was pushing the other way and has been reworded — a setting the story is *set in* is a place the source shows.

### Every slice must stand alone

From `location_prompt.md`, commit `e56ba2e`. The mechanism it was written for — compass views — is retired; the model failure is not. Adjacent slices **overlap with a stitching effect**, and each is written stateless, unknowing of the other five, *so restating is completely necessary*.

The stateless-read condition is **stronger** under orbital/radial than it was under the compass: [[frame_agent]] resolves exactly one slice at the point of use, and it is the most numerous agent in the pipeline. The failure is writing the six as one continuous tour, which is what reads well when you can see all six.

### The owner segment is copied, never re-derived

From `output_mandate.md` CANONICAL NAMING. This one re-scopes from one agent to four — [[location_agent]], [[cast_agent]], [[states_agent]], [[prop_agent]] — and [[Canon and Naming v1.5]] already names the exposure without any prompt discharging it.

Every worked example in every owned namespace uses a **one-token** parent slug that also appears in the child's name, so "slugify the child" gets the right answer four times out of four and the wrong one for any multi-token parent. Live: `subloc_lyra_home` under `loc_lyra_village` parses as owner `lyra` + slug `home`, a parent nobody declared, and `_owned_problems` passes it. This note's own "derived from the name once and then frozen" was stating the wrong procedure in the same section as the rule; the prompt now says **copy the parent's `cid`, then read the id back and name the parent it claims.**

**A rule stated only in prose is a rule the example out-argues.** `agent_prompts/examples/location_agent.json` now declares `subloc_river_town_old_mill` under `loc_river_town`, where slugifying *the old mill* would have produced `subloc_old_mill` and pointed at nothing — so the two-token case is *shown* and not only described. `diagnose.checks._owner_segment_fix_class` asks exactly that question of an example before routing an orphaned parent: an owned namespace whose example demonstrates only one-token parents routes to `missing_example`, because no sentence in a role prompt out-argues the last document read before the ask.

**And the string layer still cannot catch it, which is why the check moved to the store.** `canon.validate` sees a well-formed id and is right to. `query.orphan_parents` reads the graph instead: the id claims a parent, the parent is absent, and that is a protocol fact of the same kind `dangling` already reports — the one pointer written *inside* an identity rather than beside it.

### Name it in the culture's own words, not the nearest lookalike

From the `Culture is an input` sections, commit `3331590`. The generic-default half survived as *Architecture is culture*; the **lookalike substitution** half did not, in this prompt or [[prop_agent]]'s. It is the harder one to see: reaching for the nearest familiar word puts a different people's building on the place while reading as harmless. Wording lifted from [[cultures_agent]], where the rule is intact.

## Open

- **Anchor stability.** If `facing` is ambiguous, every slice shifts. Worth stating the anchor's evidence coordinate so [[assistant_agent]]'s gate report can check it.
- **A vehicle's position over time.** Settled that a ship is two nodes; not settled where it *is*. Its position relative to other `loc_`s is really an edge with a `chr_` span, and nothing draws it yet.

## Related

[[Pipeline v1.5]] · [[Context Assembly v1.5]] · [[cultures_agent]] · [[visuals_agent]] · [[species_agent]] · [[prop_agent]] · [[atmosphere_agent]] · [[blocking_agent]] · [[frame_agent]] · [[Frame Geometry]]
