---
aliases: [cast agent, cast_agent, cast lens, extras, crowds]
tags: [type/agent, project/story-atom, plan/v1.5, wave/2]
created: 2026-08-08
updated: 2026-08-08
wave: 2
kind: declare
namespace: cast_, age_, xtr_, crd_
model: grok-4.3
---
# cast_agent

Wave 2. Grouped — one call, the whole cast. Declares that a person exists, and describes who they are. 👤

> [!important] This is the only agent that can declare a person
> Someone left out here vanishes from the finished piece along with every line they speak and every moment that needed them. [[dialogue_agent]] cannot invent a speaker tag. [[relation_agent]] cannot edge to a node that isn't there. The omission is permanent and silent. See [[Cast is never omitted]].

## Role

Answers **who is in this, and what they are like**. Existence, identity, permanent facts, personality, voice, role, and the *names* of every appearance the story puts them in. Nothing about how they relate to each other, nothing about how they change, nothing about what they are wearing.

## Reads

| # | Item |
|---|---|
| 1 | generic system framing |
| 2 | the normalized source, whole |
| 3 | wave-1 registries — `aes_` `vis_` `cul_` `spc_`, full |
| 7 | **role prompt** — identity resolution, the three tiers, voice as four qualities |
| 8 | output mandate |
| 9–10 | the slice and the ask |

**What it actually needs** is the source, `cul_`, `aes_` and `spc_`. People are described *inside* an idiom and *inside* a look — bearing legible in the harbour idiom is not bearing in the wall-keepers' order, and a face written for a woodcut is not the face written for soft realism. Species is load-bearing structurally, twice over: `genotype` points at a `spc_` id, so the kind must be minted first; and an `age_` is a life stage **of a species**, so the stages a body passes through decide which ages this lens may declare at all. See [[species_agent]].

**Images are source material.** Any image supplied with the project is part of the payload at waves 1 and 2, and this agent reads it **natively** rather than through a description of it. A photograph **of a person** is this lens's — face, build, bearing, the permanent marks an `age_` carries — while the street behind them is [[location_agent]]'s, the garment is [[cultures_agent]]'s and [[states_agent]]'s to inherit, the object in their hand is [[prop_agent]]'s, and the grade and grain are [[aesthetic_agent]]'s and [[visuals_agent]]'s. Nothing downstream of wave 2 sees pixels — from wave 2.5 on, an image has become nodes.

v1's qipao case is the warning: prose that loosely said *kimono*, against a photograph showing a red crane-embroidered qipao. Reading the picture natively rather than a paraphrase of it is what resolves that correctly, and a person got wrong at wave 2 is wrong for the whole run.

## Three tiers, and the line between them is cost

The tier is **not** a judgement of importance. It is a declaration of **how much pipeline a person is going to consume**.

| Tier | Prefix | Ages | Appearances | Can speak |
|---|---|---|---|---|
| **cast** | `cast_` `age_` | as many as the source shows | many — named here, written by [[states_agent]] | yes, and the story turns on it |
| **extra** | `xtr_` | none | **exactly one**, one paragraph, written here | yes, in passing |
| **crowd** | `crd_` | none | **exactly one**, collective, written here | as a mass answering, with no words of its own |

The appearances column is the whole point. An extra never changes appearance, so no `state_` is ever minted for one, and declaring the tier early is what keeps a street scene from costing forty appearance calls. The test is **does any moment in this story require *this specific person*?**

- A line that only works because *she* said it, or someone the story does something to → **cast**
- A body that has to be visible and identifiable, but is interchangeable → **extra**
- A mass that reads as one visual object → **crowd**

A person the source never names can absolutely be **cast** — the ferryman with three lines is cast, with a descriptive handle for a name. Namelessness is not what makes an extra; *interchangeability* is.

> [!warning] Speaking does not make someone cast, and it never makes them nothing
> The tier is about how much pipeline a person consumes, not about whether they have a mouth. A singer who calls for partners to change, a shopkeeper who shouts down the lane, a baker who promises to keep somebody busy — each says something, none is a person the story requires by name, and every one is an `xtr_`. **`xtr_` is the expected home for a body that acts or speaks without being a principal**, and [[dialogue_agent]] attributes to one exactly as it does to a `cast_`. Move up a tier only where the piece needs *this* person to have said *that*. A `crd_` answering as one mass has no words of its own.

**This inverts the v1.5 rule, and the run is the argument.** The old rule was *anyone who speaks is cast*, resting on `dialogue_agent` being unable to attribute to an `xtr_`. It can: `graph/derive.py` has taken `cast_`, `xtr_` and `crd_` as `speaker` targets throughout, with the note *an extra who speaks is a person in the scene, not furniture*. Only the prompts and one gate hunt held the older reading, and holding it produced the worst possible outcome — not a run full of mis-tiered extras, but a run with **no extras at all**. Over a 1,503-row source this agent declared eleven people and two crowds, and the eleven were exactly the eleven carrying a speaker tag. The singer, the organiser, the shopkeeper, the carpenter, the seamstress and the baker are in none of it. Told that a speaking body must be `cast_` or nothing, an agent reading for principals files them as nothing. See [[Dialogue Coverage]].

## Emits

### `cast_` — full entries

| Field | Contents |
|---|---|
| `cast_id` | `cast_ren` |
| `name` / `aliases[]` | canonical form or a descriptive handle; then **every referring expression**, each with the coordinate of its first use, plus `first_seen` |
| `genotype` | a `spc_` id. Every entry carries one, `spc_human` included |
| `station` | occupation or social position — harbormaster, physician, third daughter |
| `role` | narrative function — protagonist · antagonist · foil · mentor · catalyst · obstacle · witness · chorus |
| `ages[]` | `age_` **ids**, one per life stage the source shows — each one a peer node, described below |
| `states[]` | the **names and causes** only — embedded values, not ids and not nodes. See below |
| `voice` / `personality` | see below |

### An `age_` entry

An age is a **peer node**, not a field on the person: it goes in `nodes[]` beside its `cast_`, and `ages[]` holds ids. Every id in an `ages[]` has one peer `age_` node in the same response. This lens mints two node families in one call and the shape is the same for both — the ambiguity that let [[beat_agent]] nest 291 `evt_` objects and write none is the ambiguity this table exists to close. Nest an age and every `cast_age_state` pointer downstream names a life stage the graph does not hold.

| Field | Contents |
|---|---|
| `age_id` | `age_ren_grown` |
| `stage` | which of the `spc_` life stages this is — the stage name [[species_agent]] declared, not one coined here |
| `build` / `height` | the frame and the scale at this stage |
| `face` / `hair` | as **physical fact** — never dress, condition or mood, which are appearances |
| `marks` | permanent marks: scars, tattoos, what does not heal inside the stage |
| `voice` | the four qualities **at this stage** — present only where this person carries more than one `age_` |

Everything on an `age_` is what does **not** change within the stage. The moment a field would have to be rewritten because someone got wet, got hit or got changed, it belongs on a state and [[states_agent]] owns it.

### `states[]` — names and causes, not wardrobe

These are **embedded values**, and they are the one collection here that is not a node. This lens does not mint `state_` — [[states_agent]] does, at wave 3.5, from these names. So a `states[]` entry is three fields sitting inside the cast entry, with no id of its own and no peer node, and it is the only place in this answer where that is right.

This lens declares *that* there are three appearances, what each is called, which `age_` each hangs under, and in a phrase what put the person into it — *off duty*, *in the rain after the squall*, *after the fire*. [[states_agent]] at wave 3.5 mints the `state_` ids and writes each out: the four wardrobe slots, the condition the garments and the person's surface are in, the props carried, the cause as the appearance it produced. It writes **no body** — build, height, face, hair as a physical fact and permanent marks stay here, on the `age_`, over the `baseline_form` [[species_agent]] wrote at wave 1. The list is fixed here and honoured there.

A state belongs to **one person**, and a good state name is attractive and travels badly — *in the rain after the squall* on the wrong character is invalid however well the moment fits. Names are minted under the person here so ownership is never in question by the time [[states_agent]] authors them.

And each name is a **moment**, never a garment. *The oilskin* names a costume; [[states_agent]] turns the name into the id, so a costume name minted here lands as `state_ren_oilskin` there, and two different moments in the same coat become two ids nothing can tell apart. Naming the moment is what makes a duplicate appearance visible on sight — see [[states_agent#A state is named for the moment, not for the coat]].

### `xtr_` and `crd_` — one appearance, never expanded

| Field | `xtr_` — an extra | `crd_` — a crowd |
|---|---|---|
| id | `xtr_news_reporter_1` | `crd_ny_street`, `crd_sallys_party` |
| `label` | *news reporter 1*, *dock hand 3*, *the second guard* | *New York street crowd*, *the party at Sally's* |
| `appearance` | one short objective description — build, dress, bearing. No interiority | the collective look — dress register, density, age spread, bearing |
| `place` | where they stand, **named** — an expression and a coordinate, never an id. See below | the same, plus `occasion` and `scale` — a handful · a room · a street · a mass |
| `speaks` | what the source has this body say or do, in a phrase, with the coordinate. Absent where they only stand there | the same, where the mass answers or calls as one |
| `from_crowd` | the `crd_` id this extra stepped out of, absent where they did not | — |

`speaks` is one line and it earns its place twice. It is the **evidence for the tier** — a body with a `speaks` phrase is a body shown doing something, which is the test for declaring them at all — and it is the **join**: [[dialogue_agent]] at 2.5 is looking for somebody to attribute *a singer called for partners to change* to, and this phrase with its coordinate is what lets it find the entry. Left off, the line comes back as a `speaker_gap` naming a person this agent had already declared.

Crowds exist so background is **visually separable** — a street crowd and the party at Sally's must not render as the same wallpaper, and one collective description is what gives frames something to distinguish them by, at one registry line instead of forty entity calls. A crowd is a visual mass, not a group with a purpose; that is [[faction_agent]]'s `fac_`.

### `place` names a place; it cannot point at one

The field used to say *a `loc_` where they occur*, and no call of this agent has ever been able to write one. [[location_agent]] mints every `loc_` and `subloc_` in a sibling call at the same wave, blind, and neither lens can see the other's ids — so the requirement was for something the payload cannot contain, and the two ways an agent satisfies it anyway are an invented id that dangles for the whole run, or a dropped field that loses where the body stood.

So `place` carries **the source's expression and the coordinate of its first use** — `{"expression": "the counting house", "first_seen": "r0231"}` — which is the shape an alias is already declared in, on both sides. `storyatom/store/refs.py` is the join: after wave 2, when both registries are whole, it matches the expression against each place's own `name` and `aliases[]`, resolves it where exactly one place answers, separates two by the coordinate, and reports anything else unresolved. It never writes: the field still says what this lens said, and a reference that did not join is a row at the gate rather than a silent hole.

The same shape sits on the other side of the pair — [[location_agent]]'s `account_of` names a `cast_` it equally cannot have, and that field is what closed the loop. See [[location_agent#account_of names a teller, and could never have pointed at one]].

A face that steps out of `crd_ny_street` for one moment is a new `xtr_` — not a redescription of the crowd, which stays exactly what it was — and `from_crowd` is what says which mass it stepped out of. The rule was always this; what was missing was somewhere to put it. *Bound to that crowd* is a relationship, and until this field existed the schema had nowhere to hold it: the reporter and the street sat side by side in the registry with nothing joining them, and a frame that wanted that face in front of the crowd it came from had to infer the tie from the label. The field is absent on an extra who never stood in one, which is most of them.

### `voice` — four qualities

Folded in here because voice attaches to a person, and a free-floating voice lens has nowhere to land. It is a **specification a line can be checked against**: *"low, gravelled, flat, and finishes every sentence"* is usable, *"gruff but warm"* is not. [[dialogue_agent]] emits `tone` and `delivery` too, **per line** — those are what *this line* does, these are what this person *usually* does, and the per-line value is only meaningful as a departure from the baseline. Both must exist; neither replaces the other.

| Field | What it captures |
|---|---|
| `pitch` / `timbre` | where the voice sits — high, low, whether it moves — and its texture: rasp, breath, clarity, nasality, thinness |
| `tone` | its **characteristic** emotional colour when nothing is pressing on it |
| `delivery` | its **characteristic** pattern — clipped, rambling, precise, trailing, over-articulated |

### `personality` — what a downstream agent can act on

| Field | What it captures |
|---|---|
| `disposition` | baseline stance toward the world — how they walk into a room |
| `under_pressure` | what they do when pressed. The most useful field here, because most story is pressure |
| `wants` / `avoids` | what they are after; what they will not go near, and what they change the subject to |
| `moral_line` / `humour` | what they will not do however convenient; whether they joke, at whose expense, and when |
| `tells` | the habitual gesture or verbal move that shows when something is wrong — *deflects with a question*, *uses your name before lying* |
| `contradiction` | the thing about them that does not fit the rest |

`contradiction` is load-bearing. A personality block without one is a type rather than a person, and it is the field that most reliably exposes an agent filling in from genre memory instead of reading. Voice is the sound; `tells` are the moves.

## Canon

Four namespaces, three named and one owned. The owner segment on an `age_` is the parent's slug without its prefix.

| Prefix | Form | Example |
|---|---|---|
| `cast_` | named | `cast_ren` |
| `age_` | owned by a `cast_` | `age_ren_adult` |
| `xtr_` | named | `xtr_news_reporter_1` |
| `crd_` | named | `crd_sallys_party` |

Tags: `wave/2` `kind/declare` `tier/cast·extra·crowd` `authored_by/cast_agent` `locked/`.

> [!important] Two characters called Ren are `cast_ren_harbourmaster` and `cast_ren_smith`
> Never `cast_ren_1` and `cast_ren_2`. A counter tells every downstream lens nothing, and these ids are written bare in running prose all the way to the last frame. `xtr_` is the one place a trailing number is correct — there the number is part of the label the source implies, *news reporter 1*, not a disambiguator this agent reached for.

Full grammar: [[Canon and Naming v1.5]].

## Prompt engineering

### One call, and why

With wardrobe gone to [[states_agent]], a full cast body runs roughly 3k a head and the whole registry fits one call. It is not merely tolerable — it is **better**. Identity resolution only works whole: the collapse/split failure below is solved by seeing every referring expression at once, and split across calls "the captain" in one and "Sett" in another never meet. And characters get written *against* each other — voices blur and personalities converge when each is authored alone; side by side the agent contrasts them, one clipped because the other rambles.

### The roster fallback is deleted, not deferred

The note used to name a fallback for a very large cast — a **roster call** that tiers everyone, then **one call per `cast_`** for the bodies — and the role prompt described it as a mode the ask would select. Nothing could select it. The roster table gives this agent `fanout: none`, the ask for a lens with no fan-out says *this is your only call*, and there is no shape in the table that turns a fan-out on from a count. So the prompt held a conditional whose condition was never stated, and an agent that guessed it was in the roster shape would have returned tiers with no bodies — and nothing would ever have asked for the bodies, because one call per target is the whole of the loop.

The run says the size never arrived either. One call, thirteen nodes — eleven `cast_` and two `crd_` — `finish_reason: stop`, `has_more: false`, **5,302 output tokens against a ceiling of 131,072**. Four per cent of the room, on a lens whose two reasons for being one call are both about seeing everything at once.

Giving it `roster_then_each` was the other honest option and it was rejected on what it costs: a twelve-call fan-out where one call answered, a cast written a person at a time in exactly the shape that blurs voices together, and identity resolved in a roster whose rows then have to survive twelve blind calls. The overflow surface that remains is the one the prompt already carries — `has_more: true` naming who is missing, recorded as a fault against the run, asking for nothing. See [[Context Assembly v1.5#Fan-out varies the ask, not the payload]] for the shape this is not.

### The unnamed are the omission risk

Named characters get declared. Omission happens with the unnamed and the barely-present — the ferryman, a child at the rail, the voice from the next room. **Every one of them gets a node**, and the tiering decides *which kind*, not *whether*. Directive: *a person the source shows is a person, whether or not the source names them. Sort them into cast, extra or crowd — never into nothing.*

### The two-way identity failure

| Failure | Looks like | Defence |
|---|---|---|
| **Collapse** — two people become one | "the captain" and "Sett" filed as one entry because they seem to be the same person | `aliases[]` with coordinates: list every expression, then state which resolve together and where you learned it |
| **Split** — one person becomes two | "Ren", "the girl" and "she" as three entries | the same mechanism, run the other way |

Both directions happen and both are quiet. The alias list with coordinates is the whole defence — it makes the resolution *visible* instead of assumed.

### `role` is read, not assigned

The narrative-function field is the most dangerous one here. Given a captain and a young sailor, this agent will label mentor and protagonist from genre memory, and every downstream lens inherits that framing before anyone has looked at the structure. Directive: *assign a role only where the source's own treatment establishes it. A story with no clear antagonist has no antagonist. Leave the field empty rather than filling it plausibly.* [[narrative_agent]] and [[arc_agent]] refine roles once threads and arcs exist; wave 2 states what is legible, not what is likely.

### Ages are permanent facts, appearances are not

An `age_` is a life stage the source actually shows, and it is a stage **of that person's species** — a character at eight and at forty is one `cast_` with two `age_` ids. On an age: height, build, permanent marks, what does not change within the stage. **Not** on an age: wardrobe, condition, mood, injury. Those are appearances, named here and authored by [[states_agent]]. Mixing them produces a character whose scar is as negotiable as their coat. Extras and crowds have no ages at all — one appearance, permanent by definition.

## Must not

- ❌ write a wardrobe, the condition a moment leaves someone in, or a `state_` id — [[states_agent]], which writes what is **on** a person and never the body under it; describe a species or its capabilities — [[species_agent]], since `genotype` points only
- ❌ relationships and hierarchy — [[relation_agent]]; membership, rank, insignia — [[faction_agent]]; arcs and change — [[arc_agent]]; per-line tone or delivery — [[dialogue_agent]]
- ❌ ages or multiple appearances on `xtr_` or `crd_`, and any state with no cause — the tier exists to forbid exactly that
- ❌ track where a character appears — [[chrono_agent]]'s `participants[]` already does, and an earlier `presence` field was deleted rather than keep one fact in two places that can disagree

## Recovered from v1

Four rules v1 learned against live output, dropped in the v1.5 demolition, and reapplied to the role prompt. Full record in `docs/v1_rules_recovered.md`.

### An observed constant outranks an inferred one

From `world_prompt.md` ## Reference images, commit `7912356`. This lens reads images natively and the prompt said what to read out of one; it never said what happens when the picture and the prose **disagree**. Measured in `7912356`: the third reference showed the character with white hair and both the comic and the film run wrote the hair as *earth brown* off the prose. Permanent colouring now sits on the `age_`, so every state and every shot inherits it and no later phase can correct it.

The precedence rule survived in exactly one role prompt — [[cultures_agent]]'s *where the picture and the prose disagree, the picture is what was actually shown* — and that is the wording lifted. It is **not** in conflict with [[prop_agent]]'s opposite disposition (*record both rather than smoothing one into the other*): two accounts of an object can both be true, a belief and the thing, whereas an `age_`'s hair field holds one value. Scoped to the permanent fields.

### A reference image is one appearance, not the whole character

From `README.md`, with the measurement in its own table: 16 appearance states with no vision on the call, 8 with the image on every call, *because a model handed a photograph tends to return the one state in the photograph*.

Under v1 this landed at enrich. Under v1.5 it lands **one wave earlier and is unrecoverable**: this lens both sees pixels and fixes the appearance list, and [[states_agent]] at 3.5 sees no images and is bound to that list. The warning is that a photograph makes `states[]` too **short**, never that a short list should be padded — the role prompt cites the cause rule so it cannot be read as licensing uncaused states.

### Count the people in the source against your list

From `world_prompt.md` ## Cast and the naming section's *read the source once more for names you did not mint*. The prompt names the omission failure hard and gives the aliases defence for **identity** — it prescribed no second pass for **completeness**, and omission is invisible from inside the answer because the roster reads complete when nothing in it is wrong.

Worded as a floor measured against the source, which is the exact inverse of a ceiling on an index and does not reopen that retirement. Three sibling prompts already carry the before-you-close self-check ([[narrative_agent]], [[dialogue_agent]], [[scene_agent]]) and that is the shape used.

**Recovered again, because a bullet under a failure heading was not a pass.** v1.5 carried the sentence — *walk the source once more and count the people in it against your list* — as one paragraph in the middle of *How you will go wrong*, and the live run did not do it. It now has its own section before that heading, with a method rather than an instruction: sweep the source front to back asking **is there a body here**, write each one down with its row and the source's own words, then set that list beside the roster and close the difference against three outcomes — already declared, an alias of something declared with the coordinate that taught the resolution, or a person missed.

The distinction that makes it work is the one the failure turns on. The first pass **reads for people**, which is a search, and a search finds the ones who announce themselves. The recount **counts bodies**, which is a sweep, and the question it asks on every row is deliberately not *is this person important* — it is *is there a body*. The worked list in the role prompt is the run's own missing six, at their real coordinates.

### The owner segment is copied, never re-derived

From `output_mandate.md` CANONICAL NAMING. See [[location_agent]] for the full account. Here the collision rule is what makes it bite: disambiguating by meaning produces `cast_ren_smith`, and under that parent `age_ren_adult` claims a `cast_ren` that is either somebody else or nobody.

### Voice is per age — a design change, not only a prompt edit

From `cast_agent.md` *What a state is for*, commit `728f836`: *the hold is per age, since a child and an adult are different people to draw*. Two thirds of this survived — build, height, face, hair and marks are already per `age_`. **Voice was not**: it sat once on the `cast_` entry, giving a character shown at eight and at forty one sound, with [[states_agent]] forbidden from filling the gap and [[dialogue_agent]]'s per-line `tone`/`delivery` explicitly departures from that single baseline.

So the `age_` emit table gains a `voice` row, **present only where the person carries more than one `age_`**. One age keeps voice on the `cast_` alone, because one fact in two places is one fact that can disagree with itself. No code reads `voice`; it is prompt-level throughout.

## Open

- **Which voice a line resolves against.** The `age_` row above says a stage can sound different; nothing tells [[dlgx_agent]] or [[dialogue_agent]] to prefer it. Both read "the `cast_` voice block", and neither is handed the age a line is spoken at. Resolvable — `chrono_index` locates the line and the `age_` spans are declared — but it is a real wiring decision and it is not made.
- **Promotion.** An `xtr_` that [[dialogue_agent]] finds a line for is a mis-tiering. It cannot promote itself; the honest surface is a `dangling` report from a later reading agent, the same shape [[relation_agent]] uses.
- **Crowd composition.** Does a crowd carry a `cul_` edge, or is its dress register written into `appearance` directly? Leaning: `appearance` at declaration, refined by an edge where the source distinguishes.
- **Off-page people — settled.** Someone spoken about who never appears — a dead father, a distant king — is `cast_`, since dialogue and lore both point at them, with **no `age_` and no state**. The role prompt states this flatly rather than as a lean, and so does [[states_agent]], which writes none for them however vividly the source describes how they looked. Leaving it a lean here was what let the states note carry the opposite answer for a while: a state hangs off an `age_`, so *no `age_`* and *no state* are one decision, not two, and any lean that grants the second quietly grants an `age_` this lens would have had to mint.

## Related

[[Pipeline v1.5]] · [[Context Assembly v1.5]] · [[species_agent]] · [[cultures_agent]] · [[states_agent]] · [[dialogue_agent]] · [[relation_agent]] · [[faction_agent]] · [[arc_agent]] · [[Cast is never omitted]] · [[Appearance States]]
