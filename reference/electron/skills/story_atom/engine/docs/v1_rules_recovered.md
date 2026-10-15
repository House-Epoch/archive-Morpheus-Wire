# v1 rules recovered

Story Atom v1.5 replaced v1 wholesale. The v1 agent prompts were deleted in the demolition and
the commit history that built them was kept, because that history is the record of a year of real
failures. Twenty rules in it were still valid and v1.5 had lost them. This is what came back,
where each came from, and what failure it was written against.

**Read this before you rewrite any of these prompts.** Every sentence listed here was written
against live output and paid for. The point of the record is to say which sentences are
load-bearing and which are prose, so the next rewrite does not delete the same twenty a second
time.

## What was deliberately retired, and must not come back

A rule that only existed to serve a retired mechanism is retired with it. Nothing below revives
any of these, and several of the restorations were narrowed specifically so they could not be
read as reviving one:

- the world phase and entity enrichment, split into wave-1/2 lenses that describe as they declare
- compass directional views, replaced by orbital/radial 60° slices anchored on the structure
- the scenes → beats → frames cascade as the only shape
- every deterministic content check `normalize.py` performed
- count ceilings on an index
- remark feedback and the re-ask loop

The class that survives a mechanism change is the rule that encodes **what a model does wrong**.
That is what was hunted and that is all that was restored.

## The rules

Ranked as reconciled. `v1 source` is where the sentence was; `commit` is where it landed or was
sharpened.

### 1 · A thing the story goes *inside* is two nodes

| | |
|---|---|
| v1 source | `world_prompt.md` + `world_schema_directive.md` |
| commit | `fbea5dd` — *Teach the page to letter, and make a vehicle the story enters two nodes* |
| now in | `roles/location_agent.md`, `roles/prop_agent.md` |

An object the story goes inside is a `prop_` for the object seen from outside and a `loc_` for
the interior. The test is decidable and it is the only test: **does a scene happen inside it?**

Measured on two independent live runs: forced to choose one lens, the agent picked prop both
times — `prop_shuttle`, no shuttle interior, three terrestrial locations. Seven film frames then
described a sealed cabin and a vast empty starfield while pointing at `loc_lyr_high_forest`,
sub_location *observation limb*, because that was the nearest location that existed.

v1.5 had rebuilt the same contradiction and moved it inside one prompt: *a ship is a vehicle and
gets both wraps* against *if it can move, change hands or change state, it is prop_agent's*.
`prop_agent` never used the word vehicle. The question v1 closed with a measured fix was sitting
open in `notes/location_agent.md`.

**Re-scoped.** The two lenses run grouped and blind at wave 2, so no id cross-link is possible.
Joined with the named-expression-plus-coordinate mechanism the pair already uses for `place` and
`account_of`: `object_of` on the interior, `entered: true` on the object. `REFERENCE_FIELDS`
gained `("loc_", "object_of") → ("prop_",)` so the field joins at the gate like the other two and
never writes. `location_agent`'s must-not needed an exception carved into it in the same edit or
it kept sending the shuttle away.

### 2 · A place is anywhere the story is set, not anywhere on a map

| | |
|---|---|
| v1 source | `world_prompt.md` ## Geography |
| commit | `2fbceaa` — *Build the places a story ends in, and notice when the camera never turns* |
| now in | `roles/location_agent.md` |

A vehicle in motion, a sealed cabin, open space, a dream, a memory, the inside of a machine are
places and get nodes. Read the source for where it **finishes**, not only where it spends its
pages.

The commit's diagnosis is that the instruction was there and the **frame** around it was terrain.
The enum half survived into v1.5 and the framing half did not.

The half that was doing the work is the downstream consequence, and it is the half v1.5 was
missing entirely: a setting with no node does not stay missing, because the later waves must
still place their shots and will author a pointer at the nearest thing that exists. Measured on
every run — a comic panel of *stars and the endless absence between them* anchored to
`loc_high_forest`/`subloc_lantern_walk`, resolving to view text describing a lantern walk of
living wood; a short film shooting its cabin interior against a ramp that *joins the main village
terrace*. Not a resolver snapping to the nearest node: the page agent authored those pointers
itself.

The must-not *invent a place the source does not show* was pushing the other way and was
reworded. A setting the story is set in is a place the source shows.

### 3 · Every slice must stand alone

| | |
|---|---|
| v1 source | `location_prompt.md` |
| commit | `e56ba2e` — *docs: expand location prompt directional view guidance* |
| now in | `roles/location_agent.md` |

Adjacent slices overlap with a stitching effect, and every slice is written stateless, *unknowing
of the implied context and text of the other directions, so restating is completely necessary*.

The failure: an agent handed six slots writes them as one continuous tour — slice `060` says what
is to the right of what `000` just described — because the agent can see all six at once. The
consumer cannot. A frame resolves exactly one slice and gets a fragment that only makes sense
beside the five it never receives.

**Re-scoped.** The mechanism that carried it — compass views — is retired. The model failure is
untouched by that and lands cleanly on orbital/radial 60° slices, where the stateless-read
condition is *stronger* than it was: `frame_agent` resolves one slice at the point of use and is
the most numerous agent in the pipeline.

### 4 · The owner segment is copied, never re-derived

| | |
|---|---|
| v1 source | `output_mandate.md` CANONICAL NAMING; reinforced in v1 `prop_agent.md` |
| commit | — (carried from the mandate) |
| now in | `roles/location_agent.md`, `roles/cast_agent.md`, `roles/states_agent.md`, `roles/prop_agent.md` |

Copy the owner segment off the parent's declared `cid` as written. Never re-derive it by
slugifying the child's own name. Before committing a minted id, read it back and name the parent
it claims.

Live in the v1.5 run: `location_agent` minted `subloc_lyra_home` under `loc_lyra_village`. The
parent's slug is `lyra_village`; the agent slugified the child's **name**, and the result happens
to start with a token of the parent, so it validates. `_owned_problems`
(`storyatom/canon.py`) only checks that an underscore exists and that the segment does not carry
its own prefix, so `subloc_lyra_home` parses cleanly as owner `lyra` plus slug `home` — a parent
nobody declared.

This is the same defect class as the `states_agent` example that shipped with an id its own
prompt names as forbidden: **the worked example teaches a reading the contract does not mean.**
Every worked example in every owned namespace used a one-token parent slug that also appears in
the child's name — `loc_harbour`→`subloc_harbour_office`, `cast_ren`→`age_ren_adult`,
`cast_ren`→`state_ren_comes_in_from_rain`, `prop_lantern`→`mode_lantern_broken` — so "slugify the
child's name" produces the right answer in all four and the wrong one for any multi-token parent.
`location_agent` stated the wrong procedure outright in the same section: *slugs are derived from
the name once and then frozen.*

`design/Canon_and_Naming_v1.5.md` already named the exposure and no role prompt discharged it.
The mandate in `agents/roles.py` cannot carry this rule, because it composes from the spec and
cannot see a parent id — which is why it went into four Canon sections instead.

### 5 · An observed constant outranks an inferred one

| | |
|---|---|
| v1 source | `world_prompt.md` ## Reference images |
| commit | `7912356` |
| now in | `roles/cast_agent.md` |

Where the image and the text disagree about something the image can settle — colouring,
silhouette, what a thing is made of — the image settles it. Where the image is silent, the text
decides.

Measured in `7912356`: the third reference showed the character with white hair, and both the
comic and the film run wrote `genotype.color.hair` as *earth brown* and *earth-toned with subtle
stripes*. Every state and every shot of that character inherits that field, and no later phase
can correct it.

The precedence rule existed in exactly one v1.5 role prompt — `cultures_agent`, *where the
picture and the prose disagree, the picture is what was actually shown* — and that is the wording
lifted. It is **not** in conflict with `prop_agent`'s opposite disposition, *where they disagree,
record both rather than smoothing one into the other*: two accounts of an object can both be
true, a belief and the thing, whereas an `age_`'s hair field holds one value. Scoped to
`cast_agent`'s permanent fields, and the wording preserves prop's line.

### 6 · Name it in the culture's own words, not the nearest lookalike

| | |
|---|---|
| v1 source | `location_agent.md` and `prop_agent.md`, *Culture is an input* |
| commit | `3331590` — *Make the enrichment calls spend the culture, not merely receive it* |
| now in | `roles/location_agent.md`, `roles/prop_agent.md` |

Two distinct silent failures, named separately in the commit. The **generic default** — *an agent
could read a culture and still write the same generic period vocabulary it would have written
without one, and nothing about the output would look wrong* — survived into both v1.5 files. The
**lookalike substitution** — *reaching for the nearest familiar garment puts a different people's
clothes on a character while reading as harmless* — was in neither. It is the harder one to see
and it is the half that was dropped.

Two agents, not three: the rule is intact in `cultures_agent`, which carries the qipao case in
full, and that is where the wording was lifted from rather than rewritten.

### 7 · The registers must be tellable apart

| | |
|---|---|
| v1 source | `world_prompt.md` |
| commit | `3fbe811` |
| now in | `roles/cultures_agent.md` |

**The test: could a viewer name the register from the silhouette alone, with the face hidden?**
If labor and everyday differ only in an adjective, they are one register written twice — and that
is the pair that collapses, so what separates those two is spelled out.

v1.5 required four occasions and closed the set, and gave no test that they differ and no account
of what separates them. A run that writes four near-identical registers passed everything the
prompt said. v1's `labor`/`ceremonial` map onto v1.5's `working`/`mourning`; the set stays closed
at four.

### 8 · The body is part of the dress

| | |
|---|---|
| v1 source | `world_prompt.md` |
| commit | `3fbe811` |
| now in | `roles/cultures_agent.md` |

The four wardrobe slots assume a clothed silhouette and plenty of peoples are not. A culture that
wears little is not a culture with little to describe — the visual information moves onto the
body. Write the absence **and** what stands in its place.

From the commit: *nothing said so, so the honest answer for such a people was "none" in three
slots, which renders a blank figure. A bare chest with ochre and white banding across the
collarbone is a complete answer; "none" is not.*

**Re-scoped.** v1.5 dropped the fields the rule redirected into — there is no `ornament` and no
`grooming`. The surviving homes are `markers[]` and `definition`, and the prompt names them
explicitly so the redirect still lands somewhere.

### 9 · Cut vocabulary is protected

| | |
|---|---|
| v1 source | `cast_agent.md`, *Wardrobe is the garment, never the person* |
| commit | `096d86b` |
| now in | `roles/states_agent.md` |

*High collar*, *wide-leg*, *shoulder panels*, *nipped at the waist*, *loose through the chest*
describe the garment's shape and are what make a description specific. The body rule must not
train them out.

This is a rule about over-correction, and it is the counterweight to v1.5's own hardening rather
than a contradiction of it. `states_agent` forbids body description harder than v1 ever did, and
its test — *would this still be true of them asleep, clean and undressed?* — is asked of the
**person**, which gives no clean answer for *nipped at the waist*. The prompt now says to ask it
of the **garment**: true of a coat lying flat on a table, false of the collarbone the coat
reveals.

**The deterministic `wardrobe_body_words` check that was tuned to allow this vocabulary is
retired with `normalize.py` and does not come back.** Prose only.

### 10 · A reference image is one appearance, not the whole character

| | |
|---|---|
| v1 source | `README.md` — Reference images, with the measurement in its own table |
| commit | — |
| now in | `roles/cast_agent.md` |

*Broadcasting the file instead cost ten times the image tokens **and** collapsed the appearance
states, because a model handed a photograph tends to return the one state in the photograph.* 16
states without vision against 8 with the image on every enrich call.

Under v1 this landed at enrich. Under v1.5 it lands one wave earlier and is unrecoverable:
`cast_agent` is the single lens that both sees pixels and fixes the appearance list, and
`states_agent` at 3.5 sees no images and is bound to that list.

**Re-scoped** so it cannot be read as licensing uncaused states: the warning is that a photograph
makes the list too **short**, not that a short list should be padded. *A state with no cause is
not a state* remains the governing constraint and the new text cites it.

### 11 · Derive dress from the world, not from a period

| | |
|---|---|
| v1 source | `world_prompt.md` |
| commit | `3fbe811` |
| now in | `roles/cultures_agent.md` |

Ask in order: what is the climate and terrain; what can these people actually make; what does the
work do to the body; what do they believe, and what does that forbid. From the commit: *four
ordered questions instead of reaching for era prose, which is the fallback this channel exists to
prevent.*

v1.5 gave a reading list for **behaviour** and no procedure at all for the four dress slots
beyond *fill each slot per occasion*.

**Re-scoped.** v1 read question two out of `advancements`. `cultures_agent` runs at wave 1 with
no registries above it, so the prompt sends question two to the source — `aesthetic_agent` is
being written blind beside it.

### 12 · Two modes with the same appearance are one mode

| | |
|---|---|
| v1 source | `prop_agent.md`, *A state is a change the story causes, not a catalogue of modes* |
| commit | `80a08b6` |
| now in | `roles/prop_agent.md` |

Either give the second a real cause **and** a real visible difference, or return one. And do not
collapse real difference either — closed on the road, open on the deck, cracked after the fall is
three modes with three causes.

This is the mirror of over-generation and the one that **survives** a causation rule: an agent
told every mode needs a cause will supply a plausible cause for a mode that looks identical to
the one before it, and now the object is *open* and *unlatched* with the same sentence under
both — two nodes and one picture. v1 pairs it with the opposite error so the agent cannot fix one
by committing the other, and v1.5 kept only the over-generation half.

`states_agent` already carried both directions, so v1.5 had the pattern and prop was the file
missing it. That is the wording lifted.

### 13 · The object, never the scene around it

| | |
|---|---|
| v1 source | `prop_agent.md`, *The object, never the scene around it* |
| commit | `80a08b6` |
| now in | `roles/prop_agent.md` |

`appearance` is the object itself and nothing around it. Neither `appearance` nor `description`
names who is holding it, where it is sitting, what light is on it, or what the story will do with
it later. **Read the slot back as if the object were alone on a table under a lamp.**

From the commit: *a prop's `appearance` could bake in the hand holding it and the room it sits
in, exactly as a location view must not contain cast.* And the general shape, from the same
commit: *the failure is always the same shape, and it always reads as diligence: a field that
names its own subject correctly and then reaches one step past it into somebody else's.* v1
carried four worked negatives against one positive; all five are restored.

`location_agent` kept its half of the same rule, so the pair v1 deliberately symmetrised had gone
asymmetric. The tension with `description`'s own *how it sits in a hand* is resolved the way v1
did it: `operation` is where the pair of hands goes.

### 14 · Wardrobe absence language

| | |
|---|---|
| v1 source | `cast_agent.md` ## Wardrobe absence language |
| commit | — (argument from `ef90024`, the atmosphere `life` channel) |
| now in | `roles/states_agent.md` |

Name what is worn, or give a concrete absence phrase. Never the bare word `none`, and nothing
about the hair that head carries.

A blank or `none` slot reads as *not considered* and renders the same as an unwritten one, so
nothing downstream can tell a deliberate bare head from a slot the agent skipped — the same
argument `ef90024` made for the atmosphere `life` channel: *a blank field reads as "not
considered" and draws the same either way.*

v1.5 offered vocabulary for `headware` and `footware` and nothing for `top` or `bottoms`, and
nothing carried the second half — which is exactly where the v1 measured failure landed, and
which is now also a body-boundary violation under `states_agent`'s own rule. The two halves went
in together.

### 15 · Count the people in the source against your list

| | |
|---|---|
| v1 source | `world_prompt.md` ## Cast, and the naming section's *read the source once more for names you did not mint* |
| commit | — |
| now in | `roles/cast_agent.md` |

Before you close the JSON, walk the source once more and count the people in it against your cast
list. A named or acting person missing from that list is an error, not a compression choice.

Omission is invisible from inside the answer — the roster reads complete because nothing in it is
wrong. The only defence is a second pass over the source counting bodies, and nothing prompted
one. v1.5 names the omission failure hard and gives the aliases defence for **identity**; the
only self-check in the file was the alias one.

**Not a conflict with the retirement of count ceilings.** This is a completeness floor measured
against the source — the exact inverse of a ceiling on an index — and it is worded so it cannot
read as a target number. `design/Density_Band.md` still carries retired ceiling text (*if a list
is over its ceiling, merge or cut until it fits*) which was deliberately **not** the model for
this edit.

Three sibling prompts already carried the before-you-close self-check —
`narrative_agent`, `dialogue_agent`, `scene_agent` — and that is the shape used.

### 16 · Codes, taboos and markers bind the wearer

| | |
|---|---|
| v1 source | `cast_agent.md` ## Culture ### Rules; `world_prompt.md` codes/customs/taboos |
| commit | — |
| now in | `roles/states_agent.md` |

Do not dress a character in what their culture never wears without a cause that explains it, and
do not spend a marker casually — if a turned-out collar lining means mourning, it means mourning
in every state you write it into.

A marker is the most legible thing in a shot after the silhouette, and a model reaching for a
striking detail will spend a mourning cord as decoration, after which the code means nothing
anywhere in the piece.

`cultures_agent` **declares** both halves and nothing bound the consumer to either.
`states_agent` — the only lens that puts a garment on a person — never used the words *marker* or
*taboo*; its wardrobe rules were entirely about provenance. Narrowed to `states_agent` alone,
because the declaring end was already present.

`states_agent`'s must-not *author or edit a culture register* is correct and survives. Spending a
marker is not editing one, and the new text says so.

### 17 · A foreign `culture_id` is valid

| | |
|---|---|
| v1 source | `cast_agent.md` ## Culture ### Rules |
| commit | `56514f8` |
| now in | `roles/states_agent.md` |

A character may wear another culture's dress — a disguise, an exile, a marriage, a gift, a
uniform issued by somebody else's army. Point the wardrobe at the culture actually being worn and
let the cause say why. What is never right is dressing them in no idiom at all.

From the commit: *a foreign id passes; an id pointing at no declared culture does not.*

Without the permission stated, an agent facing a disguise either mislabels the idiom as the
wearer's own or leaves the pointer off entirely — and a state with no `culture_id` is a person
dressed from the model's default. `states_agent`'s *author or edit a culture register* read as
further discouragement. The permission survived only in `design/Culture_and_Dress.md`, a vault
note no agent reads.

### 18 · Never a placeholder in a required field

| | |
|---|---|
| v1 source | `prop_agent.md` Completeness; in `location_prompt.md` from the first commit `613347f` |
| commit | carried unchanged through nine rewrites of both prompts |
| now in | `roles/prop_agent.md` |

Never write *unknown*, *n/a*, *none* or an empty string into a required field. A slot with no
evidence is written from what the rest implies, not filled with a token that says you skipped it.

The oldest model behaviour in the file: handed a required string with thin evidence, a model
writes a placeholder rather than doing the work, and the output validates. A `mode_` with
`appearance: "n/a"` is a node that renders as nothing.

**Not a revival of `normalize.py`'s placeholder detection.** That was the code check and the code
check is not what was restored — the prose is. `location_agent` kept a variant for its slices, so
the pattern was already in v1.5 and prop was the file missing it; that is the wording lifted. The
composed mandate in `agents/roles.py` carries nothing about field contents, so it could not have
covered this.

### 19 · `baseline_form` is one body, and a kind is often two

| | |
|---|---|
| v1 source | `world_prompt.md` ## Species |
| commit | `47d55b9` — *Expand world species guidance for male/female coverage* |
| now in | `roles/species_agent.md` |

For every species present, give as much identifying information as the fields allow, including
male versus female differences where sexual dimorphism or gendered appearance exists.

The weakest of the recovered set — a coverage directive rather than a measured failure — but it
names a body the model will default on, which is the surviving class. A single `baseline_form`
written for a dimorphic kind describes one default body, and every member the source shows as the
other is drawn from it.

`variation` is the slot it lands in, which made it a one-clause edit. Kept inside the file's own
anti-bestiary constraint — *a gap is a gap, do not complete the pattern* — so it cannot license
invented biology.

### 20 · Voice is per age

| | |
|---|---|
| v1 source | `cast_agent.md`, *What a state is for* |
| commit | `728f836` — *the hold is per age, since a child and an adult are different people to draw* |
| now in | `roles/cast_agent.md`, `notes/cast_agent.md` |

A child and an adult are different people to draw — they do not share a build, a face or a
voice — so each age carries its own physiology.

Two thirds of this was already present in v1.5: `build`, `height`, `face`, `hair` and `marks` are
on the `age_` node and `states_agent` keeps the argument. **Voice was not.** It sat once on the
`cast_` entry, giving a character shown at eight and at forty one voice, with `states_agent`
explicitly forbidden from filling the gap and `dialogue_agent`'s per-line `tone`/`delivery`
defined as departures from that single baseline.

**This one is a design change, not only a prompt edit.** The `age_` emit table gains a `voice`
row, present **only** where the person carries more than one `age_`; a single-age person keeps
voice on the `cast_` alone, because one fact in two places is one fact that can disagree with
itself. No code reads `voice` — it is prompt-level throughout — and the matching change landed in
`notes/cast_agent.md` and the vault copy.

**Left open:** nothing tells `dlgx_agent` or `dialogue_agent` to prefer the age's voice over the
person's. Both read "the `cast_` voice block" and neither is handed the age a line is spoken at.
It is resolvable — `chrono_index` locates the line — but the wiring decision is not made and is
recorded in `notes/cast_agent.md` under **Open**.

## The code that moved

Three edits outside `agent_prompts/`, all of them in service of rule 1, which could not be
reapplied as prose alone:

| file | change |
|---|---|
| `storyatom/store/refs.py` | `REFERENCE_FIELDS` gains `("loc_", "object_of") → ("prop_",)`. Without it `object_of` is a field nothing joins, which is the failure this codebase keeps naming. |
| `storyatom/waves/gates.py` | the Deferred references preamble names three fields instead of two. |
| — | nothing else. No check, no normaliser, no validator. |

The join reads and never writes, exactly as `place` and `account_of` do.

## Tests

`python -m unittest discover -s tests` — 858 tests, OK, before and after. No test encoded a
decision that any restored rule contradicts, so nothing had to be chosen between.
