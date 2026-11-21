---
name: morpheus-generate-references
description: Generate every reference a workspace needs, once and deterministically
  - cast turnaround sheets and their states, locations in three generations, prop
  grids - from Story Atom's required media, after CONFIRM STATES and the person's
  go-ahead; and promote the creator's own photos.
permalink: luna-portal/repos/morpheus-media/skills/morpheus-generate-references/skill
---

# Generate references

References are identity. A storyboard or clip keeps a person, place or prop consistent only if each one has a reference,
and if every later image of the same subject is edited from its own identity or base. Story Atom says which references
the workspace needs and lacks (`required_media`); Morpheus Wire counts, makes, stores and links them.

## Before anything is made

1. **CONFIRM STATES.** States are differences only, pinned to time points. Read Story Atom's state flags (evidence of
   50% or more) out to the person: confirm, swap, add or drop. Confirmed states are written in Story Atom; only this step
   writes states.
2. **Inventory the creator's images first.** For every subject, look at the creator's uploads and the media already
   linked. A photo the person promotes is a reference as it is: send it with `reserve_media_upload` or `import_exploration_image`, then link it with
   `link_node_media` (`role: "reference"`, the subject's `node`, `slot` = the slot it fills). Uploads and promoted images
   count as filled; nothing is generated for them.
   An exploration picture the person picked for a cast member or a place (made in the Studio) goes in with
   `import_exploration_image` (`node`, `kind` cast or location, the host `file` or a stored `media_id`): it becomes the
   node's base, and the cast sheet is drawn from it as the person picture.
3. **The required media diff.** `request_wave_approval` with `project_id`, `workspace_id` and `wave: "references"` freezes it.
   Every item is one slot of one node: its route and model (any known cost is information only). Slots with no route come back in `unrouted`: report them.

## What each route makes (04 media wiring)

| Subject | Route | How |
|---|---|---|
| cast identity | `cast_turnaround` | One Nano Banana 2.1 edit of the cast guide at 2k: with a supplied portrait from any workspace of the project: image 1 the portrait, image 2 the template, image 3 the style reference, and the portrait overrides the written look. With none: image 1 the template, image 2 the style reference. Code then dissects the sheet and links every crop. |
| cast age variant | `identity_variant` / `person_age` | A new identity edited from the base sheet (Nano Banana 2.1). |
| cast state, wardrobe, condition | `cast_state` / `wardrobe` / `condition` | "Edit image 1. Same person, same sheet layout and panels. Change only: [difference]." Image 1 is the cast member's OWN identity sheet, never another state. |
| location | `location_draft` → `location_icon` → `location_final` | Dollhouse cutaway from exactly 90° above (draft, Nano Banana 2.1, text only unless the person picked an exploration picture of the place: that picture is image 1 of the step 1 draft); an eye-level perspective icon from the draft and the style reference image; the final top-down edited from the icon and the draft, no style image. No automatic drift check: the person may keep the draft as the top-down (a plain link). |
| sublocation, landmark, tour | `sublocation` / `place_landmark` / `tour` | A sub-location has no top-down of its own: only its eye-level perspective (step 2), an edit of the parent's draft. |
| location state | `location_state` | Physical changes only, an edit of the top-down. Lighting and time of day are not states. |
| prop | `prop_base` → `prop_grid` | The base, text only on Nano Banana 2.1 (no template, no style image); then one grid of equal square cells, an edit of the base (the base is the only image), the base first and its states in order; the canvas is cols × rows (set by the service); the base cell is the icon. |
| prop mode | `prop_mode` | An edit of the prop's base. |

Order: identities and bases first (they have no image inputs), then everything edited from them.

## When 3D worlds are on: the location chain

For a project with worlds on, a location starts from a real 3D space instead of words. The Dollhouse draft is skipped.

1. **World.** The place gets one 3D world, built once. The service's writer builds it by itself and checks it from above and from inside the room. To build it yourself, use `custom_world`.
2. **Perspective** (`location_icon`, 16:9). The inside view of the world, repainted as a real photographed place. The render is the only input image, because any second image costs the geometry. Camera, framing and every object's outline hold.
3. **Top-down** (`location_final`, 16:9). The world's view from above, repainted. The perspective goes in as image 2, for materials, colours and plants only.

There are two generations, not three. The legend of what each tag is goes into the prompt as words, and no legend is drawn on a picture.

### Custom world

`custom_world` lets an outside agent build the place in the same loop the service's writer runs. Free to make.

1. Call it with the location's node. You get the instructions, the guides and what the story says about the place. It is refused when the place already has a fresh world.
2. Answer in `reply` with one jsx block holding the whole place, and send the `session` you were given. You get the lint report to fix, or once it is clean, two tagged pictures, a legend, and any objects still drawn as plain blocks. Every answer returns a new session: send the newest one.
3. Revise with a new jsx block, stand the inside camera elsewhere with a line `CAMERA x y`, or answer DONE. The world is stored as the place's world, and regular runs then use it.

Use a built-in type when one is close, and otherwise a form and material from the guide. A generally right map is enough: the painter fills in surface detail. A session lapses an hour after its last turn. No lock is held: if another writer finishes first, yours is refused and nothing is overwritten.

To change a finished world, Luna's or anyone's, call it with `edit: true`. You get the stored place and two pictures of it. Send the whole changed place or a `CAMERA x y` line, then DONE: it replaces the old world, and the location pictures painted from it and the frames and clips at that place go stale, so a `rebuild` wave remakes them (started like any wave). Exploration pictures stay. DONE with no change stores nothing. If the world changed while you worked, yours is refused: start again from the new version.

## Run

1. `request_wave_approval` freezes the list; show it to the person. Start it with Story Atom `story_atom_approval` action `approve` (your own call or the person's yes in words).
2. When the wave has started (`read_wave`), prepare each item with `prepare_provider_job` (`wave_id`, `item_key`, the item's
   `route`, `graph`, `inputs`) as `morpheus_provider_execution` describes. **The service builds the prompt** for
   `cast_turnaround`, `prop_base`, `prop_grid`, `location_draft`, `location_icon`, `location_final` and `sublocation`: send the
   graph fields in `graph` (a cast: `name`, `appearance`, `age`, `wardrobe`, `mark`; a prop: `name`, `look`, `states`; locations: `contents`, `lighting`; all: `style_line`, or a `location_slice`
   whose people and their actions the service strips) and no prompt. STYLE LINE and CONTENTS you do not send are read
   from Story Atom; a prompt sent with these routes is refused (`preset_route_prompt`).
   A cast turnaround takes `{step: "style"}` (required) and optionally `{step: "photo"}`; the service adds the template. A photo goes first as image 1, then the template, then the style reference.
   `location_icon` and `sublocation` take two inputs, `{step: "draft"}` (image 1) and `{step: "style"}` (image 2, the style
   reference); `location_final` takes two, `{step: "perspective"}` (image 1) and `{step: "draft"}` (image 2), no style
   image; `prop_grid` takes one, `{step: "base"}`, the only image.
   The outputs link by role and slot: the draft `reference`/`location_draft`, the icon `icon`/`location_icon`, the top-down
   `reference`/`location_topdown`, the prop base `reference`/`prop_base`; a sub-location's icon carries `parent_node`. An `identity_variant` takes `parent_node`: the service edits the parent's base sheet
   (refused as `parent_sheet_missing` when there is none). Other routes take the prompt the template gives. The association is `role: "reference"` (or `icon`, `state`, `sheet` for crops), the item's `node` and
   `slot`, and the `workspace_id`.
3. Collect each job until it is `ingested`. The service checks the file (valid, ratio, not blank), stores the clean
   original, keeps a tagged copy (the node's name in a black box, top right) for generation, links both to the node and
   hands the link to Story Atom. A failed check gets one retry under the same wave; then a flag.
   Code then DISSECTS at known lines: a cast turnaround or state sheet into front, back, icon, eyes and strip (each linked
   to the node with its own tagged copy); a prop grid into its cells (prepare it with `dissect: {kind: "prop_grid",
   cells: [{node}…]}`, the base first), cell 0 the prop's icon and each other cell its state.
4. Review each result against its node before the person sees it (`morpheus_visual_review_and_refinement`). Put a flag in
   the Story Atom flag bucket (`story_atom_flags`) for anything that contradicts the graph.
5. Show every reference inline as it arrives, with its link, and ask for the person's verdict. Review them with `review_results` and `submit_review`: keep, or redo with a reason.

## Generate all

`generate_all` counts references, storyboards and clips for the workspace as one list, and first makes a free first
picture for identities that have none. Start it like any wave. Clips are counted but wait, by design, for kept frames and an approved storyboard.

## Directing a reference

- Feedback that is a story fact (her hair is grey) goes into the graph through Story Atom first; the reference is then
  stale and rebuilt from the `rebuild` wave.
- Feedback on one image only is a targeted edit of that image (a new job on its edit route with the image as input).
- Rebuilding a base makes everything edited from it stale; Story Atom lists it, the person answers the rebase choices, and
  Story Atom `story_atom_rebase` records the answers.

## Never

- Never make a later image of a subject from text alone; it is always an edit of its identity or base.
- Never make a state from another state.
- Never ask the model to draw name labels; the service stamps them on the tagged copy.
- Never substitute an unrelated image for a missing input, and never send a tagged copy as the result (the person sees the clean copy; sheets are not private).


## Starting a wave

Starting a frozen wave (owner decision 2026-11-11): nothing waits on a price or a button press. Call Story Atom `story_atom_approval` action `approve` with the owned project_id, workspace_id and wave_id (delegated_in_chat optional) to start it; your own call, or the person's contextual yes in words, is enough. Present then confirm is optional: use it when you want the person's words on record (action `present`, show the items, then action `confirm` with the returned presentation_id, channel chat|voice and their verbatim words). A no or a stop from the person starts nothing and pauses that work. After an uncertain result use action `status`; never resubmit blindly. Every start returns the items and any known cost, which is information only.