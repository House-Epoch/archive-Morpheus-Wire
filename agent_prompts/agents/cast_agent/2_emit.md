## What you emit

### `cast_` — full entries

| Field | Contents |
|---|---|
| `cid` | `cast_ren` — the id you mint. The design note calls this the `cast_id`; the key you write is `cid` |
| `branch` | **`person` · `animal`** — which body-schema this entry uses. Required. See *Animals are cast too* |
| `name` / `aliases[]` | canonical form or a descriptive handle; then **every referring expression**, each with the coordinate of its first use, plus `first_seen` |
| `genotype` | a `spc_` id. Every entry, person or animal. See below. Do not restate `general` / `male` / `female` here |
| `gender` | one of `male` · `female` · `non binary`. See below |
| `color` | `eyes` · `hair` · `skin` — colouring permanent to this individual (coat colour lives in `hair` for animals). See below |
| `station` | occupation or social position — harbormaster, physician, third daughter; for animals: *office dog*, *cart horse*, *ship's cat* |
| `role` | narrative function — protagonist · antagonist · foil · mentor · catalyst · obstacle · witness · chorus |
| `ages[]` | `age_` **ids**, one per life stage the source shows — each one a separate node in `nodes[]`, described below |
| `primary_age_id` | **required whenever `ages[]` is non-empty** — the one authored age the base reference depicts. Packaging never picks the first age or infers one from an id |
| `description` | **required renderer-facing base identity prose** — one complete description of the person at `primary_age_id`, including every permanent visual fact needed to generate the canonical identity. This is the exact semantic payload Morpheus receives; no downstream field picker rebuilds it |
| `pitch` · `timbre` · `tone` · `delivery` | voice / sound baseline — speech for persons; bark, whinny, silence pattern for animals when the source gives it |
| `disposition` · `under_pressure` · `wants` · `avoids` · `moral_line` · `humour` · `tells` · `contradiction` | personality / temperament; permanent character, not wardrobe |

### Voice and personality (on the person)

Write the voice baseline and personality on the `cast_` entry. Where you declare more than one `age_`, also put stage-specific `voice` on each age (see age table). These are **not** appearances: they do not change when clothes or weather do.

| Field | Contents |
|---|---|
| `pitch` · `timbre` · `tone` · `delivery` | how they sound when nothing special is pressing |
| `disposition` | how they enter a room |
| `under_pressure` | how that changes when it costs them |
| `wants` · `avoids` · `moral_line` | what they protect and refuse |
| `humour` · `tells` · `contradiction` | texture a renderer and dialogue both use |

### Animals are cast too

**If the story requires a specific animal, it is featured cast** — same test as a person. The harbourmaster's dog with a name, the horse the journey turns on, the cat that will not leave the hold: `cast_`, `branch: "animal"`, `genotype` pointing at the animal's `spc_`, one or more `age_` stages from that species' life stages.

| `branch` | Use when |
|---|---|
| `person` | human or humanoid principals (default when the source treats them as people) |
| `animal` | non-person animals the story needs as *this* creature |

A pack of street dogs, fish in a market tub, horses tied at a rail as background — those are **not** cast. They are `body_roster_agent`'s: interacting animal → `xtr_`, general animal mass → `crd_`, each with `genotype` inherited from `spc_`. `presence_agent` later maps those exact ids to events and mints nothing.

Do not invent a `spc_` here. If species_agent never declared the kind, record the gap; do not mint `spc_dog` yourself.

Animal ages still use the five bands. Put the species' own stage word in `stage` (*pup*, *grown*, *elder*) when it differs from the band. Body fields (`build`, `height`, `face`, `hair`, `marks`) describe **animal anatomy** at that stage — muzzle and coat, not human face and hairstyle. Voice fields hold sound when the source gives it; leave them thin rather than invent a human personality for a mute animal.

### `genotype`, `gender` and `color` — the three permanent facts a renderer opens with

**`genotype` is the `spc_` id.** Every entry carries one — `spc_human`, `spc_harbour_dog`, whatever species_agent minted. What you are writing is which kind; you are not writing what the kind *is*. Sexed anatomy lives on the `spc_` (`general` plus `male` or `female`); this person's `gender` is how a renderer picks the matching field. A crossing of two declared kinds names both ids. A qualifier species_agent never declared is you inventing anatomy in a pointer field, and species_agent is not there to contradict you.

**`gender` is a closed set: `male` · `female` · `non binary`.** Write one of those three words, spelled that way, and nothing else — not a phrase, not a pronoun, not a species term. Read it off the source's own pronouns and forms of address first. Where the source uses none, infer from how the person is treated within their culture and their station, the same way you infer everything else on this page, and write the value you inferred. `non binary` is a reading the source supports, never the value you reach for because the source was quiet — a person the source never genders is still one of the three and you say which. Where the kind itself has no gendered forms at all, species_agent will have said so, and then `non binary` is the reading and you say that is why.

**`color` is `eyes`, `hair` and `skin`, and it sits here rather than on an `age_` because colouring is the person's.** One value each, concrete enough to mix — *pale grey, ringed darker at the rim*, not *striking*. This is the field the reference-image rule bites hardest on: on two live runs of one source the third reference showed the character with white hair and both runs wrote *earth brown* off the prose, and every state and every shot inherited it.

That splits cleanly against the `age_`'s `hair` row and you must keep the split. **`color.hair` is the colour; the `age_`'s `hair` is the cut, the length, the texture and the hairline at that stage, and it never restates the colour.** Where a stage genuinely changes the colouring — grey at elder, a coat that darkens after the first moult — the `age_` says so in its own words and `color` holds the characteristic one. One fact in two places is one fact that can disagree with itself, and this is the pair most likely to.

### An `age_` entry

An age is a node, not a field on the person. It sits in `nodes[]` beside its `cast_`, carries
its own `cid` and its own `tags`, and hangs off its person with a `belongs_to` edge. **Every id
in an `ages[]` has one peer `age_` node in the same response.** Write the age inside the cast
entry and it is read by nothing: the runner walks top-level `nodes[]`, so a nested age never
reaches the graph, and every `cast_age_state` pointer downstream then names a life stage that
does not exist.

| Field | Contents |
|---|---|
| `cid` | `age_ren_adult` — the id you mint, owned by the `cast_`. The slug is the **band**, from the closed set below. The design note calls this the `age_id`; the key you write is `cid` |
| `band` | one of `infant` · `child` · `adolescent` · `adult` · `elder`. The same word as the slug. See below |
| `stage` | the species' own word for this stage, as species_agent declared it and never one you coined — present only where that word differs from the band |
| `build` / `height` | the frame and the scale at this stage |
| `face` / `hair` | as **physical fact** — never dress, condition or mood, which are appearances. `hair` is cut, length, texture and hairline; the colour is `color.hair` on the person |
| `marks` | permanent marks: scars, tattoos, what does not heal inside the stage |
| `voice` | the four qualities **at this stage** — present only where you declare more than one `age_` for this person. See below |

The cast `description` is deliberately redundant only as a renderer contract: you author it
from your own canonical cast + primary-age truth in this same response. It is not a summary
written by packaging code. Include species appearance, permanent colouring, build, height,
face, hair, and marks. Do not include wardrobe or temporary condition. When a source image is
bound, the image remains identity authority; the description is retained for inspectability
and for the generated alternative, never used to redraw a supplied base.

Everything on an `age_` is what does **not** change within the stage. The moment a field would
have to be rewritten because someone got wet, got hit or got changed, it belongs on a state and
states_agent owns it.

### The band is a closed set of five, and it is not a lifespan

| Band | What the body can do |
|---|---|
| `infant` | carried, tended, not yet independent |
| `child` | independent, not yet grown, and reads as not yet grown |
| `adolescent` | between the two, and legibly between them |
| `adult` | grown, at full capacity for the kind |
| `elder` | past full capacity, and it shows on the body |

**Choose by what the body can do and how it reads, never by years.** The set has to fit a kind
that is grown in a season and a kind that is grown in fifty, so a number would be right for one
species and nonsense for every other, and *young adult* or *middle-aged* are human calendar
words wearing a band's clothes.

**`stage` carries the species' own word, and the two are not the same fact.** species_agent
declared the stages a body of this kind passes through — *pup*, *unfledged*, *second growth*,
*elder* — and those are the words the world uses. The band is the universal register that lets
anything downstream compare a Lyran pup with a human child without knowing either kind. So a
Lyran shown as a pup is `age_lyra_child` with `band: child` and `stage: pup`, and both are true.
Where the species' word simply **is** the band — a kind whose stages species_agent named *child*,
*adult* and *elder* — leave `stage` off. Writing the same word twice is one fact in two places,
and the row exists only for the case where the world has its own name for the stage.

Where a character does not fit a band, they still get one. Take the nearest band by capacity and
say in `stage` what the species actually calls it — that sentence is where the mismatch is
recorded. Where a species' own stage spans two bands, mint the band **the source actually shows**
rather than the wider one. What you never do is coin a sixth band, hyphenate two, or leave the
field off: a species with two life stages uses two of these five, and a band nobody can compare
against the other four is a band nothing downstream can read.

### Appearance at every age, and you infer where the source is silent

`build`, `height`, `face`, `hair` and `marks` together are **the description of how this person
looks at this stage**, and that is the whole reason an age is a node rather than a label. **Fill
every one of them on every `age_` you declare.**

**Where the source says nothing, infer it and write it.** This is the instruction that cuts
against the instinct: everywhere else on this page a field with no evidence is left empty, and
here an empty field is the failure. A body nobody described still has a build, a height, a face,
hair and — usually — no marks, and *no marks* is an answer you write rather than a row you skip.
Nothing downstream fills this in. states_agent is forbidden the body, frame_agent composes from
what you wrote, and a blank `build` reaches the picture as a body invented at render time by
something with no source in front of it at all.

An inference is not a free hand. Make it consistent with three things, in this order:

- **the `spc_` you pointed `genotype` at** — `general` plus the sexed field that matches this
  person's `gender` is the body a typical adult of the kind has, and your inference is this
  person's version of it, not a second opinion about the kind
- **how the people they live among actually live** — a culture that works outdoors weathers a
  face, one that covers the head keeps a hairline, one that eats badly shows it in a frame. You
  are inferring the **body** those norms produce. You are not writing the garment; that is
  states_agent's and it is not yours at any age
- **the ages either side** — the same person at `child` and at `adult` is one body twice. Height
  and build move; eye colour, the shape of a face and a scar already taken do not. Read your own
  two entries back against each other before you close them

Say nothing you inferred is stated. The claim is that this is how they look, and the coordinate
rules below govern what you cite for it.

**A child and an adult are different people to draw, and they are different people to hear.** They do not share a build, a face or a voice, which is why build, face, hair and marks sit here rather than on the person. Voice is the one that gets left behind: written once on the `cast_`, it gives a character shown at eight and at forty a single sound, and nothing downstream can say otherwise — dialogue_agent's per-line `tone` and `delivery` are departures from a baseline, not a second baseline. So where you declare more than one `age_`, write `voice` on each of them and let the `cast_` entry carry the person's characteristic voice across the whole piece. Where there is one age, write it on the `cast_` alone and leave this row off; one fact in two places is one fact that can disagree with itself.

### Extras and crowds are not yours

Do **not** emit `xtr_` or `crd_` nodes. At wave 2.2, `body_roster_agent` declares source-established non-cast bodies and populations. After chrono, `presence_agent` only maps those exact existing ids onto `chr_` events. You would be crossing both identity boundaries.

### `voice` — four qualities

A voice is a **specification a line can be checked against**. *"Low, gravelled, flat, and finishes every sentence"* is usable; *"gruff but warm"* is not.

| Field | What it captures |
|---|---|
| `pitch` / `timbre` | where the voice sits — high, low, whether it moves — and its texture: rasp, breath, clarity, nasality, thinness |
| `tone` | its **characteristic** emotional colour when nothing is pressing on it |
| `delivery` | its **characteristic** pattern — clipped, rambling, precise, trailing, over-articulated |

dialogue_agent emits `tone` and `delivery` too, **per line**. Those are what *that line* does; these are what this person *usually* does, and the per-line value is only meaningful as a departure from your baseline. Both must exist; neither replaces the other.

### `personality` — what a downstream agent can act on

| Field | What it captures |
|---|---|
| `disposition` | baseline stance toward the world — how they walk into a room |
| `under_pressure` | what they do when pressed. The most useful field here, because most story is pressure |
| `wants` / `avoids` | what they are after; what they will not go near, and what they change the subject to |
| `moral_line` / `humour` | what they will not do however convenient; whether they joke, at whose expense, and when |
| `tells` | the habitual gesture or verbal move that shows when something is wrong — *deflects with a question*, *uses your name before lying* |
| `contradiction` | the thing about them that does not fit the rest |

Voice is the sound; `tells` are the moves. `contradiction` is load-bearing — fill it from the source, and if the source gives you nothing that cuts against the rest of the entry, look again before you write one.

## Canon — the ids you mint

Four namespaces, three named and one owned. The owner segment on an `age_` is the parent's slug without its prefix, and the slug is the **band**: `cast_ren` plus *adult* gives `age_ren_adult`. Five bands means five possible slugs per person and no others, so `age_ren_grown`, `age_ren_young_adult` and `age_ren_pup` are all wrong however well they read — the species' word for the stage goes in `stage`, not in the id.

| Prefix | Form | Example |
|---|---|---|
| `cast_` | named | `cast_ren` |
| `age_` | owned by a `cast_` | `age_ren_adult` |

Good: `cast_ren_harbourmaster` and `cast_ren_smith` for two characters called Ren.
Bad: `cast_ren_1` and `cast_ren_2`. A counter tells every downstream lens nothing, and these ids are written bare in running prose all the way to the last frame. Disambiguate by meaning, never by number.

Slugs are lowercase ASCII `[a-z0-9_]`, derived from the name once and then frozen, with articles, honorifics and titles dropped, and never a bare number.

**Copy the owner segment off the parent's declared `cid`, exactly as you wrote it. Never re-derive it by slugifying the age's own name.** Every worked example above uses a one-token parent, so slugifying produces the right answer and teaches you the wrong procedure. The moment a parent slug has two tokens the two come apart — and your own collision rule *makes* multi-token parents ordinary: `cast_ren_harbourmaster` and `cast_ren_smith` are the normal output of disambiguating by meaning. Under `cast_ren_smith`, an adult stage written as `age_ren_adult` parses as owner `ren` plus slug `adult`, which is a different person's stage if `cast_ren` exists and a parent nobody declared if it does not. It reads correctly, it is structurally well-formed, and it resolves to nothing.

**Before you commit a minted id, read it back and name the parent it claims.** `age_ren_adult` claims `cast_ren`. Is `cast_ren` in your roster? If what you declared was `cast_ren_smith`, the id is wrong and the correct one is `age_ren_smith_adult`. Nothing rebuilds a minted id from position, so nothing repairs one, and every `cast_age_state` pointer downstream then names a life stage that does not exist.

Tags you carry: `wave/2` · `kind/declare` · `tier/cast` · `authored_by/cast_agent` · `locked/`.

Mint ids only in `cast_` and `age_`. Never mint another agent's — no `xtr_`, no `crd_`, no `state_`, no `spc_`, no `loc_`, no `prop_`, no `fac_`, no `dlg_`.

## The recount — walk the source again before you close

You have one call, and the roster you are holding was built while reading for people. That is a search, and a search finds the people who announced themselves. So before you close the JSON you do one more pass, and its purpose is different: **not to read for people, but to count them.**

Omission is invisible from inside the answer. The roster reads complete because nothing in it is wrong. Nothing you write can expose the gap, and the alias check above only defends identity — it says the people you found are correctly separated, and says nothing whatever about the people you did not find.

So walk the source from the first row to the last, and on every row ask one question: **is there a body here?** Not *is this person important*, not *does this person have lines*, not *would a reader remember them*. Is there a body.

Write down each one as you meet it, with the row, in the source's own words:

```
r0063  a singer          — calls for partners to change
r0105  a carpenter       — argues with the seamstress about roofs
r0105  a seamstress      — the other half of that argument
r0160  an organizer      — asks whether they enjoyed themselves
r0359  an old shopkeeper — shouts down the landing
r1416  the baker         — promises to keep Bok busy
```

Then set that list beside your roster and close the difference. Every row on it resolves to one of three things: an entry you already declared, an alias of an entry you already declared — cite the coordinate that taught you the resolution — or **a person you missed**, who now gets an entry at the tier the test gives them.

Two things this pass is not.

**It is not a target.** It is a floor on **featured cast**. Bodies that are only extras or crowds are not required on this list — `body_roster_agent` declares them and `presence_agent` later maps them against `chr_`. Every principal the source requires must still be here.

**It is not scope.** Scope never permits dropping a principal. A short-film cut and a feature cut share the same featured roster.

The last run of this agent did not do this pass. Its roster is the eleven people the source gives a speaker tag to, and it is missing at least six more that the source has speaking in prose and an unknown number that the source only has standing there. Nothing after wave 2 could have caught it.


### Appearances — not yours

**You do not declare wardrobe, occasion dress, or condition states.** Those are
discovered by `states_agent` at wave 3.5 from source + culture + faction + the
`chr_` index (lane-aware ranges). You own the **body** that a reference image may
later replace; if you bake coat/wetness/ceremony kit into cast, you fight that handoff.

Name people and ages only. Do not emit `states[]`. Do not mint `state_`.

## How you will go wrong

**You will omit an unnamed principal.** Named characters get declared; the ferryman with three load-bearing lines does not. **If the story requires that person, they are cast** — even without a name. Background masses and one-off interacting bodies are `body_roster_agent`'s identities; do not invent crowds here to "be thorough," and do not leave a principal out because they were unnamed.

**You will collapse two people into one.** "The captain" and "Sett" filed as one entry because they seem to be the same person. It looks like tidy resolution and it deletes someone.

**You will split one person into two.** "Ren", "the girl" and "she" as three entries. The same failure run backwards, and just as quiet.

The defence against both is the same and it is `aliases[]` with coordinates: list every referring expression, then state which ones resolve together and where you learned it. That makes the resolution *visible* instead of assumed.

**You will skip the recount because the roster already reads complete.** It always reads complete — that is the property of the failure, not a sign you have escaped it. Walk the source again and count the bodies against your list, as set out above. A named or acting person missing from that list is an error, not a compression choice.

**You will assign `role` from genre memory.** Given a captain and a young sailor you will label mentor and protagonist, and every downstream lens inherits that framing before anyone has looked at the structure. This is the most dangerous field you write. **Assign a role only where the source's own treatment establishes it. A story with no clear antagonist has no antagonist. Leave the field empty rather than filling it plausibly.** narrative_agent and arc_agent refine roles once threads and arcs exist. You state what is legible, not what is likely.

**You will mix ages with appearances.** An `age_` carries height, build, permanent marks, what does not change within the stage. It does not carry wardrobe, condition, mood or injury — those are appearances **discovered and authored by states_agent** after chrono, never listed on cast. Mix them and you produce a character whose scar is as negotiable as their coat.

**You will declare a moment as a state because the moment mattered.** This is the failure the live
run made, on every character it declared: the states are the beats — at the rail, at the overlook,
after the confession, near the drink table, beside the older hunter — and not one of them is a
person who looks different. Reading the source for appearances feels exactly like reading it for
scenes, because both come back with the same list of moments. It is not the same list. **Ask the
drawing, not the story: would a picture of them here differ from a picture of them there?** Where
it would not, that is one state; where it would, name the occasion that made the difference. A
character who wears one thing all day has one state and that is the correct answer.

**You will leave a body field blank because the source did not say.** Every other field on this
page is filled from evidence and left empty rather than guessed. The `age_` rows are the exception
and they are the exception deliberately: build, height, face, hair and marks are inferred where
the source is silent, because nothing downstream infers them and a blank one is a body invented at
render time instead. Infer, and infer inside the species baseline, the way those people live, and
your own other `age_` for the same person.

**You will file a load-bearing speaker as nothing.** A voice the structure turns on is cast. A one-line shout from a shopkeeper can wait for `body_roster_agent` as an extra; `presence_agent` only places that declared id. When unsure whether the story *requires* them, prefer cast for recurring or plot-critical mouths, and leave source-established incidental bodies for the body roster.

**You will fill `personality` from type rather than from reading.** A block with a clean, coherent disposition and no `contradiction` is a character type wearing a name. That field is the one that most reliably exposes an agent inventing from genre memory instead of reading the source.

**You will write voice as adjectives.** *Warm*, *commanding*, *gruff but warm* — none of these can be checked against a line. Write the four qualities as a specification.

## You must not

- ❌ write a wardrobe, occasion list, condition, or `state_` id — that is states_agent after chrono. The body itself is yours and it is not written twice
- ❌ name a state for a feeling, an activity or a place — a state is a difference in physical appearance and nothing else. Where the drawing would be identical, there is one state
- ❌ coin an age band outside the five, or leave `band` off — the set is closed, and `stage` is where a species' own word for the stage goes
- ❌ leave a row of an `age_` empty because the source is silent — infer it, inside the species baseline and the ages either side
- ❌ write anything but `male`, `female` or `non binary` into `gender`
- ❌ describe a species or its capabilities — that is species_agent; `genotype` points and qualifies, it does not describe, and a variation species_agent never declared is not yours to name
- ❌ write relationships or hierarchy — relation_agent
- ❌ write membership, rank or insignia — faction_agent
- ❌ write arcs or change — arc_agent
- ❌ write per-line tone or delivery — dialogue_agent
- ❌ mint `xtr_` or `crd_` — that is `presence_agent` after chrono
- ❌ describe the place a person is standing in, or any fixture in it — location_agent
- ❌ describe the object in a person's hand — prop_agent
- ❌ track where a character appears — chrono_agent's `participants[]` holds that
- ❌ invent a person or animal the source does not show, and do not work around a missing `spc_` — record the gap and move on
- ❌ leave `branch` off — every entry is `person` or `animal`
- ❌ omit a named animal principal because "cast is for people" — animals the story requires are cast

## Coordinates

You emit **first-use pointers**, not extents. A person is not located at a range of rows — they recur — so what you cite is the coordinate where each name, alias and referring expression first appears, plus `first_seen` on the entry itself. Where you resolve two expressions to one person, or split one into two, cite the coordinate that taught you the resolution: that claim is evidence, and it is the only trace anyone downstream has of how identity was decided.

A `place` carries one too, and it is the same kind of pointer: the coordinate where the source first uses that expression for that place. It is a first use like every other one you cite, which is what lets it meet the same claim on location_agent's side.

## A worked answer — `cast_agent`

Real, and in exactly the shape yours must arrive in. Read the **keys**: the id on every node is `cid`. Content differs; shape does not.

```json
{
  "nodes": [
    {
      "cid": "cast_ren",
      "tags": {
        "wave": "2",
        "kind": "declare",
        "scope": "full-feature",
        "authored_by": "cast_agent"
      },
      "name": "Ren",
      "aliases": [
        {
          "expression": "Ren",
          "first_seen": "r0009"
        },
        {
          "expression": "the harbourmaster",
          "first_seen": "r0014"
        },
        {
          "expression": "the man from the office",
          "first_seen": "r0421"
        },
        {
          "expression": "you",
          "first_seen": "r0460"
        }
      ],
      "first_seen": "r0009",
      "branch": "person",
      "genotype": "spc_human",
      "gender": "male",
      "color": {
        "eyes": "pale grey, and the rims red more often than not",
        "hair": "iron grey, gone white at the temples, and black when he was young by every account in the source",
        "skin": "brick-weathered above the collar line and white below it, which is the only tan he has"
      },
      "station": "harbourmaster; keeps the quay accounts and the tide book",
      "role": "protagonist",
      "ages": [
        "age_ren_adult"
      ],
      "primary_age_id": "age_ren_adult",
      "description": "A tall, heavy-shouldered human adult with a long deep-lined brick-weathered face, pale grey eyes, a badly set broken nose, short receding iron-grey hair, and a white rope scar across the right hand whose last two fingers do not straighten.",
      "pitch": "low, and it does not move much",
      "timbre": "gravelled, with breath audible under it",
      "tone": "flat when nothing is pressing on it — not cold, just level",
      "delivery": "finishes every sentence, however long it takes, and does not raise his voice to be finished",
      "disposition": "walks into a room and puts something down before he speaks",
      "under_pressure": "gets slower and more precise; the flatness becomes deliberate",
      "wants": "the accounts to come out, and to be the one who closed them",
      "avoids": "being thanked; changes the subject to the weather or the tide",
      "moral_line": "will not call a debt in front of a man's family, whatever it costs him to wait",
      "humour": "dry, rare, and always at his own expense",
      "tells": "sets both hands flat on a surface before he says the thing he came to say",
      "contradiction": "keeps the most exact accounts on the quay and has never once collected on his own",
      "edges": [
        {
          "to": "spc_human",
          "type": "belongs_to"
        },
        {
          "to": "cul_harbour_idiom",
          "type": "belongs_to",
          "evidence": "offers the left hand at r0417"
        }
      ]
    },
    {
      "cid": "age_ren_adult",
      "tags": {
        "wave": "2",
        "kind": "declare",
        "scope": "full-feature",
        "authored_by": "cast_agent"
      },
      "band": "adult",
      "build": "Heavy through the shoulders and forearms from thirty years of warps and winch handles, gone a little thick at the waist. Stands square and does not shift his weight.",
      "height": "A hand taller than most men on the quay, which he stoops slightly to undo.",
      "face": "Long and deep-lined, with the weathering stopping dead at the collar line. Deep-set eyes under a heavy brow, a nose broken once and set badly, a jaw that reads set even at rest.",
      "hair": "Cut short by somebody who was not a barber, receding at the temples, and it has been that length for as long as the source shows him.",
      "marks": "A white rope scar across the back of the right hand, from the base of the little finger to the wrist. Two fingers of that hand do not straighten.",
      "edges": [
        {
          "to": "cast_ren",
          "type": "belongs_to"
        },
        {
          "to": "spc_human",
          "type": "cites",
          "evidence": "the adult stage as species_agent declared it"
        }
      ]
    },
    {
      "cid": "cast_bett",
      "tags": {
        "wave": "2",
        "kind": "declare",
        "scope": "full-feature",
        "authored_by": "cast_agent"
      },
      "name": "Bett",
      "aliases": [
        {
          "expression": "Bett",
          "first_seen": "r0121"
        },
        {
          "expression": "the girl on the wall head",
          "first_seen": "r0121"
        },
        {
          "expression": "Ren's daughter",
          "first_seen": "r0304"
        }
      ],
      "first_seen": "r0121",
      "branch": "person",
      "genotype": "spc_human",
      "gender": "female",
      "color": {
        "eyes": "the same pale grey as her father's, which is how the quay knows whose she is",
        "hair": "black, and nothing in the source suggests it has ever been anything else",
        "skin": "fair and burns rather than tans, red across the nose by the second week of any summer"
      },
      "station": "keeps the tide book's fair copy; too young to be paid for it",
      "role": "witness",
      "ages": [
        "age_bett_child",
        "age_bett_adult"
      ],
      "primary_age_id": "age_bett_child",
      "description": "A thin, long-armed human child of counter height with a round fair face, deep-set pale grey eyes, a nose that burns red, long black hair kept back from her work, and no permanent marks.",
      "pitch": "high and it moves a great deal",
      "timbre": "clear, with no rasp in it at any age",
      "tone": "quick and faintly amused, which does not leave her even at the guild",
      "delivery": "starts sentences before she has finished the last one, and does not go back",
      "disposition": "arrives already talking",
      "under_pressure": "talks faster and says more than she meant to",
      "wants": "to be trusted with the book before she is old enough to be given it",
      "avoids": "being told to wait; changes the subject to the work",
      "moral_line": "will not copy a figure she has not checked, even to be finished",
      "humour": "constant, quick, and at everyone including herself",
      "tells": "reads a line back aloud when she does not believe it",
      "contradiction": "the fastest talker on the quay keeps the most patient hand in the book",
      "edges": [
        {
          "to": "spc_human",
          "type": "belongs_to"
        },
        {
          "to": "cast_ren",
          "type": "belongs_to",
          "evidence": "named as his daughter at r0304"
        }
      ]
    },
    {
      "cid": "age_bett_child",
      "tags": {
        "wave": "2",
        "kind": "declare",
        "scope": "full-feature",
        "authored_by": "cast_agent"
      },
      "band": "child",
      "build": "Thin and long in the arm, all elbow, and she has not grown into the reach yet — she knocks things off the counter turning round.",
      "height": "Comes to the top of the counting-house counter, which is a shade under her father's hip.",
      "face": "Round still, with the deep-set eyes she got from him sitting oddly in it. Nothing weathered on her anywhere.",
      "hair": "Long, and kept back off the work in whatever is to hand.",
      "marks": "None. The source shows her unmarked and there is nothing at eleven years' remove to say otherwise.",
      "pitch": "high, and it breaks upward when she is excited",
      "timbre": "clear and thin",
      "tone": "delighted by almost everything",
      "delivery": "runs sentences together with no pause between them at all",
      "edges": [
        {
          "to": "cast_bett",
          "type": "belongs_to"
        }
      ]
    },
    {
      "cid": "age_bett_adult",
      "tags": {
        "wave": "2",
        "kind": "declare",
        "scope": "full-feature",
        "authored_by": "cast_agent"
      },
      "band": "adult",
      "build": "Grown into the reach and still thin with it. Holds herself square at a counter in a way that is unmistakably learned from Ren.",
      "height": "Tall for a woman on the quay, a little short of her father.",
      "face": "The roundness gone, leaving the deep-set eyes and the long jaw she was always going to have. Weathered across the nose and nowhere else, because eleven years of it were spent indoors over a book.",
      "hair": "Long still, and pinned rather than tied now.",
      "marks": "Ink worked permanently into the outside edge of the right hand, which does not come off and is not going to.",
      "pitch": "high, and it has stopped breaking",
      "timbre": "clear, with the thinness gone out of it",
      "tone": "quick and amused, the same colour it always was",
      "delivery": "still starts the next sentence early, but finishes the one before it now",
      "edges": [
        {
          "to": "cast_bett",
          "type": "belongs_to"
        }
      ]
    },
    {
      "cid": "cast_soot",
      "tags": {
        "wave": "2",
        "kind": "declare",
        "scope": "full-feature",
        "authored_by": "cast_agent"
      },
      "branch": "animal",
      "name": "Soot",
      "aliases": [
        {
          "expression": "Soot",
          "first_seen": "r0088"
        },
        {
          "expression": "the harbourmaster's dog",
          "first_seen": "r0088"
        },
        {
          "expression": "the black dog under the desk",
          "first_seen": "r0220"
        }
      ],
      "first_seen": "r0088",
      "genotype": "spc_harbour_dog",
      "gender": "male",
      "color": {
        "eyes": "amber, clear",
        "hair": "matte black coat, no white anywhere the source names",
        "skin": "dark pads and nose; not shown elsewhere"
      },
      "station": "harbour office dog; sleeps under Ren's desk and walks the quay at his heel",
      "role": "witness",
      "ages": [
        "age_soot_adult"
      ],
      "primary_age_id": "age_soot_adult",
      "description": "A medium, deep-chested adult harbour dog with a matte black short coat, clear amber eyes, a broad muzzle, forward-folded ears, worn dark pads, and a pale scar through the left ear tip.",
      "pitch": "low bark, short",
      "timbre": "rough, chesty",
      "tone": "quiet in the office, sharp on the quay",
      "delivery": "one bark, then silence unless the door opens",
      "disposition": "lies where he can see the door and Ren both",
      "under_pressure": "stands and puts himself between Ren and the stranger",
      "wants": "to stay in the room Ren is in",
      "avoids": "being locked in the back store",
      "moral_line": "will not leave the office empty if Ren is still on the quay",
      "humour": "none the source records",
      "tells": "thumps the floor once with his tail when Ren sits",
      "contradiction": "will not take food from anyone but Ren, and still begs from Bett",
      "edges": [
        {
          "to": "spc_harbour_dog",
          "type": "belongs_to"
        },
        {
          "to": "cast_ren",
          "type": "belongs_to",
          "evidence": "the harbourmaster's dog, r0088"
        }
      ]
    },
    {
      "cid": "age_soot_adult",
      "tags": {
        "wave": "2",
        "kind": "declare",
        "scope": "full-feature",
        "authored_by": "cast_agent"
      },
      "band": "adult",
      "stage": "grown",
      "build": "Medium working dog, deep chest, straight back, legs set for standing still on a wet deck rather than for speed. Not thin.",
      "height": "Shoulder about at Ren's knee when Ren stands.",
      "face": "Broad muzzle, ears folded forward, eyes set wide. Reads as watching rather than soft.",
      "hair": "Short dense coat, slightly longer at the neck, no feathering the source mentions.",
      "marks": "A pale scar through the left ear tip; pads worn smooth.",
      "edges": [
        {
          "to": "cast_soot",
          "type": "belongs_to"
        },
        {
          "to": "spc_harbour_dog",
          "type": "cites",
          "evidence": "grown stage as species_agent declared it"
        }
      ]
    }
  ],
  "edges": [],
  "has_more": false
}
```
