---
name: morpheus-reference-plates
description: Make every reference plate the story needs, once and deterministically - people with their ages, wardrobe and conditions, props with their modes, places with their sublocations and six-view tour - and swap in the creator's own photos.
---

# Reference plates

Plates are identity. A board or clip can only keep a person, prop or place consistent if each one has a plate, and if
every later plate of the same subject is edited from its first one. Make them in the order below, once each.

## Mandatory creator-reference inventory

Before calling `plan_plate`, inventory uploaded photographs and existing linked graph media for every subject. Show or directly reference the creator's actual supplied assets, not substitute images. Confirm which image anchors identity, which depicts wardrobe/state, which depicts location/composition, and whether other references are available. Multiple images of one proposed character do not automatically share identity: seek confirmation when ambiguous. A supplied image can serve as a canonical base when approved and uploaded/linked; the graph stores its subject identity and provenance. Never generate a new base merely because a user-supplied image is not yet linked: first offer to link it or identify the missing upload capability.

If a base must be generated, derive the prompt from the verified story graph and style guide and use the provider/model chosen by the plan (such as Soul 2 for a person or location, Z Image for a prop). Generation requires the relevant wave authorization, not simply a request to "work on cast". Follow-on states/wardrobe/boards must retain reference IDs and edit from the linked base. If media-provider or upload tools are unavailable, do not substitute stock imagery or simulate a finished reference.

## When

- After the moodboard is linked and approved (`get_project_state`: `moodboard` completed; a current `style_guide`).
- Before the cut's Director Boards. `plan_board` refuses a block until every character, location and prop that takes
  part in its points has a current base plate.

## Which plates the story needs

Read the graph with `vault_search` (by `kind`) or `vault_at_time`, and list what takes part in the story's points:

| Note | Plate | `plan_plate` arguments | Made from | Route |
|---|---|---|---|---|
| character | base: identity on plain grey, safe undergarments, neutral pose | `target: character_*`, `plate: "base"` | text only | `person_base` (Soul 2, 3:4, 2k) |
| character | each age in `fields.ages[]` other than the base age | `plate: "age"`, `slug: <ages[].slug>` | the base plate | `person_age` (GPT Image 2.5 Flare, 3:4) |
| wardrobe | the outfit plate | `target: wardrobe_*`, `plate: "base"` | the owner's base plate, or the age plate the wardrobe names (`fields.age`) | `wardrobe` (GPT Image 2.5 Flare, 3:4) |
| wardrobe | each condition in `fields.conditions[]` (wet, muddy, wounded) | `plate: "condition"`, `slug: <conditions[].slug>` | that wardrobe plate | `condition` (GPT Image 2.5 Flare, 3:4) |
| prop | base: one clear object, square, no people | `target: prop_*`, `plate: "base"` | text only | `prop_base` (Z Image, 1:1) |
| prop | each mode in `fields.modes[]` (docked, open, broken) | `plate: "mode"`, `slug: <modes[].slug>` | the prop's base | `prop_mode` (GPT Image 2.5 Flare, 1:1) |
| location | base: one empty wide establishing view, no people | `target: location_*`, `plate: "base"` | text only | `place_base` (Soul 2, 16:9, 2k) |
| location | each place-within-place in `fields.places[]` | `plate: "place"`, `slug: <places[].slug>` | the location's base | `sublocation` (GPT Image 2.5 Flare, 16:9) |
| location | the six-view tour (60° radial or orbital views on one 2×3 sheet) | `plate: "tour"` | the location's base | `tour` (GPT Image 2.5 Flare, 21:9) |

Order: every base plate first (they have no inputs), then ages, wardrobe, conditions, modes, sublocations and tours.
An edit plate needs its base plate (and the style reference) linked first; `plan_plate` says so when it is missing.

Make only what the story uses. A character with one wardrobe and no conditions needs a base and one wardrobe plate. A
location that appears in one point does not need a tour unless a board's camera moves through it.

## Run, one plate at a time

1. `plan_plate` with `project_id`, `target`, `plate`, `slug` when the plate has one, and `note` for a director note.
2. Read what the plan will send: the prompt (style sentence, the plate's lead instruction, then the graph's own fields),
   the route, and `inputs` (the base plate, then the STYLE REFERENCE, for an edit). The program builds the prompt from
   the graph; you do not rewrite it. To change a plate, change the note or the graph, not the prompt.
3. Before preparing, tell the person what the batch makes, for example: "4 base plates (2 people at 3:4, 1 prop at 1:1,
   1 place at 16:9), then 3 edits from them."
4. **Budget first.** All the plates the graph needs belong to the `references` wave. Before the first render, `estimate_wave` with `wave: "references"`, show the person the items and credits, `request_wave_approval`, and give them the `approval_url`. Once `read_wave` says `approved`, prepare each job with `wave_id` and the plan's `prepare.item_key`: it is admitted at once. See `morpheus_provider_execution` for the refusals. The wave counts every missing
   plate from the graph, in this skill's order; `exclude` drops plates the person does not want yet (a tour, say).
5. Prepare, approve and submit each plate through `morpheus_provider_execution` (`get_skill`), with the plan's
   `prepare.medias` as `inputs` (none for a base plate; the base plate and the STYLE REFERENCE for an edit, which the
   service carries to Higgsfield itself) and exactly the plan's `association`: `role: "reference"`, the plate's `cid`
   and `association_meta` (`plate`, and `slug` for an age, condition, mode or place). The wrong `plate` or `slug`
   breaks every board that looks the plate up, so never rewrite it.
6. `collect_provider_job` until the job is `ingested`; visual references remain **unlinked review candidates** even when collection is requested with `link: true`. The service stores verified bytes; it does not approve a face, outfit or location. Never re-upload provider-generated media.
7. Inspect the actual plates with `morpheus_visual_review_and_refinement`, display them, and collect creator approval. For each accepted image call `link_node_media` using its original `reference` role and authored `plate`/`slug`. This call also saves and links a separately preserved black-box/white-name tagged derivative. Run `verify_workspace` and confirm the tagged derivative before downstream board use.

Plates that are linked and current are never made twice unless the person asks for that plate again.

## Directing a plate

- Feedback on one plate becomes its `note` (up to 2000 characters), for example
  `weathered navy wool coat, brass buttons, oilskin trousers`. Plan that plate again with the note and remake only it.
- If the feedback is a story fact (her hair is grey, the lamp is brass), write it to the graph first with
  `write_story_node` so every later plate and board inherits it, then remake the plate.
- A remade base plate makes its edit plates stale. List them, and offer to remake them so the likeness carries through.

## The creator's own photo as a plate

When the creator gives a photo of an actor, a place or an object and wants it used:

1. Look at it and write its visual traits into the graph note (`appearance`, `hair`, `face`, `marks` on a character; the
   place's or prop's body). Story Atom is text only; the description is how the graph knows the look.
2. Upload it (`reserve_media_upload`, `finalize_media_upload`, inline workspace only): it is the creator's own file, the
   one kind of plate that is uploaded. Link it with `link_node_media`: `role: "reference"`, the note's `cid`,
   `association_meta.plate: "base"`. It is now the base plate; nothing is generated.
3. Every edit plate (ages, wardrobe, conditions, modes, sublocations, tour) is then made from that photo, so the likeness
   carries: the plan lists it in `prepare.medias`, and the service imports it to Higgsfield at dispatch. If plates were
   already edited from an older base, offer to remake them.
4. If boards already show the old likeness, offer to remake those boards too.

## Done

The references stage is complete when every character, location and prop that takes part in a point has a current
base plate, and the plates the cut needs are linked. Show the full set, get the person's approval, then call
`complete_stage` with `stage: "references"`, `approved_by_user: true` and `expected_stage_version`.

## Never

- Never make a later image of a subject from text alone; it is always an edit of the first image.
- Never send a plate with people in a prop or place base, or with props in a person's base.
- Never ask the model to draw name labels; labels are stamped after rendering.
- Never substitute an unrelated image for a missing input.
