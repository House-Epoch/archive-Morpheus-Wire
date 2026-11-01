---
name: generate-cast-references
description: Makes the base reference sheet of each chosen cast member, cell by cell (seven single pictures placed into the cast guide and cut into exact pieces; the portrait is the thumbnail). The person approves the wave on its card, which shows the price, before anything is made.
type: skill
status: built
tags: [studio, media, references, cast, cells, gpt-image, locked]
relatedTo: [make-references, generate-location-references, generate-prop-references, suggest-states, build-storyboard]
---

# generate-cast-references

## What it does
THE CAST REFERENCE BUILD (EJ 2026-10-26, proven live in loop 8). Each chosen cast member's base sheet is made **cell by cell**: seven single
pictures, one per cell of the cast guide (Morpheus Wire `assets/guides/cast-guide-2048x1152.png`, 3 px lines), each at its cell's shape.
Code places them into the guide and cuts those same cells, so every piece is exact every time, whatever the model draws. The portrait
piece is the node's thumbnail; the other pieces are its details; the whole sheet is shown too, with its link (`list_media`). The entry maps the chosen cast onto the
chat `wave` tool, wave `references`, as an approval request (its card shows the price).

Why cells: four whole-sheet edits on the stand-in image model (loop 8) never held the guide's lines, so the cut crossed cells. One picture
per cell cannot move a line.

## When to use it
- The graph has cast members and the person wants their reference sheets, alone or as part of `make-references`.
- Before `build-storyboard` (frames need the cast's sheets as references).
- Not for locations or props (`generate-location-references`, `generate-prop-references`), and not for new wardrobe or condition looks (`suggest-states`, then the states route).

## Inputs
Entry `generateCastReferences({ ctx, project_id, cast })` in `index.mjs`, descriptor `CAST_REFERENCES`:
- `project_id`: string, `^project_[a-z0-9_]{1,160}$`, an existing project. Required.
- `cast`: array of graph node ids (lowercase snake, like `julie`), 1 to 50, unique. Required.
- No other fields. The cast fields (name, appearance, age, wardrobe, notable mark), the project style line, the style reference and the person's approved portrait are read from the graph by Morpheus Wire, not passed in.

## Outputs
- The wave card (`wave_id`, `workspace_id`, `wave: "references"`, `state`, `estimate_credits`, `items`, `approve`). One item per person, `<node> · cast cells`, 0.7 credits (seven pictures at 0.1). The person presses Approve on the card. Nothing is generated before that.
- After approval (Morpheus Wire, in the background, a minute or two): the pieces linked to the person, slots `cast_turnaround_<piece>`: FRONT, BACK, ICON (the thumbnail, the portrait), EYES, L-PROFILE, R-PROFILE, BACK HEAD, and the strip the director board reads. The whole sheet and the seven pictures are working files, not deliverables, but they are not hidden: `list_media` returns them and they are shown with their links.

## How to run it
```
generateCastReferences({ ctx, project_id: 'project_julie', cast: ['julie'] })              // approval card
```
The entry calls the chat tool `wave` (`studio/tools.mjs`) with `{ action: 'request_approval', wave: 'references', include: ['julie:'] }`. Each chosen node becomes the prefix `<node>:`, which selects all of that node's items.

## What runs inside
Morpheus Wire `src/core/compose/cast-cells.js` (route `cast_cells`, a code route, not a provider job):
1. **Inputs.** The person's fields from Story Atom; the style reference (image 1, its STYLE REFERENCE band copy); the approved portrait (image 2) when the person picked one: their own base picture, of this workspace, and for a character under eighteen only once the safety look passed it. Refused before anything is made when a field or the style is missing (`preset_field_missing`, `style_not_confirmed`).
2. **Step 1, two pictures:** the FRONT (full body, 9:16) and the PORTRAIT (three-quarter face, 1:1), each from image 1 and image 2.
3. **Step 2, five pictures:** BACK (9:16), EYES (wide), LEFT and RIGHT PROFILE and BACK OF HEAD (4:3), each from the style reference and the step 1 front and portrait (images 2 and 3), so every cell is the same person in the same clothes. Each prompt asks for one person in a single view.
4. **Model:** Nano Banana 2.1 on Replicate (`google/nano-banana-2.1`) with google_search and image_search on, at 2K for cast references. GPT Image 2.5 (`gpt-image-2.5-flare`) may be used only as a fallback.
5. **Checks:** each picture decodes and is not blank, or the run stops and a flag is raised.
6. **Place and cut:** each picture is fitted to its cell (cover, centered) and placed into the guide; the sheet is cut at the same cells (computed from the guide's own lines, Morpheus Wire `guides.js`), so each piece is exactly its picture.
7. **Age variants and states** (later steps) keep their own routes: an edit of the identity's sheet (Nano Banana 2.1).

The approval request is the only step this skill touches. Steps 1 to 6 run in Morpheus Wire after approval.

## Rules it keeps
- Nothing is generated before the person approves the wave (one approval; a rejected item is redone alone).
- Only chosen cast nodes are included; the entry never widens the scope.
- Stored originals carry no tags; each keeps a private name-tagged copy for generation (store both, EJ 2026-10-26), never shown.
- Every piece is linked with its role and parent identity. The node icon is the portrait piece, never a state.
- One run per approved item, at most one retry after a failure (route `max_jobs` 2); a second approval is needed after that.
- The wave uses `cast_cells`; the older single-edit sheet route is not used by the wave.

## Errors and what they mean
Coded refusals this skill can return (all from code that exists today):
- `invalid_request`: the entry refused the input before any call. `details.errors` says which field (for example a duplicate in `cast`, a node id that is not lowercase snake, an extra field).
- `project_id_required: open a project or pass project_id`: no project was given and none is open (`studio/tools.mjs`).
- `invalid_arguments`: the chat tool refused its arguments.
- `nothing_to_make` (a wave state, not an error): nothing in the chosen cast is missing, so no approval is needed.
- `pending_approval`, `approved`, `expired`, `cancelled`: wave states from `read_wave`. An expired card is asked for again.
- Morpheus Wire job codes, after approval:
  - `route_mismatch`: a job's fields do not match its route.
  - `preset_route_prompt`: a free prompt was sent on a preset route. This is a build fault, not a person's error.
  - `auto_check_failed`: the output failed the basic checks after its retry. Not stored; flagged.
  - `needs_check`: the provider has run the job for over 15 minutes. It is never resubmitted; one flag asks for a check at the provider.
  - `input_node_required` / `input_node_not_linked`: an input node (the template or the style reference) is missing or has no tagged copy.
  - `board_internal`: retired. No tool refuses a board or a working sheet any more; show it with its link.
- Known gaps: `cast_turnaround_inputs` and `style_not_confirmed` appear in the locked spec but no code raises them yet. The style gate ("after story and style are confirmed") is not enforced by code.
- `storyboard_not_approved`: a clip was prepared before its storyboard was approved (409). Once every frame is kept (`morpheus_approve_storyboard` / `approveStoryboard`), offer the output wave (`request_approval`, `wave: "output"`) and prepare the clip again.

## Proof
Loop 8 (2026-10-26), project `project_loop_8_orchid_gambit_blind_run`: one page card, 0.7 credits, run key `1a6b9e04…`, sheet
`media_5548aa4a…`. Every piece cut clean with no guide line in it; the thumbnail is the portrait alone; the same person in every cell.
Seen: the back-of-head cell drew a second figure (prompt fixed after, one person per view). Run log: handoff/runs/RUN-LOG.md.

## Conversation-driven operation
For the chat agent. The person never sees the route, the job or the node ids.

**Triggers**
- "Make the sheet for Julie", "I need reference sheets for the cast", "Do the turnarounds" (after the story and style are settled).
- A photo attached for a cast member: link it to that member first (media tool, role `reference`), then run this skill. Not this skill: new wardrobe or condition looks (suggest-states), locations or props.

**The call**
- Send the approval request: `generateCastReferences({ project_id, cast })` through the chat `wave` tool. The cast node ids come from `graph_find`. The card shows the price.
- The card then shows on the chat for the person's Approve.

**What to tell the user** (plain words; no ids, no route names, no file names)
- Request: "The reference sheet for Julie is ready for your approval; the card shows the price." Then send the card at once: the person asked for it.
- After request: "Approve the card to start. Nothing is made until you do."
- Done (later, from the walk of results): "The sheets for Julie are ready. Check each one, and tell me which to redo."
- Stopped: "One sheet did not pass its checks. I've flagged it for a look."

**Background work stays silent.** Retries, the dissection, the links and the provider's progress are never narrated. Tell the person only the statuses above.
