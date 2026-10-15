---
aliases: [cast states, appearance state, state_, states registry, cause, dress_source]
tags: [type/concept, project/story-atom, area/graph-channel]
created: 2026-08-07
updated: 2026-08-08
source: agent_prompts/roles/states_agent.md
---
# Appearance States

A state answers **one** question: *where in this story would this person visibly look different, and why?* 👥

It is not a wardrobe catalogue. And its count is not a quality signal — the cheapest way to raise "states per cast" is to invent appearances the story never shows. See [[A count is not a quality signal]].

## Two lenses, and the split is the design

The single most important structural fact about `state_`, and the one v1 did not have: **authoring an appearance and deciding which frame is in it are different jobs, done in different waves, by different agents.**

| | Lens | Wave | Answers |
|---|---|---|---|
| authored | [[states_agent]] | 3.5 | *what appearances does this story put this person in, and what caused each* |
| assigned | [[state_tracker_agent]] | 7 | *which of those is this frame in* |

The registry is written once, blind to any frame, from the events. Assignment happens after the frames exist, per chunk, against the frames in order. Neither could do the other's job: 3.5 has no frames to look at, and 7 must not invent an appearance to explain a picture it finds inconvenient.

That split is what turned `cause` from a nicety into the load-bearing field. See below.

## The structure

A `state_` is a **node in its own right**, not a leaf on a nested cast object. It carries the person and the life stage as fields and an edge, which is what lets the assigner at wave 7 read the whole registry without walking a tree.

| Field | Contents |
|---|---|
| `cid` | `state_ren_walked_the_sea_wall` — owner-scoped, and the slug names the **cause** |
| `cast_id` · `age_id` | whose, and which life stage it nests under |
| `name` | as [[cast_agent]] declared it at wave 2 |
| `wardrobe` | `headware` · `top` · `bottoms` · `footware`, plus `culture_id` / `faction_id` and `register` |
| `dress_source` | `stated` · `cultural` · `factional` |
| `condition` | what the last few hours did to the garments and to the visible surface of the person |
| `cause` | prose **plus the `chr_` ids that produced it** |
| `carried[]` | `prop_` ids on their person in this state |
| `first_shown` | coordinate |

The four wardrobe slots are the same four [[cultures_agent]] declares its registers in and [[faction_agent]] declares its `attire` in, so a register reads into a state **without translation**. That shape match is the reason cultures sits at wave 1 and states sits after faction. See [[Culture and Dress]].

> [!important] `physiological` is gone, and the rename was the fix
> The field is `condition` now. The old name asked for a body every single time it was read — from the one lens that must not supply one — and what it actually holds never changed: the state of the clothes and of the person's surface, which is a different claim from the state of the body.

## Wardrobe only

The narrowing that arrived with v1.5, and the argument for it is not tidiness.

A `state_` holds what a person is **wearing** and what this moment did to them. It never holds the body: not build, height, face, skin, limbs, covering, scale, proportion, species traits, hair as a physical fact, or any life-stage physiology. Those are owned, and owned earlier — [[species_agent]] writes `general` / `male` / `female` at wave 1, [[cast_agent]] writes the person and their `age_` at wave 2.

> [!warning] The third description is the one that gets drawn
> Two lenses have already agreed on the body by the time this one runs. A state that re-describes it is a **third** description — written last, by the lens with the least authority over it, and read by [[frame_agent]], which composes from `state_`. So the third description is the one that reaches the picture. Paraphrase here does not clutter the graph; it **overrules** two lenses that already settled the question, silently, in the only place anybody renders from.

The test is one question, asked of the person: **would this still be true of them asleep, clean and undressed?** If yes it is the body and it belongs to a lens that has already run. If an event had to happen to make it true, it is a state.

Asked of the *garment* the same question gives the opposite and correct answer, which is why cut vocabulary survives the rule rather than falling foul of it. *High collar*, *wide-leg*, *nipped at the waist* are true of a coat lying flat on a table and false of the collarbone it reveals — they describe the garment's shape and are what make a slot renderable at all.

### Hair is where the line actually runs

Hair sits on both sides of it, and the v1 finding still stands: **hair counts as much as clothing.** The pivotal image of one live source was the same qipao **with the ribbon untied** — a different drawing and a different beat, which comparing garments alone called a duplicate.

That survives the narrowing untouched, because what a state writes is how the hair is *dressed* and what this moment did to it. The same line runs through everything transient and visible.

| This lens writes | This lens must not |
|---|---|
| *hair tied back hard, soaked flat under the hood* | *dark hair, coarse, to the shoulder* — permanent, [[cast_agent]]'s `age_` |
| *cut short since the fire, still ragged where she did it herself* | *she has always worn it short* |
| *bleeding from the temple, blood dried into the collar* | *a scar through the eyebrow* — permanent |
| *mud to the knee, one boot gone* | *long in the leg, heavy through the shoulder* — [[species_agent]]'s baseline |

## `cause` is the load-bearing field, and it now points at events

Two failure modes are symmetrical and **both invisible to a count**:

- **Invented states** — an unseen suitor given court robes, armour *and* a private-chambers robe. Three appearances the story never shows and no shot will ever use.
- **Degenerate states** — two states on one age carrying the same wardrobe. Two rows, one drawing.

So each state carries the story moment that produces it. **If no moment can be named, the state does not exist.**

What changed at v1.5 is what a cause is allowed to *be*. Wave 3 has run by the time this lens does, so `chrono_index` exists and a cause names `chr_0029, chr_0030` rather than gesturing at *the storm*. That is the change that makes states **assignable**: [[state_tracker_agent]] has to decide which state each person is in across a chunk's frames, and it can only do that where a cause resolves to an event it can locate in the cut. A cause written as prose alone is legible to a reader and useless to the assigner.

> [!important] The two v1 flags are gone, and nothing replaced them
> `cast_state_uncaused` and `cast_state_duplicate_appearance` were deterministic checks that read a finished registry and reported what it lacked. They are not in v1.5 and they are not coming back — [[Pipeline v1.5]]'s constraint on the mechanical layer forbids code scoring content, and both flags were exactly that. What replaced them is the naming rule below, which makes the same two faults visible **on sight, with nothing checking them**.

## A state is named for the moment, not for the coat

The naming rule follows from the narrowing and could not have preceded it. While a state was allowed to describe a person, calling one *the oilskin* was at least honest about what it held. Once a state is a wardrobe, a cause and what the last hour did to a surface, a costume name is a name for the wrong thing.

So the slug is the **event or reason the state exists** — and that name is always available, because `cause` is already required.

| | |
|---|---|
| Good | `state_ren_comes_in_from_rain` · `state_ren_after_the_wall` · `state_ren_dressed_to_petition` |
| Bad | `state_ren_oilskin` — names the costume. Two different moments can put someone in the same coat, and then the id cannot tell them apart |
| Bad | `state_ren_2` — a counter, forbidden by the disambiguate-by-meaning rule in [[Canon and Naming v1.5]] |
| Bad | `state_comes_in_from_rain` — it belongs to nobody |

The payoff is that the duplicate-appearance failure becomes legible without a checker:

- two states with the same garments and **different causes** are obviously two drawings — the ids say so, and neither is redundant
- two states with the **same cause** are obviously one state written twice — the ids collide, or nearly, and one of them has to go

Under costume naming both cases read as *two coats*, and the second one — the real duplicate — passes review looking like thoroughness.

> [!important] Owner-scoping is the whole point of this namespace
> The owner segment is the parent's slug without its prefix: `cast_ren` plus *comes_in_from_rain* gives `state_ren_comes_in_from_rain`. Assign that id to `cast_sett` and it is **self-evidently wrong on sight** — no validator, nobody reviewing. A good state name is attractive and travels badly, and an agent authoring forty of them will reach for the one that suits the weather rather than the one that belongs to Ren.

## `dress_source` — where the wardrobe came from

Where the source says nothing about dress — and it usually says nothing — the gap gets filled. The wrong fill is what a harbourmaster wears in the model's memory of harbours. The right fill is the working register of `cul_harbour_idiom`, or `fac_pilots_company`'s attire drawn through its own cultures.

`dress_source` records which of the three answered, per state: `stated` means the page said it and the page wins; `cultural` and `factional` mean it was lifted, and `culture_id` or `faction_id` says from where. The point is that the distinction stays readable for the rest of the pipeline instead of having to be reconstructed by inspection — a STRICT run can be read for how much of its dress was inferred by **reading a field rather than scoring anything**.

A foreign `culture_id` is valid, and has to be stated as valid or an agent facing a disguise either mislabels the idiom as the wearer's own or leaves the pointer off — and a state with no `culture_id` is a person dressed from the model's default. Point it at the culture **actually being worn** and let `cause` say why.

## Extras and crowds never get one

An `xtr_` has exactly one appearance, written into its own entry at declaration; a `crd_` has one collective appearance. Neither has an `age_` to hang a state on, and no `state_` is minted for either. That is the entire point of the tier — a street scene costs a line in a registry, not forty appearance calls.

The same structural argument settles the off-page case, which was open for a while and is now closed: an off-page person — a dead father, a distant king — is declared `cast_` with **no `age_`**, and a state hangs off an `age_`, so there is nothing to hang it on. Where the source describes how such a man was dressed, that stays in the lore and the loss is recorded as a gap. The old lean the other way quietly required minting an `age_` for a man nobody draws, which is [[cast_agent]]'s to mint and would have been a body description besides.

## Measured, before and after

| | cast | states | caused | notes |
|---|---|---|---|---|
| before | 6 | 16 | 0 | an unseen suitor in armour, court robes *and* a private-chambers robe; a servant "at rest" |
| after | 6 | **8** | **8** | one state per character per moment the story actually shows |

Sixteen states described **less** of the story than eight, because two thirds of them were dressing characters for scenes that do not exist. That is the characteristic failure of this lens and it has a name — **the costume range**: five well-observed outfits, each internally coherent, none of which any moment in the story calls for. It reads as thoroughness. It is a lookbook.

Naming for the moment prices that failure honestly, which is the second reason for the rule. A lookbook now has to invent five *moments* to hang five outfits on, and invented moments read as invented in a way invented coats never did.

## Downstream

A frame's `state` value carries `subject_states[]` — `cast_id`, `age_id`, `state_id`, all three — written by [[state_tracker_agent]] at wave 7 and by nothing else. The frame schema's pictorial flags (`appearance_state_jump`, `appearance_age_jump`, `appearance_state_unknown`, `appearance_state_missing`, `appearance_state_age_mismatch`, `appearance_cast_unknown`) are **stamped by the pipeline, never authored**.

The continuity that survives a cut comes from `exit_states`: [[state_tracker_agent]] is the one chained lens in the system, and chunk N+1 is assembled only after chunk N has returned, precisely so the closing appearance of one chunk is the opening appearance of the next. Without it every chunk resets to whatever `state_` looked most apt in isolation and **the coat comes back because nothing said it had gone.**

## Related

[[states_agent]] · [[state_tracker_agent]] · [[cast_agent]] · [[species_agent]] · [[cultures_agent]] · [[faction_agent]] · [[frame_agent]] · [[Culture and Dress]] · [[Canon and Naming v1.5]] · [[A count is not a quality signal]]
