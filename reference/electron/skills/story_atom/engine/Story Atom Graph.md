# Story Atom — Graph Catalogue

> **What this is.** Every node namespace the pipeline mints, every field on it, organised by the wave that emits it. Built for handing to an agent: one contiguous block per namespace, verbatim field names, no invention.
>
> **Where it comes from.** `agent_prompts/notes/<agent>.md` (the source of truth for what each agent emits) and `storyatom/waves/spec.py::AGENTS` (the machine-readable roster). Generated 2026-08-14.
>
> ⚠️ **`schemas/*.json` is retired v1.** `beats` / `cut` / `frames` / `scenes` / `story_atom` describe the world→story→enrich→scenes→beats→frames cascade that `storyatom/pipeline.py` ran. Nothing in v1.5 reads them. They are history, not contract. Only `species_enum.json` is live.

---

## How to read this

Each block is one **node namespace** — the atomic unit the graph stores. The header line says who mints it, at which wave, in what mode, on which model. The table is every field, expanded to leaves with dotted paths.

A field marked ⚠️ is one where the note contradicts itself, leaves the shape unstated, or names a field in one section that its own Emits table omits. Every one of those is collected again in §7 as a work list.

**Ownership is the load-bearing invariant.** No two agents claim the same namespace prefix — that is what makes a fully parallel wave safe. At wave 7, one lens owns one *field*, one level down.

---

## Legend

```
 ●  minted        a node this agent creates and owns
 ◐  patched       a field written onto a node another agent minted
 ○  embedded      a value nested inside a node; not a node, has no id
 ◇  plan          a fan-out unit; nothing in the graph points at it
 ⚠️  contested     note contradicts itself, or shape is unstated
 ␀  retired       documented but removed from the live roster

 ref → x_         holds an id in namespace x_
 coordinate       a source row pointer, e.g. r0412 or (r0412–r0428)
```

---

## 1 · The wave map

```
  SOURCE  ── coordinate-normalized rows (r0001 … rNNNN) ────────────────────┐
                                                                            │
  W1   registries · read the source whole · SEES PIXELS                     │
       ● syn_   what the story is                                           │
       ● aes_   the look, as qualities                                      │
       ● vis_   the look, as an executable palette                          │
       ● cul_   ways of living → the four wardrobe slots                    │
       ● spc_   kinds of being → life stages                                │
                                                                            │
  W2   declare the entities · SEES PIXELS                                    │
       ● cast_ ● age_        who, and at what life stage                     │
       ● loc_  ● subloc_     where, wrapped orbital + radial                 │
       ● prop_ ● mode_       what is handled, and in what condition          │
                                                                            │
  W2.5 ● dlg_               everything the source says was said              │
                                                                            │
  W3   ● chr_ ● lane_       THE INDEX — the motion of the story              │
       ● rel_               who stands how to whom                           │
       ● fac_               organised groups → attire                        │
       ● nar_ ● ke_ ● cfl_  threads, key events, conflicts                   │
       ● thm_               themes + showcases                               │
       ● lore_              history, standing conditions, limits             │
                                                                            │
  W3.2 ● dlgx_              AUTHORED dialogue · gated: STRICT runs it not at all
       ◇ exchange           roster plan — fan-out unit, mints nothing        │
                                                                            │
  W3.5 ● arc_               per cast_ · how they change                      │
       ● vw_                per chr_ · what the audience knows               │
       ● mov_               per chr_ · motion in 3 phases  ──────────────┐   │
       ● state_ ● state_trigger_  appearance, wardrobe, condition       │   │
       ● xtr_ ● crd_        extras and crowds                            │   │
                                                                         │   │
  W4   THE CONTAINER — one branch fires, by scope                        │   │
       ● scene_   film        ● page_   comic       ● cut_   trailer     │   │
                                                                         │   │
  W5   ● beat_ ● evt_  film   ● panel_  comic       (trailer: skipped)   │   │
                                                                         │   │
  W6   ● frame_        THE PICTURE · deepseek · per-chunk ◀──────────────┘   │
                       under comic the panel_ IS the picture                 │
                                                                             │
  W7   FOUR LENSES over one chunk · disjoint fields · no merge step           │
       ◐ blocking_agent   → position · bearing     (handoff: boundary_frame)  │
       ◐ atmosphere_agent → light · weather (+hour shadow air mood …)         │
       ◐ sfx_agent        → sound  (ambience effects voice_treatment …)       │
       ␀ state_tracker_agent — REMOVED (P10). Continuity is now a graph walk: │
         frame/panel → unit → chr_ → state_                                   │
                                                                             │
  W8   ● package_agent · MECHANICAL, never LLM-dispatched                     │
       ● media_  hub per picture                                              │
       ● image_  gen-ready still prompt      ◀── THE IMAGE PROMPT             │
       ● sound_  ambience, perspective, voice                                 │
       ● video_  per-frame motion leaf                                        │
       ● comic_page_  one ready comic sheet  ◀── THE PAGE PROMPT              │
                                                                             │
  W9   ◐ clip_planner_agent → video_clip_plan_v2
  W10  ◐ video_acting_agent → video_acting_plan_v2
  W11  ◐ video_motion_agent → video_motion_plan_v2 ──── THE VIDEO PLAN ────────┘
```

**Scope branches.** Waves 4, 5, 6 and 7 fan out over the *same* container — the scope's wave-4 one.

| Scope | Wave 4 | Wave 5 | Wave 6 | evt_ → picture ratio |
|---|---|---|---|---|
| film scopes | `scene_` | `beat_` + `evt_` | `frame_` | 1 : 1–3 |
| comic | `page_` | `panel_` | *panel is the picture* | 1 : 1 |
| trailer | `cut_` | *skipped* | `frame_` | 1 : 1 |

---

## 2 · Roster — all dispatched agents

| Wave | Agent | Kind | Mints / patches | Model | Fan-out | Over | Load-bearing input |
|---|---|---|---|---|---|---|---|
| 1 | `synopsis_agent` | interpret | `syn_` | grok-4.3 | none | — | source |
| 1 | `aesthetic_agent` | interpret | `aes_` | grok-4.3 | none | — | source |
| 1 | `visuals_agent` | interpret | `vis_` | grok-4.3 | none | — | source |
| 1 | `cultures_agent` | interpret | `cul_` | grok-4.3 | none | — | source |
| 1 | `species_agent` | declare | `spc_` | grok-4.3 | none | — | source |
| 2 | `cast_agent` | declare | `cast_` `age_` | grok-4.3 | none | — | source · `cul_` `aes_` `spc_` |
| 2 | `location_agent` | declare | `loc_` `subloc_` | grok-4.3 | roster→each | `loc_` | source · `cul_` `aes_` `vis_` |
| 2 | `prop_agent` | declare | `prop_` `mode_` | grok-4.3 | none | — | source · `cul_` `aes_` |
| 2.5 | `dialogue_agent` | extract | `dlg_` | grok-4.3 | none | — | source · `cast_` |
| 3 | `chrono_agent` | index | `chr_` `lane_` | grok-4.3 | none | — | source · `cast_` `loc_` `prop_` `dlg_` · scope |
| 3 | `relation_agent` | extract | `rel_` | grok-4.3 | none | — | source · `cast_` `dlg_` |
| 3 | `faction_agent` | declare | `fac_` | grok-4.3 | none | — | source · `cast_` `cul_` |
| 3 | `narrative_agent` | compose | `nar_` `ke_` `cfl_` | grok-4.3 | none | — | source · `cast_` `loc_` `prop_` `dlg_` |
| 3 | `thematic_agent` | interpret | `thm_` | grok-4.3 | none | — | source · `prop_` `loc_` `dlg_` |
| 3 | `lore_agent` | interpret | `lore_` | grok-4.3 | none | — | source · `loc_` `prop_` `cul_` `dlg_` |
| 3.2 | `dlgx_agent` ⛨ | compose | `dlgx_` | grok-4.3 | roster→each | exchange | `cast_` `dlg_` `chr_` `rel_` `cfl_` |
| 3.5 | `arc_agent` | interpret | `arc_` | grok-4.3 | per entity | `cast_` | `rel_` `chr_` `cast_` `dlg_` `dlgx_` `fac_` |
| 3.5 | `viewer_agent` | interpret | `vw_` | grok-4.3 | none | — | `chr_` `nar_` `dlg_` `dlgx_` `lore_` |
| 3.5 | `movement_action_agent` | compose | `mov_` | grok-4.3 | per entity | `chr_` | `chr_` `loc_` `cast_` `rel_` |
| 3.5 | `states_agent` | compose | `state_` `state_trigger_` | grok-4.3 | none | — | `cast_` `age_` `cul_` `fac_` `lane_` `chr_` `prop_` `mov_` · source |
| 3.5 | `presence_agent` | compose | `xtr_` `crd_` | grok-4.3 | none | — | `chr_` `lane_` `cast_` `spc_` `loc_` `subloc_` `dlg_` · source |
| 4 | `scene_agent` | compose | `scene_` | grok-4.3 | none | — | `syn_` `chr_` `nar_` `ke_` `arc_` `vw_` · scope |
| 4 | `cuts_agent` | compose | `cut_` | grok-4.3 | none | — | same as scene_agent |
| 4 | `page_agent` | compose | `page_` | grok-4.3 | none | — | same as scene_agent |
| 5 | `beat_agent` | compose | `beat_` `evt_` | **deepseek-v4** | per entity | `scene_` | `scene_` `chr_` `dlg_` `dlgx_` `mov_` `nar_` |
| 5 | `panel_agent` | compose | `panel_` | **deepseek-v4** | per entity | `page_` | `page_` `chr_` `dlg_` `dlgx_` `mov_` |
| 6 | `frame_agent` | render | `frame_` | **deepseek-v4** | per chunk | container | `beat_` `evt_` `panel_` `mov_` `loc_` `subloc_` `state_` `dlg_` `dlgx_` `vis_` |
| 7 | `blocking_agent` | render | ◐ `position` `bearing` | grok-4.3 | per chunk | container | `frame_` `panel_` `mov_` `loc_` `subloc_` · source |
| 7 | `atmosphere_agent` | render | ◐ `light` `weather` | grok-4.3 | per chunk | container | `frame_` `panel_` `aes_` `vis_` `chr_` |
| 7 | `sfx_agent` | render | ◐ `sound` | grok-4.3 | per chunk | container | `frame_` `panel_` `mov_` `dlg_` `dlgx_` `aes_` |
| 8 | `package_agent` | render | `media_` `image_` `sound_` `video_` | — mechanical | none | — | `frame_` `panel_` `dlg_` `dlgx_` `mov_` `state_` `chr_` |
| 9 | `clip_planner_agent` | render | ◐ `video_clip_plan_v2` | grok-4.3 | per chunk | container | `video_` `media_` `image_` `sound_` `frame_` `panel_` `scene_` `page_` `cut_` `mov_` `spk_` `dlgx_` `aes_` `cast_` |
| 10 | `video_acting_agent` | render | ◐ `video_acting_plan_v2` | grok-4.3 | per chunk | container | same as clip planner |
| 11 | `video_motion_agent` | render | ◐ `video_motion_plan_v2` | grok-4.3 | per chunk | container | same as clip planner |

⛨ = freedom-gated. Under STRICT, `agents_for("3.2")` returns an empty list — no call is made at all, and the emptiness of `dlgx_` is how a STRICT run is verified.

**Outside the wave model:** `assistant_agent` mints nothing and is invoked by a person, never dispatched.

**Chunk handoffs** — what one fan-out unit inherits from the unit before it:

| Handoff | Who | Forces chained execution? |
|---|---|---|
| `none` | `atmosphere_agent`, `sfx_agent` | no — fully parallel |
| `boundary_frame` | `blocking_agent` | no — wave 6 wrote it before wave 7 opened |
| `exit_state` | ␀ `state_tracker_agent` (removed) | yes — needs the predecessor *call's* answer |

---

## 3 · The catalogue

### Wave 1 — the registries

Read the source whole. These two waves are the only ones that see pixels: an image supplied with the project is read **natively** here. From wave 2.5 on, an image has become nodes.

#### ● `syn_` — story synopsis
*minted by* `synopsis_agent` · wave `1` · kind `interpret` · model `grok-4.3`

| Field | Type / values | Meaning |
|---|---|---|
| `cid` ⚠️ | const `syn_main` | the id is a constant, not a title and not a counter |
| `premise` | prose | the situation and the pressure inside it — what this story *is*, not what it does |
| `follows` | prose | who it is with, in the source's own words, and whose account we are inside |
| `turns_on` | prose | what the story is weighing: what is asked, of whom, what answering costs either way |
| `changes` | prose | what is different at the end that was not true at the start. **The difference, never the route** |
| `costs` | prose | what the change takes, and from whom |
| `ends_on` | prose | the condition the piece closes in — what is *true* when it stops, not what happens last |
| `not_this` | prose | the story this will be mistaken for. At least two refusals |

Explicitly absent by design: no `evidence[]`, no `extent`, no `edges`, no `kind`, no coordinate range.

> ⚠️ `cid` is the only wave-1 id field not named `<prefix>_id` (cf. `aes_id`, `vis_id`, `cul_id`).

#### ● `aes_` — aesthetic register (the look, as qualities)
*minted by* `aesthetic_agent` · wave `1` · kind `interpret` · model `grok-4.3`

| Field | Type / values | Meaning |
|---|---|---|
| `aes_id` ⚠️ | `aes_main` | one per piece; plural only for a piece that deliberately changes register partway |
| `register` | prose, one line | the whole look said in one breath. No medium, no reference |
| `qualities[]` | array\<object\> | three to five qualities that together **are** this look |
| `qualities[].name` | unstated | the quality in plain words — *light comes from living things, never from fixtures* |
| `qualities[].shows_as` | unstated | the observable any picture of this world would have to contain |
| `period_characteristics` | unstated | what the era looks like *as a made object* — how things are joined, finished, ornamented, mended, worn |
| `advancements` | unstated | what this world can **do** and therefore make: tools, light sources, transport, textiles, printing, joinery |
| `principles[]` | array | the rules it runs on, read for how they show |
| `restraint` | unstated | what this look explicitly refuses — at least three refusals; a quality it will not have, never a technique |
| `evidence[]` | array\<coordinate range\> | ranges the reading rests on |
| `kind` | enum: `stated` · `implied` | attestation of the claim |

Removed, do not re-add: `references[]`, `medium_affordances`.

> ⚠️ Cardinality contradicts itself — Emits says "exactly one per piece", the same row and the Open section permit several.

#### ● `vis_` — visual spec (the executable half of the look)
*minted by* `visuals_agent` · wave `1` · kind `interpret` · model `grok-4.3`

| Field | Type / values | Meaning |
|---|---|---|
| `vis_id` ⚠️ | `vis_main` | one per piece |
| `palette` | object | named colour **roles** — below |
| `palette.ground` | described value + where it appears | the base the piece sits on — walls, water, weather, the colour of most of the frame |
| `palette.flesh` | described value + where | how skin reads against the ground |
| `palette.accent` | described value + where | the colour that means something when it appears |
| `palette.void` | described value + where | what the darks are made of — neutral black, blue, warm brown, ink |
| `palette.signal` | described value + where | the colour reserved for danger, arrival or a turn |
| `palette_logic` | unstated | why this scheme, what it means, and **when it breaks** |
| `contrast` | unstated | how far the piece pushes light to dark, and where hardest |
| `light_behaviour` | unstated | sources, quality, direction tendencies, what shadows do |
| `texture` | unstated | what surfaces are made of, their condition, how the edge between two behaves — never how the image was manufactured |
| `depth` | unstated | how layers separate, what sits in front of what, what stays readable behind a person |
| `signature_image` | unstated | the one composition the piece keeps returning to |
| `evidence[]` | array\<coordinate range\> | ranges the reading rests on |
| `kind` | enum: `stated` · `implied` | attestation |

Hex, ratios and numeric values are forbidden as the primary form. Roles are omitted where the source gives nothing, never invented to complete the set.

> ⚠️ Cardinality contradicts itself — "one per piece" vs. `vis_harbour_winter` allowed "where a piece carries more than one spec". Canon has no way to enforce one.

#### ● `cul_` — culture registry (ways of living)
*minted by* `cultures_agent` · wave `1` · kind `interpret` · model `grok-4.3`

| Field | Type / values | Meaning |
|---|---|---|
| `cul_id` | named, e.g. `cul_harbour_idiom` | disambiguation by meaning, never by counter — one node per identifiable culture |
| `name` | unstated | named for its **expression**, not for a people — *the harbor idiom*, *the wall-keepers' order* |
| `definition` | free prose, ordered | living · building · eating · marking time · households · belief — then what it values, forbids, believes |
| `registers` | object | the four wardrobe slots, described per occasion |
| `registers.headware` | described per occasion | occasion set closed at four: everyday · working · formal · mourning |
| `registers.top` | described per occasion | " |
| `registers.bottoms` | described per occasion | " |
| `registers.footware` | described per occasion | " |
| `markers[]` | array | the specific observable signs: a knot, a colour, a greeting, an order of serving |
| `evidence[]` | array\<coordinate range\> | ranges the reading rests on |
| `kind` | enum: `stated` · `implied` | `implied` entries are recorded, never dropped, including under STRICT |

Each register must carry what is ordinary, what weather changes, what it never changes, and what is never removed or never worn. **Registers must be tellable apart by silhouette alone with the face hidden.** Body ornament and how hair is bound go to `markers[]` / `definition` — there is no `ornament` and no `grooming` field.

*Edges:* none minted here. Binding people and places to cultures happens at wave 3, written by `relation_agent` / `faction_agent`.

#### ● `spc_` — a kind of being
*minted by* `species_agent` · wave `1` · kind `declare` · model `grok-4.3`

| Field | Type / values | Meaning |
|---|---|---|
| `spc_id` | named, e.g. `spc_human`, `spc_reef_folk` | a life stage is **not** a kind of being |
| `name` | string | in the source's own terms — never a taxonomy this agent invented |
| `aliases[]` | array\<string\> | every referring expression the source uses for the kind |
| `general` | unstated | **the shared body.** Scale, proportion, limbs, covering, colouring range. No sexed traits |
| `male` | unstated | male-specific body the source shows. Empty if the source shows one body |
| `female` | unstated | female-specific body the source shows. Empty if the source shows one body |
| `lifespan` | unstated | how long one lasts, where the source establishes it |
| `life_stages[]` | array\<object\> | the stages a member passes through |
| `life_stages[].stage` | string | the name the source uses — *child*, *unfledged*, *elder*, *second growth* |
| `life_stages[].marks` | string | what visibly distinguishes it — size, covering, colour, bearing |
| `life_stages[].boundary` | string | what ends it, where the source says |
| `capabilities` | unstated | what this body can do that a human's cannot |
| `limits` | unstated | what it cannot do |
| `sensory` | unstated | how it perceives, specifically where that differs from a human's |
| `reproduction_and_kinship` | unstated | **only** where the source establishes it *and* it bears on how members stand to each other |
| `evidence[]` | array\<coordinate range\> | ranges the reading rests on |
| `kind` | enum: `stated` · `implied` | |
| `baseline_form` ⚠️ | — | **forbidden.** *Do not emit `baseline_form` or `variation`* |
| `variation` ⚠️ | — | **forbidden**, same line |

> ⚠️ `baseline_form` / `variation` are retired here but `cast_agent` still describes `genotype` as carrying "a declared `variation`", and `presence_agent` says extra/crowd appearance "is written inside `baseline_form` / `variation`". Three notes, two contracts.

---

### Wave 2 — declare the entities

#### ● `cast_` — featured cast member
*minted by* `cast_agent` · wave `2` · kind `declare` · model `grok-4.3`

| Field | Type / values | Meaning |
|---|---|---|
| `cast_id` | named, e.g. `cast_ren` | |
| `name` | string | canonical form or a descriptive handle |
| `aliases[]` | array\<object\> | **every referring expression**, each with the coordinate of its first use |
| `aliases[].first_seen` | coordinate | |
| `genotype` | ref → `spc_` + qualifier | a `spc_` id plus a declared `variation`, or both ids of a crossing. Every entry carries one, `spc_human` included |
| `branch` ⚠️ | enum: `person` · `animal` | required |
| `gender` | enum: `male` · `female` · `non binary` | a closed set of three, written as one of those words and nothing else |
| `color` | object | the person's colouring, which is the person's and not the stage's |
| `color.eyes` | unstated | |
| `color.hair` | unstated | colour on the person; cut, length, hairline on the `age_` |
| `color.skin` | unstated | |
| `station` | unstated | occupation or social position — harbormaster, physician, third daughter |
| `role` | enum: `protagonist` · `antagonist` · `foil` · `mentor` · `catalyst` · `obstacle` · `witness` · `chorus` | assigned only where the source's own treatment establishes it, else empty |
| `ages[]` | array\<ref → `age_`\> | **ids**, one per life stage the source shows — each a peer node |
| `states[]` | array\<object\> | the **names and causes** only — embedded values, not ids and not nodes |
| `states[].name` | string | the **occasion or event** that changed the appearance — never a garment, never a spot |
| `states[].age` ⚠️ | ref → `age_` | which life stage the appearance hangs under |
| `states[].cause` | string | in a phrase, what put the person into it |
| `voice` | object | four qualities; a specification a line can be checked against |
| `voice.pitch` | unstated | where the voice sits — high, low, whether it moves |
| `voice.timbre` | unstated | its texture: rasp, breath, clarity, nasality, thinness |
| `voice.tone` | unstated | its **characteristic** emotional colour when nothing is pressing on it |
| `voice.delivery` | unstated | its **characteristic** pattern — clipped, rambling, precise, trailing, over-articulated |
| `personality` | object | what a downstream agent can act on |
| `personality.disposition` | unstated | baseline stance toward the world — how they walk into a room |
| `personality.under_pressure` | unstated | what they do when pressed |
| `personality.wants` | unstated | what they are after |
| `personality.avoids` | unstated | what they will not go near, and what they change the subject to |
| `personality.moral_line` | unstated | what they will not do however convenient |
| `personality.humour` | unstated | whether they joke, at whose expense, and when |
| `personality.tells` | unstated | the habitual gesture or verbal move that shows when something is wrong |
| `personality.contradiction` | unstated | the thing about them that does not fit the rest |

**Three tiers, and the line between them is cost.** `cast_` = as many ages as the source shows, many appearances, speaks, gets an arc. `xtr_` = no ages, exactly one appearance, speaks in passing, no arc. `crd_` = no ages, one collective appearance, answers as a mass. The test is *does any moment require **this specific person**?* — namelessness is not what makes an extra, **interchangeability** is.

> ⚠️ `branch` is required by the Emits callout and by `presence_agent` but has no row in the `cast_` emit table.
> ⚠️ `states[].age` is written as the band in one place and as the `age_` id in the emit.

#### ● `age_` — a life stage of a cast member
*minted by* `cast_agent` · wave `2` · kind `declare` · model `grok-4.3`

An age is a **peer node**, not a field. It goes in `nodes[]` beside its `cast_`, and `ages[]` holds ids.

| Field | Type / values | Meaning |
|---|---|---|
| `age_id` | owned, e.g. `age_ren_adult` | the slug **is** the band; owner segment copied from the parent's slug, never re-derived |
| `band` | enum: `infant` · `child` · `adolescent` · `adult` · `elder` | closed; chosen by what the body can do and how it reads, never by years |
| `stage` | string | the species' own word for this stage — present only where it differs from the band |
| `build` | unstated | the frame at this stage |
| `height` | unstated | the scale at this stage |
| `face` | unstated | as **physical fact** — never dress, condition or mood |
| `hair` | unstated | cut, length, texture, hairline. The colour is `color.hair` on the person |
| `marks` | unstated | permanent marks: scars, tattoos, what does not heal inside the stage |
| `voice.pitch` ⚠️ | unstated | the four qualities **at this stage** — present only where the person carries more than one `age_` |
| `voice.timbre` ⚠️ | unstated | " |
| `voice.tone` ⚠️ | unstated | " |
| `voice.delivery` ⚠️ | unstated | " |
| `branch` ⚠️ | enum: `person` · `animal` | required per the callout; no row in the emit table |

#### ● `loc_` — a place
*minted by* `location_agent` · wave `2` · kind `declare` · model `grok-4.3` · fan-out `roster → each`

| Field | Type / values | Meaning |
|---|---|---|
| `loc_id` | named, e.g. `loc_harbour` | |
| `name` | string | |
| `aliases[]` | array\<{expression, first_seen}\> | every expression, with first-use coordinates |
| `scale` | enum: `region` · `settlement` · `building` · `room` · `vehicle` · `open ground` | decides which wraps it gets |
| `description` | prose | **the main description.** Written first — the slices elaborate it, they do not replace it |
| `has_exterior` ⚠️ | declared with the reason | |
| `has_interior` ⚠️ | declared with the reason | |
| `facing` | unstated | the orbital anchor, where there is an exterior — the aspect the story treats as the front |
| `entrance` | unstated | the radial anchor, where there is an interior — the way in the story uses |
| `orbital{}` | object, or absent | six 60° slices of the camera **circling** the place from `facing` |
| `orbital.orb_000` … `orb_300` ⚠️ | `orb_000` `orb_060` `orb_120` `orb_180` `orb_240` `orb_300` | orbital `000` is the face itself, as approached |
| `radial{}` | object, or absent | six 60° slices of the camera **standing at the centre** turning from `entrance` |
| `radial.rad_000` … `rad_300` ⚠️ | `rad_000` `rad_060` `rad_120` `rad_180` `rad_240` `rad_300` | radial `180` is what you face on walking in |
| `sub_locations[]` | array\<ref → `subloc_`\> | **ids** — each a peer node, never nested inside its parent |
| `entered` | boolean | does anyone go there, or is it only spoken of |
| `account_of` | {expression, first_seen} | whose account this place exists in, **named** — never an id. Absent where the place is shown |
| `object_of` | {expression, first_seen} | where this place is the inside of a movable object, that object **named** — never a `prop_` id |
| `variants[]` | array\<object\> | where the place changes permanently — each a complete base state with its own `description` and slices |
| `variants[].description` | prose | |
| `variants[].orbital{}` | object | |
| `variants[].radial{}` | object | |
| `variants[].span` ⚠️ | coordinate span | |
| `first_seen` | coordinate | |
| `coverage` ⚠️ | statement, **roster call only** | a sweep over the whole source: the settings, the ground between them, the places only spoken of, any stretch it could not attach to a place. Sits beside `nodes[]`; the runner writes nothing from it |

> ⚠️ The note gives a bearing table of bare `000`/`060`/… while prose and `frame_agent`'s `view` use `orb_180` / `rad_180`. The literal key names inside `orbital{}` / `radial{}` are never stated.

#### ● `subloc_` — a place owned by a `loc_`
*minted by* `location_agent` · wave `2` · kind `declare` · model `grok-4.3`

Same per-place entry shape as `loc_` — a full entry with its own description and its own radial set. A building's rooms each wrap independently, and **this radial set is what frames point at**. A room is radial and never orbital.

> ⚠️ The note gives one field table keyed `loc_id` and never states whether the id field on a `subloc_` entry is `loc_id` or something else.
> ⚠️ Ownership is carried inside the id (owner segment = parent's slug without its prefix) and by the parent's `sub_locations[]`. There is no explicit `parent` / `owner` field.

#### ● `prop_` — a handled object
*minted by* `prop_agent` · wave `2` · kind `declare` · model `grok-4.3`

| Field | Type / values | Meaning |
|---|---|---|
| `prop_id` | named, e.g. `prop_ledger` | |
| `name` | string | |
| `aliases[]` | array\<{expression, first_seen}\> | with first-use coordinates |
| `description` ⚠️ | prose | the object in full — material, scale, age, make, condition. **The object, never the scene around it** |
| `function` | string | what it is for |
| `operation` | string | how it is used, and where the source shows it being used — this is where the pair of hands lives |
| `modes[]` | array\<ref → `mode_`\> | **ids** — each a peer node |
| `seen` | boolean | is the object ever present, or is it only spoken of |
| `entered` | boolean | does the story put a character inside it — `true` only where a scene happens in there |
| `first_seen` | coordinate | |

> ⚠️ `seen: false` with a populated `modes[]` is stated to be a contradiction — an unseen object has no modes — but nothing in the field table encodes that.

#### ● `mode_` — a condition of exactly one `prop_`
*minted by* `prop_agent` · wave `2` · kind `declare` · model `grok-4.3`

| Field | Type / values | Meaning |
|---|---|---|
| `mode_id` | owner-scoped, e.g. `mode_lantern_broken` | |
| `name` | e.g. `lit` · `unlit` · `broken` · `sealed` · `bloodied` | travelling examples, not a closed enum |
| `appearance` | prose | what it looks like in this mode, in full |
| `cause` | string | what put it in this mode — **load-bearing.** *If you cannot name the cause, it is not a mode* |

---

### Wave 2.5 — extract what was said

#### ● `dlg_` — dialogue extract
*minted by* `dialogue_agent` · wave `2.5` · kind `extract` · model `grok-4.3`

| Field | Type / values | Meaning |
|---|---|---|
| `dlg_id` | ordinal, zero-padded to four (`dlg_0042`) | sequential in source order |
| `speaker` | ref → `cast_` / `xtr_` / `crd_` | **absent** where the registry holds nobody |
| `speaker_gap` | object | written **only** where `speaker` is absent |
| `speaker_gap.expression` | string | the source's own expression, e.g. `"an old shopkeeper"` |
| `speaker_gap.first_seen` | coordinate | e.g. `"r0359"` |
| `addressee[]` | array\<ref → `cast_`/`xtr_`/`crd_`\> | where the source establishes them |
| `line` | string | **verbatim** from the source — the speaker's words on `quoted`, the narrator's sentence on `indirect` and `implied` |
| `extent` | coordinate range | |
| `mode` | enum: `quoted` · `indirect` · `implied` · `thought` · `written` · `sung` · `narration` | which kind of saying this is |
| `voice_source` | enum: `identified` · `selected` · `none` | **narration only** — named narrator / closest cast voice chosen / genuinely impersonal |
| `distance` | enum: `interior` · `close` · `observational` · `omniscient` · `documentary` | **narration only** — where the telling stands |
| `tense` | unstated | **narration only** — and whether it holds |
| `access` | list of `cast_` ids + the explicit negative half | **narration only** — which people this narrating position can enter, **and where it demonstrably cannot** |
| `attribution` | enum: `tagged` · `alternation` · `context` · `inferred` · `unnamed` | how the speaker was reached |
| `tone` | prose | the emotional register of **this** delivery |
| `delivery` | prose | volume, pace, interruption, what it is doing to the listener |
| `overlaps[]` | array\<ref → `dlg_`\> | the lines this one is spoken over |
| `has_more` | boolean | survives as a **report, not a trigger** — `true` means *I did not finish my job*, said on the record |

**Beside `nodes[]`, one `coverage` object** — the abandonment check written down where a reader can run it:

| Field | Type | Meaning |
|---|---|---|
| `coverage.last_row_examined` | row coordinate | the last row this agent examined |
| `coverage.source_last_row` | row coordinate | the last row of the source, beside it |
| `coverage.silent[]` | array\<row range\> | every stretch of more than fifty rows that produced no entry — listing one is a **claim that those rows were read** and report no saying |

---

### Wave 3 — the index, and everything read off it

#### ● `chr_` — chrono index bullet (the story-progress point)
*minted by* `chrono_agent` · wave `3` · kind `index` · model `grok-4.3` · scope-sensitive

**This is the spine.** Everything downstream hangs off a `chr_`.

| Field | Type / values | Meaning |
|---|---|---|
| `chr_id` | ordinal · source order, zero-padded to four, **never reused** | |
| `lane` | ref → `lane_` | |
| `line` | string | a **to-the-point summary of what happened**, short, **written in ids inline** — never a re-telling of the rows |
| `grain` ⚠️ | the directive's own words, same phrase on every bullet | the scope's unit, recorded so the index says what resolution it was taken at |
| `extent` | coordinate range, e.g. `(r0412–r0428)` | the whole stretch the event runs over, setting included. **This is where the detail lives** |
| `participants[]` | array\<ref → `cast_`/`loc_`/`prop_`\> | a field for querying, redundant with the inline ids on purpose |
| `dialogue[]` | array\<ref → `dlg_`\> | ids delivered here |
| `lane_seq` | integer | position within its own lane — one counter per lane, nothing repeated, nothing skipped |
| `grain_check` ⚠️ | prose position statement | on the bullets where a check is taken — row reached, rows per event since the first row, rows per event since the last check |
| `sweep_close` | prose | on the last bullet only — last row examined, events indexed, opening vs closing rate, rows left unclaimed |
| `has_more` | boolean | inverted meaning: **I did not finish my job**. Surfaced on the run report and as a wave-3.5 gate finding |
| gap markers ⚠️ | unnamed | `── gap: lane_1 resumes after an unstated interval ──` between adjacent events on one lane |

#### ● `lane_` — timeline lane
*minted by* `chrono_agent` · wave `3` · kind `index` · model `grok-4.3`

| Field | Type / values | Meaning |
|---|---|---|
| `lane_` id ⚠️ | ordinal, declared once ahead of the first bullet | e.g. `lane_2` |
| name ⚠️ | string | **lanes are named, never numbered** — `[2]` is uninterpretable three waves downstream. *the harbour war, twenty years prior* |

> ⚠️ The note gives no Fields table for `lane_`; both names are read off the `LANES` declaration block.

#### ● `rel_` — relation edge
*minted by* `relation_agent` · wave `3` · kind `extract` · model `grok-4.3`

The whole node **is** the edge: two declared entities, one cited statement, held over a `span`.

| Field | Type / values | Meaning |
|---|---|---|
| `rel_id` | ordinal, zero-padded to four; never reissued after a deletion | |
| `type` | enum: `address` · `hierarchy` · `kinship` · `intimacy` · `obligation` · `ownership` · `membership` · `residence` · `allegiance / enmity` | |
| `from` | ref → any namespace | `cast_` `crd_` `cul_` `loc_` `prop_` `fac_` |
| `to` | ref → any namespace | " |
| `statement` | **free prose** | what this relation actually is, in the source's terms |
| `evidence[]` | array\<ref → `dlg_` \| coordinate range\> | **prefer a `dlg_` id wherever the evidence is something said** |
| `span` | coordinate range | where the relation holds; resolved to `chr_` at wave 3.5 |
| `asymmetric` ⚠️ | boolean | whether it runs the same way both ways |
| `contested` | boolean | the source itself disagrees about this — recorded, never resolved |
| `dangling` ⚠️ | list | a relation whose participant was never declared. The nearest thing v1.5 has to a completeness check; read, not enforced |

*Edge families:* `ownership` `cast_`→`prop_` · `membership` `cast_`→`cul_`/`fac_` · `residence` `cast_`→`loc_` · `allegiance/enmity` `cast_`/`crd_`→`cast_`/`crd_` · `address` `cast_`→`cast_`/`crd_` (a vocative can be aimed at a crowd) · `hierarchy` · `kinship` (the only family requiring a singular person at both ends) · `intimacy` · `obligation`.

> ⚠️ `asymmetric` — the name says *asymmetric*, the stated meaning is "whether it runs the same way both ways". The polarity is inverted relative to the name.

#### ● `fac_` — faction
*minted by* `faction_agent` · wave `3` · kind `declare` · model `grok-4.3`

| Field | Type / values | Meaning |
|---|---|---|
| `fac_id` | named, e.g. `fac_pilots_company` | |
| `name` | string | as the source names it, or a descriptive handle |
| `aliases[]` | array\<string\> | *the Company*, *the pilots*, *them* |
| `purpose` | string | **what it exists to do.** The field that decides whether this is a faction at all |
| `structure` | string | how authority runs inside it — ranks, elders, a single head, none |
| `members[]` | array\<object\> | a **structured reference** per member |
| `members[].id` | ref → `cast_`/`xtr_`/`crd_` | the key is `id`, **never `cid`** — `cid` is what says *this object is a node* |
| `members[].rank` | string | where the source gives one |
| `cultures[]` | array\<ref → `cul_`\> | **the load-bearing link to wardrobe** |
| `attire` | object | the group's dress, in the same four slots — lifts into a `state_` without translation |
| `attire.headware` | unstated | |
| `attire.top` | unstated | |
| `attire.bottoms` | unstated | |
| `attire.footware` | unstated | |
| `insignia` | string | the observable sign of belonging — mark, colour, badge, knot, tattoo, cut of a sleeve |
| `standing` | enum: `sanctioned` · `tolerated` · `hunted` · `secret` | how the world regards it |
| `rivals[]` | array\<ref → `fac_`\> | cite only where attested; a source with one faction has one faction |
| `allies[]` | array\<ref → `fac_`\> | " |
| `territory[]` | array\<ref → `loc_`\> | |
| `evidence[]` | array\<coordinate range\> | **evidence, not extent** — the line that named it, the moment a badge was recognised |
| `kind` ⚠️ | enum: `stated` · `implied` | |

> ⚠️ `kind` names two different things: attestation on the node, and the agent's own `declare` classification in the frontmatter.

#### ● `nar_` — narrative threads
*minted by* `narrative_agent` · wave `3` · kind `compose` · model `grok-4.3`

| Field | Type / values | Meaning |
|---|---|---|
| `nar_id` | named slug, e.g. `nar_the_ledger` | |
| `title` | string | the thread in its own terms |
| `spine` | free prose | what this thread is, from where it starts to where it lands |
| `events[]` | array\<**coordinate range**\> | in order — **not `chr_` ids** |
| `dialogue[]` | array\<ref → `dlg_`\> | the lines the thread turns on — upstream from 2.5, so cited as ids |
| `principals[]` | array\<ref → `cast_`\> | |
| `themes[]` | array\<theme **names**\> | resolved to `thm_` at 3.5 |
| `resolution` | enum: `resolved` · `unresolved` · `abandoned` · `displaced` | |
| `logline` ⚠️ | string | **top level of `narrative_registry`**, not on a node |
| `time_span` ⚠️ | unstated | " |
| `genre` ⚠️ | unstated | the register of **this telling**. " |

#### ● `ke_` — key events
*minted by* `narrative_agent` · wave `3` · kind `compose` · model `grok-4.3`

| Field | Type / values | Meaning |
|---|---|---|
| `ke_id` | named slug, e.g. `ke_ledger_refused` | |
| `extent` | coordinate range | where the moment is located |
| `dialogue[]` | array\<ref → `dlg_`\> | the lines that carry it |
| `weight` ⚠️ | unstated | how much the piece rests on it. No scale given |
| `narratives[]` | array\<ref → `nar_`\> | which threads it serves |
| `why` | free prose | one or two lines |

#### ● `cfl_` — conflicts
*minted by* `narrative_agent` · wave `3` · kind `compose` · model `grok-4.3`

| Field | Type / values | Meaning |
|---|---|---|
| `cfl_id` | named slug, e.g. `cfl_debt_called_in` | |
| `name` | string | the opposition in its own terms |
| `between` | ref → `cast_`/`crd_`, or a **named force** | where a side is not a person |
| `kind` | enum: `interpersonal` · `internal` · `institutional` · `environmental` · `circumstantial` | |
| `over` | ref → `prop_` / `loc_` | what is contested |
| `stakes` | free prose, **per side** | what each side loses |
| `escalations[]` | array\<coordinate range \| ref → `dlg_`\> | where the pressure rises, in order |
| `resolution` ⚠️ | unstated | how it ends, or that it does not. No value set given |

#### ● `thm_` — themes and showcases
*minted by* `thematic_agent` · wave `3` · kind `interpret` · model `grok-4.3`

| Field | Type / values | Meaning |
|---|---|---|
| `thm_id` | named slug, e.g. `thm_ledger_debt` | |
| `name` | string | stated in **this story's** terms, not in literary-criticism terms |
| `statement` | free prose | what the story is saying, arguing, or refusing to resolve |
| `showcases[]` ⚠️ | array\<object\> | the moments |
| `showcases[].extent` | coordinate range | the moment **is** here |
| `showcases[].how` | free prose | what this moment does with the theme: states it, tests it, inverts it, costs someone something |
| `showcases[].carriers[]` | array\<ref → `cast_`\|`prop_`\|`loc_`\|`dlg_`\> | ids the moment runs through |
| `evidence[]` | array\<coordinate range\> | ranges the theme as a whole rests on |

> The one lens that emits both semantics: `evidence[]` is evidence; `showcases[].extent` is a true location.
> ⚠️ Open: one showcase almost certainly belongs to several themes. Many-to-many wants its own ids rather than nesting.

#### ● `lore_` — history and standing conditions
*minted by* `lore_agent` · wave `3` · kind `interpret` · model `grok-4.3`

| Field | Type / values | Meaning |
|---|---|---|
| `lore_id` | named slug, e.g. `lore_the_wall`, `lore_rider_speed` | |
| `name` | string | in the source's terms where it has one |
| `account` | **free prose** | what happened, what it changed, what it left behind |
| `touches[]` | array\<ref → `cast_`\|`loc_`\|`prop_`\|`cul_`\|`spc_`\> | ids this history bears on |
| `residue` | unstated | what in the present is a leftover of it — **the thing a reader can see** |
| `era` | the source's own terms | never a century this agent picked |
| `constraints[]` | array | **what is not possible here**, where the source establishes a limit |
| `evidence[]` | array\<coordinate range \| ref → `dlg_`\> | **evidence, not extent** |
| `kind` | enum: `stated` · `implied` | |
| `contested` ⚠️ | unstated | more than one account, or a character is lying about it |

> ⚠️ `contested` is described as a flag but required to hold structure — "both accounts and both evidence sets", "cite the `dlg_` ids of each account" — with no sub-field names given.

---

### Wave 3.2 — authored dialogue ⛨

**Freedom-gated.** Under STRICT no call is made at all. The emptiness of `dlgx_` is how a STRICT run is verified — an agent that ran and chose to emit nothing is indistinguishable from one that ran and drifted.

#### ● `dlgx_` — authored dialogue
*minted by* `dlgx_agent` · wave `3.2` · kind `compose` · model `grok-4.3`

| Field | Type / values | Meaning |
|---|---|---|
| `dlgx_id` | owned by the `chr_`, event order — `dlgx_chr_0031_0001` | |
| `speaker` ⚠️ | ref → `cast_` (or `xtr_`/`crd_` on `ambient` only) | |
| `addressee[]` | array\<ref → `cast_`\> | empty where it is said to the room |
| `text` | string | **the line itself.** The one place in the system an agent writes words that will be spoken |
| `chr_id` | ref → `chr_` | **required** — a line with no event is a line in no story |
| `exchange` | integer | the run it belongs to. **Not an id** |
| `seq` | integer | position within the exchange, so lines have order before containers exist |
| `mode` | enum: `spoken` · `narration` · `interior` | which instrument the line is delivered on |
| `delivery` | prose | volume, pace, interruption — stated **as a departure from the speaker's baseline**, not from nothing |
| `ambient` | `true`, absent otherwise | an incidental line that populates a space. Travels with an `xtr_`/`crd_` speaker; neither a `fill` nor evidence for one |
| `rewords` | ref → `dlg_` | where this is a rewording. **The `dlg_` it names stands unchanged** |
| `freedom` | enum: `balanced` · `creative` | which rule authorised this line |
| `evidence[]` | array\<coordinate range\> | the stretch this line was written **from** |
| `warrant` | one line | what in the source says this was said. **The field that separates writing from fanfiction** |

**No `extent`** — an authored line is not in the source, so it cannot claim one.

#### ◇ roster plan — `exchange`
*planned by* `dlgx_agent` · **mints nothing**

A fan-out unit. Nothing in the graph points at one, it appears in no namespace, and `exchange` is an integer that must not be written in a form resembling a `cid` (`dlgx_ex_0001` was the failure — twelve fan-out units went into the graph as nodes).

| Field | Type / values | Meaning |
|---|---|---|
| `exchange` | integer | numbered in event order |
| `chr_ids[]` | array\<ref → `chr_`\> | the contiguous run of events this exchange covers |
| `cast_ids[]` | array\<ref → `cast_`\> | who is together for it |
| `source_state` | enum: `quotes` · `narrates` | what the source does across this stretch |
| `pass` | enum: `refine` · `fill` · `none` · `invent` | what this exchange needs |
| `rule` | one line | which row of the freedom table applies, and why |
| `evidence[]` | array\<coordinate range\> | the range this exchange was read from |

---

### Wave 3.5 — read off the index

#### ● `arc_` — character arc
*minted by* `arc_agent` · wave `3.5` · kind `interpret` · model `grok-4.3` · fan-out per `cast_`

**Featured cast only.** Where the piece makes no claim of change — no `rel_` movement, no `chr_` turn, one declared appearance — the agent must **emit no node**. `shape: flat` is reserved for *resisted pressure*, not for silence.

| Field | Type / values | Meaning |
|---|---|---|
| `arc_id` | slug copied from the cast slug, e.g. `arc_ren` | |
| `cast_id` | ref → `cast_` | |
| `from` | unstated | the position they hold at the start — belief, allegiance, self-account, capacity |
| `to` | unstated | the position they hold at the end — same four |
| `turns[]` ⚠️ | array\<ref → `chr_` + what moved and why\> | the events where it moved |
| `relations_moved[]` | array\<ref → `rel_`\> | relations whose `span` ended or began at a turn |
| `standing_moved[]` ⚠️ | array\<ref → `rel_` + ref → `fac_`\> | membership/allegiance relations that opened, ended or inverted |
| `states_crossed[]` | array\<ref → `state_`\> | the appearances that make the change **visible** |
| `cost` | unstated | what the change took from them |
| `shape` | enum: `rise` · `fall` · `flat` · `circular` · `fractured` · `corrupted` | |
| `visible` | unstated | does the piece *show* this change, or only imply it |

#### ● `vw_` — viewer / disclosure trace
*minted by* `viewer_agent` · wave `3.5` · kind `interpret` ⚠️ · model `grok-4.3`

| Field | Type / values | Meaning |
|---|---|---|
| `vw_id` ⚠️ | ordinal keyed to `chr_`, e.g. `vw_0114` | the number **is** the event's number |
| `chr_id` | ref → `chr_` | the event this entry annotates |
| `holds[]` | array | what the audience knows by now — carried forward, cumulative |
| `disclosed[]` ⚠️ | array, with mode `shown` · `stated` · `implied` | what this event newly gives, and how |
| `withheld[]` | array | what the piece is actively keeping back at this point |
| `asymmetry[]` | array | who on the page knows less or more than the reader — dramatic irony, made explicit |
| `tension` | prose | what the audience is waiting for or afraid of |
| `delivery` | enum: `reveal` · `confirmation` · `escalation` · `relief` · `restatement` · `misdirection` | |
| `retrace_of` | ref → `vw_`, absent on the story-order trace | on a re-trace after a cut, the entry this re-reading derives from |

> ⚠️ Frontmatter says `kind: interpret`; the Canon table tags the node `kind/judge`.

#### ● `mov_` — movement, action and performance
*minted by* `movement_action_agent` · wave `3.5` · kind `compose` · model `grok-4.3` · fan-out per `chr_`

**This is the node the video prompts are built out of.**

| Field | Type / values | Meaning |
|---|---|---|
| `mov_id` | owned by the `chr_`, zero-padded — `mov_chr_0031_0001` | the event id in full, then the motion's place inside it |
| `chr_events[]` | array\<ref → `chr_`\> | the events this motion connects or sits inside — **coverage**, as against the owner in the id, which is provenance |
| `kind` | enum: `travel` · `traversal` · `action` · `motion` · `micro` | |
| ↳ `travel` | between locations, over time | nine days east; the crossing; the approach by water |
| ↳ `traversal` | across one location | crossing the yard, climbing to the gallery, descending |
| ↳ `action` | an executed deed on a person or object | taking the ledger, striking, forcing a door, handing it over |
| ↳ `motion` | the body without displacement | turning away, standing, reaching, flinching |
| ↳ `micro` | hands, face, gaze | only where the absence would change the meaning |
| `actors[]` | array\<ref → `cast_`\|`xtr_`\|`crd_`\> | two actors moving as **one motion** are one `mov_` with both here |
| `objects[]` | array\<ref → `prop_`\> | ids handled |
| `from` ⚠️ | ref → `loc_`\|`subloc_`, or a spatial relation within one place | where the motion starts |
| `to` ⚠️ | ref → `loc_`\|`subloc_`, or a spatial relation within one place | where the motion ends |
| `means` | unstated | on foot, by skiff, carried, dragged — for travel and traversal |
| `duration` | unstated | how long it takes, and which `chr_` gap it fills |
| `description` | prose, **ordered** | what physically happens, in order |
| `performance` | prose | the manner of execution — how **this** actor does this **now**; keyed to the actor's `personality` and to what this moment costs them |
| `phases` ⚠️ | object, ordered | the phased shape, so a frame can choose its instant deliberately |
| `phases.anticipation` | unstated | the moment before the blow |
| `phases.execution` | unstated | the blow |
| `phases.aftermath` | unstated | the moment after the blow |
| `attested` | enum: `stated` · `implied` · `required` | three different **kinds** of motion, not a confidence scale. `required` = the story does not work unless it happened |
| `source` | coordinate range | where the source states it |

#### ● `state_` — appearance state
*minted by* `states_agent` · wave `3.5` · kind `compose` · model `grok-4.3`

Belongs to **exactly one person**. The slug names the **cause** — the occasion or event that produced the appearance, never a garment.

| Field | Type / values | Meaning |
|---|---|---|
| `state_id` | `state_<owner>_<slug>`, e.g. `state_ren_comes_in_from_rain` | |
| `cast_id` | ref → `cast_` | whose |
| `age_id` | ref → `age_` | the life stage it nests under |
| `name` | string | as cast declared it |
| `wardrobe` | object | four slots plus provenance |
| `wardrobe.headware` | hat · hood · wrap · bare | name what is worn or a **concrete absence phrase** (*bare head*), never the bare word `none` |
| `wardrobe.top` | string | everything above the waist, layered outward |
| `wardrobe.bottoms` | string | everything below |
| `wardrobe.footware` | boots · wrapped · bare | concrete absence phrase, never `none` |
| `wardrobe.culture_id` | ref → `cul_` | where the dress is a culture register. **A foreign `culture_id` is valid** — point it at the culture actually being worn |
| `wardrobe.faction_id` | ref → `fac_` | where it is faction attire |
| `wardrobe.register` | enum: `everyday` · `working` · `formal` · `mourning` | |
| `dress_source` | enum: `stated` · `cultural` · `factional` | whether the dress was on the page (**and the page wins**) or lifted from a register |
| `condition` ⚠️ | prose | what the last few hours did to the garments and the visible surface of the person — soaked, torn, singed, mud to the knee, bleeding, hair cut short, exhaustion legible in how they stand. **Never the body under it** |
| `cause` ⚠️ | free prose **+** array\<ref → `chr_`\> | **the load-bearing field** |
| `carried[]` | array\<ref → `prop_`\> | ids on their person in this state |
| `first_shown` | coordinate | |

> ⚠️ `condition` was previously `physiological`; both names appear in the file. `condition` is current.
> ⚠️ `cause` — "prose plus the `chr_` ids" but the two sub-fields are never named.
> ⚠️ `wardrobe` is called "four slots plus provenance", then lists seven keys.

#### ● `state_trigger_` — mid-event surface flip
*minted by* `states_agent` · wave `3.5` · **⚠️ no contract exists**

| Field | Type | Meaning |
|---|---|---|
| — ⚠️ | unstated | Declared in the frontmatter `namespace:` and in the Role line ("Optional `state_trigger_` when surface flips inside one `chr_`"), but Canon says "**One** owned namespace" and Emits declares only `state_`. **No fields, no id form, no shape anywhere in the note.** |

#### ● `xtr_` — an extra
*minted by* `presence_agent` · wave `3.5` · kind `compose` · model `grok-4.3`

Test: interacts as **one body**. Exactly one appearance, no `age_`, no `state_`, no arc.

| Field | Type / values | Meaning |
|---|---|---|
| id | named, e.g. `xtr_news_reporter_1` | the trailing number is part of the label the source implies, not a disambiguator |
| `branch` | enum: `person` · `animal` | |
| `genotype` | ref → `spc_` (+ variation) — **required** | |
| `appearance` | unique free prose, in species range | written inside `baseline_form`/`variation`, **not as a second species sheet** |
| `how_many` | `1` | always one for an extra |
| `applies` | array\<ref → `chr_`\> | the events this body is present at |
| `from_crowd` | ref → `crd_`, optional | the mass this extra stepped out of |
| `place.expression` | string | the source's own expression for the place |
| `place.first_seen` | coordinate, e.g. `r0231` | |
| `label` ⚠️ | string | *news reporter 1*, *dock hand 3* — **cast_agent's table only** |
| `speaks` ⚠️ | string | what the source has this body say or do, in a phrase, with the coordinate — **cast_agent's table only**. Absent where they only stand there |

> ⚠️ **Ownership is contradicted.** `cast_agent`'s frontmatter and Canon table claim `xtr_`/`crd_` ("Four namespaces"), while its own callout and `presence_agent` both say cast mints only `cast_` and `age_`. `waves/spec.py` sides with presence_agent.
> ⚠️ The two field sets disagree: `label`/`speaks` exist only in cast's table; `branch`/`genotype`/`how_many`/`applies` only in presence's.

#### ● `crd_` — a crowd
*minted by* `presence_agent` · wave `3.5` · kind `compose` · model `grok-4.3`

Test: a general group / mass that reads as one visual object. Has no words of its own; answers as a mass.

| Field | Type / values | Meaning |
|---|---|---|
| id | named, e.g. `crd_sallys_party` | |
| `branch` | enum: `person` · `animal` · `mixed` | |
| `genotype` | ref → `spc_` (primary) — **required** | |
| `appearance` | collective free prose, in range | dress register, density, age spread, bearing |
| `how_many` | free prose headcount — **required** | |
| `applies` | array\<ref → `chr_`\> | |
| `place.expression` | string | |
| `place.first_seen` | coordinate | |
| `label` ⚠️ | string | *New York street crowd* — cast_agent's table only |
| `occasion` ⚠️ | unstated | what the mass is gathered for — placement relative to `place` unstated |
| `scale` ⚠️ | enum: `a handful` · `a room` · `a street` · `a mass` | " |
| `speaks` ⚠️ | string | where the mass answers or calls as one — cast_agent's table only |

---

### Wave 4 — the container (one branch fires)

#### ● `scene_` — film scene container
*minted by* `scene_agent` · wave `4` · kind `compose` · model `grok-4.3` · scope `film`

Deliberately minimal. **Beat opens the bag.**

| Field | Required | Meaning |
|---|---|---|
| `cid` | yes | |
| `number` | yes | ordering number |
| `title` | yes | short |
| `act_position` | yes | order in act |
| `events[]` | yes | ref → `chr_` — the bag |
| `narratives[]` | yes | ref → `nar_` |
| ~~dialogue~~ ⚠️ | **no** | not emitted here |
| ~~cast sheets~~ ⚠️ | **no** | " |
| ~~mov lists~~ ⚠️ | **no** | " |
| ~~long summary~~ ⚠️ | **no** | " |

> ⚠️ The last four are prose descriptions of what a scene must **not** carry, listed as one table row — not declared fields. The note gives no per-field types.

#### ● `page_` — comic page
*minted by* `page_agent` · wave `4` · kind `compose` · model `grok-4.3` · scope `comic`

| Field | Type / values | Meaning |
|---|---|---|
| `page_id` | ordinal, zero-padded, e.g. `page_0017` | assigned in **delivery (reading) order** |
| `number` | integer | |
| `recto_verso` | enum: `recto` · `verso` | recto = right, before a turn; verso = left, after one |
| `events[]` | array\<ref → `chr_`\> | in reading order |
| `turn_hook` | string | what the final panel withholds |
| `turn_payoff` | string | what the next page opens on |
| `panel_budget` | integer | how many panels this page supports — follows the lettering claim |
| `balloon_budget` | integer, literal `200` | character cap |
| `lettering_chars` | integer | sum of claimed `line`/`text` lengths. Must be ≤ 200 |
| `dialogue[]` | array\<ref → `dlg_`\|`dlgx_`\> | **required** — with the `chr_` in `events[]` |
| `movements[]` | array\<ref → `mov_`\> | |
| `disclosure` | ref → `vw_` | |
| `spread` | boolean | is this page half of a double-page spread |

`has_more` is explicitly **not** a page field — it sits once at the top level beside `nodes[]`.

#### ● `cut_` — trailer movement (with embedded shots)
*minted by* `cuts_agent` · wave `4` · kind `compose` · model `grok-4.3` · scope `trailer`

| Field | Type / values | Meaning |
|---|---|---|
| `cut_id` | e.g. `cut_0002` | written as `cid` |
| `movement` | enum: `hook` · `promise` · `escalation` · `button` | |
| `order` | unstated | position in the trailer |
| `sells` | one line | the question this movement sharpens — **the same question the other three sharpen** |
| `shot[]` ○ | array\<object\> — **embedded values**, no `shot_` namespace, no id | the shots, in delivery order |
| `shot[].chr_id` | ref → `chr_` | the event this image is lifted from |
| `shot[].mov_id` | ref → `mov_` | with `chr_id`, this **is** the picture |
| `shot[].phase` | enum: `anticipation` · `execution` · `aftermath` | |
| `shot[].cast_present[]` | array\<ref → `cast_`\|`xtr_`\|`crd_`\> | |
| `shot[].dlg_id` | ref → `dlg_`\|`dlgx_` | a line used as a **stinger**. Optional, and rare |
| `shot[].duration_feel` | ordered enum, longest→shortest: `hold` · `breath` · `pulse` · `clip` · `flash` · `blink` | the only tempo instrument on this branch |
| `shot[].montage_run` | boolean | groups this shot with its neighbours into one burst; a change of `duration_feel` closes the run |
| `shot[].withholds` | string | what this shot deliberately does not show |
| `shot[].misleads` | string | what the audience is led to believe, wrongly |

> ⚠️ Dead-code `graph/cut.py` still expects v1 fields (`image`, `pace`, `title`, `knowledge`, `source_event_id`) the v1.5 shape does not emit.

---

### Wave 5 — cut the container down

#### ● `beat_` — film beat
*minted by* `beat_agent` · wave `5` · kind `compose` · model **`deepseek-v4`** · scope `film` · fan-out per `scene_`

| Field | Type / values | Meaning |
|---|---|---|
| `beat_id` | e.g. `beat_scene_0012_0003` | |
| `scene_id` | ref → `scene_` | |
| `order` | unstated | position within the scene |
| `intent` | one line | what this beat is *for* |
| `source_events[]` | array\<ref → `chr_`\> | the index bullets this beat opens out |
| `events[]` | array\<ref → `evt_`\> | **ids**, in delivery order — never the event objects themselves |
| `dialogue[]` | array\<ref → `dlg_`\|`dlgx_`\> | |
| `cast_present[]` | array\<ref → `cast_`\|`xtr_`\|`crd_`\> | |
| `movements[]` | array\<ref → `mov_`\> | |
| `turn` | boolean-reading | does the scene pivot here |
| `delivery_order` ⚠️ | unstated | Canon names it; the Emits table does not carry it (`order` covers it there) |

#### ● `evt_` — film event (peer node)
*minted by* `beat_agent` · wave `5` · kind `compose` · model **`deepseek-v4`** · scope `film`

**One event is not one frame.** `evt_` is the unit of *happening*; `frame_` is the unit of *rendering*. Under film one event may take one, two or three frames.

| Field | Type / values | Meaning |
|---|---|---|
| `evt_id` | e.g. `evt_beat_scene_0012_0003_0001` | |
| `order` | unstated | position within the beat |
| `description` | string | what is happening **at this instant** |
| `cast_age_state` ⚠️ | object — composite pointer, **all three parts always** | `cast_` **at** `age_` **in** `state_` |
| `cast_age_state.cast_` | ref → `cast_` | |
| `cast_age_state.age_` | ref → `age_` | |
| `cast_age_state.state_` | ref → `state_` | a `state_id` belongs to one character |
| `prop_state` ⚠️ | object — composite pointer | `prop_` **in** `mode_` |
| `prop_state.prop_` | ref → `prop_` | |
| `prop_state.mode_` | ref → `mode_` | |
| `location` | ref → `loc_`\|`subloc_` | |
| `motion_phase` | ref → `mov_` + enum: `anticipation` · `execution` · `aftermath` | which phase of which motion |
| `dialogue[]` | array\<ref → `dlg_`\|`dlgx_`\> | |
| `disclosure` | unstated | does this event give the audience something |
| `delivery_order` ⚠️ | unstated | Canon only |

> ⚠️ Leaf key names for the composite pointers are not given in the note; the dotted paths above use the prefixes the note names.

#### ● `panel_` — comic panel
*minted by* `panel_agent` · wave `5` · kind `compose` · model **`deepseek-v4`** · scope `comic` · fan-out per `page_`

**Each panel becomes exactly one `frame_` at wave 6** — and under comic the panel already *is* the drawn image, so there is nothing left downstream to decide about coverage. `panel_budget` is a **tiling, filled exactly**; it is not a cap and must not be read as one.

| Field | Type / values | Meaning |
|---|---|---|
| `panel_id` | e.g. `panel_page_0021_0001` | |
| `page_id` | ref → `page_` | |
| `order` | unstated | reading order within the page |
| `size` ⚠️ | a share of the page | **the rhythm decision** — give one panel the top half and every other panel is now smaller |
| `shape` ⚠️ | enum: `wide` · `tall` · `inset` · `bleed` · `borderless` | |
| `description` | string | what is happening at this instant |
| `cast_age_state[]` ⚠️ | array\<object\> | composite pointer |
| `cast_age_state[].cast_` | ref → `cast_` | |
| `cast_age_state[].age_` | ref → `age_` | |
| `cast_age_state[].state_` | ref → `state_` | |
| `prop_state[]` ⚠️ | array\<object\> | composite pointer |
| `prop_state[].prop_` | ref → `prop_` | |
| `prop_state[].mode_` | ref → `mode_` | |
| `location` | ref → `loc_`\|`subloc_` | |
| `dialogue[]` | array\<object\> | a **structured reference** per line |
| `dialogue[].id` | ref → `dlg_`\|`dlgx_` | the key is `id`, **never `cid`** |
| `dialogue[].lettering` | unstated | its lettering style |
| `sfx_lettering[]` | array | sound rendered **as drawing** — it occupies picture area |
| `motion_phase` ⚠️ | ref → `mov_` + phase | no enum given here, unlike `beat_agent` |
| `gutter_jump` | unstated; `none` is a legitimate value | what happens in the gap **before** this panel — the reader completes it. Filled on 34 of 47 panels in the live run |
| `delivery_order` ⚠️ | unstated | Canon only |

> ⚠️ `shape: inset` implies a containment relation the flat `order` list cannot express — flagged Open.

---

### Wave 6 — the picture

#### ● `frame_` — the rendered picture
*minted by* `frame_agent` · wave `6` · kind `render` · model **`deepseek-v4`** · fan-out per chunk

One call carries a whole container's frames, not one frame. *A frame authored alone is composed blind to the frames either side of it, so a scene comes back as a sequence of individually defensible pictures that do not cut together.*

| Field | Type / values | Meaning |
|---|---|---|
| `frame_id` | `frame_<chunk_id>_<NNNN>`, e.g. `frame_scene_0012_0001` | owned by the chunk, zero-padded place inside it |
| `evt_id` | ref → `evt_` | the event this frame draws — **several frames may carry the same one** |
| `location` | ref → `loc_` \| `subloc_` | |
| `view` | one slice, e.g. `orb_180` · `rad_180` | which orbital or radial slice the camera faces — **exactly one**, the resolved base |
| `edges[]` | array\<object\> | the `views` edge |
| `edges[].to` | ref → `subloc_` \| `loc_` | whose slice this frame faces |
| `edges[].type` | enum: `views` | makes the geometry **traversable in the store** rather than parseable out of prose |
| `edges[].view` | e.g. `rad_180` | duplicates the `view` field deliberately |
| `shot` | enum: `wide` · `full` · `medium` · `close` · `detail` | scale |
| `angle` | enum: `level` · `low` · `high` · `over-shoulder` | height and tilt relative to subject |
| `subjects[]` | array\<ref → `cast_` **at** `age_`, `xtr_`, `crd_`\> | the person and the life stage, **never the `state_`** |
| `props[]` | array\<ref → `prop_`\> | the object, **never the `mode_`** |
| `motion_phase` ⚠️ | names a `mov_` + one of `anticipation` · `execution` · `aftermath` | which phase of which motion this instant samples |
| `composition` | prose, **not coordinates** | what sits where, in relation |
| `dialogue[]` | array\<ref → `dlg_` \| `dlgx_`\> | whichever the atom above it placed |
| `focus` | string | what the eye is meant to land on |
| `palette_roles[]` | array\<ref → `vis_` role\> | which roles are present, and where |
| `delivery_order` ⚠️ | ordinal, not part of the id | *Identity answers which picture is this; order answers where is it seen* |

*Edges:* `views` : `frame_` → `subloc_`/`loc_` — the one slice the camera faces. Emitted by every frame including detail closes.

> ⚠️ `motion_phase` gives no shape for carrying both the `mov_` id and the phase token.
> ⚠️ Live contradiction the note resolves in its own favour: `state_tracker_agent` and `blocking_agent` still describe several frames on one event as *one instant seen three ways, not three instants*, while `frame_agent` now writes the emphasis pair as **two instants** naming different `motion_phase` values.

---

### Wave 7 — the four lenses ◐

They mint nothing. They patch **disjoint** fields on the picture nodes wave 6 wrote, which is the entire reason four lenses can pass over the same nodes at once with no merge step. `PATCH_TARGETS` = `frame_` `panel_`; under comic, `panel_` is the picture.

`view` is deliberately **not** blocking's — `frame_agent` keeps it, because `atmosphere_agent` structurally needs to read it at the instant blocking would be writing it, and `PATCH_FIELDS` is withheld from every wave-7 slice.

#### ◐ `blocking_agent` → `position`
*wave `7` · kind `render` · model `grok-4.3` · handoff `boundary_frame`*

| Field | Type / values | Meaning |
|---|---|---|
| `position` | object `{staging, mark}`, one patch per frame | where every body and object stands, how posed, relative to each other and to the place |
| `position.staging` | free prose | every body and every object, posed, relative. Opens on what the first frame inherits from the previous chunk's last frame |
| `position.mark` ⚠️ | array\<object\> | one short entry per placement. **An index into the prose, never a second telling of it** |
| `position.mark[].subject` | unstated | |
| `position.mark[].placement` | a few words | stage-relative and coordinate-free — *toward `orb_240` of the shelf, three paces off the rail* |
| `position.mark[].mark` ⚠️ | enum: `attested` · `placed` | **the only remaining defence that lets a reader spot invention** |
| `position.mark[].from` | unstated | naming the handle |

#### ◐ `blocking_agent` → `bearing`
*One patch per **chunk**, on the chunk's first frame.*

| Field | Type / values | Meaning |
|---|---|---|
| `bearing` | object `{bearings: [...]}` | which side of the place the staging is measured from, **for the run** — chosen with the whole chunk in view |
| `bearing.bearings[].place` | ref → `loc_` \| `subloc_` — **required** | 23 of 465 consecutive pairs change `location`, so a chunk spans places |
| `bearing.bearings[].wrap` ⚠️ | enum: `orbital` · `radial` | must be a wrap the named place actually **declares** |
| `bearing.bearings[].degrees` | must be a key that wrap actually holds | `000` · `060` · `120` · `180` · `240` · `300` |
| `bearing.bearings[].why` | unstated | why this bearing, for this place, across this chunk |

> ⚠️ `subloc_` was a silent contract failure: 0 of 33 blocking prompts carried one across the live run, while 262 frames sit in a sub-location.

#### ◐ `atmosphere_agent` → `light` · `weather` (owned set)
*wave `7` · kind `render` · model `grok-4.3` · handoff `none`*

Canon "Owned fields": `hour` · `light` · `shadow` · `weather` · `temperature` · `air` · `mood` · `palette_shift`.

| Field | Type / values | Meaning |
|---|---|---|
| `hour` | unstated | time of day — **the hour the light is doing, not the clock**. Never left unstated; a windowless interior inherits the hour its chunk's `chr_` supplies |
| `light` | unstated | sources, quality, direction, hardness. Carries the fact that a windowless room never sees the inherited hour |
| `shadow` | unstated | what shadows do here, and how deep |
| `weather` ⚠️ | unstated | the condition, **and whether it is visible in this frame or only felt** |
| `temperature` | unstated | as it shows on bodies and surfaces — breath, sweat, damp, stiff hands |
| `air` | unstated | dust, smoke, mist, clarity — **what the light has to travel through** |
| `mood` | one line | the emotional register of the light |
| `palette_shift` | bends `vis_` **roles**, never renames or replaces them | how this condition bends the palette |
| `inherited_from` ⚠️ | per channel | which layer supplied it — the room, the chunk, or the `chr_` hour standing behind a windowless one |
| `scene_condition` ⚠️ | chunk-level | the establishing state — **the sentence the whole chunk sits under** |
| `progression` ⚠️ | chunk-level | does the light change across this chunk. Structural changes must be paced *across* the frames |

> ⚠️ `inherited_from`, `scene_condition`, `progression` are in Emits but absent from the Canon owned-fields row, and the note never says which node a chunk-level patch lands on.
> ⚠️ `weather` is required to cite a source range "as **extent**", but no `extent` key exists in Emits and the segment-9 callout says the range "is gone from the claim rather than computed".
> `continuity_from` was **removed** — a guess in a continuity field is worse than a blank.

#### ◐ `sfx_agent` → `sound` (owned set)
*wave `7` · kind `render` · model `grok-4.3` · handoff `none`*

Canon "Owned fields": `ambience` · `effects` · `voice_treatment` · `perspective` · `silence`.

| Field | Type / values | Meaning |
|---|---|---|
| `ambience` ⚠️ | unstated | **the bed** — what this place sounds like with nothing happening in it. Comes from the `loc_` wrap, barely changes across a chunk. *Footsteps in `ambience` collapses bed and event* |
| `effects[]` ⚠️ | array\<object\> | an effect earns a record when **its absence would change what the moment means** |
| `effects[].what` | unstated | the sound, described |
| `effects[].source` | ref → `mov_` / `prop_`+`mode_` / a body — **required** | *Sound with no source is score, not effect* |
| `effects[].weight` | unstated | how much of the frame it occupies |
| `voice_treatment` | close · distant · muffled · over other noise · cut off | how the `dlg_`/`dlgx_` in this frame is heard. **Elaborates `delivery`, never overrules it.** Maps onto lettering style under comic |
| `perspective` | unstated | whose ears we are at, where the source establishes one; else the lens decides and records that it did |
| `silence` | unstated | deliberate absence, and what it makes audible. Defined against what came before — all inside the chunk |
| `sound_bed` ⚠️ | chunk-level | what this chunk sounds like underneath everything |
| `progression` ⚠️ | chunk-level | does the sound world change — the rain arriving, the room emptying |
| `signature` ⚠️ | chunk-level | the one sound this chunk is built on |

> ⚠️ The frontmatter says this lens patches `sound`, but **no field named `sound` appears anywhere** in Emits or Canon.
> ⚠️ `progression` collides with `atmosphere_agent`'s identically-named chunk field. *Two records of one fact is duplication; one record is a field owned by the wrong lens.*
> ⚠️ Under comic, effects become **lettered SFX** — drawn marks with placement, size and weight sitting inside the panel. Placement and size are required there and exist as no declared key.

#### ␀ `state_tracker_agent` — RETIRED (P10)

Removed from the live roster. Appearance continuity is now a **graph walk**: frame/panel → unit → `chr_` → `state_` (states_agent writes cause→`chr_` edges at 3.5). There is no chained wave-7 wardrobe pass, which is what removed the only `exit_state` handoff in the system.

Its historical field set, for reference: `subject_states[]` (`.cast_id` `.age_id` `.state_id`), `prop_states[]` (`.prop_id` `.mode_id`), `carried[]`, and chunk-level `entry_states` / `changes[]` / `exit_states` / `continuity_from`.

---

### Wave 8 — package · mechanical, never LLM-dispatched

`agents_for("8")` returns `[]`. `package.media.assemble` mints the tree from picture nodes at package time.

#### ● `media_` — hub per picture
⚠️ The note gives the namespace role only — *hub per picture → image / sound / video cids* — and **no field-level contract**.

#### ● `image_` — gen-ready still prompt ◀ THE IMAGE PROMPT
⚠️ Role only: *gen-ready still prompt (composition → focus → staging first)*. **No field-level contract.**

#### ● `sound_` — sound leaf
⚠️ Topics only: *ambience, perspective, effects, silence, voice, dialogue, speakers*. **No field-level contract.**

#### ● `video_` — per-frame motion leaf
⚠️ Role only: *per-frame motion leaf; wave 9 adds its clip-local primary prompt, ordered extension prompts, and timing plan*. **No field-level contract.**

#### ● `comic_page_` — one ready comic sheet ◀ THE PAGE PROMPT
⚠️ *page-claimed dialogue delivered onto panel slots + draw `prompt`* — `prompt` is the only field named, type unstated. `comic_page_` appears in the Namespaces table but **not** in the frontmatter `namespace:` line, which reads `media_ image_ sound_ video_` only.

---

### Waves 9–11 — layered video directing ◐

`video_prompt_agent` is retired. The live path is three sequential patchers on the container mailbox `video_{first approved frame}`:

| Wave | Agent | Field |
|---|---|---|
| 9 | `clip_planner_agent` | `video_clip_plan_v2` |
| 10 | `video_acting_agent` | `video_acting_plan_v2` |
| 11 | `video_motion_agent` | `video_motion_plan_v2` |

Legacy `video_prompt` / `video_extension_prompts` / `video_prompt_plan` fields may still be validated by `package.video_prompt` when present. They are not authored by a live agent.

---

## 4 · The envelope

Composed per agent by `storyatom/agents/roles.py::output_mandate` from that agent's `AgentSpec`, so the namespaces it names are the namespaces the roster gave it.

| Key | Meaning |
|---|---|
| `nodes[]` | the minted nodes |
| `edges[]` | declared edges |
| `patches[]` | field writes onto nodes another agent minted (wave 7, wave 9) |
| `has_more` | **inverted from v1.** No longer *ask me again* — it means *I did not finish my job*, said on the record. Surfaced on the run report and as a wave-3.5 gate finding. Sits once at the top level, never copied onto a node |
| `problems` | reported empty on the measured runs |

**Per-agent extras beside `nodes[]`:** `dialogue_agent` → `coverage{last_row_examined, source_last_row, silent[]}` · `location_agent` → `coverage` (roster call only) · `narrative_agent` → `logline`, `time_span`, `genre`.

**There is no `continuations` fan-out shape.** It was deleted rather than left unused: it licensed an early stop. Chrono restarted mid-source and broke `lane_seq` monotonicity; dialogue never reached ~40% of the speech after seven passes whose entire purpose was completeness. **One call, the whole source, and the ask says so.**

---

## 5 · Namespace index

| Namespace | Owner | Wave | What it is |
|---|---|---|---|
| `aes_` | aesthetic_agent | 1 | the look, as qualities |
| `age_` | cast_agent | 2 | a life stage of a person |
| `arc_` | arc_agent | 3.5 | how a person changes |
| `beat_` | beat_agent | 5 | film beat |
| `cast_` | cast_agent | 2 | featured cast member |
| `cfl_` | narrative_agent | 3 | conflict |
| `chr_` | chrono_agent | 3 | **the index bullet — the spine** |
| `comic_page_` | package_agent | 8 | ready comic sheet |
| `crd_` | presence_agent | 3.5 | a crowd |
| `cul_` | cultures_agent | 1 | a way of living |
| `cut_` | cuts_agent | 4 | trailer movement |
| `dlg_` | dialogue_agent | 2.5 | extracted dialogue |
| `dlgx_` | dlgx_agent | 3.2 | authored dialogue ⛨ |
| `evt_` | beat_agent | 5 | film event |
| `fac_` | faction_agent | 3 | faction |
| `frame_` | frame_agent | 6 | **the picture** |
| `image_` | package_agent | 8 | gen-ready still prompt |
| `ke_` | narrative_agent | 3 | key event |
| `lane_` | chrono_agent | 3 | timeline lane |
| `loc_` | location_agent | 2 | a place |
| `lore_` | lore_agent | 3 | history, standing conditions |
| `media_` | package_agent | 8 | hub per picture |
| `mode_` | prop_agent | 2 | a condition of one prop |
| `mov_` | movement_action_agent | 3.5 | **motion in three phases** |
| `nar_` | narrative_agent | 3 | narrative thread |
| `page_` | page_agent | 4 | comic page |
| `panel_` | panel_agent | 5 | comic panel |
| `prop_` | prop_agent | 2 | a handled object |
| `scene_` | scene_agent | 4 | film scene container |
| `sound_` | package_agent | 8 | sound leaf |
| `spc_` | species_agent | 1 | a kind of being |
| `state_` | states_agent | 3.5 | appearance state |
| `state_trigger_` | states_agent | 3.5 | ⚠️ no contract |
| `subloc_` | location_agent | 2 | a place owned by a place |
| `syn_` | synopsis_agent | 1 | what the story is |
| `thm_` | thematic_agent | 3 | theme + showcases |
| `video_` | package_agent | 8 | per-frame motion leaf |
| `vis_` | visuals_agent | 1 | the executable palette |
| `vw_` | viewer_agent | 3.5 | what the audience knows |
| `xtr_` | presence_agent | 3.5 | an extra |

---

## 6 · Where the generative prompts come from

The three prompt surfaces, and the fields that feed them.

```
  IMAGE  ──  image_  (W8, mechanical)
             ◀ frame_.composition  .focus  .shot  .angle  .view
             ◀ frame_.subjects[] → cast_.color · age_.face/hair/build · state_.wardrobe.*
             ◀ frame_.props[]    → prop_.description · mode_.appearance
             ◀ frame_.location   → loc_/subloc_.description · .orbital{} · .radial{}
             ◀ frame_.palette_roles[] → vis_.palette.*  ⊕ atmosphere.palette_shift
             ◀ atmosphere ◐ hour light shadow weather temperature air mood
             ◀ blocking   ◐ position.staging  position.mark[]  bearing.bearings[]
             ◀ aes_.register · .qualities[].shows_as · .restraint

  VIDEO  ──  video_  (W8 mechanical baseline → W9 agent refines)
             ◀ video_prompt · video_extension_prompts · video_prompt_plan
             ◀ mov_.description .performance .phases{anticipation,execution,aftermath}
                  .means .duration .actors[] .objects[] .from .to     → action_t
             ◀ dlgx_.text .delivery .mode  ⊕ dlg_.line .tone .delivery → dialogue_t
             ◀ sfx ◐ ambience effects[] voice_treatment perspective silence

  PAGE   ──  comic_page_  (W8)
             ◀ page_.recto_verso .turn_hook .turn_payoff .spread .panel_budget
             ◀ page_.lettering_chars ≤ balloon_budget(200)
             ◀ panel_[] slots ← dialogue[].id + dialogue[].lettering

  PANEL  ──  panel_  IS the picture under comic scope (no frame_ mint)
             ◀ panel_.size .shape .gutter_jump .sfx_lettering[]
             ◀ same subject/prop/location/atmosphere feeds as IMAGE
```

⚠️ Every wave-8 namespace — `media_` `image_` `sound_` `video_` `comic_page_` — has **no field-level contract in its note**. The arrows above are what the upstream notes say feeds them, not a declared schema. This is the single biggest gap in the catalogue.

---

## 7 · Work list — contradictions and unstated shapes

Every ⚠️ above, as a list. These are the decisions the catalogue could not make for you.

**No contract at all**

1. `state_trigger_` — declared in `namespace:` and the Role line, then Canon says "one owned namespace" and Emits documents only `state_`. No fields, no id form, nothing.
2. `media_` `image_` `sound_` `video_` `comic_page_` — wave 8 has five namespaces and zero field tables. Everything the image / video / page prompts actually contain is undeclared.
3. `lane_` — no Fields table; id and name read off an example block.

**Ownership disputes**

4. `xtr_` / `crd_` — cast_agent's frontmatter and Canon claim them; cast_agent's own callout and presence_agent say otherwise. `waves/spec.py` sides with presence. The two field sets also disagree (`label`/`speaks` vs `branch`/`genotype`/`how_many`/`applies`).
5. `baseline_form` / `variation` — species_agent forbids emitting them; cast_agent and presence_agent both still reference them.
6. `progression` — atmosphere_agent and sfx_agent both declare a chunk-level field of that name. *Two records of one fact is duplication; one record is a field owned by the wrong lens.*
7. `dlgx_.speaker` — Emits allows `xtr_`/`crd_` on ambient lines; dialogue_agent's Open section records that the role prompt still says cast-only. "The two notes currently disagree and one of them is wrong."

**Named in Canon, absent from Emits**

8. `delivery_order` on `beat_`, `evt_`, `panel_`, `frame_` — named as a field in Canon, `order` covers it in the tables.
9. `branch` on `cast_` and `age_` — required by the callout, no row in either emit table.
10. `inherited_from`, `scene_condition`, `progression` (atmosphere) and `sound_bed`, `progression`, `signature` (sfx) — in Emits, absent from the Canon owned-fields rows. Nor does either note say which node a chunk-level patch lands on.
11. `sfx_agent` patches a field called `sound` per the roster and frontmatter; no field named `sound` exists in the note.

**Shape unstated**

12. `loc_.orbital{}` / `radial{}` — bare `000`/`060`/… in the bearing table vs `orb_180`/`rad_180` in prose and in `frame_agent.view`. The literal keys are never stated.
13. `subloc_` id field — the one per-place table is keyed `loc_id`; nothing says what a sub-location's id field is called. No explicit `parent`/`owner` field either.
14. `evt_.cast_age_state` / `prop_state`, `panel_.cast_age_state[]` / `prop_state[]` — composite pointers with no leaf key names.
15. `frame_.motion_phase` — carries a `mov_` id **and** a phase token; no shape given. Same on `panel_`, which additionally gives no phase enum.
16. `state_.cause` — "free prose plus the `chr_` ids", two sub-fields never named.
17. `mov_.phases` — written as an arrow sequence; object with three leaves, ordered list, or enum of the phase reached is not stated. `mov_.from`/`to` alternative value ("a spatial relation within one place") has no form.
18. `arc_.turns[]` / `standing_moved[]` — "each with what moved and why" / "each with the `fac_` id"; no sub-fields.
19. `vw_.disclosed[]` — content and mode combined, no named sub-fields.
20. `lore_.contested` — flag, but required to carry both accounts and both evidence sets.
21. `blocking.position.mark` — "one short entry per placement" then "the entries"; object or list not stated. `mark.mark` also repeats its parent's name.
22. `atmosphere.weather` — required to cite a range "as extent"; no `extent` key exists and the segment-9 callout says the range is gone from the claim.
23. `chr_` gap markers — present in the emitted example, absent from the Fields table, no field name.

**Semantic hazards**

24. `rel_.asymmetric` — the stated meaning ("whether it runs the same way both ways") is the inverse of the field name.
25. `fac_.kind` and the agent's `kind/declare` tag are the same word for two different things. Same for `syn_.cid` vs. every other wave-1 `<prefix>_id`.
26. `aes_id` / `vis_id` cardinality — "exactly one per piece" in Emits, several permitted in the same row and in Open. Canon cannot enforce one.
27. `prop_.seen: false` with a populated `modes[]` is stated to be a contradiction; nothing in the field table encodes it.
28. `frame_agent` writes an emphasis pair as **two instants** with different `motion_phase`; `state_tracker_agent` and `blocking_agent` still describe it as *one instant seen three ways*.
29. Two write paths for `video_prompt` / `video_extension_prompts` / `video_prompt_plan` — the mechanical baseline and the wave-9 agent. Precedence on re-run unstated.
30. `graph/cut.py` is dead code expecting v1 `cut_` fields (`image`, `pace`, `title`, `knowledge`, `source_event_id`) that v1.5 does not emit.
31. `thm_.showcases[]` nest under one theme; the note itself says the relation is many-to-many and showcases probably want their own ids.
32. `nar_.logline` / `time_span` / `genre` sit at the registry top level, not on a node; the note leaves per-thread vs. whole unresolved.
