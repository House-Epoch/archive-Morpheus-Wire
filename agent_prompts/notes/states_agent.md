---
aliases: [states agent, states_agent, appearance states, wardrobe lens, state_]
tags: [type/agent, project/story-atom, plan/v1.5, wave/3.5]
created: 2026-08-08
updated: 2026-08-09
wave: 3.5
kind: compose
namespace: state_
model: grok-4.3
---
# states_agent

> **The prompt itself:** [[prompts/states_agent|what this lens is actually sent]] — the role prompt verbatim, its scope overlays, its worked example, and which registries reach it in which segment. This note says why; that one says what.

Wave 3.5. Grouped, parallel with arc, viewer and movement. Authors every appearance the story puts a person in. 🧥

> [!abstract] Why it moved out of wave 3
> Wardrobe draws on **three** sources, and a state cannot be written until all three exist:
> - the **culture register** from [[cultures_agent]] — the four shared slots, wave 1
> - the **faction attire** from [[faction_agent]] — wave 3, which is precisely why this lens could not stay in wave 3 beside it
> - **what the source states on the page** — always available, always first in priority
>
> Run states and faction as siblings and the factional path silently degrades to genre memory: a pilot dressed from the model's memory of pilots rather than from `fac_pilots_company`. One extra sequential step closes it. The `chr_` set arriving with wave 3 is a second dividend — see `cause`, below.

## Role

Answers **what is this person wearing at each moment the story visibly changes them**. The wardrobe, the condition it and they are in, and why. One entry per appearance, each nested under an `age_` and attached to exactly one person. Never the body underneath — that was described twice before this lens ran, and this lens does not describe it a third time.

> [!important] A `state_` is a difference in physical appearance, and nothing else
> A wig on, a jacket off, a swimsuit, dressed for work, soaked through, in armour, hair cut. It is what a renderer needs in order to draw the same person differently. It is **not** an emotional state, **not** an activity and **not** a position in a room: [[blocking_agent]] owns where somebody stands, [[movement_action_agent]] owns what they are doing, [[arc_agent]] and the dialogue own what they feel, and none of the three changes the drawing. The test is asked of the picture — **if the person's appearance would be identical, it is not a state** — and two entries differing only in mood or only in location are one state. Stated here, in [[cast_agent]] where the names are declared, and in [[state_tracker_agent]] where they are pinned; the three have to agree or the namespace means something different at each wave.

The boundary with [[cast_agent]] is exact and both prompts state it. Cast declares the state **names** — *high forest party*, *in the rain*, *after the fire* — the cause in a phrase, and which `age_` each hangs under. This lens writes each one out in full. Nothing new is declared; the list is fixed at wave 2 and this lens honours it.

That rule now cuts both ways. Where cast hands over two names that are the **same appearance** — the live run's *at the rail above the party* and *at the Twin Moon Falls overlook*, one character, one set of clothes — this lens cannot merge them, delete one, or invent a difference to justify both. It writes both, honestly, and says in the second `cause` that it is the first appearance at another moment. Two entries whose wardrobe and condition come out word for word identical is the readable form of a wave-2 mis-declaration; smoothing them into two distinct outfits is what buries it, and that is the costume-range failure entered through a different door.

A state now also records **which of the three sources dressed it**, in `dress_source`. That distinction stays readable for the rest of the pipeline: a wardrobe lifted from a register is a different kind of claim from one the page supplied, and the difference should never have to be reconstructed by inspection.

## Wardrobe only — the body is described twice before this lens runs

A `state_` holds **what a person is wearing and what this moment did to them**. It never holds the body itself: not build, height, face, skin, limbs, covering, scale, proportion, species traits, hair as a physical fact, or any life-stage physiology. Those are owned, and owned earlier.

| Lens | Wave | Owns |
|---|---|---|
| [[species_agent]] | 1 | `baseline_form` — the body a typical adult of the kind has — plus `variation`, `capabilities`, `limits`, `sensory` and `life_stages[]` |
| [[cast_agent]] | 2 | the individual person, their `genotype` pointer, and the `age_` life stages their body passes through |
| **this lens** | 3.5 | what is on that body in this appearance, and what has happened to its surface |

> [!warning] The third description is the one that gets drawn
> Two lenses have already agreed on the body by the time this one runs. A state that re-describes it is a **third** description — written last, by the lens with the least authority over it, and read by [[frame_agent]], which composes from `state_`. So the third description is the one that reaches the picture. The rule is not that paraphrase is untidy. It is that paraphrase **overrules** two lenses that already settled the question, silently, in the only place anybody renders from.

### Hair, and the line that actually needs care

Hair is where this boundary gets crossed, because it sits on both sides of it. [[Appearance States]] settled long ago that **hair counts as much as clothing** — the pivotal image of one live source was the same qipao with the ribbon untied, which is a different drawing and a different beat. That stays true and it is not a body description, because what is written is how the hair is **dressed** and what this moment did to it. The same line runs through everything else transient and visible: wet, bleeding, mud-caked, bandaged. The **surface** of a person in this moment is this lens's; the body under it is not.

| This lens writes | This lens must not |
|---|---|
| *hair tied back hard, soaked flat under the hood* | *dark hair, coarse, to the shoulder* — a permanent fact, [[cast_agent]]'s `age_` |
| *cut short since the fire, still ragged where she did it herself* | *she has always worn it short* |
| *bleeding from the temple, blood dried into the collar* | *a scar through the eyebrow* — permanent, [[cast_agent]]'s |
| *mud to the knee, one boot gone* | *long in the leg, heavy through the shoulder* — [[species_agent]]'s baseline or [[cast_agent]]'s age |

The test is one question: **would this still be true of them asleep, clean and undressed?** If yes, it is the body and it belongs to a lens that has already run. If an event had to happen to make it true, it is a state.

## Reads

| # | Item |
|---|---|
| 1 | generic system framing |
| 2 | the normalized source — read for what is **described on the page**, not as the first authority on dress |
| 3 | wave-1 registries — `cul_` with its registers, `aes_`, `vis_`, `spc_` |
| 4 | wave-2 registries — `cast_` with its declared state names and causes, `loc_`, `prop_` |
| 4b | `dialogue_extract` — every `dlg_`; `authored_dialogue` — every `dlgx_` from wave 3.2, empty under STRICT |
| 5 | wave-3 registries — `fac_` with its `attire`, `rel_`, `chrono_index` |
| 7 | **role prompt** — the narrowing to wardrobe, provenance, cause, the costume-range failure |
| 8 | output mandate |
| 9 | the slice — the cast list this call covers |
| 10 | the ask — one line |

**What it actually needs.** `cast_` · `cul_` · `fac_` · `chr_` · the source. `cast_` says whose states these are, which `age_` each nests under, and fixes the list so nothing is invented. `cul_` and `fac_` are the two registers a wardrobe is **lifted** from where the page is silent, which it usually is. `chr_` supplies the events that *cause* states — the squall, the fire, the crossing — and it is the reason the cause field is now a pointer rather than a description. The source is what outranks both registers wherever it actually speaks. `prop_` supports `carried[]` and nothing else here turns on it; `aes_` keeps the wardrobe inside the register the whole piece is made in, because an oilskin under a register where nothing is allowed to shine is not the same garment as an oilskin under one where wet things are the brightest thing in the picture. The register names qualities and never a way of making pictures — see [[aesthetic_agent]] — so this lens takes what is stated and infers no medium behind it.

`spc_` is read for a different reason from the rest: not so a body can be written here, but so the body already written elsewhere is not written again. A kind whose covering *is* its skin has a wardrobe question this lens still has to answer, and answering it correctly starts with knowing what [[species_agent]] already said.

## Emits

One `state_registry`.

| Field | Contents |
|---|---|
| `state_id` | `state_ren_comes_in_from_rain` — named for the moment, and **belongs to exactly one person** |
| `cast_id` | whose |
| `age_id` | the life-stage it nests under |
| `name` | as cast declared it |
| `wardrobe` | four slots plus provenance — see below |
| `dress_source` | `stated` · `cultural` · `factional` |
| `condition` | what the last few hours did to the garments and to the visible surface of the person — soaked, torn, singed, mud to the knee, bleeding, hair cut short, exhaustion legible in how they stand. **Never the body under it** |
| `cause` | free prose **plus the `chr_` ids that caused it.** The load-bearing field |
| `carried[]` | `prop_` ids on their person in this state |
| `first_shown` | coordinate |

`condition` was called `physiological`, and the name was doing real damage — it asked for a body every time it was read, from the one lens that must not supply one. What it holds has not changed: the condition of the clothes and of the person's surface, which is a different claim from the condition of the body.

### `wardrobe` — four slots and where they came from

| Slot | Contents |
|---|---|
| `headware` | hat, hood, wrap, bare |
| `top` | everything above the waist, layered outward |
| `bottoms` | everything below |
| `footware` | boots, wrapped, bare |
| `culture_id` | present where the dress is a `cul_` register |
| `faction_id` | present where it is a `fac_` attire |
| `register` | which occasion register — everyday · working · formal · mourning |

These are the same four slots [[cultures_agent]] declares its registers in and [[faction_agent]] declares its `attire` in, so a register or an attire reads into a state **without translation** — nothing is mapped at read time, because the shapes already match. That contract is the whole reason cultures sits at wave 1, and the reason this lens sits after faction.

> [!warning] A `state_` belongs to one person
> `state_ren_comes_in_from_rain` on the wrong character is invalid however well the moment fits. A good state name is attractive, and an agent authoring forty of them will reach for the one that suits the weather rather than the one that belongs to Ren.

## Canon

One owned namespace. Every id carries the person it belongs to, and every slug names the moment that produced the state.

| | |
|---|---|
| Prefix · form | `state_<owner>_<slug>` · owned by a `cast_` · the slug names the **cause** |
| Good | `state_ren_comes_in_from_rain` · `state_ren_after_the_wall` · `state_ren_dressed_to_petition`, all owned by `cast_ren` |
| Bad | `state_ren_oilskin` — names the costume, not the moment; `state_comes_in_from_rain` — it belongs to nobody; `state_ren_comes_in_from_rain` under `cast_sett` — it belongs to somebody else; `state_ren_2` — a counter, forbidden by the disambiguate-by-meaning rule |
| Tags | `wave/3.5` `kind/compose` `dress_source/stated·cultural·factional` `authored_by/states_agent` `locked/` |

> [!important] Owner-scoping is the whole point of this namespace
> The owner segment is the parent's slug without its prefix: `cast_ren` plus *comes_in_from_rain* gives `state_ren_comes_in_from_rain`. Assign that id to `cast_sett` and it is **self-evidently wrong on sight** — no validator, no check, nobody reviewing. A good state name is attractive and travels badly, and an agent authoring forty of them will reach for the one that suits the weather. This is the failure class v1 had to keep warning against; the convention kills it by construction.

Full grammar: [[Canon and Naming v1.5]].

## Prompt engineering

### Nested under an age, before anything else is true

A `state_` hangs off an `age_` because a person looks different at eight and at forty before wardrobe, weather or injury enter it. Height, build and permanent marks live on the age, written at wave 2 against a `baseline_form` written at wave 1; the coat, the exhaustion and the wet hair live on the state. Mixing them produces a character whose scar is as negotiable as their coat — and, run the other way, a coat as permanent as a scar.

### A state is named for the occasion — not for the coat, and not for the spot

The naming rule follows from the narrowing and could not have preceded it. While a state was allowed to describe a person, naming one *the oilskin* was at least honest about what it held. Once a state is **not** a costume — once it is a wardrobe, a cause, and what the last hour did to a surface — a costume name is a name for the wrong thing.

So the slug is the **occasion or event that produced the appearance**. That name is always available, because `cause` is already required: a state with no nameable story moment does not exist at all.

| | |
|---|---|
| Good | `state_ren_comes_in_from_rain` · `state_ren_after_the_wall` · `state_ren_dressed_to_petition` · `state_bok_high_forest_party` |
| Bad | `state_ren_oilskin` — names the costume. Two different moments can put someone in the same coat, and then the id cannot tell them apart |
| Bad | `state_bok_at_the_rail_above_the_party` — names the **spot**, which [[location_agent]] owns and [[blocking_agent]] pins, and makes no claim about appearance at all. Minted for real, across the whole cast, on the live run |
| Bad | `state_ren_2` — a counter, and [[Canon and Naming v1.5]] forbids disambiguating by number for the same reason `cast_ren_1` is forbidden |

The wording moved from *moment* to *occasion or event that changed how they look*, because *moment* was satisfied by the position names above — the run obeyed the old rule exactly and produced a registry of blocking. The anti-costume half is unchanged; what is added is that a map reference is not a name either.

The payoff is that the **duplicate-appearance** failure becomes visible on sight, with nothing checking it:

- two states with the same garments and **different causes** are obviously two drawings — the ids say so, and neither is redundant
- two states with the **same cause** are obviously one state written twice — the ids collide, or nearly, and one of them has to go

Under costume naming both cases read as *two coats*, and the second one — the real duplicate — passes review looking like thoroughness.

### `cause` now points at an event, not at a mood

Wave 3 has run, so `chrono_index` exists and a cause can name `chr_0118` rather than gesturing at *the storm*. This is the change that makes states **assignable** later: [[state_tracker_agent]] at wave 7 has to decide which state each person is in across a scene's frames, and it can only do that when a state's cause resolves to an event it can locate in the cut. A cause written as prose alone is legible to a reader and useless to the assigner.

Directive: *name the `chr_` ids that put them in this appearance. If no event accounts for it, it is not a state — it is a costume idea.*

### The failure: the costume range

The characteristic failure of this lens. It produces five well-observed outfits, each internally coherent, none of which any moment in the story calls for. It reads as thoroughness. It is a lookbook, and every frame that reaches for it will be dressing a scene that does not exist.

Directive: *work from the events, not from the person — find the moments where they visibly differ, then describe those.* Five states is not better than two; see [[A count is not a quality signal]]. Naming for the moment prices this failure honestly: a lookbook has to invent five moments to hang five outfits on, and invented moments read as invented in a way invented coats never did.

### The second failure: genre memory instead of a register

Where the source says nothing about dress — and it usually says nothing — the gap gets filled. The wrong fill is what a harbourmaster wears in the model's memory of harbours. The right fill is the working register of `cul_harbour_idiom`, or `fac_pilots_company`'s attire drawn through its own `cultures[]`.

`dress_source` is what keeps that honest. `stated` means the page said it and the page wins. `cultural` and `factional` mean it was lifted, and the `culture_id` or `faction_id` says from where. [[assistant_agent]]'s gate report can then see exactly where the source was silent, and a STRICT run can be read for how much of its dress was inferred by reading a field rather than scoring anything.

### The third failure: mood written into `condition`

The wrong entry rarely announces itself in the wardrobe slots. It announces itself in `condition`, where *tense across the shoulders because he has not said it yet* sits comfortably beside *stiff at the shoulders because the oilskin has set* and reads exactly like it. One is a drawing; the other is a feeling that looks like one.

Exhaustion belongs in `condition` when it is legible in how somebody stands, and that is the line: legible. Apprehension is not, because it looks like nothing and a picture cannot carry it.

Directive: *every clause of a state has to survive the question — what does this make me draw differently? If the answer is nothing, it belongs to a lens running beside you.*

### The fourth failure: the body, described a third time

The one the narrowing above exists to stop, and the one that reads most like diligence. An entry that opens *tall, broad through the shoulder, dark hair to the jaw* before it gets to the coat looks more complete than one that starts at the coat — and every word of it was already written by [[species_agent]] at wave 1 and [[cast_agent]] at wave 2.

It is not a tidiness problem. [[frame_agent]] composes from `state_`, so the third description is the one that reaches the picture, and it was written by the lens with the least claim on it.

Directive: *write what is on them and what happened to them. If it would still be true of them asleep, clean and undressed, it is not yours.*

### Extras and crowds never reach this agent

An `xtr_` has exactly one appearance, written into its own entry at declaration, and a `crd_` has one collective appearance. Neither has an `age_` to nest under, and no `state_` is ever minted for either. That is the entire point of the tier — a street scene costs a line in a registry, not forty appearance calls. See [[cast_agent#Three tiers, and the line between them is cost]].

## Must not

- ❌ **describe, infer or restate the body** — build, height, face, skin, limbs, covering, scale, proportion, species traits, hair as a physical fact, any life-stage physiology. [[species_agent]] wrote `baseline_form` at wave 1 and [[cast_agent]] wrote the person and their `age_` at wave 2; a third description written here is the one that gets drawn
- ❌ name a state for its costume, for where the person is standing, or with a number — `state_ren_oilskin`, `state_bok_at_the_rail_above_the_party`, `state_ren_2`. The slug is the occasion that changed how they look
- ❌ write a mood, an intention or an activity into `condition` — a clause that changes no drawing belongs to another lens
- ❌ merge, drop or rename two cast-declared names that turn out to be one appearance — write both and let the duplication show
- ❌ declare a person, or add a state cast did not name — [[cast_agent]]
- ❌ record permanent facts — height, build and scars belong on an `age_`, at wave 2
- ❌ mint any state for an `xtr_` or a `crd_` — the tier exists to forbid exactly that
- ❌ declare or describe a prop — [[prop_agent]]; `carried[]` points only
- ❌ author or edit a culture register — [[cultures_agent]] owns `cul_`
- ❌ author or edit a faction attire — [[faction_agent]] owns `fac_`
- ❌ author an event to justify a cause — [[chrono_agent]] owns `chr_`
- ❌ decide which state a given frame uses — [[state_tracker_agent]] assigns at wave 7
- ❌ say what the change of appearance *means* — [[arc_agent]] points at these via `states_crossed[]`

## Recovered from v1

Five rules v1 learned against live output, dropped in the v1.5 demolition, and reapplied to the role prompt. Full record in `docs/v1_rules_recovered.md`.

### Cut vocabulary is protected

From `cast_agent.md` *Wardrobe is the garment, never the person*, stated as a design constraint on the body rule itself in commit `096d86b`: *cut vocabulary is explicitly protected … so the rule must not train them out*. v1.5's body prohibition is **harder** than v1's, and it shipped without the counterweight — so this is the counterweight to this lens's own hardening, not a contradiction of it.

*High collar*, *wide-leg*, *shoulder panels*, *nipped at the waist*, *loose through the chest* describe the **garment's shape** and are what make a slot renderable. The file's own test — *would this still be true of them asleep, clean and undressed?* — is asked of the **person** and gives no clean answer for any of them, so the prompt now says to ask it of the garment: true of a coat lying flat on a table, false of the collarbone the coat reveals.

Note the deterministic `wardrobe_body_words` check that was tuned to allow this vocabulary is retired with `normalize.py` and does **not** come back. Prose only.

### Wardrobe absence language

From `cast_agent.md` ## Wardrobe absence language. Name what is worn or give a concrete absence phrase — *bare head*, *no headwear* — never the bare word `none`, and nothing about the hair that head carries. The second half is where the measured failure landed and it is now also a body-boundary violation under this lens's own rule, so the two halves reinforce each other.

The argument is [[atmosphere_agent]]'s, from commit `ef90024`: a blank field reads as *not considered* and draws the same either way, so nothing downstream can tell a deliberate bare head from a slot that was skipped. v1.5 gave vocabulary for `headware` and `footware` and nothing for `top` or `bottoms`.

### Codes, taboos and markers bind the wearer

From `cast_agent.md` ## Culture ### Rules. [[cultures_agent]] **declares** both halves — `markers[]`, and taboo folded into `definition` — and nothing bound the consumer to either. This lens is the only one that puts a garment on a person, so it is the only place a code can be honoured or spent, and it never used the words *marker* or *taboo*.

A marker is the most legible thing in a shot after the silhouette, and a model reaching for a striking detail will spend a mourning cord as decoration — after which the code means nothing anywhere in the piece. The must-not *author or edit a culture register* is correct and survives; the new text says plainly that spending a marker is not editing one.

### A foreign `culture_id` is valid

From `cast_agent.md` ## Culture ### Rules, commit `56514f8`: *wearing another culture's dress is a story move … so a foreign id passes; an id pointing at no declared culture does not.* A disguise, an exile, a marriage, a gift, a uniform issued by somebody else's army — point `culture_id` at the culture **actually being worn** and let the `cause` say why.

Without the permission stated, an agent facing a disguise either mislabels the idiom as the wearer's own or leaves the pointer off, and a state with no `culture_id` is a person dressed from the model's default. It survived only in [[Culture and Dress]], which no agent reads.

### The owner segment is copied, never re-derived

From `output_mandate.md` CANONICAL NAMING. See [[location_agent]] for the full account. Here the parent registry is **in front of this lens** — `cast_` is a read — so the copy is available and the failure is purely one of procedure.

## Open

- **Does a state need a span?** A `chr_` range for how long the person is in it. Lean: **`first_shown` plus the `cause` events only** — wave 7 assignment resolves the rest, and a span would be a third place presence is tracked.
- **Fan-out.** Forty characters at three states each is a hundred and twenty appearances in one call. Lean: keep it single-call for v1.5 and measure; if it thins, the shape is one call per `cast_`, same prompt and namespace.
- **Off-page people — settled: no.** A dead father, a distant king, anyone spoken about who never appears. The old lean here was *yes where the source describes how he was **dressed***, and the role prompt says **write none**, so one of the two had to go. The role prompt is right, and for a structural reason rather than a taste one: an off-page person is declared `cast_` with **no `age_`**, a state hangs off an `age_`, and there is nothing to hang it on. [[cast_agent]] also names no state for them, and this lens invents none — the list is fixed at wave 2 either way. So the dress described in a line of lore stays in the lore, and where that reads as a loss it is recorded as a gap. The old lean quietly required minting an `age_` for a man who never appears, which is `cast_agent`'s to mint and would have been a body description of a person nobody draws.
- **Shared states.** Two guards in the same uniform. Not a shared `state_` — either they are extras, or they each get their own entry citing the same `fac_` attire.

## Related

[[Pipeline v1.5]] · [[Context Assembly v1.5]] · [[species_agent]] · [[cast_agent]] · [[cultures_agent]] · [[faction_agent]] · [[chrono_agent]] · [[state_tracker_agent]] · [[frame_agent]] · [[arc_agent]] · [[assistant_agent]] · [[Appearance States]] · [[Culture and Dress]] · [[A count is not a quality signal]]
