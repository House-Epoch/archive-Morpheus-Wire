---
name: generate-cast-references
description: Makes the base reference sheet of each chosen cast member (a 2048x1152 turnaround built from the locked cast template and the project style). Estimate first; the person approves the wave before anything is made.
type: skill
status: built
tags: [studio, media, references, cast, seedream, locked]
relatedTo: [make-references, generate-location-references, generate-prop-references, suggest-states, build-storyboard]
---

# generate-cast-references

## What it does
Makes the base turnaround of each chosen cast member: one 2048x1152 sheet with a front and back full-body view, a three-quarter face icon, an eye close-up and the head profiles. The sheet is an edit of the locked cast template (Figma 168:2247, shipped as a static PNG, never redrawn), so every identity sits on the same grid. The entry maps the chosen cast onto the chat `wave` tool, wave `references`, as an estimate or as an approval request.

## When to use it
- The graph has cast members and the person wants their reference sheets, alone or as part of `make-references`.
- Before `build-storyboard` (frames need the cast's sheets as references).
- Not for locations or props (`generate-location-references`, `generate-prop-references`), and not for new wardrobe or condition looks (`suggest-states`, then the states route).

## Inputs
Entry `generateCastReferences({ ctx, project_id, cast, step })` in `index.mjs`, descriptor `CAST_REFERENCES`:
- `project_id`: string, `^project_[a-z0-9_]{1,160}$`, an existing project. Required.
- `cast`: array of graph node ids (lowercase snake, like `julie`), 1 to 50, unique. Required.
- `step`: `estimate` (default) or `request`.
- No other fields. The cast fields (name, appearance, age, wardrobe, notable mark) and the project style line are read from the graph and the project by Morpheus Wire, not passed in.

## Outputs
- `estimate`: the wave card (`wave_id`, `workspace_id`, `wave: "references"`, `state`, `estimate_credits`, `items`). Writes nothing.
- `request`: the same card with `approve`. The person presses Approve on the card. Nothing is generated before that.
- What changes in the graph after approval (Morpheus Wire): each piece is stored unmarked and linked to its identity with a role (FRONT, BACK, ICON, EYES, L-PROFILE, R-PROFILE, BACK HEAD, or MARK when a notable mark replaces the back-of-head strip). The node icon is the ICON piece (C).

## How to run it
```
generateCastReferences({ ctx, project_id: 'project_julie', cast: ['julie'] })              // estimate
generateCastReferences({ ctx, project_id: 'project_julie', cast: ['julie'], step: 'request' })  // approval card
```
The entry calls the chat tool `wave` (`studio/tools.mjs`) with `{ action: 'estimate' | 'request_approval', wave: 'references', include: ['julie:'] }`. Each chosen node becomes the prefix `<node>:`, which selects all of that node's items.

## What runs inside
Step by step, with the model route from MEDIA_LOCKED §8:
1. **Base turnaround (edit).** Seedream 5 Flash on Higgsfield, 1 credit, one edit call.
   - Image 1: the template PNG (`_media/templates/cast-turnaround-template-2048x1152.png`, exported from 168:2247 at 1x). Static asset.
   - Image 2: the style reference image from the L6 EXPRESSION node.
   - Image 3 (optional): the user's photo of the character, with the line `Match the person in image 3 exactly.`
   - Prompt (verbatim, Story House text node 420:2381, with the fields filled from the graph):

     > Edit image 1. Image 1 is a character reference-sheet template: a white canvas divided by black grid lines into labeled cells. Paint ONE character, [CHARACTER NAME], into the cells. Keep every grid line and cell boundary exactly where it is and fill each cell edge to edge.
     > Character: [APPEARANCE]. Age [AGE]. Wearing [WARDROBE].
     > Cell A (left): full-body FRONT view, standing, neutral pose, arms relaxed, head to feet inside the cell.
     > Cell B (middle): full-body BACK view, same pose and same scale as A.
     > Cell C (right, large): three-quarter face portrait, head and shoulders, on pure white.
     > Cell D (top-right strip): close-up of both eyes.
     > Bottom-right strip: E1 left profile of the head, E2 right profile of the head, E3 back of the head.
     > [IF NOTABLE MARK] Replace the bottom-right strip with one close-up of [NOTABLE MARK].
     > Same person, same face, same proportions and same wardrobe in every cell. Cells A, B, D and E on a soft white-to-grey gradient; cell C on pure white. Even neutral studio light. No text, labels, numbers, borders or watermarks inside the cells.
     > Match the art style, palette and rendering of image 2 exactly. [STYLE LINE]
2. **Output check.** The 2048x1152 result is checked: valid file, 16:9, not blank. One retry, then the item is flagged (`auto_check_failed`). A passing result is stored unmarked (no name tags on the stored original).
3. **Dissect** at the template's pixel boxes: A 0-645 x 0-1152; B 651-1293 x 0-1152; D 1299-2048 x 0-197; C 1299-2048 x 203-949; E1 1299-1546, E2 1552-1797, E3 1803-2048 (all x 955-1152). Each piece is tagged and linked.
4. **Age variants** (later step): an edit of the base sheet, Nano Banana 2.1, its own full sheet, same crops.
5. **States** (later step): an edit of the identity's own sheet, Nano Banana 2.1, differences only, pinned to time points. Chosen by the person in `suggest-states`.

Estimate and approval are the only steps this skill touches. Steps 1 to 3 run in Morpheus Wire after approval.

## Rules it keeps
- Nothing is generated before the person approves the wave (one approval; a rejected item is redone alone).
- Only chosen cast nodes are included; the entry never widens the scope.
- Stored originals carry no tags. Name tags exist only on the temporary copy sent into a generation.
- Every piece is linked with its role and parent identity. The node icon is never a state.
- Seedream 5 Flash is the route for the base turnaround; Nano Banana 2.1 for variants and states (MEDIA_LOCKED §8).
- The 21:9 3024x1296 sheet (node 168:3016) is not used for cast. The 16:9 template 168:2247 is.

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
  - `board_internal`: a board or a working sheet was asked for directly. The chat never does this.
- Known gaps: `cast_turnaround_inputs`, `style_not_confirmed` and `storyboard_not_approved` appear in the locked spec but no code raises them yet. The style gate ("after story and style are confirmed") is not enforced by code.

## Proof
pending live proof. No run exists yet. The proof is one real generated sheet with its dissected pieces, on the Story House board.

## Conversation-driven operation
For the chat agent. The person never sees the route, the job or the node ids.

**Triggers**
- "Make the sheet for Julie", "I need reference sheets for the cast", "Do the turnarounds" (after the story and style are settled).
- A photo attached for a cast member: link it to that member first (media tool, role `reference`), then run this skill. Not this skill: new wardrobe or condition looks (suggest-states), locations or props.

**The call**
- Estimate first: `generateCastReferences({ project_id, cast, step: 'estimate' })` through the chat `wave` tool. The cast node ids come from `graph_find`.
- When the person agrees to the price: the same call with `step: 'request'`. The card then shows on the chat for the person's Approve.

**What to tell the user** (plain words; no ids, no route names, no file names)
- Estimate: "The reference sheets for Julie would cost about <estimate_credits> credits, read from the estimate. Want me to send it for your approval?"
- After request: "Approve the card to start. Nothing is made until you do."
- Done (later, from the walk of results): "The sheets for Julie are ready. Check each one, and tell me which to redo."
- Stopped: "One sheet did not pass its checks. I've flagged it for a look."

**Background work stays silent.** Retries, the dissection, the links and the provider's progress are never narrated. Tell the person only the statuses above.
