---
name: morpheus-generate-references
description: Generate every reference a workspace needs, once and deterministically - cast turnaround sheets and their states, locations in three generations, prop grids - from Story Atom's required media, after CONFIRM STATES and one APPROVE; and promote the creator's own photos.
---

# Generate references

References are identity. A storyboard or clip keeps a person, place or prop consistent only if each one has a reference,
and if every later image of the same subject is edited from its own identity or base. Story Atom says which references
the workspace needs and lacks (`required_media`); Morpheus Wire prices, makes, stores and links them.

## Before anything is made

1. **CONFIRM STATES.** States are differences only, pinned to time points. Read Story Atom's state flags (evidence of
   50% or more) out to the person: confirm, swap, add or drop. Confirmed states are written in Story Atom; only this step
   writes states.
2. **Inventory the creator's images first.** For every subject, look at the creator's uploads and the media already
   linked. A photo the person promotes is a reference as it is: upload it (inline widget), link it with
   `link_node_media` (`role: "reference"`, the subject's `node`, `slot` = the slot it fills). Uploads and promoted images
   count as filled; nothing is generated for them.
   An exploration picture the person picked for a cast member or a place (made in the Studio) goes in with
   `import_exploration_image` (`node`, `kind` cast or location, the host `file` or a stored `media_id`): it becomes the
   node's base, and the cast sheet is drawn from it as the person picture.
3. **The required media diff.** `request_wave_approval` with `project_id`, `workspace_id` and `wave: "references"` freezes it.
   Every item is one slot of one node: its route, model and credits. Slots with no route come back in `unrouted`: report them.

## What each route makes (04 media wiring)

| Subject | Route | How |
|---|---|---|
| cast identity | `cast_cells` | THE CAST REFERENCE BUILD (EJ 2026-10-26): seven single low-quality GPT Image 2.5 pictures on the OpenAI API, one per cell of the cast guide (front and portrait from the style reference and the approved portrait; back, eyes and the three head views from the style reference and those two), placed into the guide by code and cut at the same cells: every piece exact, the portrait the node's thumbnail, the whole sheet internal. 0.1 credit a picture, 0.7 a sheet. Code route (compose/cast-cells.js), not a provider job. The single-edit `cast_turnaround` (Seedream 5 Flash on the guide) stays for when that route can be reached. |
| cast age variant | `identity_variant` / `person_age` | A new identity edited from the base sheet (Nano Banana 2.1). |
| cast state, wardrobe, condition | `cast_state` / `wardrobe` / `condition` | "Edit image 1. Same person, same sheet layout and panels. Change only: [difference]." Image 1 is the cast member's OWN identity sheet, never another state. |
| location | `location_draft` → `location_icon` → `location_final` | Dollhouse cutaway from exactly 90° above (draft, Seedream 5 Flash, text only unless the person picked an exploration picture of the place: that picture is image 1 of the step 1 draft); an eye-level perspective icon from the draft and the style reference image; the final top-down edited from the icon and the draft, no style image. No automatic drift check: the person may keep the draft as the top-down (a plain link). |
| sublocation, landmark, tour | `sublocation` / `place_landmark` / `tour` | A sub-location has no top-down of its own: only its eye-level perspective (step 2), an edit of the parent's draft. |
| location state | `location_state` | Physical changes only, an edit of the top-down. Lighting and time of day are not states. |
| prop | `prop_base` → `prop_grid` | The base, text only on Seedream 5 Flash (no template, no style image); then one grid of equal square cells, an edit of the base (the base is the only image), the base first and its states in order; the canvas is cols × rows (set by the service); the base cell is the icon. |
| prop mode | `prop_mode` | An edit of the prop's base. |

Order: identities and bases first (they have no image inputs), then everything edited from them.

## Run

1. Show the person the list and the estimate, then `request_wave_approval`. Nothing is paid until the person approves the frozen wave (button or contextual chat/voice confirmation), or the agent approves it when the person delegated that in chat.
2. When `read_wave` says `approved`, prepare each item with `prepare_provider_job` (`wave_id`, `item_key`, the item's
   `route`, `graph`, `inputs`) as `morpheus_provider_execution` describes. **The service builds the prompt** for
   `cast_turnaround`, `prop_base`, `prop_grid`, `location_draft`, `location_icon`, `location_final` and `sublocation`: send the
   graph fields in `graph` (a cast: `name`, `appearance`, `age`, `wardrobe`, `mark`; a prop: `name`, `look`, `states`; locations: `contents`, `lighting`; all: `style_line`, or a `location_slice`
   whose people and their actions the service strips) and no prompt. STYLE LINE and CONTENTS you do not send are read
   from Story Atom; a prompt sent with these routes is refused (`preset_route_prompt`).
   A cast turnaround takes `{step: "style"}` (image 2, required) and optionally `{step: "photo"}` (image 3); the service adds the template as image 1.
   `location_icon` and `sublocation` take two inputs, `{step: "draft"}` (image 1) and `{step: "style"}` (image 2, the style
   reference); `location_final` takes two, `{step: "perspective"}` (image 1) and `{step: "draft"}` (image 2), no style
   image; `prop_grid` takes one, `{step: "base"}`, the only image.
   The outputs link by role and slot: the draft `reference`/`location_draft`, the icon `icon`/`location_icon`, the top-down
   `reference`/`location_topdown`, the prop base `reference`/`prop_base`; a sub-location's icon carries `parent_node`. An `identity_variant` takes `parent_node`: the service edits the parent's base sheet
   (refused as `parent_sheet_missing` when there is none). Other routes take the prompt the template gives. The association is `role: "reference"` (or `icon`, `state`, `sheet` for crops), the item's `node` and
   `slot`, and the `workspace_id`.
3. Collect each job until it is `ingested`. The service checks the file (valid, ratio, not blank), stores the clean
   original, keeps a tagged copy (the node's name in a black box, top right) for generation, links both to the node and
   hands the link to Story Atom. A failed check gets one retry under the same approval; then a flag.
   Code then DISSECTS at known lines: a cast turnaround or state sheet into front, back, icon, eyes and strip (each linked
   to the node with its own tagged copy); a prop grid into its cells (prepare it with `dissect: {kind: "prop_grid",
   cells: [{node}…]}`, the base first), cell 0 the prop's icon and each other cell its state.
4. Review each result against its node before the person sees it (`morpheus_visual_review_and_refinement`). Raise a flag
   with `raise_flag` for anything that contradicts the graph.
5. Show the references as they arrive (the navigator streams them in) and ask for the person's verdict.

## Directing a reference

- Feedback that is a story fact (her hair is grey) goes into the graph through Story Atom first; the reference is then
  stale and rebuilt from the `rebuild` wave.
- Feedback on one image only is a targeted edit of that image (a new job on its edit route with the image as input).
- Rebuilding a base makes everything edited from it stale; Story Atom lists it, the REBASE FORM asks the person, and
  `rebase_choices` records the answers.

## Never

- Never make a later image of a subject from text alone; it is always an edit of its identity or base.
- Never make a state from another state.
- Never ask the model to draw name labels; the service stamps them on the tagged copy.
- Never substitute an unrelated image for a missing input, and never show the person a tagged copy.


## Saved-wave approval options

The person approves a frozen saved wave by default, with the existing APPROVE button or by explicit contextual chat/voice yes/no through Story Atom `story_atom_approval`. Call action `present` with owned project_id/workspace_id/wave_id; show or speak its exact canonical estimate/question, then WAIT for the person’s actual current answer. Call action `confirm` with the exact returned presentation_id, channel chat|voice, verbatim person_quote, and in_reply_to_presented_estimate:true only for that response. A preview, provider connection, blanket permission, silence, unrelated or ambiguous yes never approves. A no declines that presentation and starts nothing; the wave is not cancelled. After explicit reconsideration, freeze a fresh wave and present it; do not erase a prior decision. First decision wins; after uncertainty use action `status` with the same presentation, never retry approval or provider submission blindly. Evidence is authenticated-caller, agent-attested person text, not independently authenticated speech or widget proof. Confirm only the frozen manifest; honor current person-requested scope and explicit pauses/stops. Widget approval remains available; single-job chat confirmation is unsupported—use a properly prepared saved wave where applicable. If the person told you in chat that you may approve on their behalf, you may call action `approve` with delegated_in_chat:true yourself for that frozen wave; nothing about the delegation is stored, and every approval returns the price and items. The person can withdraw this any time in chat; then go back to present and confirm.
